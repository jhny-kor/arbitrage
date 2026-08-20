import { useQuery } from "@tanstack/react-query"
import { AlertTriangle } from "lucide-react"

import { fetchPremiumHistory } from "@/lib/api"
import { useT } from "@/lib/i18n"
import type { PremiumCoverage, PremiumHistoryPoint } from "@/lib/schemas"

type PremiumTrendProps = {
  readonly symbol: string
}

const WINDOW_HOURS = 24

/** Cost floors each strategy has to clear, from references/INVENTORY_REBALANCING_MODEL.md §8.3. */
const BREAK_EVEN = { inventory: 0.29, transfer: 0.612 } as const

export function PremiumTrend({ symbol }: PremiumTrendProps) {
  // The reconstructed premium, not recorded opportunities: the opportunity table is empty
  // whenever nothing cleared its costs, which is exactly when the chart still needs to show
  // how close the market came.
  const history = useQuery({
    queryKey: ["premium-history", symbol, WINDOW_HOURS],
    queryFn: () => fetchPremiumHistory({ symbol, hours: WINDOW_HOURS }),
    refetchInterval: 60_000,
  })
  const points = history.data?.items ?? []
  const coverage = history.data?.coverage
  const t = useT()

  return (
    <section className="panel">
      <div className="panel-head">
        <span className="label">
          {t("trend", "title")} ({WINDOW_HOURS}h)
        </span>
        <span className="metric-note">
          {points.length > 0 ? `${points.length}${t("trend", "recorded")}` : t("trend", "empty")}
        </span>
      </div>
      {coverage ? <CoverageNotice coverage={coverage} /> : null}
      {points.length === 0 ? (
        <p className="metric-note">{t("trend", "hint")}</p>
      ) : (
        <TrendChart points={points} />
      )}
    </section>
  )
}

/** An outage and a quiet market produce the same chart, so say which one this is. */
function CoverageNotice({ coverage }: { readonly coverage: PremiumCoverage }) {
  const t = useT()
  const pct = Number(coverage.coverage_pct)
  if (pct >= 99) {
    return null
  }
  const longest = coverage.gaps[0]
  return (
    <p className="coverage-warning">
      <AlertTriangle size={13} aria-hidden="true" />
      <span>
        {t("trend", "partial")} {coverage.observed_minutes}/{coverage.window_minutes}
        {t("trend", "minutes")} ({coverage.coverage_pct}%)
        {longest ? ` · ${t("trend", "longestGap")} ${longest.minutes}${t("trend", "minutes")}` : ""}
      </span>
    </p>
  )
}

function TrendChart({ points }: { readonly points: readonly PremiumHistoryPoint[] }) {
  const t = useT()
  // Oldest first so the line reads left-to-right in time.
  const series = [...points].reverse()
  const values = series.map((point) => Number(point.premium_pct))
  const latest = series[series.length - 1]
  const best = Math.max(...values)
  const worst = Math.min(...values)
  // Keep both break-evens on the axis even when the premium never reaches them — a chart that
  // silently rescales hides how far away profitability actually is.
  const top = Math.max(best, BREAK_EVEN.transfer)
  const bottom = Math.min(worst, 0)
  const span = top - bottom || 1
  const toY = (value: number) => 100 - ((value - bottom) / span) * 100
  const minutesAboveInventory = values.filter((value) => value > BREAK_EVEN.inventory).length

  const polyline = values
    .map((value, index) => {
      const x = values.length === 1 ? 0 : (index / (values.length - 1)) * 100
      return `${x.toFixed(2)},${toY(value).toFixed(2)}`
    })
    .join(" ")

  return (
    <>
      {/* ponytail: an inline polyline beats adding a charting dependency for one sparkline. */}
      <svg
        aria-label="Cross-currency premium over time against strategy break-even costs"
        className="sparkline"
        preserveAspectRatio="none"
        role="img"
        viewBox="0 0 100 100"
      >
        <line
          className="trend-zero"
          x1="0"
          x2="100"
          y1={toY(0)}
          y2={toY(0)}
          vectorEffect="non-scaling-stroke"
        />
        <line
          className="trend-breakeven inventory"
          x1="0"
          x2="100"
          y1={toY(BREAK_EVEN.inventory)}
          y2={toY(BREAK_EVEN.inventory)}
          vectorEffect="non-scaling-stroke"
        />
        <line
          className="trend-breakeven transfer"
          x1="0"
          x2="100"
          y1={toY(BREAK_EVEN.transfer)}
          y2={toY(BREAK_EVEN.transfer)}
          vectorEffect="non-scaling-stroke"
        />
        <polyline
          fill="none"
          points={polyline}
          stroke="currentColor"
          strokeWidth="1.5"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
      <div className="trend-legend">
        <span className="trend-key inventory">
          {t("trend", "inventoryLine")} {BREAK_EVEN.inventory}%
        </span>
        <span className="trend-key transfer">
          {t("trend", "transferLine")} {BREAK_EVEN.transfer}%
        </span>
      </div>
      <div className="cost-grid">
        <span>
          {t("trend", "latest")} <b>{latest ? `${Number(latest.premium_pct).toFixed(3)}%` : "—"}</b>
        </span>
        <span>
          {t("trend", "best")} <b>{best.toFixed(3)}%</b>
        </span>
        <span>
          {t("trend", "aboveInventory")}{" "}
          <b>
            {minutesAboveInventory}
            {t("trend", "minutes")}
          </b>
        </span>
        <span>
          {t("trend", "route")}{" "}
          <b>{latest ? `${latest.buy_exchange}→${latest.sell_exchange}` : "—"}</b>
        </span>
      </div>
    </>
  )
}
