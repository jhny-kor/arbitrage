import { z } from "zod"

export const inventoryModeSchema = z.enum(["PAPER", "LIVE"])

export const inventoryBalanceSchema = z.object({
  exchange: z.string(),
  asset: z.string(),
  available: z.string(),
  locked: z.string(),
  target_ratio: z.string(),
  actual_ratio: z.string(),
  drift_pct: z.string(),
  updated_at: z.string(),
})

export const rebalanceTaskSchema = z.object({
  id: z.string(),
  from_exchange: z.string(),
  to_exchange: z.string(),
  asset: z.string(),
  amount: z.string(),
  status: z.enum(["PROPOSED", "WAITING_APPROVAL", "COMPLETED"]),
  reason: z.string(),
  approval_required: z.boolean(),
  withdrawal_request_id: z.string().nullable(),
})

export const inventorySettingsSchema = z.object({
  mode: inventoryModeSchema,
  target_base_ratio_pct: z.string(),
  drift_threshold_pct: z.string(),
  rebalance_cooldown_seconds: z.number(),
  rebalance_cost_cap_pct: z.string(),
  max_rebalance_transfers: z.number(),
  max_order_amount: z.string(),
  min_profit_pct: z.string(),
  leg_risk_limit_pct: z.string(),
  leg_risk_abs: z.string(),
})

export const inventorySnapshotSchema = z.object({
  mode: inventoryModeSchema,
  trading_enabled: z.boolean(),
  emergency_stop: z.boolean(),
  balances: z.array(inventoryBalanceSchema),
  rebalance_tasks: z.array(rebalanceTaskSchema),
})

const inventoryMetaSchema = z.object({
  request_id: z.string(),
  timestamp: z.string(),
})

const inventoryEnvelopeSchema = <TSchema extends z.ZodType>(data: TSchema) =>
  z.object({
    data,
    meta: inventoryMetaSchema,
  })

export const inventoryResponseSchema = inventoryEnvelopeSchema(inventorySnapshotSchema)
export const inventoryStrategyResponseSchema = inventoryEnvelopeSchema(inventorySettingsSchema)

export type InventorySettings = z.infer<typeof inventorySettingsSchema>
export type InventorySnapshot = z.infer<typeof inventorySnapshotSchema>
export type RebalanceTask = z.infer<typeof rebalanceTaskSchema>
