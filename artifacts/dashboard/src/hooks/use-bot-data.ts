import { useState, useEffect, useCallback } from 'react';

type HealthStatus = "healthy" | "degraded" | "critical" | "recovering" | "stopped" | "paused";
type Direction = "BUY" | "SELL";

export interface RuntimeData {
  health: HealthStatus;
  status: string;
  uptime: string;
  uptime_seconds: number;
  loop_alive: boolean;
  restart_count: number;
  total_crashes: number;
  consecutive_failures: number;
  last_healthy_at: string | null;
  last_crash_at: string | null;
  last_crash_reason: string | null;
  last_cycle_at: string | null;
  paused_at: string | null;
  recent_events: { timestamp: string; type: string; message: string }[];
  recent_crashes: { timestamp: string; reason: string }[];
}

export interface Trade {
  id: string;
  direction: Direction;
  entry_price: number;
  lot_size: number;
  open_time: string;
  strategy: string;
  quality_score: number;
  stop_loss?: number;
  take_profit?: number;
  pnl_usd: number;
}

export interface ClosedTrade extends Omit<Trade, 'lot_size' | 'quality_score' | 'stop_loss' | 'take_profit' | 'open_time'> {
  exit_price: number;
  outcome: "win" | "loss";
  close_time: string;
}

export interface TradesData {
  open_trades: Trade[];
  closed_trades: ClosedTrade[];
  wins: number;
  losses: number;
  win_rate: number;
  total_pnl: number;
  total_pnl_usd: number;
}

export interface StrategyData {
  wins: number;
  losses: number;
  total_pnl_usd: number;
  user_enabled: boolean;
  effectively_enabled: boolean;
  display_name: string;
  description: string;
  win_rate: number | null;
  total_trades: number;
  last_traded_at: string | null;
  auto_disabled: boolean;
}

export type StrategyMap = Record<string, StrategyData>;

export interface StrategyResponse {
  strategies: StrategyMap;
  active_strategy: string | null;
  last_selection_reason: string | null;
  last_selected_at: string | null;
  last_updated: string | null;
  regime: string | null;
  volatility: string | null;
  regime_label: string | null;
  global_trade_counter: number;
}

export interface CooldownData {
  active: boolean;
  reason: string | null;
  expires_at: string | null;
}

export interface RiskData {
  date: string;
  starting_balance: number;
  daily_pnl: number;
  trades_today: number;
  consecutive_losses: number;
  blocked?: boolean;
  block_reason?: string | null;
}

export interface RegimeData {
  regime: string;
  volatility: string;
  label: string;
  trend_strength: number;
  consistency: number;
  atr_pct: number;
  atr_ratio: number;
  available: boolean;
}

export interface MarketData {
  price: number;
  rsi_5m: number;
  ema50_1h: number;
  ema200_1h: number;
  ema50_15m: number;
  ema200_15m: number;
  atr: number;
  trend_1h: string;
  trend_15m: string;
  regime: RegimeData;
  _stale?: boolean;
}

export interface ControlData {
  command: "running" | "paused" | "stop" | "emergency_stop";
  requested_at: string | null;
  source: string;
}

export interface ControlResult {
  success: boolean;
  message?: string;
  error?: string;
}

export interface ActivityEvent {
  id: string;
  ts: string;
  type: string;
  label: string;
  detail: string;
  severity: "info" | "success" | "warning" | "error";
}

export interface ActivityLog {
  events: ActivityEvent[];
}

export interface EnvPackage {
  name: string;
  pip_name: string;
  import_name: string;
  available: boolean;
  version: string | null;
  critical: boolean;
  installed_this_session: boolean;
  description: string;
}

export interface EnvHealth {
  status: "healthy" | "repaired" | "checking" | "failed" | "unknown";
  checked_at: string | null;
  python_version: string | null;
  packages: EnvPackage[];
  repair_log: string[];
  all_critical_ok: boolean;
}

export interface TelegramStatus {
  connected: boolean;
  token_configured: boolean;
  chat_id_configured: boolean;
  last_alert_at: string | null;
  last_alert_type: string | null;
  error: string | null;
  checked_at: string | null;
}

type ConfigSource = "env" | "saved" | "fallback" | "missing";

interface KeyStatus { source: ConfigSource; masked: string | null; set: boolean; }

