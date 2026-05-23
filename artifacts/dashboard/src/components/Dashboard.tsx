import { useState } from "react";
import { useBotData } from "@/hooks/use-bot-data";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import {
  AlertTriangle, ArrowDownRight, ArrowUpRight, Ban,
  CheckCircle2, Clock, ActivitySquare, RefreshCcw,
  ShieldAlert, Timer, WifiOff,
} from "lucide-react";
import { format } from "date-fns";
import BotControls from "./BotControls";
import SetupWizard from "./SetupWizard";
import Mt5StatusCard from "./Mt5Status";
import EnvHealthCard from "./EnvHealth";
import ActivityTimeline from "./ActivityTimeline";

export default function Dashboard() {
  const {
    runtime, trades, strategyResp, cooldown, risk, market,
    controlData, setup, mt5Status, envHealth, activityLog, lastRefreshed, isOffline,
    sendControl, startBot, saveSetup, validateSetup, checkMt5,
  } = useBotData();

  const [, setTelegramTesting] = useState(false);
  const [, setTelegramTestResult] = useState<{ success: boolean; error?: string } | null>(null);

  const getHealthColor = (health?: string) => {
    switch (health) {
      case "healthy":    return "bg-emerald-500/10 text-emerald-400 border-emerald-500/20";
      case "paused":     return "bg-amber-500/10  text-amber-400  border-amber-500/20";
      case "degraded":   return "bg-amber-500/10  text-amber-400  border-amber-500/20";
      case "critical":   return "bg-red-500/10    text-red-400    border-red-500/20";
      case "recovering": return "bg-blue-500/10   text-blue-400   border-blue-500/20";
      case "stopped":    return "bg-gray-500/10   text-gray-400   border-gray-500/20";
      default:           return "bg-gray-500/10   text-gray-400   border-gray-500/20";
    }
  };

  const pnlColor = (val: number) =>
    val > 0 ? "text-emerald-400" : val < 0 ? "text-red-400" : "text-gray-400";

  const usd = (val?: number | null) => {
    if (val == null) return "--";
    return new Intl.NumberFormat("en-US", {
      style: "currency", currency: "USD", minimumFractionDigits: 2,
    }).format(val);
  };

  const strategies = strategyResp?.strategies ?? null;

  return (
    <div className="min-h-screen bg-background text-foreground pb-12 font-mono selection:bg-primary/30">

      {/* Header */}
      <header className="sticky top-0 z-50 border-b border-border bg-background/95 backdrop-blur">
        <div className="container mx-auto px-4 h-12 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <h1 className="text-base font-bold tracking-tight">XAUUSD Bot</h1>
            {runtime ? (
              <Badge variant="outline"
                className={`rounded-sm text-[10px] uppercase px-1.5 py-0 ${getHealthColor(runtime.health)}`}>
                {runtime.health}
              </Badge>
            ) : (
              <Skeleton className="h-5 w-20" />
            )}
            {runtime && (
              <span className="text-xs text-muted-foreground hidden sm:inline">{runtime.status}</span>
            )}
          </div>
          <div className="flex items-center gap-4 text-xs text-muted-foreground">
            {runtime && (
              <span className="flex items-center gap-1">
                <Clock className="w-3 h-3" /> {runtime.uptime}
              </span>
            )}
            <span className="flex items-center gap-1">
              <RefreshCcw className="w-3 h-3" />
              {lastRefreshed ? format(lastRefreshed, "HH:mm:ss") : "--:--:--"}
            </span>
          </div>
        </div>
      </header>

      <main className="container mx-auto px-4 pt-5">
        <div className="space-y-4">

          {/* API unreachable banner */}
          {isOffline && !runtime && (
            <div className="flex items-center gap-3 px-4 py-3 rounded-md border border-amber-500/30 bg-amber-500/5 text-amber-400 text-sm">
              <ActivitySquare className="w-4 h-4 shrink-0" />
              <span>API unreachable — the bot data server may be starting up. Controls below are still available.</span>
            </div>
          )}

          {/* Setup Wizard */}
          <SetupWizard
            setup={setup}
            onSave={saveSetup}
            onValidate={validateSetup}
          />

          {/* Bot Controls */}
          <BotControls
            runtime={runtime}
            controlData={controlData}
            isOffline={isOffline}
            onStart={startBot}
            onPause={() => sendControl("paused")}
            onResume={() => sendControl("running")}
            onStop={() => sendControl("stop")}
            onEmergencyStop={() => sendControl("emergency_stop")}
          />

          {/* Python Environment Health */}
          <EnvHealthCard envHealth={envHealth} />

          {/* Activity Timeline */}
          <ActivityTimeline events={activityLog} />

          {/* Main data grid */}
          {(runtime || trades || market) && (
          <div className="space-y-4">

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">

              {/* Live Price */}
              <Card className="lg:col-span-2 border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2 flex flex-row items-start justify-between">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Live Market · XAUUSD</CardTitle>
                  {market?._stale && (
                    <Badge variant="outline" className="text-amber-500 border-amber-500/20 bg-amber-500/10 text-[10px]">STALE</Badge>
                  )}
                </CardHeader>
                <CardContent>
                  {market ? (
                    <div className="flex flex-col sm:flex-row sm:items-end gap-5">
                      <div>
                        <div className="text-5xl font-bold tracking-tight text-white">
                          {market.price.toFixed(2)}
                        </div>
                        <div className="flex flex-wrap items-center gap-2 mt-2">
                          <Badge variant="outline" className="bg-primary/10 text-primary border-primary/20 text-[10px]">
                            {market.regime?.label ?? market.regime?.regime ?? "Unknown"}
                          </Badge>
                          <span className="text-xs border border-border px-2 py-0.5 rounded flex items-center gap-0.5">
                            1H {market.trend_1h === "Bullish"
                              ? <ArrowUpRight className="w-3 h-3 text-emerald-400" />
                              : <ArrowDownRight className="w-3 h-3 text-red-400" />}
                            <span className={market.trend_1h === "Bullish" ? "text-emerald-400" : "text-red-400"}>
                              {market.trend_1h}
                            </span>
                          </span>
                          <span className="text-xs border border-border px-2 py-0.5 rounded flex items-center gap-0.5">
                            15M {market.trend_15m === "Bullish"
                              ? <ArrowUpRight className="w-3 h-3 text-emerald-400" />
                              : <ArrowDownRight className="w-3 h-3 text-red-400" />}
                            <span className={market.trend_15m === "Bullish" ? "text-emerald-400" : "text-red-400"}>
                              {market.trend_15m}
                            </span>
                          </span>
                        </div>
                      </div>
                      <div className="grid grid-cols-2 gap-x-8 gap-y-2 text-sm">
                        <div>
                          <div className="text-muted-foreground text-xs">RSI (5m)</div>
                          <div className={`font-semibold ${market.rsi_5m < 30 ? "text-emerald-400" : market.rsi_5m > 70 ? "text-red-400" : ""}`}>
                            {market.rsi_5m.toFixed(1)}
                          </div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs">ATR</div>
                          <div className="font-semibold">{market.atr.toFixed(2)}</div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs">EMA 50/1h</div>
                          <div className="font-semibold">{market.ema50_1h.toFixed(2)}</div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs">EMA 200/1h</div>
                          <div className="font-semibold">{market.ema200_1h.toFixed(2)}</div>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <Skeleton className="h-28 w-full" />
                  )}
                </CardContent>
              </Card>

              {/* P&L Summary */}
              <Card className="border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Performance</CardTitle>
                </CardHeader>
                <CardContent>
                  {trades ? (
                    <div className="space-y-4">
                      <div>
                        <div className="text-xs text-muted-foreground mb-1">Total P&L</div>
                        <div className={`text-3xl font-bold ${pnlColor(trades.total_pnl_usd)}`}>
                          {trades.total_pnl_usd >= 0 ? "+" : ""}{usd(trades.total_pnl_usd)}
                        </div>
                      </div>
                      <div className="grid grid-cols-2 gap-2 text-sm border-t border-border/30 pt-3">
                        <div>
                          <div className="text-muted-foreground text-xs mb-1">Win Rate</div>
                          <div className="font-semibold">{trades.win_rate.toFixed(1)}%</div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs mb-1">W / L</div>
                          <div className="font-semibold">
                            <span className="text-emerald-400">{trades.wins}</span>
                            {" / "}
                            <span className="text-red-400">{trades.losses}</span>
                          </div>
                        </div>
                      </div>
                    </div>
                  ) : <Skeleton className="h-24 w-full" />}
                </CardContent>
              </Card>

              {/* Risk Engine */}
              <Card className="border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2 flex flex-row items-center justify-between">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Risk Engine</CardTitle>
                  {risk?.blocked && <ShieldAlert className="w-4 h-4 text-red-500" />}
                </CardHeader>
                <CardContent>
                  {risk ? (
                    <div className="space-y-3">
                      {risk.blocked ? (
                        <div className="bg-red-500/10 border border-red-500/20 text-red-400 p-2 rounded text-xs flex items-start gap-2">
                          <Ban className="w-3.5 h-3.5 mt-0.5 shrink-0" />
                          <div>
                            <div className="font-bold">BLOCKED</div>
                            <div className="opacity-75">{risk.block_reason}</div>
                          </div>
                        </div>
                      ) : (
                        <div className="bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 p-2 rounded text-xs flex items-center gap-2">
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          <span className="font-semibold">ACTIVE & ALLOWED</span>
                        </div>
                      )}
                      <div className="grid grid-cols-2 gap-y-2 gap-x-2 text-sm">
                        <div>
                          <div className="text-muted-foreground text-xs">Daily P&L</div>
                          <div className={pnlColor(risk.daily_pnl)}>{usd(risk.daily_pnl)}</div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs">Trades Today</div>
                          <div className="text-gray-300">{risk.trades_today}</div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs">Loss Streak</div>
                          <div className={risk.consecutive_losses > 0 ? "text-amber-400" : "text-gray-300"}>
                            {risk.consecutive_losses}
                          </div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs">Balance</div>
                          <div className="text-gray-300">{usd(risk.starting_balance)}</div>
                        </div>
                      </div>
                    </div>
                  ) : <Skeleton className="h-24 w-full" />}
                </CardContent>
              </Card>

              {/* Cooldown (only shown when active) */}
              {cooldown?.active && (
                <Card className="lg:col-span-1 border-amber-500/30 bg-amber-500/5 shadow-none">
                  <CardHeader className="pb-2 flex flex-row items-center justify-between">
                    <CardTitle className="text-xs text-amber-400 uppercase tracking-widest">Cooldown Active</CardTitle>
                    <Timer className="w-4 h-4 text-amber-400" />
                  </CardHeader>
                  <CardContent className="text-sm">
                    <div className="text-amber-300/90 mb-1">{cooldown.reason}</div>
                    <div className="text-xs text-amber-500/70">
                      Expires: {cooldown.expires_at ? new Date(cooldown.expires_at).toLocaleTimeString() : "unknown"}
                    </div>
                  </CardContent>
                </Card>
              )}

              {/* Strategies */}
              <Card className="lg:col-span-2 border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2 flex flex-row items-start justify-between">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Strategies</CardTitle>
                  {strategyResp?.active_strategy && (
                    <Badge variant="outline" className="bg-primary/10 text-primary border-primary/20 text-[10px]">
                      Active: {strategyResp.active_strategy.replace(/_/g, " ")}
                    </Badge>
                  )}
                </CardHeader>
                <CardContent>
                  {strategies ? (
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                      {Object.entries(strategies).map(([key, data]) => (
                        <div key={key} className="border border-border/50 rounded-md p-3 bg-background/40">
                          <div className="flex items-center justify-between mb-2">
                            <div className="text-xs font-semibold truncate pr-2">{data.display_name ?? key.replace(/_/g, " ")}</div>
                            <div className={`w-2 h-2 rounded-full shrink-0 ${data.effectively_enabled ? "bg-emerald-500" : "bg-gray-600"}`} />
                          </div>
                          <div className={`text-lg font-bold mb-1 ${pnlColor(data.total_pnl_usd)}`}>
                            {usd(data.total_pnl_usd)}
                          </div>
                          <div className="text-xs text-muted-foreground">
                            W <span className="text-emerald-400">{data.wins}</span>{" "}
                            L <span className="text-red-400">{data.losses}</span>
                            {data.win_rate != null && (
                              <span className="ml-2 text-gray-500">({data.win_rate.toFixed(0)}%)</span>
                            )}
                          </div>
                          {data.auto_disabled && (
                            <div className="text-[10px] text-amber-400 mt-1">Auto-disabled</div>
                          )}
                        </div>
                      ))}
                    </div>
                  ) : <Skeleton className="h-24 w-full" />}
                  {strategyResp?.last_selection_reason && (
                    <div className="mt-3 text-xs text-muted-foreground border-t border-border/30 pt-2 leading-relaxed">
                      {strategyResp.last_selection_reason}
                    </div>
                  )}
                </CardContent>
              </Card>

              {/* Open Positions */}
              <Card className="lg:col-span-2 border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2 flex flex-row items-center justify-between">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Open Positions</CardTitle>
                  <Badge variant="secondary" className="text-xs">{trades?.open_trades?.length ?? 0}</Badge>
                </CardHeader>
                <CardContent>
                  {trades ? (
                    trades.open_trades.length > 0 ? (
                      <div className="space-y-2 max-h-[260px] overflow-y-auto pr-1 custom-scrollbar">
                        {trades.open_trades.map(trade => (
                          <div key={trade.id}
                            className="flex items-center justify-between p-2.5 border border-border/50 rounded bg-background/40 text-sm">
                            <div className="flex items-center gap-2.5">
                              <span className={`font-bold px-1.5 py-0.5 rounded text-[10px] ${trade.direction === "BUY" ? "bg-emerald-500/20 text-emerald-400" : "bg-red-500/20 text-red-400"}`}>
                                {trade.direction}
                              </span>
                              <div>
                                <div className="font-medium">{trade.lot_size} lot @ {trade.entry_price.toFixed(2)}</div>
                                <div className="text-xs text-muted-foreground">
                                  {trade.strategy.replace(/_/g, " ")} &bull; score {trade.quality_score}
                                </div>
                              </div>
                            </div>
                            <div className={`font-bold text-right ${pnlColor(trade.pnl_usd)}`}>
                              {usd(trade.pnl_usd)}
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div className="text-center py-8 text-muted-foreground text-xs border border-dashed border-border/40 rounded">
                        No open positions
                      </div>
                    )
                  ) : <Skeleton className="h-28 w-full" />}
                </CardContent>
              </Card>

              {/* System Health */}
              <Card className="lg:col-span-2 border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">System Health</CardTitle>
                </CardHeader>
                <CardContent>
                  {runtime ? (
                    <div className="space-y-3">
                      <div className="grid grid-cols-4 gap-3 text-sm">
                        <div>
                          <div className="text-muted-foreground text-xs mb-1">Restarts</div>
                          <div className="font-semibold text-lg">{runtime.restart_count}</div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs mb-1">Crashes</div>
                          <div className={`font-semibold text-lg ${runtime.total_crashes > 0 ? "text-amber-400" : ""}`}>
                            {runtime.total_crashes}
                          </div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs mb-1">Consec. Fails</div>
                          <div className={`font-semibold text-lg ${runtime.consecutive_failures > 0 ? "text-red-400" : ""}`}>
                            {runtime.consecutive_failures}
                          </div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs mb-1">Last Healthy</div>
                          <div className="text-xs text-gray-300 mt-1">
                            {runtime.last_healthy_at
                              ? format(new Date(runtime.last_healthy_at), "MM/dd HH:mm")
                              : "Never"}
                          </div>
                        </div>
                      </div>
                      {runtime.last_crash_reason && (
                        <div className="p-2.5 bg-red-500/10 border border-red-500/20 rounded text-xs">
                          <div className="flex items-center gap-2 text-red-400 mb-1">
                            <AlertTriangle className="w-3.5 h-3.5" />
                            <span className="font-bold uppercase tracking-wider">Last Crash</span>
                            {runtime.last_crash_at && (
                              <span className="opacity-60 ml-auto">{format(new Date(runtime.last_crash_at), "MM/dd HH:mm")}</span>
                            )}
                          </div>
                          <div className="text-red-300/80 font-mono break-all line-clamp-2">{runtime.last_crash_reason}</div>
                        </div>
                      )}
                    </div>
                  ) : <Skeleton className="h-24 w-full" />}
                </CardContent>
              </Card>

              {/* Recovery Events */}
              <Card className="lg:col-span-2 border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Recovery Events</CardTitle>
                </CardHeader>
                <CardContent>
                  {runtime ? (
                    <div className="space-y-0 max-h-[200px] overflow-y-auto custom-scrollbar text-xs font-mono pr-1">
                      {runtime.recent_events.length > 0 ? (
                        runtime.recent_events.map((ev, i) => (
                          <div key={i} className="flex gap-2 py-1.5 border-b border-border/20 last:border-0 hover:bg-white/[0.03] px-1 transition-colors">
                            <span className="text-muted-foreground shrink-0 w-11">
                              {format(new Date(ev.timestamp), "HH:mm")}
                            </span>
                            <span className={`shrink-0 w-16 ${
                              ev.type === "ERROR"    ? "text-red-400"   :
                              ev.type === "WARNING"  ? "text-amber-400" :
                              ev.type === "INFO"     ? "text-blue-400"  : "text-gray-500"
                            }`}>{ev.type}</span>
                            <span className="text-gray-300 truncate">{ev.message}</span>
                          </div>
                        ))
                      ) : (
                        <div className="text-center py-6 text-muted-foreground">No events recorded</div>
                      )}
                    </div>
                  ) : <Skeleton className="h-24 w-full" />}
                </CardContent>
              </Card>

              {/* MT5 Connection */}
              <div className="lg:col-span-2">
                <Mt5StatusCard mt5={mt5Status} onCheck={checkMt5} />
              </div>

              {/* Closed Trades */}
              {trades && trades.closed_trades.length > 0 && (
                <Card className="lg:col-span-4 border-border/50 bg-card/50 shadow-none">
                  <CardHeader className="pb-2 flex flex-row items-center justify-between">
                    <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Recent Closed Trades</CardTitle>
                    <Badge variant="secondary" className="text-xs">{trades.closed_trades.length}</Badge>
                  </CardHeader>
                  <CardContent>
                    <div className="space-y-1.5 max-h-[300px] overflow-y-auto pr-1 custom-scrollbar">
                      {trades.closed_trades.slice(0, 20).map(trade => (
                        <div key={trade.id}
                          className="flex items-center justify-between p-2.5 border border-border/50 rounded bg-background/40 text-xs">
                          <div className="flex items-center gap-2.5">
                            <span className={`font-bold px-1.5 py-0.5 rounded ${trade.direction === "BUY" ? "bg-emerald-500/20 text-emerald-400" : "bg-red-500/20 text-red-400"}`}>
                              {trade.direction}
                            </span>
                            <div>
                              <span className="font-medium">{trade.entry_price.toFixed(2)}</span>
                              <span className="text-muted-foreground mx-1">→</span>
                              <span className="font-medium">{trade.exit_price.toFixed(2)}</span>
                              <span className="text-muted-foreground ml-2">{trade.strategy.replace(/_/g, " ")}</span>
                            </div>
                          </div>
                          <div className="flex items-center gap-3">
                            <span className="text-muted-foreground">{new Date(trade.close_time).toLocaleTimeString()}</span>
                            <span className={`font-bold ${pnlColor(trade.pnl_usd)}`}>{usd(trade.pnl_usd)}</span>
                            <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${trade.outcome === "win" ? "bg-emerald-500/20 text-emerald-400" : "bg-red-500/20 text-red-400"}`}>
                              {trade.outcome.toUpperCase()}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </CardContent>
                </Card>
              )}

            </div>
          </div>
          )}

          {/* Offline / no data banner */}
          {isOffline && runtime && (
            <div className="flex items-center gap-3 px-4 py-3 rounded-md border border-red-500/30 bg-red-500/5 text-red-400 text-sm">
              <WifiOff className="w-4 h-4 shrink-0" />
              <span>Connection lost — displaying last known data.</span>
            </div>
          )}

        </div>
      </main>
    </div>
  );
}
