import { ArrowDownCircle, ArrowUpCircle, Gauge, Percent } from "lucide-react"

import { ageLabel, compactDecimal } from "@/lib/format"
import { useT } from "@/lib/i18n"
import type { MarketSnapshot } from "@/lib/schemas"

type BestPriceCardsProps = {
  readonly snapshot: MarketSnapshot | undefined
  readonly isLoading: boolean
}

/** Best bid minus best ask across venues — the number the whole dashboard exists to surface. */
function grossSpreadPct(ask: string, bid: string): number | undefined {
  const askValue = Number(ask)
  const bidValue = Number(bid)
  if (!Number.isFinite(askValue) || !Number.isFinite(bidValue) || askValue === 0) {
    return undefined
  }
  return ((bidValue - askValue) / askValue) * 100
}

export function BestPriceCards({ snapshot, isLoading }: BestPriceCardsProps) {
  const lowest = snapshot?.items.find((item) => item.is_lowest_ask)
  const highest = snapshot?.items.find((item) => item.is_highest_bid)
  const fxRate = snapshot?.fx_rate
  const t = useT()
  const spread = lowest && highest ? grossSpreadPct(lowest.ask, highest.bid) : undefined
  const losing = spread !== undefined && spread < 0
  const placeholder = isLoading ? "..." : "-"

  return (
    <section className="metric-grid" aria-label="Best prices">
      <article className="metric-card tone-emerald">
        <div className="metric-head">
          <span className="label">{t("card", "lowestAsk")}</span>
          <ArrowDownCircle size={15} color="var(--emerald)" />
        </div>
        <p className="metric-value">{lowest ? compactDecimal(lowest.ask) : placeholder}</p>
        <p className="metric-note">{lowest ? lowest.exchange.toUpperCase() : t("card", "noAsk")}</p>
      </article>
      <article className="metric-card tone-blue">
        <div className="metric-head">
          <span className="label">{t("card", "highestBid")}</span>
          <ArrowUpCircle size={15} color="var(--blue)" />
        </div>
        <p className="metric-value">{highest ? compactDecimal(highest.bid) : placeholder}</p>
        <p className="metric-note">
          {highest ? highest.exchange.toUpperCase() : t("card", "noBid")}
        </p>
      </article>
      <article className={`metric-card ${losing ? "tone-red" : "tone-emerald"}`}>
        <div className="metric-head">
          <span className="label">{t("card", "spread")}</span>
          <Percent size={15} color={losing ? "var(--red)" : "var(--emerald)"} />
        </div>
        <p className={`metric-value ${losing ? "negative" : "positive"}`}>
          {spread === undefined ? placeholder : `${spread > 0 ? "+" : ""}${spread.toFixed(3)}%`}
        </p>
        <p className="metric-note">
          {lowest && highest
            ? `${lowest.exchange.toUpperCase()} → ${highest.exchange.toUpperCase()}`
            : t("card", "noSpread")}
        </p>
      </article>
      <article className="metric-card tone-amber">
        <div className="metric-head">
          <span className="label">{t("card", "fxRate")}</span>
          <Gauge size={15} color="var(--amber)" />
        </div>
        <p className="metric-value">{fxRate ? compactDecimal(fxRate.rate) : placeholder}</p>
        <p className="metric-note">
          {fxRate ? `${fxRate.source} ${ageLabel(fxRate.as_of)}` : t("card", "noFx")}
        </p>
      </article>
    </section>
  )
}
