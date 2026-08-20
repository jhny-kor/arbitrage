import { z } from "zod"

export const exchangeStatusSchema = z.enum([
  "HEALTHY",
  "STALE",
  "DEGRADED",
  "RATE_LIMITED",
  "MAINTENANCE",
  "DISCONNECTED",
  "DISABLED",
])

const metaSchema = z.object({
  request_id: z.string(),
  timestamp: z.string(),
})

const fxRateSchema = z
  .object({
    pair: z.string(),
    rate: z.string(),
    source: z.string(),
    as_of: z.string(),
    bid: z.string(),
    ask: z.string(),
  })
  .nullable()

export const exchangeInfoSchema = z.object({
  code: z.string(),
  name: z.string(),
  enabled: z.boolean(),
  market_data_enabled: z.boolean(),
  trading_enabled: z.boolean(),
  withdrawal_enabled: z.boolean(),
  status: exchangeStatusSchema,
  latency_ms: z.number().nullable(),
  last_error: z.string().nullable(),
})

export const marketQuoteSchema = z.object({
  exchange: z.string(),
  symbol: z.string(),
  bid: z.string(),
  bid_qty: z.string(),
  ask: z.string(),
  ask_qty: z.string(),
  last: z.string(),
  volume_24h: z.string(),
  source_timestamp: z.string(),
  received_timestamp: z.string(),
  latency_ms: z.number(),
  status: exchangeStatusSchema,
  is_lowest_ask: z.boolean(),
  is_highest_bid: z.boolean(),
  // Present only when bid/ask were converted into USDT (e.g. a KRW market).
  native_symbol: z.string().nullable(),
  native_bid: z.string().nullable(),
  native_ask: z.string().nullable(),
})

export const opportunityHistoryPointSchema = z.object({
  symbol: z.string(),
  buy_exchange: z.string(),
  sell_exchange: z.string(),
  gross_spread_pct: z.string(),
  estimated_profit: z.string(),
  estimated_profit_pct: z.string(),
  detected_at: z.string(),
})

export const collectionGapSchema = z.object({
  started_at: z.string(),
  ended_at: z.string(),
  minutes: z.number(),
})

export const premiumCoverageSchema = z.object({
  window_minutes: z.number(),
  observed_minutes: z.number(),
  coverage_pct: z.string(),
  gaps: z.array(collectionGapSchema),
})

export const premiumHistoryPointSchema = z.object({
  bucket: z.string(),
  premium_pct: z.string(),
  buy_exchange: z.string(),
  sell_exchange: z.string(),
})

export const marketSnapshotSchema = z.object({
  symbol: z.string(),
  trade_amount: z.string(),
  lowest_ask_exchange: z.string().nullable(),
  highest_bid_exchange: z.string().nullable(),
  fx_rate: fxRateSchema,
  items: z.array(marketQuoteSchema),
})

const costsSchema = z.object({
  buy_fee: z.string(),
  sell_fee: z.string(),
  slippage: z.string(),
  withdrawal: z.string(),
  fx: z.string(),
  safety_margin: z.string(),
})

export const opportunitySchema = z.object({
  id: z.string(),
  symbol: z.string(),
  trade_amount: z.string(),
  buy_exchange: z.string(),
  sell_exchange: z.string(),
  strategy_type: z.string(),
  buy_vwap: z.string(),
  sell_vwap: z.string(),
  gross_spread_pct: z.string(),
  costs: costsSchema,
  estimated_profit: z.string(),
  estimated_profit_pct: z.string(),
  common_networks: z.array(z.string()),
  fx_rate: fxRateSchema,
  valid: z.boolean(),
  invalid_reason: z.string().nullable(),
  estimated_fields: z.array(z.string()),
  detected_at: z.string(),
  calculation_version: z.string(),
})

export const settingsSchema = z.object({
  market_stale_ms: z.number(),
  default_trade_amount: z.string(),
  min_profit_pct: z.string(),
  safety_margin_pct: z.string(),
  telegram_enabled: z.boolean(),
  trading_enabled: z.boolean(),
  withdrawal_enabled: z.boolean(),
  emergency_stop: z.boolean(),
})

export const alertRuleSchema = z.object({
  id: z.string(),
  name: z.string(),
  symbol: z.string(),
  min_profit_pct: z.string(),
  min_duration_seconds: z.number(),
  cooldown_seconds: z.number(),
  improvement_threshold_pct: z.string(),
  telegram_enabled: z.boolean(),
  enabled: z.boolean(),
})

export const alertHistorySchema = z.object({
  id: z.string(),
  rule_id: z.string(),
  opportunity_id: z.string(),
  duplicate_key: z.string(),
  status: z.enum(["PENDING", "SENT", "RETRYING", "FAILED", "SUPPRESSED"]),
  profit_pct: z.string(),
  sent_at: z.string().nullable(),
  failure_reason: z.string().nullable(),
  message: z.string(),
})

