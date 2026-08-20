# Implementation Status

- Last updated: 2026-08-19 — **collection decommissioned, see below**
- Source of truth: this folder's PRD/API/feature specs plus the current worktree.
- Verification at last update: `uv run pytest` → **111 passed**; `ruff check .` and `basedpyright`
  clean repo-wide; frontend `lint`/`typecheck`/`build` clean.

## Decommissioned 2026-08-19

Collection stopped and the runtime torn down: containers removed, the Postgres volume deleted,
Docker images and build cache pruned. **The source tree is unchanged and the test suite still
passes (111 tests)** — only the running deployment is gone.

The observation record survives as `output/archive/premium_minutes.csv` (24,655 minutes,
2026-07-31 to 2026-08-19) with `output/archive/SUMMARY.md` alongside it. Everything the raw
tables held beyond that — 2.1M market snapshots, the depth samples — was already distilled into
those two files and the findings below.

**Why it stopped.** The question the observation phase existed to answer came back negative for
both strategies:

| | break-even | minutes cleared in 17.1 days of observation |
|---|---:|---:|
| Inventory | 0.290% | **55**, all on the first day |
| Transfer | 0.612% | **0** — the all-time high of 0.4048% reached 66% of cost |

Nineteen consecutive days produced zero viable minutes, with the daily maximum sitting steadily
around half the break-even. Lowering the threshold does not help: every minute above 0.190% in
the entire history falls on 2026-07-31. The cost model was never the binding constraint.

**To restart.** `docker compose up -d`, apply migrations (`uv run alembic upgrade head`), then
`nohup sh backend/scripts/run_collector.sh >> backend/supervisor.log 2>&1 < /dev/null & disown`.
The database starts empty; the archived CSV cannot be loaded back into `premium_minutes` without
a small import script, and is meant to be read directly instead.

## Snapshot

| Area | State | Note |
|---|---|---|
| Read-only market dashboard | ✅ Working | 7 venues, public WS-first + REST fallback |
| VWAP / cost engine | ✅ Working | Every price compared in USDT; real `fx` and `withdrawal` costs |
| Cross-currency (kimchi premium) | ✅ Working | KRW↔USDT pairs priced on a single USDT basis |
| Persistence (PG + Redis) | ✅ Working | Retention automated for the high-volume tables |
| Telegram opportunity alerts | ✅ Working | Opt-in, disabled by default |
| Funding / Inventory / Withdrawal | ✅ PAPER / review-only | No live order or withdrawal path |
| Observability | ✅ Code + config | Stack not yet started end to end — see R11 |
| Exchange coverage | ✅ 4 KRW + 3 USDT | New venues ship disabled; 20-venue list in R4 |
| Auth (`AUTH_MODE`) | ✅ none/token enforced | `rbac` fails closed until the trading rollout |
| Rate limiting | ✅ Working | 120 read / 20 write / 5 high-risk per minute |
| Opportunity history | ✅ API | Valid opportunities only, 1-year retention |
| Premium history | ✅ API + chart | Durable per-minute rollup, 1-year retention |
| Observation coverage | ✅ API + UI + SQL | Every series states how much of the window was observed |
| Strategy pricing | ✅ TRANSFER + INVENTORY | Every pair priced under both, from one VWAP pass |
| CI | ✅ Working | Backend + frontend + safety-default gates |
| Frontend tests | ❌ None | See R9b |
| Runtime venue enable | ✅ Persisted | Survives restart; only the operator flags are written |
| Collection liveness | ✅ In health | `collection_age_seconds`; 503 when the pipeline stalls |

**Status: stopped.** The table above describes code that still works; nothing is deployed. The
observation phase ran 2026-07-31 to 2026-08-19 and answered its question — see Decommissioned
above. Restarting is a `docker compose up -d` away, but the market, not the software, is what
would have to change first.

## Completed

### Phase 0/1 Read-Only MVP
- FastAPI response envelope with Decimal values serialized as JSON strings.
- Exchange, latest market, opportunity, settings, alert-rule, funding, inventory, inventory strategy, PAPER execution, audit, metrics, and safe withdrawal review surfaces.
- Market WebSocket `/ws/markets` and opportunity WebSocket `/ws/opportunities`.
- Stale quote exclusion and lowest ask / highest bid highlighting.
- VWAP-based transfer opportunity calculation with fee, execution buffer, safety margin, network, and invalid-reason output.
- Next.js dashboard for market table, opportunities, collector state, alert guard, funding basis, inventory paper state/settings, execution history, withdrawal whitelist review, and observability state.

