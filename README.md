# ArbiScope

Read-only arbitrage market dashboard MVP based on `ArbiScope_설계문서_v2`.

## Scope

- FastAPI backend with `/health`, `/metrics`, `/api/v1/health`, `/api/v1/readiness`, `/api/v1/exchanges`, `/api/v1/markets/latest`, `/api/v1/opportunities`, `/api/v1/settings`, `/api/v1/alert-rules`, `/api/v1/funding`, `/api/v1/inventory`, `/api/v1/strategy/inventory`, `/api/v1/executions`, `/api/v1/audit-logs`, mock withdrawal review endpoints, `/ws/markets`, and `/ws/opportunities`.
- Next.js dashboard for BTC/USDT and BTC/KRW monitoring.
- Decimal-backed market and VWAP calculations.
- Stale quote exclusion and lowest ask / highest bid highlighting.
- Read-only funding basis detection, PAPER inventory state, editable inventory strategy settings, execution history, audit log surface, and mock withdrawal prepare/approve review.
- Telegram mock alert rule evaluation, duplicate suppression, dashboard rule editing, and mock test-send action.
- Prometheus readiness gauges, API request metrics, Alertmanager rules, and a Grafana overview dashboard under `observability/`.
- Offline Upbit, Binance, OKX, and Bybit adapter contract fixtures for order book, ticker, and asset-network parsing.
- Trading and withdrawal remain disabled by default.

## Local Run

Backend:

```bash
cd backend
uv run uvicorn arbiscope.main:app --host 0.0.0.0 --port 8000 --reload
```

Frontend:

```bash
cd frontend
bun install
bun run dev
```

Docker Compose:

```bash
docker compose up -d
```

Open `http://localhost:3000`.

## Verification

```bash
cd backend
uv run pytest
uv run ruff check .
uv run basedpyright

cd ../frontend
bun run lint
bun run typecheck
bun run build
```

## Safety Defaults

```env
AUTH_MODE=none
PUBLIC_EXPOSURE=false
TELEGRAM_ENABLED=false
TRADING_ENABLED=false
WITHDRAWAL_ENABLED=false
EMERGENCY_STOP=true
```

MVP access assumes VPN or tunnel-only exposure. Inventory execution is PAPER-only, supports partial-fill leg-risk simulation, rejects stale/underfunded signals, and records zero live orders. Withdrawal review is mock-only: prepare/approve can create an audited request, but internal execution is blocked by `EMERGENCY_STOP=true` and `WITHDRAWAL_ENABLED=false`.

## Implementation Status

Progress against the design docs is tracked in `ArbiScope_설계문서_v2/IMPLEMENTATION_STATUS.md`.
