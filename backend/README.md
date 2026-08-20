# ArbiScope Backend

FastAPI service for the ArbiScope read-only/PAPER MVP.

Implemented safety surfaces:

- Market, opportunity, funding, inventory, inventory strategy settings, PAPER execution history, settings, alert rule, audit, and health APIs.
- `/metrics` Prometheus text output with dependency readiness, API request, exchange, opportunity, and WebSocket gauges without credentials or high-cardinality labels.
- `/api/v1/readiness` fails closed when configured DB/Redis probes are down.
- Mock withdrawal prepare/approve timeline with whitelist validation and audit logs.
- Internal withdrawal execution route that remains blocked while emergency stop or disabled rollout is active.
- Internal inventory submit route that rejects stale/underfunded signals, simulates partial fills and leg-risk, settles only virtual PAPER fills, and records zero live orders.