### API_SPEC.md Progress
- `GET /health`: implemented.
- `GET /exchanges`: implemented with `enabled`, `status`, and `market_data_enabled` filters.
- `PATCH /exchanges/{code}`: implemented for `enabled` and `market_data_enabled`; trading and withdrawal remain forced false.
- `GET /markets/latest`: implemented with stale filtering, positive `trade_amount` validation, and documented comma-separated `exchanges` filtering.
- `GET /opportunities`: implemented with positive `trade_amount`, typed `TRANSFER`/`FUNDING` strategy filtering, `min_profit_pct`, `valid_only`, and `limit`.
- `GET /alert-rules`: implemented.
- `POST /alert-rules`: implemented.
- `PATCH /alert-rules/{id}`: implemented.
- `GET /settings`: implemented.
- `PATCH /settings`: implemented for safe runtime fields; direct trading/withdrawal enablement is rejected.
- `PATCH /strategy/funding`: implemented for guarded read-only funding settings; it does not enable futures execution.
- `GET /strategy/inventory`: implemented for PAPER strategy settings.
- `PATCH /strategy/inventory`: implemented for target ratio, drift, rebalance, max order, min profit, and leg-risk settings.
- `POST /strategy/inventory/mode`: implemented with PAPER allowed and LIVE rejected by safety gate.
- `GET /executions`: implemented for PAPER execution history.
- `POST /internal/v1/executions/{id}/submit`: implemented as PAPER-only virtual settlement with idempotency, stale-signal rejection, balance precheck, optional partial-fill simulation, leg-risk status, and zero live orders.
- `/ws/markets`: implemented.
- `/ws/opportunities`: implemented.
- `/metrics`: implemented with Prometheus text for exchange and opportunity state.
- `GET /audit-logs`: implemented for append-only in-memory audit events.
- `GET /withdrawals/whitelist`: implemented with masked whitelist data.
- `POST /withdrawals/prepare`: implemented as mock-only whitelist and limit validation.
- `POST /withdrawals/{id}/approve`: implemented as mock 2FA approval with idempotency.
- `POST /internal/v1/withdrawals/{id}/execute`: implemented as an internal route that records an audit event and blocks execution while emergency stop or disabled rollout is active.
- `GET /withdrawals/{id}`: implemented with status timeline.

### P0 Market Collection & Persistence Progress
- Public REST collection is active for Upbit, Binance, OKX, and Bybit with independent per-exchange failure isolation; it collects BTC/USDT plus Upbit BTC/KRW without credentials or trading access.
- SQLAlchemy 2 + Alembic creates `exchanges`, `exchange_symbols`, and `market_snapshots` history structures in PostgreSQL; scheduled 7-day retention cleanup remains part of deployment operations work.
- Each successful public market update writes exact Decimal-safe best bid/ask snapshots to PostgreSQL and Redis keys `market:{exchange}:{symbol}` and `book:{exchange}:{symbol}` with a 10-second TTL.
- Startup restores Redis latest values first; after Redis loss it restores the latest PostgreSQL value as stale data. Persistence errors are isolated from the read-only collector loop.
- Trading and withdrawal flags remain forced off throughout the persistence path.

### P0 Alert, Runtime Setting & Audit Persistence Progress
- PostgreSQL persists alert rules, alert history, and runtime settings; all are restored when the API starts, preserving Decimal string values and alert cooldown history.
- The PostgreSQL `audit_logs` table persists API audit events and is protected by a database trigger that rejects UPDATE and DELETE operations.
- Safe settings, exchange-state, strategy, PAPER execution, and withdrawal-review audit events write through the same persistence boundary without enabling real orders or withdrawals.
- Scheduled retention cleanup for 1-year alert history and 3-year audit logs remains deployment operations work.

### PAPER Strategy State Persistence Progress
- Funding settings, Inventory PAPER settings, virtual balances, PAPER execution history, and idempotency-key mapping are persisted in a dedicated `paper_strategy_state` PostgreSQL table.
- State restoration rejects any stored `LIVE` inventory mode before it reaches the strategy store; the P2 live execution tables remain unused.
- Funding and Inventory setting updates plus newly created PAPER executions write the whole safe state atomically before a response is returned.

### FEATURE_TELEGRAM_ALERT.md Progress
- Rule create/update/read implemented.
- Duplicate key logic uses `symbol+buy_exchange+sell_exchange+strategy_type`.
- The test-send path records `PENDING` before delivery and then persists `SENT`, `FAILED`, or `SUPPRESSED` after the delivery decision while honoring cooldown/improvement rules.
- An opt-in Telegram Bot API `sendMessage` transport handles server-provided 429 `retry_after` delays, timeout retries (up to three), invalid chat IDs, and masks bot credentials from logs.
- Dashboard alert guard includes an alert rule settings form and test message action backed by the alert-rule APIs.
- `TELEGRAM_ENABLED=false` remains the Compose default; no token or chat ID is stored in the repository, Compose file, database, or logs.

### FEATURE_FUNDING_BASIS.md Progress
- Read-only `GET /api/v1/funding` collects current public Binance, OKX, and Bybit perpetual funding rates, settlement times, mark/index prices, and funding intervals; no account or trading API is called.
- Latest read-only funding-rate snapshots are stored in PostgreSQL and short-lived Redis keys, then restored before the seeded values on API startup. Per-exchange collection failures and records older than the configured freshness window become `STALE` and are excluded from funding opportunities.
- Funding opportunities are available through `GET /api/v1/opportunities?strategy_type=FUNDING`.
- Expected funding profit subtracts fees, execution buffer, and safety margin.
- `PATCH /api/v1/strategy/funding` and its dashboard form are implemented with a 5x leverage ceiling and 30% minimum reserve margin.
- Live futures trading remains unavailable; this is read-only detection only.

### Dashboard Progress
- Market WebSocket events invalidate the market/opportunity queries, reconnect after disconnect, and display the latest event time; sequence gaps force a full query refresh.
- Public Upbit, Binance, OKX, and Bybit market collectors now use official public WebSocket streams first; connection/control messages are isolated, per-exchange reconnect uses exponential backoff, and only a failed or gapped exchange falls back to its REST snapshot.
- The market table supports native keyboard-accessible column sorting plus exchange, region, status, price, volume, and latency filters.
- Opportunity cards expose all cost and estimated-input details through native disclosures.
- Funding rows show APR and basis, while mock withdrawal review renders the immutable request-event timeline after prepare/approve.

