import ky from "ky"
import type { InventoryExecution } from "@/lib/executionSchemas"
import { executionsResponseSchema } from "@/lib/executionSchemas"
import type { InventorySettings, InventorySnapshot } from "@/lib/inventorySchemas"
import { inventoryResponseSchema, inventoryStrategyResponseSchema } from "@/lib/inventorySchemas"
import type {
  AlertHistory,
  AlertRule,
  AuditLog,
  ExchangeInfo,
  FundingRate,
  FundingSettings,
  MarketEvent,
  MarketSnapshot,
  Opportunity,
  OpportunityHistoryPoint,
  PremiumHistory,
  RuntimeSettings,
  WithdrawalWhitelistEntry,
} from "@/lib/schemas"
import {
  alertHistoryResponseSchema,
  alertRulesResponseSchema,
  auditLogsResponseSchema,
  exchangesResponseSchema,
  fundingResponseSchema,
  marketEventSchema,
  marketLatestResponseSchema,
  opportunitiesResponseSchema,
  opportunityHistoryResponseSchema,
  premiumHistoryResponseSchema,
  settingsResponseSchema,
  withdrawalWhitelistResponseSchema,
} from "@/lib/schemas"
import type { WithdrawalRequest } from "@/lib/withdrawalSchemas"
import { withdrawalResponseSchema } from "@/lib/withdrawalSchemas"

const apiBaseUrl = process.env["NEXT_PUBLIC_API_BASE_URL"] ?? "http://localhost:8000/api/v1"
const wsBaseUrl = process.env["NEXT_PUBLIC_WS_BASE_URL"] ?? "ws://localhost:8000"
const apiRootUrl = apiBaseUrl.replace(/\/api\/v1\/?$/, "")

const api = ky.create({
  prefixUrl: apiBaseUrl,
  timeout: 5000,
  retry: {
    limit: 1,
    methods: ["get"],
  },
})
const apiRoot = ky.create({
  prefixUrl: apiRootUrl,
  timeout: 5000,
  retry: {
    limit: 1,
    methods: ["get"],
  },
})

class EmptyApiItemsError extends Error {
  readonly resource: string

  constructor(resource: string) {
    super(`${resource} response did not include an item`)
    this.name = "EmptyApiItemsError"
    this.resource = resource
  }
}

export type MarketQuery = {
  readonly symbol: string
  readonly tradeAmount: string
  readonly includeStale: boolean
}

export type AlertRuleInput = {
  readonly name: string
  readonly symbol: string
  readonly min_profit_pct: string
  readonly min_duration_seconds: number
  readonly cooldown_seconds: number
  readonly improvement_threshold_pct: string
  readonly telegram_enabled: boolean
  readonly enabled: boolean
}

export type AlertRulePatch = Omit<AlertRuleInput, "symbol">

export type InventoryStrategyPatch = Omit<InventorySettings, "mode">

export type WithdrawalPrepareInput = {
  readonly source_exchange: string
  readonly destination_exchange: string
  readonly asset: string
  readonly network: string
  readonly amount: string
  readonly whitelist_id: string
  readonly opportunity_id?: string
}

export type FundingStrategyPatch = FundingSettings

export async function fetchExchanges(): Promise<readonly ExchangeInfo[]> {
  const responseBody: unknown = await api.get("exchanges").json()
  return exchangesResponseSchema.parse(responseBody).data.items
}

export async function fetchLatestMarket(query: MarketQuery): Promise<MarketSnapshot> {
  const responseBody: unknown = await api
    .get("markets/latest", {
      searchParams: {
        symbol: query.symbol,
        trade_amount: query.tradeAmount,
        include_stale: String(query.includeStale),
      },
    })
    .json()
  return marketLatestResponseSchema.parse(responseBody).data
}

export async function fetchOpportunities(query: MarketQuery): Promise<readonly Opportunity[]> {
  const responseBody: unknown = await api
    .get("opportunities", {
      searchParams: {
        symbol: query.symbol,
        trade_amount: query.tradeAmount,
      },
    })
    .json()
  return opportunitiesResponseSchema.parse(responseBody).data.items
}

export async function fetchSettings(): Promise<RuntimeSettings> {
  const responseBody: unknown = await api.get("settings").json()
  return settingsResponseSchema.parse(responseBody).data
}

export async function fetchAlertRules(): Promise<readonly AlertRule[]> {
  const responseBody: unknown = await api.get("alert-rules").json()
  return alertRulesResponseSchema.parse(responseBody).data.items
}

export async function createAlertRule(payload: AlertRuleInput): Promise<AlertRule> {
  const responseBody: unknown = await api.post("alert-rules", { json: payload }).json()
  return firstItem(alertRulesResponseSchema.parse(responseBody).data.items, "alert rule")
}

export async function patchAlertRule(ruleId: string, payload: AlertRulePatch): Promise<AlertRule> {
  const responseBody: unknown = await api.patch(`alert-rules/${ruleId}`, { json: payload }).json()
  return firstItem(alertRulesResponseSchema.parse(responseBody).data.items, "alert rule")
}

