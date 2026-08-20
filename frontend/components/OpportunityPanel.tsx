import { BadgeDollarSign } from "lucide-react"

import { compactDecimal, signedPercent } from "@/lib/format"
import { useT } from "@/lib/i18n"
import type { Opportunity } from "@/lib/schemas"

type OpportunityPanelProps = {
  readonly opportunities: readonly Opportunity[]
  readonly isLoading: boolean
}

/** Red for a loss — amber already means "stale" everywhere else in the dashboard. */
function profitClass(profitPct: string): string {
  return Number(profitPct) < 0 ? "profit negative" : "profit"
}

export function OpportunityPanel({ opportunities, isLoading }: OpportunityPanelProps) {
  const t = useT()

  return (
    <section className="panel">
      <div className="panel-head">
        <span className="label">{t("opportunity", "title")}</span>
        <BadgeDollarSign size={18} color="var(--emerald)" />
      </div>
      <div className="opportunity-list">
        {opportunities.length === 0 ? (
          <p className="metric-note">
            {isLoading ? t("opportunity", "loading") : t("opportunity", "empty")}
          </p>
        ) : (
          opportunities.slice(0, 4).map((opportunity) => (
            <article className="opportunity" key={opportunity.id}>
              <div className="opportunity-top">
                <div>
                  <div className="route">
                    {opportunity.buy_exchange.toUpperCase()}
                    {" → "}
                    {opportunity.sell_exchange.toUpperCase()}
                  </div>
                  <div className="route-meta">
                    <span className={`strategy-tag ${opportunity.strategy_type.toLowerCase()}`}>
                      {opportunity.strategy_type === "INVENTORY"
                        ? t("opportunity", "inventory")
                        : t("opportunity", "transfer")}
                    </span>
                    <span className="metric-note">
                      {opportunity.strategy_type === "INVENTORY"
                        ? t("opportunity", "noTransfer")
                        : opportunity.common_networks.join(", ") || "no network"}
                    </span>
                  </div>
                </div>
                <div className={profitClass(opportunity.estimated_profit_pct)}>
                  {signedPercent(opportunity.estimated_profit_pct)}
                </div>
              </div>
              <div className="cost-grid">
                <span>
                  {t("opportunity", "buyVwap")} <b>{compactDecimal(opportunity.buy_vwap)}</b>
                </span>
                <span>
                  {t("opportunity", "sellVwap")} <b>{compactDecimal(opportunity.sell_vwap)}</b>
                </span>
                <span>
                  {t("opportunity", "fee")} <b>{compactDecimal(opportunity.costs.buy_fee)}</b>
                </span>
                <span>
                  {t("opportunity", "buffer")} <b>{compactDecimal(opportunity.costs.slippage)}</b>
                </span>
              </div>
              <details className="opportunity-details">
                <summary>
                  {opportunity.strategy_type} {t("opportunity", "details")}
                </summary>
                <div className="cost-grid">
                  <span>Profit {compactDecimal(opportunity.estimated_profit)}</span>
                  <span>Sell fee {compactDecimal(opportunity.costs.sell_fee)}</span>
                  <span>Withdrawal {compactDecimal(opportunity.costs.withdrawal)}</span>
                  <span>Margin {compactDecimal(opportunity.costs.safety_margin)}</span>
                  <span>FX {compactDecimal(opportunity.costs.fx)}</span>
                  <span>
                    {opportunity.estimated_fields.length > 0
                      ? `Estimated ${opportunity.estimated_fields.join(", ")}`
                      : "Live inputs"}
                  </span>
                </div>
              </details>
              {opportunity.invalid_reason ? (
                <p className="metric-note invalid">{opportunity.invalid_reason}</p>
              ) : null}
            </article>
          ))
        )}
      </div>
    </section>
  )
}