### FEATURE_INVENTORY_STRATEGY.md Progress
- `GET /api/v1/inventory` returns PAPER mode balances, drift, and approval-gated rebalance tasks.
- `GET/PATCH /api/v1/strategy/inventory` exposes conservative PAPER parameters for target base ratio, drift threshold, rebalance limits, max order, min profit, and leg-risk limit.
- `POST /api/v1/strategy/inventory/mode` rejects LIVE mode until live trading gates exist.
- `GET /api/v1/executions` returns PAPER execution and PnL history.
- `POST /internal/v1/executions/{id}/submit` settles valid current opportunities in PAPER mode, updates virtual balances, records fees/realized PnL, and deduplicates by `Idempotency-Key`.
- Stale signals are rejected with `STALE_SIGNAL`; oversized or underfunded opportunities are rejected with `INSUFFICIENT_BALANCE`.
- Optional PAPER fill ratios simulate partial IOC fills; matched quantity is settled with `PARTIALLY_FILLED` or `LEG_IMBALANCED` when leg-risk exceeds configured limits.
- Rebalance tasks are generated when drift exceeds the configured threshold and remain `WAITING_APPROVAL`; no automatic withdrawal is triggered.
- Dashboard inventory settings can patch PAPER strategy parameters and re-assert PAPER mode through the existing safe strategy APIs.
- Emergency stop produces an `ABORTED` execution record and keeps live order count at zero.
- Execution settlement writes append-only audit events.
- `TRADING_ENABLED=false` and `EMERGENCY_STOP=true` are preserved.
- No live order path exists yet; all execution records are virtual and `txless=true`.

### FEATURE_APPROVED_WITHDRAWAL.md Progress
- Whitelist validation, amount limits, prepare idempotency, mock approval, immutable request timeline, and audit events are implemented.
- Safe review-only withdrawal requests, DB-enforced append-only timeline events, and prepare/approval idempotency mappings persist in PostgreSQL and are restored on restart; approval tokens and any exchange credentials are never stored.
- Dashboard withdrawal review can prepare a mock whitelisted withdrawal, show fee/net amount and latest timeline status, and approve it with a mock 2FA token.
- Internal execution endpoint exists but blocks live execution by default and never emits a TXID while `EMERGENCY_STOP=true` or `WITHDRAWAL_ENABLED=false`.
- Separate withdrawal service/container, real exchange API execution, TXID tracking, deposit tracking, and production 2FA remain unimplemented.

### OBSERVABILITY_SPEC.md Progress
- `/health` and `/api/v1/health` return liveness-style collector state.
- `/api/v1/readiness` checks configured DB/Redis sockets plus the minimum healthy collector floor and returns 503 when a configured dependency is down.
- `/metrics` exposes DB/Redis readiness, API request counts/durations, exchange health, stale ratio, opportunity counts, and WS client gauges as Prometheus text.
- Settings, exchange updates, strategy, PAPER execution, and withdrawal-review workflow events are persisted as append-only PostgreSQL audit logs.
- Prometheus Alertmanager rules, scrape configuration, a Grafana overview dashboard, and Grafana provisioning are checked in under `observability/`. `docker compose --profile observability` defines all three services on localhost-only ports; Grafana requires `GRAFANA_ADMIN_PASSWORD` through a Compose secret.
- One-line structured JSON request logs include timestamp, level, service, request ID, event, latency, and error code; token, API-key, secret, and withdrawal-address values are masked before formatting.
- Alertmanager routes warning and critical events separately to an internal webhook. Each path uses a separate `OPERATIONS_WARNING_TELEGRAM_*` or `OPERATIONS_CRITICAL_TELEGRAM_*` credential set, never the user opportunity-alert bot; absent credentials safely suppress delivery and record an audit event.

### USDT-Denominated Comparison & Transfer Costs (former R1/R2)
- **Every price is compared on a single USDT basis.** Candidate pairing is keyed on the base asset
  instead of the full symbol, so `BTC/KRW` and `BTC/USDT` now meet in the same comparison space.
  Conversion happens inside the engine (`arbitrage.py`) and the dashboard snapshot (`market.py`)
  through one shared module, `fx.py`; storage keeps native prices, so `market_persistence.py` and
  the Alembic revisions were left untouched and any rate change can be recomputed from the original.
- **The FX rate is collected, not hardcoded.** Upbit's public `KRW-USDT` market is polled through the
  existing public collector, adapter parser, and failure isolation; `USDT/KRW` reaches the store as an
  ordinary quote and is exposed with its bid/ask, source, and timestamp. It is treated as stale on the
  same `MARKET_STALE_MS` rule as any other market.
- **`cost.fx` is real.** The FX order-book spread `(ask − bid) / mid` is charged against the notional
  of the leg that actually converts currency. Same-currency pairs (USDT↔USDT, and KRW↔KRW once a
  second Korean venue exists) are charged nothing.
- **`cost.withdrawal` is real.** Asset-denominated withdrawal fees (e.g. `0.0002 BTC`) are converted
  into the USDT quote via the buy VWAP, so transfer economics differ per venue as they do in
  practice. Withdrawal-fee endpoints require signed API keys, which a read-only deployment cannot
  call, so these values stay operator-configured and are always reported through
  `estimated_fields: ["withdrawal_fee"]`.
- **Transferable pairs are derived from the network data** rather than a hardcoded exchange-pair map,
  which removes the earlier one-directional gap where a premium in the opposite direction was
  silently reported as `NO_COMMON_NETWORK`.
