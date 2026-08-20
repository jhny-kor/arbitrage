export function compactDecimal(value: string, maximumFractionDigits = 2): string {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) {
    return value
  }
  return new Intl.NumberFormat("en-US", {
    maximumFractionDigits,
    minimumFractionDigits: 0,
  }).format(parsed)
}

export function signedPercent(value: string): string {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) {
    return value
  }
  const formatted = new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 4,
    minimumFractionDigits: 2,
  }).format(parsed)
  return `${parsed > 0 ? "+" : ""}${formatted}%`
}

export function ratePercent(value: string, maximumFractionDigits = 4): string {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) {
    return value
  }
  const formatted = new Intl.NumberFormat("en-US", {
    maximumFractionDigits,
    minimumFractionDigits: 2,
  }).format(parsed * 100)
  return `${parsed > 0 ? "+" : ""}${formatted}%`
}

export function ageLabel(timestamp: string): string {
  const parsed = Date.parse(timestamp)
  if (!Number.isFinite(parsed)) {
    return "unknown"
  }
  return new Intl.DateTimeFormat("ko-KR", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    timeZone: "Asia/Seoul",
  }).format(parsed)
}