export interface SetupStatus {
  telegram: {
    token: KeyStatus;
    chat_id: KeyStatus;
    configured: boolean;
    last_validated_at: string | null;
  };
  mt5: {
    login: KeyStatus;
    password: KeyStatus;
    server: KeyStatus;
    configured: boolean;
  };
  missing_critical: string[];
  overall: "complete" | "partial" | "empty";
}

export interface SetupSavePayload {
  telegram_token?: string;
  chat_id?: string;
  mt5_login?: string;
  mt5_password?: string;
  mt5_server?: string;
}

interface Mt5DiagStep { name: string; ok: boolean; message: string; }

export interface Mt5Account {
  login:       number;
  name:        string;
  server:      string;
  currency:    string;
  balance:     number;
  equity:      number;
  margin:      number;
  free_margin: number;
  leverage:    number;
  trade_mode:  string;
  demo:        boolean;
}

export interface Mt5SymbolInfo {
  name:        string;
  description: string;
  bid:         number;
  ask:         number;
  spread:      number;
  digits:      number;
  trade_mode:  number;
  visible:     boolean;
  note?:       string;
}

export interface Mt5Status {
  available:        boolean;
  initialized:      boolean;
  connected:        boolean;
  account_detected: boolean;
  symbol_detected:  boolean;
  mode:             "demo_live" | "simulation" | "unavailable" | "unknown" | "connected_no_account";
  reason:           string;
  detail:           string;
  limitation:       string;
  account:          Mt5Account | null;
  symbol_info:      Mt5SymbolInfo | null;
  response_ms:      number | null;
  checked_at:       string | null;
  platform:         string | null;
  steps:            Mt5DiagStep[];
}