- **Partial-failure isolation.** Without a usable FX rate, KRW pairs are surfaced as
  `MISSING_FX_RATE` with zeroed figures (never mistakable for a real opportunity) and unconvertible
  rows are withheld from the table, while USDT↔USDT pairs keep pricing normally.
  `WITHDRAW_DISABLED` and `DEPOSIT_DISABLED` are now emitted as well; previously all three reasons
  existed only in the spec.
- **Dashboard shows both figures**: `bid`/`ask` are the USDT basis used for ranking, with the venue's
  native price (`native_symbol`/`native_bid`/`native_ask`) beside it for verification.
- Seed data was corrected to match reality: the fictitious `upbit BTC/USDT` market was removed, the
  Upbit book is KRW, and book/quote prices agree so the table and the opportunity list cannot drift.

### Korean Venue Expansion (former R4)
- **Bithumb, Coinone, and Korbit** are collected from their public REST APIs alongside Upbit, so
  four KRW venues now feed the USDT comparison (7 venues total with Binance/OKX/Bybit).
- Bithumb's v1 API mirrors Upbit's payload shape exactly, so the existing Upbit parsers were
  parameterized by exchange and reused rather than duplicated. Coinone and Korbit needed their own
  parsers; both expose `[{price, qty}]` rows, which share one helper.
- Korbit's order book omits the symbol and its ticker omits bid/ask sizes, so the collector injects
  both from the request and the book — the same pattern Upbit already needed.
- **New venues ship disabled** (`PROJECT_PRD.md` §14): they are seeded with `enabled=false` and
  `status=DISABLED`, and an operator turns each on with `PATCH /api/v1/exchanges/{code}`. A test
  covers the disabled→enabled transition and asserts the venue then appears converted into USDT.
- Fixtures were captured live for all three and are checked in under
  `backend/tests/fixtures/exchanges/`. Their withdrawal-network endpoints require signed keys, so
  those fixtures carry no `asset_networks` case; the contract test treats that case as optional and
  records why.
- Effect: valid opportunities went from 2 to 5+ on seeded data, because each KRW venue adds another
  premium pair.

### History Retention (former R3)
- `MarketPersistence.purge_expired` trims `market_snapshots` and `funding_rates` at 7 days, and
  `alert_history` and `arbitrage_opportunities` at 1 year, on a 6-hour loop started only when
  storage is configured. Windows are env-tunable.
- `audit_logs` and `withdrawal_events` are **deliberately excluded**: a database trigger makes them
  append-only, so trimming them requires a privileged migration rather than a background job. A test
  asserts the job never touches them.

### API Guards: Auth Tiers & Rate Limiting (former R5/R6)
- `AUTH_MODE` is now read and enforced (`references/AUTH_AND_ACCESS.md` §3): `none` leaves writes
  open for the VPN-only MVP, `token` requires a bearer token on write and high-risk routes while
  leaving reads open, and `rbac` **fails closed with 503** instead of silently behaving like `none`.
- Rate limits follow `API_SPEC.md` §12 — 120 read / 20 write / 5 high-risk per minute, per client and
  per bucket, with a sliding window. `/health` and `/metrics` are exempt so monitoring cannot
  throttle itself. Rejections use the documented error envelope.
- The limiter is in-process, which is correct for a single-worker personal deployment and is marked
  with the condition that would require moving it to Redis.

### Opportunity History (former R7)
- New `arbitrage_opportunities` table (migration `20260730_06`) records **only valid** opportunities:
  every cycle evaluates every pair, so storing rejected ones would bury the signal.
- `GET /api/v1/opportunities/history?symbol=&hours=&limit=` returns the recorded series, bounded to
  1 hour–1 year and 1–1000 rows, and answers with an empty series (not an error) when storage is not
  configured.
- The dashboard renders the trend as an **inline SVG sparkline** with latest/best/route figures — no
  charting dependency was added for one chart.

### Deployment Assets (former R10)
- `deploy/Caddyfile` binds the proxy to the Tailscale interface and states plainly that this binding
  *is* the access control while `AUTH_MODE=none`. `/metrics` is not proxied.
- `deploy/RUNBOOK.md` covers Tailscale setup, Oracle/host firewall rules, migrations, an explicit
  "confirm the public interface is closed" check, ARM64 notes, backups, and the ordered rollback.

### CI (former R9)
- `.github/workflows/ci.yml` runs three jobs: backend (`pytest`, `ruff check`, `ruff format
  --check`, `basedpyright`), frontend (`lint`, `typecheck`, `build`), and a **safety-defaults** job
  that asserts trading/withdrawal/emergency-stop defaults in `.env.example` and `docker-compose.yml`
  and that `.env` stays untracked.
- Repo-wide lint and type checks now pass, so the gates cover everything: `migrations/` is exempted
  from the package-layout rule Alembic violates by design, and tests are allowed to touch internals
  and untyped JSON fixtures.
- Secret scanning was deliberately **not** implemented as a grep: it produced only false positives
  (matching the workflow file itself) and is GitHub's built-in job.

### ADAPTER_CONTRACT_TESTS.md Progress
- Offline fixture contracts exist for Upbit, Binance, OKX, and Bybit under `backend/tests/fixtures/exchanges`.
- Pure parsers normalize order book, ticker, and asset-network payloads into common ArbiScope models without network calls.
- Contract tests verify bid/ask ordering, crossed-book rejection, Decimal-safe string values, sequence IDs, symbol normalization, and withdrawal fee network metadata.
- Public WebSocket adapters normalize the four exchange top-of-book formats; an OKX sequence discontinuity is isolated and requests REST recovery for that exchange only. A recorded OKX stream-gap fixture protects this recovery path.
- Public REST HTTP 429 responses are exposed as the explicit `RATE_LIMITED` exchange state instead of generic degradation.