export async function testAlertRule(ruleId: string): Promise<AlertHistory> {
  const responseBody: unknown = await api
    .post(`alert-rules/${ruleId}/test`, {
      headers: { "Idempotency-Key": `alert-ui-${Date.now()}` },
    })
    .json()
  return firstItem(alertHistoryResponseSchema.parse(responseBody).data.items, "alert history")
}

export async function fetchFunding(symbol: string): Promise<readonly FundingRate[]> {
  const responseBody: unknown = await api
    .get("funding", {
      searchParams: { symbol },
    })
    .json()
  return fundingResponseSchema.parse(responseBody).data.items
}

export async function fetchFundingSettings(symbol: string): Promise<FundingSettings> {
  const responseBody: unknown = await api
    .get("funding", {
      searchParams: { symbol },
    })
    .json()
  return fundingResponseSchema.parse(responseBody).data.settings
}

export async function patchFundingStrategy(
  payload: FundingStrategyPatch,
): Promise<FundingSettings> {
  const responseBody: unknown = await api.patch("strategy/funding", { json: payload }).json()
  return fundingResponseSchema.parse(responseBody).data.settings
}

export async function fetchInventory(): Promise<InventorySnapshot> {
  const responseBody: unknown = await api.get("inventory").json()
  return inventoryResponseSchema.parse(responseBody).data
}

export async function fetchInventoryStrategy(): Promise<InventorySettings> {
  const responseBody: unknown = await api.get("strategy/inventory").json()
  return inventoryStrategyResponseSchema.parse(responseBody).data
}

export async function patchInventoryStrategy(
  payload: InventoryStrategyPatch,
): Promise<InventorySettings> {
  const responseBody: unknown = await api.patch("strategy/inventory", { json: payload }).json()
  return inventoryStrategyResponseSchema.parse(responseBody).data
}

export async function setInventoryMode(
  mode: InventorySettings["mode"],
): Promise<InventorySettings> {
  const responseBody: unknown = await api.post("strategy/inventory/mode", { json: { mode } }).json()
  return inventoryStrategyResponseSchema.parse(responseBody).data
}

export async function fetchExecutions(): Promise<readonly InventoryExecution[]> {
  const responseBody: unknown = await api.get("executions").json()
  return executionsResponseSchema.parse(responseBody).data.items
}

export async function fetchWithdrawalWhitelist(): Promise<readonly WithdrawalWhitelistEntry[]> {
  const responseBody: unknown = await api.get("withdrawals/whitelist").json()
  return withdrawalWhitelistResponseSchema.parse(responseBody).data.items
}

export async function prepareWithdrawal(
  payload: WithdrawalPrepareInput,
): Promise<WithdrawalRequest> {
  const responseBody: unknown = await api
    .post("withdrawals/prepare", {
      headers: { "Idempotency-Key": `withdrawal-ui-prepare-${Date.now()}` },
      json: payload,
    })
    .json()
  return withdrawalResponseSchema.parse(responseBody).data
}

export async function approveWithdrawal(
  withdrawalId: string,
  approvalToken: string,
): Promise<WithdrawalRequest> {
  const responseBody: unknown = await api
    .post(`withdrawals/${withdrawalId}/approve`, {
      headers: { "Idempotency-Key": `withdrawal-ui-approve-${Date.now()}` },
      json: { approval_token: approvalToken },
    })
    .json()
  return withdrawalResponseSchema.parse(responseBody).data
}

export async function fetchAuditLogs(): Promise<readonly AuditLog[]> {
  const responseBody: unknown = await api.get("audit-logs").json()
  return auditLogsResponseSchema.parse(responseBody).data.items
}

export async function fetchMetrics(): Promise<string> {
  return apiRoot.get("metrics").text()
}

export async function fetchOpportunityHistory(query: {
  readonly symbol: string
  readonly hours: number
}): Promise<readonly OpportunityHistoryPoint[]> {
  const responseBody: unknown = await api
    .get("opportunities/history", {
      searchParams: { symbol: query.symbol, hours: String(query.hours) },
    })
    .json()
  return opportunityHistoryResponseSchema.parse(responseBody).data.items
}

export async function fetchPremiumHistory(query: {
  readonly symbol: string
  readonly hours: number
}): Promise<PremiumHistory> {
  const responseBody: unknown = await api
    .get("markets/premium-history", {
      searchParams: { symbol: query.symbol, hours: String(query.hours) },
    })
    .json()
  return premiumHistoryResponseSchema.parse(responseBody).data
}

export function marketsWebSocketUrl(): string {
  return `${wsBaseUrl}/ws/markets`
}

export function parseMarketEvent(raw: string): MarketEvent {
  const parsed: unknown = JSON.parse(raw)
  return marketEventSchema.parse(parsed)
}

function firstItem<TItem>(items: readonly TItem[], resource: string): TItem {
  const item = items[0]
  if (item === undefined) {
    throw new EmptyApiItemsError(resource)
  }
  return item
}
