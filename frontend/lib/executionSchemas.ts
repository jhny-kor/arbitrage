import { z } from "zod"

const metaSchema = z.object({
  request_id: z.string(),
  timestamp: z.string(),
})

const envelopeSchema = <TSchema extends z.ZodType>(data: TSchema) =>
  z.object({
    data,
    meta: metaSchema,
  })

export const executionOrderSchema = z.object({
  exchange: z.string(),
  side: z.enum(["BUY", "SELL"]),
  quantity: z.string(),
  price: z.string(),
  notional: z.string(),
  fee: z.string(),
  status: z.enum(["FILLED", "PARTIALLY_FILLED", "ABORTED", "REJECTED"]),
  txless: z.boolean(),
})

export const inventoryExecutionSchema = z.object({
  id: z.string(),
  opportunity_id: z.string(),
  status: z.enum(["SETTLED", "PARTIALLY_FILLED", "LEG_IMBALANCED", "ABORTED", "REJECTED"]),
  mode: z.enum(["PAPER", "LIVE"]),
  symbol: z.string(),
  buy_exchange: z.string(),
  sell_exchange: z.string(),
  requested_qty: z.string(),
  buy_filled_qty: z.string(),
  sell_filled_qty: z.string(),
  matched_qty: z.string(),
  buy_order: executionOrderSchema,
  sell_order: executionOrderSchema,
  fees: z.string(),
  realized_pnl: z.string(),
  leg_imbalance_qty: z.string(),
  leg_imbalance_notional: z.string(),
  abort_reason: z.string().nullable(),
  trading_enabled: z.boolean(),
  emergency_stop: z.boolean(),
  live_order_count: z.number(),
  created_at: z.string(),
})

export const executionsResponseSchema = envelopeSchema(
  z.object({ items: z.array(inventoryExecutionSchema) }),
)

export type InventoryExecution = z.infer<typeof inventoryExecutionSchema>