## Remaining

Ordered by product impact. P0 items block the stated MVP value; P1 items block the specs already
written in this folder; P2 items are intentionally deferred strategy work.

> **R1–R7, R9, R10 are done.** See the matching sections under Completed: USDT-Denominated
> Comparison & Transfer Costs (R1/R2), History Retention (R3), Korean Venue Expansion (R4),
> API Guards (R5/R6), Opportunity History (R7), CI (R9), Deployment Assets (R10).

### Inventory Strategy Pricing & Premium Reconstruction (2026-08-01)

Both shipped together because they are one problem: the product could not show the strategy the
project had chosen.

**Engine prices both strategies.** `build_opportunities` emitted a single hardcoded
`strategy_type="TRANSFER"` row per pair and always charged the withdrawal fee and FX spread.
`_evaluate_pair` now returns one row per entry in `arbitrage.STRATEGIES`, sharing a single VWAP
pass. INVENTORY differs in exactly three ways, all traceable to it never moving the asset:

| | TRANSFER | INVENTORY |
|---|---|---|
| `costs.withdrawal` | asset fee × buy VWAP | `0` |
| `costs.fx` | FX spread on the converting leg | `0` |
| Blocking reasons | `NO_COMMON_NETWORK`, `WITHDRAW_DISABLED`, `DEPOSIT_DISABLED` | none of them |
| `common_networks` | the shared networks | `[]` — advertises no route it does not use |

Measured live at 1,000 USDT: **INVENTORY 0.290%** (fee 0.14 + buffer 0.05 + margin 0.10) against
**TRANSFER 0.612%**. `_opportunity_id` now includes the strategy; without it the two rows collide
on the same uuid5 and `ON CONFLICT DO NOTHING` silently keeps one.

**Premium history endpoint.** `arbitrage_opportunities` held **0 rows after 3.7 days** — only
valid opportunities are stored and nothing cleared transfer costs — so the trend chart was
structurally incapable of ever drawing. `GET /api/v1/markets/premium-history` reconstructs the
premium per minute from `market_snapshots` (the same CTE as `backend/scripts/premium_report.sql`;
keep the two in step) and is therefore always populated. The chart draws both break-even lines and
keeps them on the axis even when the premium never reaches them, so the distance to profitability
stays visible instead of being rescaled away.

The two endpoints answer different questions and both are kept: `opportunities/history` is when a
trade was actionable, `markets/premium-history` is what the market offered regardless.

### Durable Premium Record & Observation Coverage (2026-08-01)

Both shipped together because they protect the same thing: the evidence the observation phase is
being run to gather.

**`premium_minutes` rollup.** The premium was reconstructed from `market_snapshots`, which are
deleted after 7 days — so the record needed to answer "is a spike routine" was on a rolling
delete before it could ever accumulate. A rollup task folds snapshots into one row per minute per
base asset, upserting on `(bucket, base_asset)` so re-running is safe and a restart backfills
whatever snapshots survive. The first pass after startup covers the whole snapshot retention
window; after that a 10-minute overlap is enough.

| | Per day | Per year |
|---|---:|---:|
| Raw snapshots | ~190,000 rows (209 MB / 4 days) | not retainable |
| `premium_minutes` | 1,440 rows | ~525,000 rows |

Retention is a separate `PREMIUM_RETENTION_DAYS` (default 365) so the rollup deliberately
outlives the snapshots it is derived from. `load_premium_history` now reads the rollup rather
than recomputing, which also makes the endpoint cheap.

**Coverage on every series.** A collection outage and a quiet market produce identical statistics
once the missing minutes are simply absent from the data. `GET /api/v1/markets/premium-history`
now returns `coverage` — window minutes, observed minutes, percentage, and the gap list — the
dashboard shows an amber banner below 99%, and `premium_report.sql` leads with `coverage_pct`
and ends with a gap listing.

Verified against the live database: the 24h window reports 99.65% and the 48h window 69.51%,
correctly flagging that FX collection only began 2026-07-31 02:55.

### Complementary Collectors (former R19, 2026-08-02)

`main.py` started the WebSocket collectors **or** the REST loop (`if … elif …`), but the two are
not alternatives — the WebSocket path is a strict subset:

| | WebSocket | REST |
|---|---|---|
| Covers | upbit (BTC/KRW only), binance, okx, bybit | all 8 endpoints |
| Missing when streaming | — | bithumb, coinone, korbit, **upbit USDT/KRW** |

So enabling WebSockets dropped the three Korean venues *and* the FX market every KRW price is
converted through, with nothing in the log. `docker-compose.yml` set both flags true, so a compose
deployment got the degraded set.

Both collectors now run side by side, with REST covering only what is not streamed:

- **Filtering by venue code would have re-broken it.** Upbit has two REST endpoints (BTC/KRW and
  USDT/KRW) but streams only the first, so a code-level filter drops the FX rate again.
  `rest_fallback_endpoint()` decides which single endpoint a stream replaces, and both the
  WebSocket fallback and the "what is left for REST" filter call it — they cannot disagree.
- **The REST loop now merges instead of replacing.** It used `replace_collected_market_data`,
  which swaps the entire quote set; collecting a subset would have erased the streamed venues on
  every cycle. It now uses the same `merge_collected_market_data` the WebSocket path already used,
  so a venue that stops responding ages out through the staleness rules rather than vanishing.

