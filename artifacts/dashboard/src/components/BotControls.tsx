import { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Play, Pause, Square, Zap, Activity, Clock, RefreshCcw, WifiOff,
} from "lucide-react";
import { format } from "date-fns";
import type { RuntimeData, ControlData, ControlResult } from "@/hooks/use-bot-data";

interface BotControlsProps {
  runtime:     RuntimeData | null;
  controlData: ControlData | null;
  isOffline:   boolean;
  onStart:         () => Promise<ControlResult>;
  onPause:         () => Promise<ControlResult>;
  onResume:        () => Promise<ControlResult>;
  onStop:          () => Promise<ControlResult>;
  onEmergencyStop: () => Promise<ControlResult>;
}

type ActionKey = "start" | "pause" | "resume" | "stop" | "estop" | null;

export default function BotControls({
  runtime,
  controlData,
  isOffline,
  onStart,
  onPause,
  onResume,
  onStop,
  onEmergencyStop,
}: BotControlsProps) {
  const [pending, setPending]         = useState<ActionKey>(null);
  const [confirmStop, setConfirmStop] = useState(false);
  const [feedback, setFeedback]       = useState<{ text: string; ok: boolean } | null>(null);

  const status      = runtime?.status ?? "unknown";
  const health      = runtime?.health ?? "unknown";
  const isRunning   = status === "running" || status === "recovering" || health === "healthy" || health === "recovering" || health === "degraded" || health === "critical";
  const isPaused    = status === "paused"  || health === "paused";
  const isStopped   = !runtime || health === "stopped" || status === "stopped" || status === "unknown" || isOffline;
  const isActive    = isRunning || isPaused;
  const isZombie    = runtime?.loop_alive === false && isRunning;

  const statusConfig: Record<string, { label: string; color: string; dot: string }> = {
    healthy:    { label: "Running",    color: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20", dot: "bg-emerald-500 animate-pulse" },
    running:    { label: "Running",    color: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20", dot: "bg-emerald-500 animate-pulse" },
    recovering: { label: "Recovering", color: "bg-blue-500/10   text-blue-400   border-blue-500/20",     dot: "bg-blue-400  animate-pulse" },
    degraded:   { label: "Degraded",   color: "bg-amber-500/10  text-amber-400  border-amber-500/20",    dot: "bg-amber-400 animate-pulse" },
    critical:   { label: "Critical",   color: "bg-red-500/10    text-red-400    border-red-500/20",      dot: "bg-red-500   animate-pulse" },
    paused:     { label: "Paused",     color: "bg-amber-500/10  text-amber-400  border-amber-500/20",    dot: "bg-amber-400" },
    stopped:    { label: "Stopped",    color: "bg-gray-500/10   text-gray-400   border-gray-500/20",     dot: "bg-gray-500" },
    unknown:    { label: "Offline",    color: "bg-gray-500/10   text-gray-400   border-gray-500/20",     dot: "bg-gray-600" },
  };

  const cfg = statusConfig[health] ?? statusConfig.unknown;

  const run = async (key: ActionKey, action: () => Promise<ControlResult>) => {
    if (pending) return;
    setPending(key);
    setFeedback(null);
    try {
      const result = await action();
      if (!result.success) {
        setFeedback({ text: result.message ?? result.error ?? "Action failed", ok: false });
        setTimeout(() => setFeedback(null), 5000);
      } else {
        setFeedback({ text: key === "start" ? "Bot started — monitoring cycle beginning…" : "", ok: true });
        setTimeout(() => setFeedback(null), 3000);
      }
    } finally {
      setPending(null);
    }
  };

  const handleEmergencyConfirm = async () => {
    setConfirmStop(false);
    await run("estop", onEmergencyStop);
  };

  const fmtTime = (ts: string | null | undefined) => {
    if (!ts) return "--";
    try { return format(new Date(ts), "HH:mm:ss"); } catch { return ts; }
  };

  return (
    <>
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2 flex flex-row items-center justify-between">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">
            Bot Controls
          </CardTitle>
          <div className="flex items-center gap-2">
            {runtime ? (
              <>
                <span className={`w-2 h-2 rounded-full ${cfg.dot}`} />
                <Badge variant="outline" className={`rounded-sm text-[10px] uppercase px-1.5 py-0 ${cfg.color}`}>
                  {isZombie ? "Zombie" : cfg.label}
                </Badge>
              </>
            ) : (
              <Skeleton className="h-5 w-20" />
            )}
          </div>
        </CardHeader>

        <CardContent>
          <div className="flex flex-col sm:flex-row gap-4">

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-x-6 gap-y-3 text-sm flex-1">
              <div>
                <div className="text-xs text-muted-foreground mb-1 flex items-center gap-1">
                  <Activity className="w-3 h-3" /> Monitoring
                </div>
                {runtime ? (
                  <div className={`font-semibold text-xs flex items-center gap-1.5 ${
                    isZombie    ? "text-red-400"     :
                    isRunning   ? "text-emerald-400" :
                    isPaused    ? "text-amber-400"   : "text-gray-500"
                  }`}>
                    <span className={`w-1.5 h-1.5 rounded-full ${
                      isZombie  ? "bg-red-500"     :
                      isRunning ? "bg-emerald-500 animate-pulse" :
                      isPaused  ? "bg-amber-400"   : "bg-gray-600"
                    }`} />
                    {isZombie ? "Zombie (stale)" : isPaused ? "Paused" : isRunning ? "Active" : "Inactive"}
                  </div>
                ) : <Skeleton className="h-4 w-16" />}
              </div>

              <div>
                <div className="text-xs text-muted-foreground mb-1 flex items-center gap-1">
                  <Clock className="w-3 h-3" /> Uptime
                </div>
                {runtime ? (
                  <div className="font-semibold text-xs text-gray-300">
                    {isStopped && !isPaused ? <span className="text-gray-500">—</span> : runtime.uptime}
                  </div>
                ) : <Skeleton className="h-4 w-14" />}
              </div>

              <div>
                <div className="text-xs text-muted-foreground mb-1 flex items-center gap-1">
                  <RefreshCcw className="w-3 h-3" /> Last Cycle
                </div>
                {runtime ? (
                  <div className="font-semibold text-xs text-gray-300">{fmtTime(runtime.last_cycle_at)}</div>
                ) : <Skeleton className="h-4 w-16" />}
              </div>

              <div>
                <div className="text-xs text-muted-foreground mb-1">Control</div>
                {controlData ? (
                  <div className="font-semibold text-xs text-gray-400 capitalize">
                    {controlData.command.replace(/_/g, " ")}
                    {controlData.source !== "auto" && (
                      <span className="text-muted-foreground ml-1 normal-case">({controlData.source})</span>
                    )}
                  </div>
                ) : <Skeleton className="h-4 w-16" />}
              </div>
            </div>

            <div className="flex flex-row sm:flex-col gap-2 justify-end sm:justify-start sm:items-end">

              <Button
                size="sm"
                variant="outline"
                className={`gap-1.5 text-xs transition-colors ${
                  isStopped && !isActive
                    ? "text-emerald-400 border-emerald-500/40 hover:bg-emerald-500/10 hover:border-emerald-500/60"
                    : "text-gray-600 border-gray-700/40 opacity-40 cursor-not-allowed"
                }`}
                disabled={pending !== null || isActive}
                onClick={() => !isActive && run("start", onStart)}
              >
                <Play className="w-3.5 h-3.5" />
                {pending === "start" ? "Starting…" : "Start Bot"}
              </Button>

              {isRunning && !isZombie && (
                <Button
                  size="sm"
                  variant="outline"
                  className="gap-1.5 text-amber-400 border-amber-500/30 hover:bg-amber-500/10 hover:border-amber-500/50 text-xs"
                  disabled={pending !== null}
                  onClick={() => run("pause", onPause)}
                >
                  <Pause className="w-3.5 h-3.5" />
                  {pending === "pause" ? "Pausing…" : "Pause Bot"}
                </Button>
              )}

              {isPaused && (
                <Button
                  size="sm"
                  variant="outline"
                  className="gap-1.5 text-emerald-400 border-emerald-500/30 hover:bg-emerald-500/10 hover:border-emerald-500/50 text-xs"
                  disabled={pending !== null}
                  onClick={() => run("resume", onResume)}
                >
                  <Play className="w-3.5 h-3.5" />
                  {pending === "resume" ? "Resuming…" : "Resume Bot"}
                </Button>
              )}

              {(isActive || isZombie) && (
                <Button
                  size="sm"
                  variant="outline"
                  className="gap-1.5 text-gray-300 border-gray-500/30 hover:bg-gray-500/10 hover:border-gray-500/50 text-xs"
                  disabled={pending !== null}
                  onClick={() => run("stop", onStop)}
                >
                  <Square className="w-3.5 h-3.5" />
                  {pending === "stop" ? "Stopping…" : "Stop Bot"}
                </Button>
              )}

              <Button
                size="sm"
                variant="outline"
                className={`gap-1.5 text-xs ${
                  isStopped && !isActive
                    ? "text-gray-700 border-gray-800/30 opacity-30 cursor-not-allowed"
                    : "text-red-400 border-red-500/30 hover:bg-red-500/10 hover:border-red-500/50"
                }`}
                disabled={pending !== null || (isStopped && !isActive)}
                onClick={() => setConfirmStop(true)}
              >
                <Zap className="w-3.5 h-3.5" />
                {pending === "estop" ? "Stopping…" : "Emergency Stop"}
              </Button>

            </div>
          </div>

          {feedback && feedback.text && (
            <div className={`mt-3 text-xs rounded px-3 py-2 flex items-center gap-2 ${
              feedback.ok
                ? "text-emerald-400 bg-emerald-500/10 border border-emerald-500/20"
                : "text-amber-400 bg-amber-500/10 border border-amber-500/20"
            }`}>
              {feedback.text}
            </div>
          )}

          {isZombie && (
            <div className="mt-3 text-xs text-red-400 bg-red-500/10 border border-red-500/20 rounded px-3 py-2 flex items-start gap-2">
              <WifiOff className="w-3.5 h-3.5 mt-0.5 shrink-0" />
              <div>
                <div className="font-bold mb-0.5">Zombie process detected</div>
                <div className="opacity-80">
                  Runtime file shows "running" but no heartbeat in the last 12 minutes.
                  Click Stop Bot to clear the state, then Start Bot to restart.
                </div>
              </div>
            </div>
          )}

          {isPaused && runtime?.paused_at && (
            <div className="mt-3 text-xs text-amber-400 bg-amber-500/5 border border-amber-500/20 rounded px-3 py-2 flex items-center gap-2">
              <Pause className="w-3 h-3 shrink-0" />
              Bot paused since {fmtTime(runtime.paused_at)} — trading cycles suspended.
              Click Resume to continue.
            </div>
          )}

          {isStopped && !isPaused && runtime && !isZombie && (
            <div className="mt-3 text-xs text-gray-500 bg-gray-500/5 border border-gray-700/30 rounded px-3 py-2 flex items-center gap-2">
              <Square className="w-3 h-3 shrink-0" />
              Bot stopped. Click Start Bot to begin a new monitoring session.
            </div>
          )}
        </CardContent>
      </Card>

      <Dialog open={confirmStop} onOpenChange={setConfirmStop}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-red-400">
              <Zap className="w-4 h-4" /> Emergency Stop
            </DialogTitle>
            <DialogDescription className="text-sm text-muted-foreground pt-1">
              This immediately sends SIGTERM to the bot process and clears all active state.
              Open trades are <strong>not</strong> closed — they stay in paper trade records.
              <br /><br />
              Click <strong>Start Bot</strong> to restart when ready.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2">
            <Button variant="outline" size="sm" onClick={() => setConfirmStop(false)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              size="sm"
              onClick={handleEmergencyConfirm}
              className="gap-1.5"
            >
              <Zap className="w-3.5 h-3.5" />
              Confirm Emergency Stop
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
