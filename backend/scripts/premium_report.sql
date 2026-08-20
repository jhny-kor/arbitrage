-- Kimchi-premium observation report.
--
-- Reconstructs the premium from stored native prices, so it works even though only *valid*
-- opportunities are written to arbitrage_opportunities (and there are none while the spread
-- stays under the break-even cost).
--
-- Premium = (best KRW bid converted to USDT − best global ask) / best global ask
--         = what you earn buying abroad and selling in Korea, before costs.
--
-- Usage:
--   docker exec arbitrage-postgres-1 psql -U arbiscope -d arbiscope \
--     -v hours=24 -f - < backend/scripts/premium_report.sql
--   (or paste the body; \set hours 24 first)

\set ON_ERROR_STOP on
\if :{?hours}
\else
  \set hours 24
\endif

WITH minute_bars AS (
    SELECT date_trunc('minute', ms.received_timestamp) AS bucket,
           e.code                                      AS venue,
           s.canonical_symbol                          AS symbol,
           avg(ms.bid)                                 AS bid,
           avg(ms.ask)                                 AS ask
    FROM market_snapshots ms
    JOIN exchanges e ON e.id = ms.exchange_id
    JOIN exchange_symbols s ON s.id = ms.symbol_id
    WHERE ms.received_timestamp > now() - (:'hours' || ' hours')::interval
    GROUP BY 1, 2, 3
),
fx AS (
    SELECT bucket, (bid + ask) / 2 AS krw_per_usdt
    FROM minute_bars
    WHERE symbol = 'USDT/KRW'
),
korea AS (
    SELECT bucket, max(bid) AS best_krw_bid
    FROM minute_bars
    WHERE symbol = 'BTC/KRW'
    GROUP BY bucket
),
global AS (
    SELECT bucket, min(ask) AS best_usdt_ask
    FROM minute_bars
    WHERE symbol = 'BTC/USDT'
    GROUP BY bucket
),
premium AS (
    SELECT k.bucket,
           ((k.best_krw_bid / f.krw_per_usdt) - g.best_usdt_ask) / g.best_usdt_ask * 100
               AS premium_pct
    FROM korea k
    JOIN fx f USING (bucket)
    JOIN global g USING (bucket)
)
SELECT count(*)                                                          AS minutes_observed,
       -- Coverage first: an outage and a quiet market produce identical averages once the
       -- missing minutes are simply absent. Read every figure below against this one.
       round(100.0 * count(*) / (:hours * 60.0), 2)                      AS coverage_pct,
       round(min(premium_pct), 4)                                        AS min_pct,
       round(avg(premium_pct), 4)                                        AS avg_pct,
       round(max(premium_pct), 4)                                        AS max_pct,
       -- 0.140% is fees alone; 0.290% is what the engine actually charges inventory once the
       -- execution buffer and safety margin are included; 0.612% is the transfer form.
       count(*) FILTER (WHERE premium_pct > 0.140)                       AS minutes_over_fees,
       count(*) FILTER (WHERE premium_pct > 0.290)                       AS minutes_inventory,
       count(*) FILTER (WHERE premium_pct > 0.612)                       AS minutes_transfer,
       round(100.0 * count(*) FILTER (WHERE premium_pct > 0.290)
             / nullif(count(*), 0), 2)                                   AS inventory_pct_of_time,
       -- Direction flips matter: alternating premium lets inventory self-restore without transfers.
       count(*) FILTER (WHERE premium_pct > 0)                           AS minutes_positive,
       count(*) FILTER (WHERE premium_pct < 0)                           AS minutes_negative
FROM premium;

-- Gaps, so a collection outage can never be mistaken for a flat market.
WITH ordered AS (
    SELECT bucket, lag(bucket) OVER (ORDER BY bucket) AS previous
    FROM premium_minutes
    WHERE base_asset = 'BTC' AND bucket > now() - (:'hours' || ' hours')::interval
)
SELECT previous            AS gap_start,
       bucket              AS gap_end,
       (bucket - previous) AS gap
FROM ordered
WHERE previous IS NOT NULL AND bucket - previous > interval '3 minutes'
ORDER BY gap DESC
LIMIT 10;