export const fundingRateSchema = z.object({
  exchange: z.string(),
  symbol: z.string(),
  strategy_type: z.literal("FUNDING"),
  funding_rate: z.string(),
  interval_seconds: z.number(),
  next_funding_at: z.string(),
  mark_price: z.string(),
  index_price: z.string(),
  basis_pct: z.string(),
  annualized_rate_pct: z.string(),
  collected_at: z.string(),
  status: z.enum(["HEALTHY", "STALE", "DISABLED"]),
})

export const fundingSettingsSchema = z.object({
  enabled: z.boolean(),
  max_leverage: z.string(),
  reserve_margin_pct: z.string(),
  delta_threshold_pct: z.string(),
})

export const withdrawalWhitelistEntrySchema = z.object({
  id: z.string(),
  source_exchange: z.string(),
  destination_exchange: z.string(),
  asset: z.string(),
  network: z.string(),
  address_masked: z.string(),
  memo: z.string().nullable(),
  min_amount: z.string(),
  max_amount: z.string(),
  withdrawal_fee: z.string(),
  enabled: z.boolean(),
})

export const auditLogSchema = z.object({
  id: z.number(),
  actor: z.string(),
  actor_role: z.string().nullable(),
  action: z.string(),
  resource_type: z.string().nullable(),
  resource_id: z.string().nullable(),
  request_id: z.string().nullable(),
  before: z.record(z.string(), z.string()).nullable(),
  after: z.record(z.string(), z.string()).nullable(),
  created_at: z.string(),
})

export const marketEventSchema = z.object({
  type: z.literal("market_update"),
  sequence: z.number(),
  data: z.object({
    exchange: z.string(),
    symbol: z.string(),
    bid: z.string(),
    ask: z.string(),
    latency_ms: z.number(),
    status: exchangeStatusSchema,
  }),
  timestamp: z.string(),
})

const envelopeSchema = <TSchema extends z.ZodType>(data: TSchema) =>
  z.object({
    data,
    meta: metaSchema,
  })

export const exchangesResponseSchema = envelopeSchema(
  z.object({ items: z.array(exchangeInfoSchema) }),
)
export const marketLatestResponseSchema = envelopeSchema(marketSnapshotSchema)
export const opportunitiesResponseSchema = envelopeSchema(
  z.object({ items: z.array(opportunitySchema) }),
)
export const settingsResponseSchema = envelopeSchema(settingsSchema)
export const alertRulesResponseSchema = envelopeSchema(
  z.object({ items: z.array(alertRuleSchema) }),
)
export const alertHistoryResponseSchema = envelopeSchema(
  z.object({ items: z.array(alertHistorySchema) }),
)
export const fundingResponseSchema = envelopeSchema(
  z.object({
    items: z.array(fundingRateSchema),
    settings: fundingSettingsSchema,
  }),
)
export const withdrawalWhitelistResponseSchema = envelopeSchema(
  z.object({ items: z.array(withdrawalWhitelistEntrySchema) }),
)
export const auditLogsResponseSchema = envelopeSchema(z.object({ items: z.array(auditLogSchema) }))
export const opportunityHistoryResponseSchema = envelopeSchema(
  z.object({ symbol: z.string(), items: z.array(opportunityHistoryPointSchema) }),
)

export const premiumHistoryResponseSchema = envelopeSchema(
  z.object({
    symbol: z.string(),
    items: z.array(premiumHistoryPointSchema),
    coverage: premiumCoverageSchema,
  }),
)

export type ExchangeInfo = z.infer<typeof exchangeInfoSchema>
export type ExchangeStatus = z.infer<typeof exchangeStatusSchema>
export type MarketQuote = z.infer<typeof marketQuoteSchema>
export type MarketSnapshot = z.infer<typeof marketSnapshotSchema>
export type Opportunity = z.infer<typeof opportunitySchema>
export type RuntimeSettings = z.infer<typeof settingsSchema>
export type AlertRule = z.infer<typeof alertRuleSchema>
export type AlertHistory = z.infer<typeof alertHistorySchema>
export type FundingRate = z.infer<typeof fundingRateSchema>
export type FundingSettings = z.infer<typeof fundingSettingsSchema>
export type WithdrawalWhitelistEntry = z.infer<typeof withdrawalWhitelistEntrySchema>
export type AuditLog = z.infer<typeof auditLogSchema>
export type MarketEvent = z.infer<typeof marketEventSchema>
export type OpportunityHistoryPoint = z.infer<typeof opportunityHistoryPointSchema>
export type PremiumHistoryPoint = z.infer<typeof premiumHistoryPointSchema>
export type PremiumCoverage = z.infer<typeof premiumCoverageSchema>
export type PremiumHistory = z.infer<typeof premiumHistoryResponseSchema>["data"]
