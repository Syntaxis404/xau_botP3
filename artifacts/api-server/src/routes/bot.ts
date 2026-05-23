import { Router, type IRouter } from "express";
import fs from "fs";
import path from "path";
import { execFile, spawn } from "child_process";
import { promisify } from "util";
import type { ChildProcess } from "child_process";
import { appendEvent } from "../lib/activityLog.js";

const router: IRouter = Router();
const execFileAsync = promisify(execFile);

const BOT_DIR = path.resolve(process.cwd(), "../../python-app");

function readJson(file: string): Record<string, unknown> {
  try {
    return JSON.parse(fs.readFileSync(file, "utf-8")) as Record<string, unknown>;
  } catch {
    return {};
  }
}

function writeJson(file: string, data: unknown): void {
  fs.writeFileSync(file, JSON.stringify(data, null, 2));
}

let _botProcess: ChildProcess | null = null;

function isBotRunning(): boolean {
  if (_botProcess !== null && _botProcess.exitCode === null) {
    return true;
  }
  try {
    const runtimeFile = path.join(BOT_DIR, "trades/runtime_state.json");
    const stat = fs.statSync(runtimeFile);
    const ageMs = Date.now() - stat.mtimeMs;
    const state = readJson(runtimeFile);
    const status = (state.status as string) ?? "";
    if (status === "stopped") return false;
    if (ageMs >= 12 * 60 * 1000) return false;
    const ctrl = readJson(path.join(BOT_DIR, "trades/bot_control.json"));
    const cmd = (ctrl.command as string) ?? "running";
    if (cmd === "stop" || cmd === "emergency_stop") return false;
    return status !== "";
  } catch {
    // file doesn't exist yet — bot has never run
  }
  return false;
}

router.post("/bot/start", (_req, res) => {
  if (isBotRunning()) {
    return res.json({ success: false, message: "Bot is already running" });
  }

  try {
    const controlFile = path.join(BOT_DIR, "trades/bot_control.json");
    writeJson(controlFile, {
      command:      "running",
      requested_at: new Date().toISOString(),
      source:       "dashboard_start",
    });
  } catch {
    // non-fatal
  }

  _botProcess = spawn("python3", ["watchdog.py"], {
    cwd:      BOT_DIR,
    detached: false,
    stdio:    "ignore",
  });

  _botProcess.on("exit", () => {
    _botProcess = null;
  });

  appendEvent({ type: "bot_start", label: "Bot started", detail: "Started via dashboard", severity: "success" });

  return res.json({ success: true, message: "Bot started" });
});

router.get("/bot/control", (_req, res) => {
  const ctrl = readJson(path.join(BOT_DIR, "trades/bot_control.json"));
  res.json(
    Object.keys(ctrl).length > 0
      ? ctrl
      : { command: "running", source: "auto", requested_at: null }
  );
});

function _patchRuntimeStatus(status: string): void {
  const runtimeFile = path.join(BOT_DIR, "trades/runtime_state.json");
  try {
    const state = readJson(runtimeFile);
    if (Object.keys(state).length === 0) return;
    state.status = status;
    if (status === "stopped") {
      state.stop_timestamp       = Date.now() / 1000;
      state.consecutive_failures = 0;
    }
    if (status === "paused") {
      state.paused_at = new Date().toUTCString();
    }
    if (status === "running") {
      state.paused_at = null;
    }
    writeJson(runtimeFile, state);
  } catch { /* non-fatal */ }
}

router.post("/bot/control", (req, res) => {
  const { command } = req.body as { command: string };
  const valid = ["running", "paused", "stop", "emergency_stop"];

  if (!valid.includes(command)) {
    return res.status(400).json({ error: `Invalid command. Must be one of: ${valid.join(", ")}` });
  }

  const state = {
    command,
    requested_at: new Date().toISOString(),
    source:       "dashboard",
  };

  try {
    writeJson(path.join(BOT_DIR, "trades/bot_control.json"), state);
  } catch {
    return res.status(500).json({ error: "Failed to write control file" });
  }

  const isStop = command === "stop" || command === "emergency_stop";

  if (isStop && _botProcess !== null) {
    try { _botProcess.kill("SIGTERM"); } catch { /* ignore */ }
  }

  if (isStop) {
    try {
      execFile("pkill", ["-f", "watchdog.py"], () => { /* fire-and-forget */ });
    } catch { /* ignore */ }
  }

  if (isStop)            _patchRuntimeStatus("stopped");
  else if (command === "paused")  _patchRuntimeStatus("paused");
  else if (command === "running") _patchRuntimeStatus("running");

  const eventMap: Record<string, { label: string; detail: string; severity: "info" | "success" | "warning" | "error" }> = {
    running:       { label: "Bot resumed",         detail: "Resume command sent from dashboard",         severity: "success" },
    paused:        { label: "Bot paused",           detail: "Pause command sent from dashboard",          severity: "warning" },
    stop:          { label: "Bot stopped",          detail: "Stop command sent from dashboard",           severity: "info"    },
    emergency_stop:{ label: "Emergency stop",       detail: "Emergency stop triggered from dashboard",    severity: "error"   },
  };
  const ev = eventMap[command];
  if (ev) appendEvent({ type: command, ...ev });

  return res.json({ success: true, ...state });
});

