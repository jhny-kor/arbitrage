import { z } from "zod"

const metaSchema = z.object({
  request_id: z.string(),
  timestamp: z.string(),
})

const withdrawalStatusSchema = z.enum([
  "REQUESTED",
  "VALIDATING",
  "WAITING_APPROVAL",
  "APPROVED",
  "PROCESSING",
  "TXID_ISSUED",
  "BLOCKCHAIN_CONFIRMING",
  "DEPOSIT_DETECTED",
  "COMPLETED",
  "MANUAL_REVIEW",
  "REJECTED",
  "FAILED",
  "DELAYED",
])

const withdrawalEventSchema = z.object({
  status: withdrawalStatusSchema,
  actor: z.string(),
  reason: z.string().nullable(),
  created_at: z.string(),
})

export const withdrawalRequestSchema = z.object({
  id: z.string(),
  source_exchange: z.string(),
  destination_exchange: z.string(),
  asset: z.string(),
  network: z.string(),
  amount: z.string(),
  whitelist_id: z.string(),
  status: withdrawalStatusSchema,
  fee: z.string(),
  net_amount: z.string(),
  txid: z.string().nullable(),
  failure_reason: z.string().nullable(),
  approval_expires_at: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
  events: z.array(withdrawalEventSchema),
})

export const withdrawalResponseSchema = z.object({
  data: withdrawalRequestSchema,
  meta: metaSchema,
})

export type WithdrawalRequest = z.infer<typeof withdrawalRequestSchema>
