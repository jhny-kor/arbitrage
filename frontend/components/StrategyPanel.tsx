import { Boxes, Gauge, History, SlidersHorizontal } from "lucide-react"

import type { InventoryExecution } from "@/lib/executionSchemas"
import { compactDecimal, ratePercent, signedPercent } from "@/lib/format"
import { useT } from "@/lib/i18n"
import type { InventorySettings, InventorySnapshot } from "@/lib/inventorySchemas"
import type { FundingRate, FundingSettings } from "@/lib/schemas"
import { FundingSettingsForm } from "./FundingSettingsForm"
import { InventorySettingsForm } from "./InventorySettingsForm"

type StrategyPanelProps = {
  readonly symbol: string
  readonly fundingRates: readonly FundingRate[]
  readonly fundingSettings: FundingSettings | undefined
  readonly inventory: InventorySnapshot | undefined
  readonly inventorySettings: InventorySettings | undefined
  readonly executions: readonly InventoryExecution[]
}

export function StrategyPanel({
  symbol,
  fundingRates,
  fundingSettings,
  inventory,
  inventorySettings,
  executions,
}: StrategyPanelProps) {
  const t = useT()
  const latestExecution = executions[0]
  const firstRebalanceTask = inventory?.rebalance_tasks[0]

  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <span className="label">{t("panel", "funding")}</span>
          <Gauge size={18} color="var(--emerald)" />
        </div>
        <div className="strategy-list">
          {fundingRates.map((rate) => (
            <div className="strategy-row" key={`${rate.exchange}-${rate.symbol}`}>
              <span>{rate.exchange.toUpperCase()}</span>
              <strong>{ratePercent(rate.funding_rate, 4)}</strong>
              <span>
                {compactDecimal(rate.annualized_rate_pct, 2)}% APR · basis{" "}
                {ratePercent(rate.basis_pct, 2)}
              </span>
            </div>
          ))}
        </div>
        <FundingSettingsForm symbol={symbol} settings={fundingSettings} />
      </section>
      <section className="panel">
        <div className="panel-head">
          <span className="label">{t("panel", "inventorySettings")}</span>
          <SlidersHorizontal size={18} color="var(--emerald)" />
        </div>
        <div className="strategy-list">
          <div className="strategy-row">
            <span>Target base</span>
            <strong>{inventorySettings?.target_base_ratio_pct ?? "50"}%</strong>
            <span>{inventorySettings?.mode ?? "PAPER"}</span>
          </div>
          <div className="strategy-row">
            <span>Drift trigger</span>
            <strong>{inventorySettings?.drift_threshold_pct ?? "10"}%</strong>
            <span>{inventorySettings?.max_rebalance_transfers ?? 3} max</span>
          </div>
          <div className="strategy-row">
            <span>Max order</span>
            <strong>{compactDecimal(inventorySettings?.max_order_amount ?? "1000", 0)}</strong>
            <span>{compactDecimal(inventorySettings?.leg_risk_abs ?? "50", 0)} leg</span>
          </div>
        </div>
        <InventorySettingsForm settings={inventorySettings} />
      </section>
      <section className="panel">
        <div className="panel-head">
          <span className="label">{t("panel", "execution")}</span>
          <History size={18} color="var(--amber)" />
        </div>
        <div className="strategy-list">
          <div className="strategy-row">
            <span>Latest</span>
            <strong>{latestExecution?.status ?? "NONE"}</strong>
            <span>
              {latestExecution ? `${compactDecimal(latestExecution.realized_pnl, 2)} PnL` : "idle"}
            </span>
          </div>
          {executions.slice(0, 2).map((execution) => (
            <div className="strategy-row" key={execution.id}>
              <span>
                {execution.buy_exchange.toUpperCase()} to {execution.sell_exchange.toUpperCase()}
              </span>
              <strong>{compactDecimal(execution.matched_qty, 6)}</strong>
              <span>{execution.live_order_count} live orders</span>
            </div>
          ))}
        </div>
      </section>
      <section className="panel">
        <div className="panel-head">
          <span className="label">{t("panel", "inventoryPaper")}</span>
          <Boxes size={18} color="var(--blue)" />
        </div>
        <div className="strategy-list">
          <div className="strategy-row">
            <span>Mode</span>
            <strong>{inventory?.mode ?? "PAPER"}</strong>
            <span>{inventory?.emergency_stop ? "guarded" : "clear"}</span>
          </div>
          {(inventory?.balances ?? []).map((balance) => (
            <div className="strategy-row" key={`${balance.exchange}-${balance.asset}`}>
              <span>
                {balance.exchange.toUpperCase()} {balance.asset}
              </span>
              <strong>{compactDecimal(balance.available, 4)}</strong>
              <span>{signedPercent(balance.drift_pct)} drift</span>
            </div>
          ))}
          <div className="strategy-row">
            <span>Rebalance</span>
            <strong>{firstRebalanceTask?.status ?? "NONE"}</strong>
            <span>
              {firstRebalanceTask
                ? `${firstRebalanceTask.from_exchange.toUpperCase()} to ${firstRebalanceTask.to_exchange.toUpperCase()}`
                : "no task"}
            </span>
          </div>
        </div>
      </section>
    </>
  )
}