Verified live with **both flags on** — the configuration that was broken. All 7 venues and the FX
rate are present, and one minute of writes shows the split cleanly: binance 475 / bybit 59 /
okx 71 / upbit BTC/KRW 46 rows (streamed, sub-second) against bithumb, coinone, korbit, and
upbit USDT/KRW at exactly 34 rows each (the 1 Hz REST cycle). `docker-compose.yml` needs no
change; setting both flags is now correct.

### Persisted Venue Enablement (former R18, 2026-08-01)

`PATCH /api/v1/exchanges/{code}` updated the in-memory store only. Bithumb, Coinone, and Korbit
ship disabled by design (staged rollout, `PROJECT_PRD.md` §14), so every restart silently dropped
back to four venues — and since `USDT/KRW` is collected from the REST endpoints alongside the KRW
venues, the FX rate went with them and every KRW pair reported `MISSING_FX_RATE`. The dashboard
still looked healthy; the data was simply narrower.

- The `exchanges` table already had `enabled` and `market_data_enabled`, so no migration.
- `save_exchange_flags` writes **only those two columns**. `status`, latency, and last error
  belong to the collector and are maintained by `_upsert_exchange` on every snapshot write;
  writing them here would overwrite live health with whatever the store happened to hold.
- `load_exchange_flags` is applied first in `_restore_persisted_state`. Codes absent from storage
  keep their shipped defaults, so an incomplete map cannot reset venues it does not mention.
- A restored venue comes back `DISCONNECTED`, not `HEALTHY`: nothing has been fetched from it yet
  this run, and the collector promotes it on the first success.

Verified end to end against the live stack: after a restart with **no** manual PATCH, all seven
venues and the FX rate returned on their own; a persisted *disable* also survived a restart and
the venue stayed out of the comparison.

Note that a disabled venue still shows `HEALTHY` because the collector polls every endpoint and
the enable flags are applied when building the comparison, not when fetching. That is pre-existing
behaviour and is only cosmetic — the venue is correctly excluded from pricing.

### Cost Model Measured Against Collected Data (2026-08-12)

Half of the 0.290% inventory break-even was configured guesswork rather than measurement
(0.14% fees + 0.05% execution buffer + 0.10% safety margin). Both buffer components have now been
measured against the collected series.

**Execution buffer (0.05%) is about right.** Measured the adverse move in the cross-currency
premium over the execution window, 194,055 samples at 3-second resolution across the whole
history:

| horizon | p50 | p95 | p99 | worst |
|---|---:|---:|---:|---:|
| 6 s | 0.0000 | 0.0163 | 0.0404 | — |
| 12 s | — | 0.0242 | 0.0536 | 0.2304 |

The buffer covers the p99 of a 6-second window with room to spare, and 98.8% of 12-second
windows. It is neither generous nor tight — it is calibrated for what it actually covers, which
is price drift between detection and fill, *not* depth (the engine already walks the live book).

**Depth slippage by size** now measurable via `order_book_depth` (migration `20260812_08`) and
`scripts/slippage_report.py`. Round-trip slippage (buy + sell, on top of quoted prices):

Measured over 22,711 depth snapshots (24h, all 7 venues):

| venue | 1,000 | 5,000 | 20,000 | too thin at 20,000 |
|---|---:|---:|---:|---:|
| binance | 0.000% | 0.000% | 0.000% | 141 / 2,839 |
| bybit | 0.000% | 0.000% | 0.001% | 19 |
| okx | 0.000% | 0.000% | 0.001% | 2 |
| bithumb | 0.009% | 0.019% | 0.040% | 51 |
| korbit | 0.008% | 0.020% | 0.069% | 4 |
| upbit | 0.010% | 0.023% | 0.044% | 165 |
| coinone | 0.014% | 0.029% | 0.041% | **2,151** |

Global venues are effectively slippage-free at every size tested; the Korean side is 10–100×
worse but still under 0.03% at 1,000–5,000 USDT. At 20,000 the Korean leg alone reaches
0.04–0.07%, i.e. the size of the entire execution buffer, and Coinone can rarely fill it.

**Caveat on "unfillable":** the stored book is only as deep as the collector fetches — coinone 5
levels, binance/okx/bybit 20, bithumb/korbit/upbit 30. Coinone failing at 20,000 and binance
failing 3 of 18 times is a fetch-depth limit, not evidence of illiquidity. Raising
`size=`/`limit=` in `PUBLIC_MARKET_ENDPOINTS` would extend the measurable range.

**What this did not change.** Lowering the break-even does not create opportunities. Minutes above
each threshold, by day:

| threshold | total minutes | on 2026-07-31 | on the other 12 days |
|---|---:|---:|---:|
| 0.140% (fees only) | 261 | 244 | 17 |
| 0.190% | 149 | 149 | **0** |
| 0.260% | 86 | 86 | **0** |
| 0.290% (as configured) | 55 | 55 | **0** |

Every minute above 0.190% in the entire history falls on a single day. Tightening the buffer moves
55 minutes to 86 — all still on 2026-07-31. **The cost model is not the binding constraint; the
market is.**

### Live observations (2026-08-01, 24h, BTC)

First real read on whether any of this pays. 1,441 minutes:

| | Value |
|---|---|
| Average premium | +0.0845% |
| Peak | +0.4048% (14:00–17:00 UTC / 23:00–02:00 KST) |
| Above 0.140% (inventory fees only) | 236 min (16.4%) |
| Above 0.290% (inventory as priced) | 55 min (3.8%) |
| Above 0.612% (transfer) | **0 min** |

The premium is **episodic, not stationary**: a ~4-hour spike to 0.4% then 0.04–0.07% for the rest
of the day. A window that includes the spike and one that does not give completely different
answers, so any single-window figure is unreliable until there are several days of data.

