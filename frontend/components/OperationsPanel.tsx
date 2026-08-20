import { Activity, ShieldCheck } from "lucide-react"

import { compactDecimal } from "@/lib/format"
import { useT } from "@/lib/i18n"
import type { AuditLog, WithdrawalWhitelistEntry } from "@/lib/schemas"
import { WithdrawalReviewActions } from "./WithdrawalReviewActions"

type OperationsPanelProps = {
  readonly whitelist: readonly WithdrawalWhitelistEntry[]
  readonly auditLogs: readonly AuditLog[]
  readonly metrics: string | undefined
}

export function OperationsPanel({ whitelist, auditLogs, metrics }: OperationsPanelProps) {
  const t = useT()
  const firstWhitelist = whitelist[0]
  const latestAudit = auditLogs[0]
  const hasMetrics = metrics?.includes("exchange_up") === true

  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <span className="label">{t("panel", "withdrawal")}</span>
          <ShieldCheck size={18} color="var(--amber)" />
        </div>
        <div className="strategy-list">
          <div className="strategy-row">
            <span>Status</span>
            <strong>MOCK</strong>
            <span>guarded</span>
          </div>
          {firstWhitelist ? (
            <div className="strategy-row">
              <span>
                {firstWhitelist.source_exchange.toUpperCase()} to{" "}
                {firstWhitelist.destination_exchange.toUpperCase()}
              </span>
              <strong>{firstWhitelist.asset}</strong>
              <span>
                max {compactDecimal(firstWhitelist.max_amount, 4)} {firstWhitelist.network}
              </span>
            </div>
          ) : null}
        </div>
        <WithdrawalReviewActions whitelist={whitelist} />
      </section>
      <section className="panel">
        <div className="panel-head">
          <span className="label">{t("panel", "observability")}</span>
          <Activity size={18} color="var(--emerald)" />
        </div>
        <div className="strategy-list">
          <div className="strategy-row">
            <span>Metrics</span>
            <strong>{hasMetrics ? "READY" : "EMPTY"}</strong>
            <span>/metrics</span>
          </div>
          <div className="strategy-row">
            <span>Audit</span>
            <strong>{latestAudit?.action ?? "NONE"}</strong>
            <span>{latestAudit?.resource_type ?? "local"}</span>
          </div>
        </div>
      </section>
    </>
  )
}
