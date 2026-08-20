# Deployment runbook (Oracle Cloud ARM64, personal use)

Target: one Always Free Ampere A1 VM running Postgres, Redis, the API, and the dashboard as
containers. Access is over Tailscale only — the dashboard is never published to the internet.

Specs this follows: `references/AUTH_AND_ACCESS.md` §2, `TECH_SPEC.md` §17, `PROJECT_PRD.md` §14.

---

## 1. Why the network is the security boundary

With `AUTH_MODE=none` the app performs no authentication. That is deliberate for a single-operator
deployment, but it means **exposing the port is the same as publishing an admin panel**. Two layers
must both hold:

1. the reverse proxy binds to the Tailscale interface, not `0.0.0.0`;
2. the cloud firewall and host firewall drop everything else.

If you ever need a public URL, set `AUTH_MODE=token` and `API_TOKEN` **before** opening a port.

## 2. First-time setup

```bash
# Tailscale on the VM
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up --ssh

# Confirm the tailnet name; use it as ARBISCOPE_HOST below
tailscale status --json | jq -r '.Self.DNSName'
```

Oracle Cloud: in the VCN Security List, keep ingress limited to SSH from your own address.
Do **not** add 3000/8000/8080. Tailscale needs no inbound rule.

Host firewall (Ubuntu images ship with permissive iptables):

```bash
sudo iptables -I INPUT -i tailscale0 -j ACCEPT
sudo iptables -A INPUT -p tcp --dport 3000 -j DROP
sudo iptables -A INPUT -p tcp --dport 8000 -j DROP
sudo iptables -A INPUT -p tcp --dport 8080 -j DROP
sudo netfilter-persistent save
```

## 3. Run

```bash
cp .env.example .env        # then fill DATABASE_URL/REDIS_URL and leave the safety flags alone
docker compose up -d
docker compose exec api uv run alembic upgrade head

export ARBISCOPE_HOST="$(tailscale status --json | jq -r '.Self.DNSName' | sed 's/\.$//')"
caddy run --config deploy/Caddyfile
```

Optional observability stack (needs image disk headroom):

```bash
export GRAFANA_ADMIN_PASSWORD=...   # via a Compose secret, never committed
docker compose --profile observability up -d
```

## 4. Verify before trusting it

```bash
# Reachable over the tailnet
curl -s "http://${ARBISCOPE_HOST}:8080/api/v1/health" | jq .

# NOT reachable from the public interface — this must fail/time out
PUBLIC_IP=$(curl -s ifconfig.me)
timeout 5 curl -s "http://${PUBLIC_IP}:8080/" && echo "EXPOSED — fix the firewall" || echo "ok: closed"

# Safety flags still off
curl -s "http://${ARBISCOPE_HOST}:8080/api/v1/settings" | jq '.data | {trading_enabled, withdrawal_enabled, emergency_stop}'
```

Expected: `trading_enabled=false`, `withdrawal_enabled=false`, `emergency_stop=true`.

## 5. ARM64 notes

- `postgres:16-alpine`, `redis:7-alpine`, and the project images all build for `linux/arm64`.
- Build on the VM itself; cross-building from an x86 machine needs `--platform linux/arm64`.
- Always Free caps: up to 4 OCPU / 24 GB across Ampere VMs — ample for this workload
  (`references/DATABASE_SCHEMA.md` Part B).

## 6. Backups

`market_snapshots` is disposable (7-day retention). What matters is settings, alert rules, and
audit logs:

```bash
docker compose exec -T postgres pg_dump -U arbiscope arbiscope | gzip > "arbiscope-$(date +%F).sql.gz"
```

Copy the dump off the VM. Restoring `audit_logs` requires dropping its append-only trigger first,
so keep the migration handy.

## 7. Rollback

Order matters (`PROJECT_PRD.md` §14):

1. `curl -X PATCH .../api/v1/settings -d '{"emergency_stop": true}'` (or set `EMERGENCY_STOP=true`)
2. disable the suspect exchange: `PATCH /api/v1/exchanges/{code}` with `{"enabled": false}`
3. `docker compose up -d --force-recreate` on the previous image tag
4. `uv run alembic downgrade -1` only if the release included a migration
5. confirm §4 checks again, and that the audit log recorded the change