**Actual collection history is much shorter than the table suggests.** A gap query found one
outage of **2 days 22h 42m** (2026-07-28 04:13 → 2026-07-31 02:55), so the record is ~2 hours on
07-28 plus a continuous run from 07-31 02:55. Nothing in the system reported it at the time; it
surfaced only when the gap was queried by hand, which is what the coverage work above exists to
prevent. A second 5-minute gap on 08-01 11:46 came from restarting the API during development.

### Blocked on operating experience or environment

**R21. Collection dies silently while the process keeps serving — fixed 2026-08-12.**
- The four background loops caught `(OSError, RedisError, SQLAlchemyError)`. A driver-level error
  raised during connection setup — `asyncpg.exceptions.CannotConnectNowError` while Postgres was
  in recovery — is none of those. It escaped, killed the task, and brought down the whole anyio
  task group, while uvicorn carried on answering `/api/v1/markets/latest` from the in-memory
  store. The API returned 200 with seven healthy venues for 25 minutes while nothing was written.
- This is the worst possible failure shape: the supervisor sees a live process, the status script
  sees a healthy API, and only the snapshot lag reveals it.
- **It also explains the 2026-08-04 outage** that ran 25h38m with "no error in the log" — the log
  had been truncated by the `>` redirect, and this is almost certainly the same escape.
- Fixed by catching `Exception` in all four loops. A daemon loop whose job is to keep running
  must not be taken down by a transient dependency failure, and enumerating every driver
  exception is exactly the fragility that caused this.
- `GET /api/v1/health` now reports `collection_age_seconds` and goes **degraded (503)** when the
  last cycle is older than `MAX_COLLECTION_AGE_SECONDS` (default 120). Venue counters cannot
  fall when the task dies — they record the last attempt's outcome — so age is the only field
  that actually moves. The check is skipped when neither collector flag is set, since the seeded
  store used by tests and fixture-only development never advances.
- `scripts/collector_status.sh` prints a `pipeline` line from that endpoint, so the stalled case
  is visible without reading the snapshot lag by hand.
- `scripts/run_collector.sh` now supervises **both** failure shapes. The outer loop restarts a
  process that exits; an inner watchdog polls `/api/v1/readiness` every 30s and kills the process
  after 4 consecutive non-200s, so a stalled-but-alive pipeline recovers in about 2.5 minutes.
  The supervisor also sets `DATABASE_HOST`/`REDIS_HOST` — without them `_dependency_status`
  returns OK for an unset host, so the readiness dependency check was vacuous.
- Verified both branches: an isolated harness pointed at a 404 confirmed the counter, the kill,
  and the restart; the live collector then held one pid across 100 s of successful probes,
  confirming the success path resets the counter rather than accumulating toward a restart.

**R20. Nothing alerts while collection is actually stopped.**
- Every rule in `observability/prometheus/arbiscope-alert-rules.yml` is evaluated against metrics
  scraped from the API itself, so all five fire only while the API is **up**. Both real outages so
  far — the 2-day 22h gap and the 2026-08-02 disk-full crash — killed the process outright, which
  is exactly the case none of them cover.
- Prometheus already emits `up{job="arbiscope-api"}` per target; a rule on `up == 0` (plus a disk
  headroom rule) is what turns the observability stack from decoration into a watchdog.
- Now unblocked: the Docker VM had 62.9 MB free on 2026-08-02 and has 14.2 GB after pruning the
  build cache, which is what previously made R11 impossible to start.

**R8. Per-exchange stale thresholds.** *Deliberately not built.*
- Spec: `features/FEATURE_MARKET_DASHBOARD.md` §15 lists this as 검토 (to consider), not a
  requirement. A single global `MARKET_STALE_MS` applies to every venue today.
- Why it is deferred: choosing per-venue thresholds requires measured latency distributions per
  exchange. Inventing numbers before that data exists would encode a guess as configuration, and the
  wrong threshold either hides fresh data or admits stale data into pricing.
- Trigger to build it: after a few days of live collection, if `exchange_latency_seconds` shows one
  venue routinely exceeding 3s while remaining usable. Add `stale_ms` to `exchanges` and pass a
  per-exchange map into `select_market_snapshot`.

**R9b. Frontend component tests.**
- `frontend/package.json` has no test runner; CI covers `lint`, `typecheck`, and `build` only.
- Worth adding for the market table's sort/filter logic and the conversion display, which are the
  places a regression would silently mislead rather than crash.

**R11. Observability runtime is unverified.**
- Config for Prometheus, Alertmanager, and Grafana is checked in under `observability/` and wired to
  `docker compose --profile observability`, but the stack has not been started end to end: Docker
  Desktop's image disk must have capacity for the three images, and the two operational Telegram
  credential sets (`OPERATIONS_WARNING_TELEGRAM_*`, `OPERATIONS_CRITICAL_TELEGRAM_*`) plus
  `GRAFANA_ADMIN_PASSWORD` must be configured before external delivery can be confirmed.
- This is an environment limitation, not missing code.

### P2 — Deliberately deferred

**R12. LIVE inventory execution.** Real IOC order adapters, live partial-fill handling, and
automatic leg-imbalance clearing beyond the PAPER simulator. Gated on `TRADING_ENABLED` plus the
`rbac` tier from R5. Numeric model already specified in `references/INVENTORY_REBALANCING_MODEL.md`.

