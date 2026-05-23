# XAU Master Bot

A XAUUSD (gold) algorithmic trading bot with a React dashboard frontend, Express API server, and Python trading engine.

## Run & Operate

- `pnpm --filter @workspace/api-server run dev` — run the API server (port 8080, proxied at /api)
- `pnpm --filter @workspace/dashboard run dev` — run the dashboard UI (port 23183, proxied at /)
- `python python-app/main.py` — run the Python trading bot directly
- `pnpm run typecheck` — full typecheck across all packages
- `pnpm run build` — typecheck + build all packages

## Stack

- pnpm workspaces, Node.js 24, TypeScript 5.9
- API: Express 5
- Dashboard: React + Vite + Tailwind CSS + shadcn/ui, Wouter routing, TanStack Query
- Bot: Python 3.11, MetaTrader5 (optional), pandas, numpy, yfinance, TA-Lib
- Validation: Zod (`zod/v4`)
- Build: esbuild (CJS bundle)

## Where things live

- `python-app/` — Python trading bot engine
- `python-app/trades/` — JSON file communication channel between API server and bot
  - `runtime_state.json` — bot health, uptime, cycle timestamps
  - `control.json` — dashboard → bot commands (running/paused/stop/emergency_stop)
  - `trades.json` — open and closed trade records
  - `strategy.json` — strategy selection and performance data
  - `risk.json` — daily risk engine state
  - `market.json` — latest market data snapshot
  - `cooldown.json` — cooldown state
- `python-app/logs/` — crash logs and activity log (activity_log.jsonl, crash_log.jsonl)
- `python-app/config/` — saved credentials (telegram.json, mt5.json)
- `artifacts/api-server/src/routes/` — Express route handlers (one file per domain)
- `artifacts/dashboard/src/` — React dashboard source
  - `hooks/use-bot-data.ts` — central data fetching and control hook
  - `components/Dashboard.tsx` — main dashboard layout
  - `components/BotControls.tsx` — start/pause/stop/emergency-stop controls
  - `components/SetupWizard.tsx` — credential configuration UI
  - `components/Mt5Status.tsx` — MT5 diagnostics panel
  - `components/EnvHealth.tsx` — Python environment package checker
  - `components/ActivityTimeline.tsx` — activity event log

## Architecture decisions

- **File-based IPC**: The Python bot and Node API server communicate purely via JSON files in `python-app/trades/`. No shared database or message queue needed — the bot writes state, the API reads it.
- **API as a thin proxy**: The Express API server reads/writes JSON files and spawns/signals the Python process. It has no database of its own.
- **Paper trading by default**: Without a Windows MT5 installation, the bot runs in simulation mode using yfinance price data. MT5 integration is optional.
- **PWA-capable dashboard**: The dashboard includes a service worker and web app manifest for mobile home-screen installation.
- **Route CWD resolution**: API routes resolve python-app paths via `path.resolve(process.cwd(), "../../python-app")` — the server must run from `artifacts/api-server/`.

## Product

A gold trading bot dashboard that lets you:
- Start, pause, resume, or emergency-stop the XAUUSD trading bot
- Monitor bot health, uptime, recovery events, and crash history
- View live market data (price, RSI, EMA, ATR, trend, market regime)
- Track open positions and closed trade P&L
- Review per-strategy performance (Momentum Breakout, Mean Reversion, Confluence)
- Monitor risk engine state (daily P&L, trade count, consecutive losses, block status)
- Configure Telegram alerts and MT5 account credentials via the Setup Wizard
- Run MT5 connectivity diagnostics
- Check Python environment package availability

## User preferences

- Dark terminal-style theme (black background, amber/green accents, monospace font)
- All credentials stored in local config files or Replit Secrets, never hardcoded

## Gotchas

- MT5 only runs on Windows — on Linux/Replit it always falls back to simulation mode using yfinance
- The `python-app/trades/` directory must exist before the API server starts
- The API server must be rebuilt (`pnpm run dev`) before route changes take effect
- Do not use `pnpm dev` at the workspace root — use workflow restart instead

## Pointers

- See the `pnpm-workspace` skill for workspace structure, TypeScript setup, and package details
