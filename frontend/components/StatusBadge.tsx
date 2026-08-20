import { AlertTriangle, CheckCircle2, CircleOff } from "lucide-react"

import type { ExchangeStatus } from "@/lib/schemas"

type StatusBadgeProps = {
  readonly status: ExchangeStatus
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const Icon = status === "HEALTHY" ? CheckCircle2 : status === "STALE" ? AlertTriangle : CircleOff
  return (
    <span className={`status status-${status.toLowerCase().replace("_", "-")}`}>
      <Icon size={13} strokeWidth={2.2} />
      {status}
    </span>
  )
}