export function useBotData() {
  const [runtime, setRuntime]         = useState<RuntimeData | null>(null);
  const [trades, setTrades]           = useState<TradesData | null>(null);
  const [strategyResp, setStrategyResp] = useState<StrategyResponse | null>(null);
  const [cooldown, setCooldown]       = useState<CooldownData | null>(null);
  const [risk, setRisk]               = useState<RiskData | null>(null);
  const [market, setMarket]           = useState<MarketData | null>(null);
  const [controlData, setControlData] = useState<ControlData | null>(null);
  const [telegram, setTelegram]       = useState<TelegramStatus | null>(null);
  const [setup, setSetup]             = useState<SetupStatus | null>(null);
  const [mt5Status, setMt5Status]     = useState<Mt5Status | null>(null);
  const [envHealth, setEnvHealth]     = useState<EnvHealth | null>(null);
  const [activityLog, setActivityLog] = useState<ActivityEvent[] | null>(null);
  const [lastRefreshed, setLastRefreshed] = useState<Date | null>(null);
  const [isOffline, setIsOffline]     = useState(false);

  const fetchData = useCallback(async <T,>(endpoint: string, setter: (data: T) => void) => {
    try {
      const res = await fetch(`/api/${endpoint}`);
      if (!res.ok) {
        if (res.status === 404 || res.status === 502 || res.status === 503) {
          setIsOffline(true);
        }
        return;
      }
      const data = await res.json();
      setter(data as T);
      setIsOffline(false);
    } catch (err) {
      console.error(`Failed to fetch ${endpoint}`, err);
    }
  }, []);

  useEffect(() => {
    const fetchRuntime  = () => fetchData<RuntimeData>('runtime', setRuntime);
    const fetchTrades   = () => fetchData<TradesData>('trades', setTrades);
    const fetchStrategy = () => fetchData<StrategyResponse>('strategy', setStrategyResp);
    const fetchCooldown = () => fetchData<CooldownData>('cooldown', setCooldown);
    const fetchRisk     = () => fetchData<RiskData>('risk', setRisk);
    const fetchMarket   = () => fetchData<MarketData>('market', setMarket);
    const fetchControl  = () => fetchData<ControlData>('bot/control', setControlData);
    const fetchTelegram = () => fetchData<TelegramStatus>('telegram/status', setTelegram);
    const fetchSetup    = () => fetchData<SetupStatus>('setup/status', setSetup);
    const fetchMt5      = () => fetchData<Mt5Status>('mt5/status', setMt5Status);
    const fetchEnv      = () => fetchData<EnvHealth>('env', setEnvHealth);
    const fetchActivity = () => fetchData<ActivityLog>('activity', (d) => setActivityLog(d.events));

    fetchRuntime(); fetchTrades(); fetchStrategy();
    fetchCooldown(); fetchRisk(); fetchMarket(); fetchControl(); fetchTelegram(); fetchSetup(); fetchMt5(); fetchEnv(); fetchActivity();
    setLastRefreshed(new Date());

    const intervals = [
      setInterval(() => { fetchRuntime(); fetchControl(); setLastRefreshed(new Date()); }, 5000),
      setInterval(() => fetchTrades(), 10000),
      setInterval(() => fetchStrategy(), 15000),
      setInterval(() => fetchCooldown(), 10000),
      setInterval(() => fetchRisk(), 10000),
      setInterval(() => fetchMarket(), 65000),
      setInterval(() => fetchTelegram(), 15000),
      setInterval(() => fetchSetup(), 30000),
      setInterval(() => fetchMt5(), 60000),
      setInterval(() => fetchEnv(), 60000),
      setInterval(() => fetchActivity(), 8000),
    ];

    return () => intervals.forEach(clearInterval);
  }, [fetchData]);

  const refreshActivity = useCallback(
    () => fetchData<ActivityLog>('activity', (d) => setActivityLog(d.events)),
    [fetchData]
  );

  const sendControl = useCallback(
    async (command: "running" | "paused" | "stop" | "emergency_stop"): Promise<ControlResult> => {
      try {
        const res = await fetch('/api/bot/control', {
          method:  'POST',
          headers: { 'Content-Type': 'application/json' },
          body:    JSON.stringify({ command }),
        });
        const data = await res.json() as ControlResult;
        await Promise.all([
          fetchData<ControlData>('bot/control', setControlData),
          fetchData<RuntimeData>('runtime', setRuntime),
        ]);
        setTimeout(refreshActivity, 400);
        return data;
      } catch (err) {
        return { success: false, error: String(err) };
      }
    },
    [fetchData, refreshActivity]
  );

  const startBot = useCallback(async (): Promise<ControlResult> => {
    try {
      const res = await fetch('/api/bot/start', { method: 'POST' });
      const data = await res.json() as ControlResult;
      setTimeout(async () => {
        await Promise.all([
          fetchData<RuntimeData>('runtime', setRuntime),
          fetchData<ControlData>('bot/control', setControlData),
        ]);
        refreshActivity();
      }, 2000);
      return data;
    } catch (err) {
      return { success: false, error: String(err) };
    }
  }, [fetchData, refreshActivity]);

  const testTelegram = useCallback(async (): Promise<ControlResult> => {
    try {
      const res = await fetch('/api/telegram/test', { method: 'POST' });
      const data = await res.json() as ControlResult;
      setTimeout(() => {
        fetchData<TelegramStatus>('telegram/status', setTelegram);
        refreshActivity();
      }, 1500);
      return data;
    } catch (err) {
      return { success: false, error: String(err) };
    }
  }, [fetchData, refreshActivity]);

  const saveSetup = useCallback(async (payload: SetupSavePayload): Promise<ControlResult> => {
    try {
      const res = await fetch('/api/setup/save', {
        method:  'POST',
        headers: { 'Content-Type': 'application/json' },
        body:    JSON.stringify(payload),
      });
      const data = await res.json() as ControlResult;
      setTimeout(() => {
        fetchData<SetupStatus>('setup/status', setSetup);
        refreshActivity();
      }, 500);
      return data;
    } catch (err) {
      return { success: false, error: String(err) };
    }
  }, [fetchData, refreshActivity]);

  const validateSetup = useCallback(async (): Promise<ControlResult & { telegram_ok?: boolean }> => {
    try {
      const res = await fetch('/api/setup/validate', { method: 'POST' });
      const data = await res.json() as ControlResult & { telegram_ok?: boolean };
      setTimeout(() => {
        fetchData<SetupStatus>('setup/status', setSetup);
        fetchData<TelegramStatus>('telegram/status', setTelegram);
      }, 1000);
      return data;
    } catch (err) {
      return { success: false, error: String(err) };
    }
  }, [fetchData]);

  const checkMt5 = useCallback(async (): Promise<{ success: boolean; result?: Mt5Status; error?: string }> => {
    try {
      const res  = await fetch('/api/mt5/check', { method: 'POST' });
      const data = await res.json() as { success: boolean; result?: Mt5Status; error?: string };
      if (data.result) setMt5Status(data.result);
      return data;
    } catch (err) {
      return { success: false, error: String(err) };
    }
  }, []);

  return {
    runtime, trades, strategyResp, cooldown, risk, market,
    controlData, telegram, setup, mt5Status, envHealth, activityLog, lastRefreshed, isOffline,
    sendControl, startBot, testTelegram, saveSetup, validateSetup, checkMt5,
  };
}
