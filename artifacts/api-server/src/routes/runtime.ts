import { Router, type IRouter } from "express";
import fs from "fs";
import path from "path";

const router: IRouter = Router();

const RUNTIME_STATE_FILE = path.resolve(
  process.cwd(),
  "../../python-app/trades/runtime_state.json"
);

const CRASH_LOG_FILE = path.resolve(
  process.cwd(),
  "../../python-app/logs/crash_log.jsonl"
);

function readRuntimeState(): Record<string, unknown> {
  try {
    const raw = fs.readFileSync(RUNTIME_STATE_FILE, "utf-8");
    return JSON.parse(raw) as Record<string, unknown>;
  } catch {
    return { status: "unknown", error: "state file not found" };
  }
}

function getRecentCrashes(n = 5): { timestamp: string; reason: string }[] {
  try {
    const raw = fs.readFileSync(CRASH_LOG_FILE, "utf-8");
    const lines = raw
      .split("\n")
      .filter((l) => l.trim())
      .slice(-200);
    const entries: { timestamp: string; reason: string }[] = [];
    for (let i = lines.length - 1; i >= 0 && entries.length < n; i--) {
      try {
        const parsed = JSON.parse(lines[i]) as Record<string, unknown>;
        entries.push({
          timestamp: (parsed.time as string) ?? (parsed.timestamp as string) ?? "",
          reason:    (parsed.message as string) ?? (parsed.reason as string) ?? "",
        });
      } catch {
        // skip malformed lines
      }
    }
    return entries;
  } catch {
    return [];
  }
}

function normaliseEvents(events: unknown[]): { timestamp: string; type: string; message: string }[] {
  return events.map((ev) => {
    const e = ev as Record<string, unknown>;
    return {
      timestamp: (e.timestamp as string) ?? (e.time as string) ?? "",
      type:      ((e.type as string) ?? "INFO").toUpperCase(),
      message:   (e.message as string) ?? "",
    };
  });
}

function formatUptime(startTs: number | null, stopTs: number | null, status: string): string {
  if (!startTs) return "unknown";
  const endTs = (status === "stopped" && stopTs) ? stopTs : Date.now() / 1000;
  const secs  = Math.max(0, Math.floor(endTs - startTs));
  const days  = Math.floor(secs / 86400);
  const hrs   = Math.floor((secs % 86400) / 3600);
  const mins  = Math.floor((secs % 3600) / 60);
  const sec   = secs % 60;
  if (days > 0) return `${days}d ${hrs}h ${mins}m`;
  if (hrs  > 0) return `${hrs}h ${mins}m`;
  return `${mins}m ${sec}s`;
}

function deriveHealth(state: Record<string, unknown>, fileAgeMs: number): string {
  const status   = (state.status as string) || "unknown";
  const failures = (state.consecutive_failures as number) || 0;
  if (status === "stopped")    return "stopped";
  if (status === "paused")     return "paused";
  if ((status === "running" || status === "recovering") && fileAgeMs > 12 * 60 * 1000) {
    return "stopped";
  }
  if (failures >= 5)           return "critical";
  if (failures >= 2)           return "degraded";
  if (status === "recovering") return "recovering";
  return "healthy";
}

router.get("/runtime", (_req, res) => {
  const state   = readRuntimeState();
  const startTs = (state.start_timestamp as number) ?? null;
  const stopTs  = (state.stop_timestamp  as number) ?? null;
  const rawEvents = (state.recovery_events as unknown[]) ?? [];

  let fileAgeMs = 0;
  try {
    const stat = fs.statSync(RUNTIME_STATE_FILE);
    fileAgeMs = Date.now() - stat.mtimeMs;
  } catch { /* file might not exist */ }

  const health     = deriveHealth(state, fileAgeMs);
  const isStopped  = health === "stopped";
  const realStatus = isStopped && (state.status as string) !== "stopped"
    ? "stopped"
    : (state.status as string) ?? "unknown";

  const uptimeSeconds = (() => {
    if (!startTs) return 0;
    const endTs = (isStopped && stopTs) ? stopTs : Date.now() / 1000;
    return Math.max(0, endTs - startTs);
  })();

  const summary = {
    health,
    status:               realStatus,
    uptime:               formatUptime(startTs, stopTs, realStatus),
    uptime_seconds:       uptimeSeconds,
    loop_alive:           !isStopped && fileAgeMs < 12 * 60 * 1000,
    restart_count:        state.restart_count        ?? 0,
    total_crashes:        state.total_crashes        ?? 0,
    consecutive_failures: state.consecutive_failures ?? 0,
    last_healthy_at:      state.last_healthy_at      ?? null,
    last_crash_at:        state.last_crash_at        ?? null,
    last_crash_reason:    state.last_crash_reason    ?? null,
    last_cycle_at:        state.last_cycle_at        ?? null,
    paused_at:            state.paused_at            ?? null,
    recent_events:        normaliseEvents(rawEvents.slice(-10)),
    recent_crashes:       getRecentCrashes(5),
  };

  res.json(summary);
});

export default router;