router.get("/trades", (_req, res) => {
  const state = readJson(path.join(BOT_DIR, "trades/paper_trades.json"));
  const wins    = (state.wins    as number) ?? 0;
  const losses  = (state.losses  as number) ?? 0;
  const total   = wins + losses;
  res.json({
    open_trades:   state.open_trades   ?? [],
    closed_trades: state.closed_trades ?? [],
    wins,
    losses,
    win_rate:      total > 0 ? Math.round((wins / total) * 1000) / 10 : 0,
    total_pnl:     state.total_pnl     ?? 0,
    total_pnl_usd: state.total_pnl_usd ?? 0,
  });
});

router.get("/strategy", (_req, res) => {
  const state = readJson(path.join(BOT_DIR, "trades/strategy_stats.json"));
  res.json(state);
});

router.get("/cooldown", (_req, res) => {
  const state = readJson(path.join(BOT_DIR, "trades/cooldown_state.json"));
  res.json(
    Object.keys(state).length > 0
      ? state
      : { active: false, reason: null, expires_at: null }
  );
});

router.get("/risk", (_req, res) => {
  const state = readJson(path.join(BOT_DIR, "trades/risk_state.json"));
  res.json(state);
});

router.get("/telegram/status", (_req, res) => {
  const statusFile = path.join(BOT_DIR, "trades/telegram_status.json");
  const status = readJson(statusFile);
  if (Object.keys(status).length === 0) {
    return res.json({
      connected:          false,
      token_configured:   false,
      chat_id_configured: false,
      last_alert_at:      null,
      last_alert_type:    null,
      error:              "Status file not found — bot has not started yet.",
      checked_at:         null,
    });
  }
  return res.json(status);
});

router.post("/telegram/test", async (_req, res) => {
  try {
    const { stdout } = await execFileAsync(
      "python3",
      ["telegram_test.py"],
      { cwd: BOT_DIR, timeout: 15_000 }
    );
    const result = JSON.parse(stdout.trim()) as { success: boolean; error?: string };
    appendEvent({
      type: "telegram_test",
      label: result.success ? "Telegram test passed" : "Telegram test failed",
      detail: result.success ? "Test message delivered successfully" : (result.error ?? "Could not send test message"),
      severity: result.success ? "success" : "error",
    });
    return res.json(result);
  } catch (err: unknown) {
    const e = err as { stdout?: string; message?: string };
    if (e.stdout) {
      try {
        const result = JSON.parse(e.stdout.trim()) as { success: boolean; error?: string };
        appendEvent({
          type: "telegram_test",
          label: result.success ? "Telegram test passed" : "Telegram test failed",
          detail: result.success ? "Test message delivered successfully" : (result.error ?? "Could not send test message"),
          severity: result.success ? "success" : "error",
        });
        return res.json(result);
      } catch { /* fall through */ }
    }
    appendEvent({ type: "telegram_test", label: "Telegram test failed", detail: e.message ?? "Telegram test failed", severity: "error" });
    return res.json({ success: false, error: e.message ?? "Telegram test failed" });
  }
});

let _marketCache: { data: unknown; ts: number } | null = null;
const MARKET_TTL_MS = 55_000;

router.get("/market", async (_req, res) => {
  if (_marketCache && Date.now() - _marketCache.ts < MARKET_TTL_MS) {
    return res.json(_marketCache.data);
  }

  try {
    const { stdout } = await execFileAsync(
      "python3",
      ["dashboard.py"],
      { cwd: BOT_DIR, timeout: 30_000 }
    );
    const data = JSON.parse(stdout.trim()) as unknown;
    _marketCache = { data, ts: Date.now() };
    return res.json(data);
  } catch {
    if (_marketCache) {
      return res.json({ ..._marketCache.data as object, _stale: true });
    }
    return res.status(503).json({ error: "market data unavailable" });
  }
});

export default router;