**R13. Approved withdrawal production flow.** Separate executor service on an isolated
container/static IP, a real 2FA provider, TXID and deposit confirmation tracking, and actual
exchange withdrawal API calls. Blocked by `WITHDRAWAL_ENABLED=false` and `EMERGENCY_STOP=true`
today, and additionally constrained by Korean travel-rule requirements
(`references/EXCHANGE_TRANSFER_GUIDE.md` §4, §8.2).

**R14. Multi-exchange rebalancing solver.** The min-cost-flow / greedy matching from
`references/INVENTORY_REBALANCING_MODEL.md` §3.6 for 3+ venues.

**R15. Transfer-form arbitrage as an execution strategy** — only after R1, R2, and inventory LIVE
have been validated (`features/FEATURE_INVENTORY_STRATEGY.md` §15).

**R16. Funding strategy extensions.** Negative-funding (spot-short) handling and cross-exchange
spot/perp topology; currently same-exchange, positive-funding only
(`features/FEATURE_FUNDING_BASIS.md` §4.1).

**R17. Out of scope by decision.** Triangular arbitrage, statistical arbitrage, DEX/bridge routes,
and tax/legal automation (`PROJECT_PRD.md` §12).

## Suggested sequence

1. ~~R1, R2~~ — every price is compared in USDT and transfer costs are real.
2. ~~R9~~ — git + CI, including a safety-defaults gate.
3. ~~R4~~ — four KRW venues now feed the comparison.
4. ~~R3~~ — retention runs before volume becomes a problem.
5. ~~R5/R6, R7, R10~~ — auth tiers, rate limits, history, deployment assets.
6. **Operate it read-only against live data.** Enable the collectors, watch
   `exchange_latency_seconds` and the premium trend for a few days. This is what unblocks R8
   (real latency data) and R11 (a running stack), and it is the only way to learn whether the
   detected premiums survive real fees and transfer times.
7. P2 (LIVE execution, approved withdrawal) only after that, and only in the staged order each
   feature document defines.

### Bugs found by running the dashboard (2026-07-30)

Four defects that only appeared once the UI was driven against a live API. All are fixed and
covered by tests.

1. **Rate limiting throttled the dashboard against itself.** The spec's 120 reads/min was below what
   the dashboard needs: WebSocket events invalidate queries every second and the panels poll on top
   of that. Reads are now 600/min, and `API_SPEC.md` §12 records the measurement that overruled the
   original number.
2. **A sequence reset was mistaken for a gap.** Restarting the API resets its WebSocket sequence
   counter; the dashboard read the lower number as a gap and called
   `invalidateQueries()` with no key — re-fetching *every* panel on *every* message. Measured
   450–500 req/min across 11 endpoints. A decreasing sequence is now treated as a restart, and a
   real gap re-syncs only the market-derived queries. Same workload afterwards: ~100 req/min, with
   only `markets` and `opportunities` following the stream.
3. **Enabling a venue left its status `DISABLED`.** `PATCH /exchanges/{code}` updated the flags but
   copied the old status, so a venue reported `enabled=true, status=DISABLED` and the healthy-collector
   count was wrong ("4/7"). Status now tracks the flags: `DISCONNECTED` when switched on but not yet
   collecting, `DISABLED` when switched off.
4. **Two frontend display defects.** The native KRW price rendered glued to the USDT figure
   (`106,872.98148,500,000 KRW`) because it reused an inline class, and the region filter classified
   only Upbit as `KR`, so the three new Korean venues showed as `Global`.

Fixing (3) also exposed real test-isolation debt: several suites called `create_app()` without a
store and shared the module-level singleton, which made them order-dependent. They now each build
their own `InMemoryStore()`.

## Verified behavior (2026-07-30)

With seeded data and all venues enabled, `/api/v1/markets/latest?symbol=BTC/USDT` puts every venue
on one USDT basis:

| venue | bid (USDT) | native |
|---|---:|---|
| upbit | 106,872.98 | 148,500,000 KRW |
| bithumb | 106,801.01 | 148,400,000 KRW |
| coinone | 106,765.02 | 148,350,000 KRW |
| korbit | 106,729.04 | 148,300,000 KRW |
| okx | 104,260.00 | — |
| binance | 104,220.00 | — |
| bybit | 104,210.00 | — |

`/api/v1/opportunities`:

| buy | sell | spread | profit | `cost.fx` | `cost.withdrawal` | valid |
|---|---|---:|---:|---:|---:|---|
| okx | upbit | 2.486% | +16.94 | 0.738 | 4.17 | ✅ |
| okx | bithumb | 2.417% | +16.35 | 0.738 | 4.17 | ✅ |
| okx | coinone | 2.383% | +15.91 | 0.738 | 4.17 | ✅ |
| okx | korbit | 2.348% | +14.03 | 0.738 | 4.17 | ✅ |
| binance | upbit | 2.544% | +0.85 | 0.738 | 20.84 | ✅ |
| binance | okx | 0.037% | −23.97 | 0.000 | 20.84 | NEGATIVE_PROFIT |
| bybit | upbit | 2.516% | −30.72 | 0.738 | 52.13 | NEGATIVE_PROFIT |

Three things this table proves, none of which were visible before:
- Upbit's `148,500,000 KRW` bid reads as `106,872.98 USDT` (= 148,500,000 ÷ 1389.50) and wins best
  bid — only comparable because every price shares one currency.
- `cost.fx` is charged exactly on the pairs that convert currency and is `0.000` on USDT↔USDT.
- The per-venue withdrawal fee decides profitability: the same premium is profitable out of OKX
  (0.00004 BTC ≈ 4.17 USDT) and a loss out of Bybit (0.0005 BTC ≈ 52.13 USDT).
