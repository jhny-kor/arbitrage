from datetime import datetime

from pydantic import Field

from arbiscope.alerts import AlertHistory
from arbiscope.audit import AuditLog
from arbiscope.funding import FundingPayload
from arbiscope.inventory import InventorySettings, InventorySnapshot
from arbiscope.inventory_execution import InventoryExecution
from arbiscope.models import (
    AlertRule,
    ApiModel,
    ArbitrageOpportunity,
    ExchangeInfo,
    MarketSnapshot,
    OpportunityHistoryPoint,
    PremiumCoverage,
    PremiumHistoryPoint,
    RuntimeSettings,
)
from arbiscope.withdrawals import WithdrawalRequest, WithdrawalWhitelistEntry


class ResponseMeta(ApiModel):
    request_id: str
    timestamp: datetime


class ApiResponse[PayloadT: ApiModel](ApiModel):
    data: PayloadT
    meta: ResponseMeta


class ErrorPayload(ApiModel):
    code: str
    message: str
    details: dict[str, str] = Field(default_factory=dict)


class ErrorResponse(ApiModel):
    error: ErrorPayload
    meta: ResponseMeta


class HealthPayload(ApiModel):
    status: str
    database: str
    redis: str
    active_collectors: int
    degraded_collectors: int
    stale_market_count: int
    # Seconds since the last collection cycle landed. The venue counters above cannot fall when
    # the collector task dies, so this is the field that reveals a stalled pipeline.
    collection_age_seconds: float = 0.0


class ExchangesPayload(ApiModel):
    items: list[ExchangeInfo]


class OpportunityHistoryPayload(ApiModel):
    symbol: str
    items: list[OpportunityHistoryPoint]


class PremiumHistoryPayload(ApiModel):
    symbol: str
    items: list[PremiumHistoryPoint]
    coverage: PremiumCoverage


class OpportunitiesPayload(ApiModel):
    items: list[ArbitrageOpportunity]


class AlertRulesPayload(ApiModel):
    items: list[AlertRule]


class AlertHistoryPayload(ApiModel):
    items: list[AlertHistory]


class SettingsPayload(RuntimeSettings):
    pass


class AuditLogsPayload(ApiModel):
    items: list[AuditLog]


class WithdrawalWhitelistPayload(ApiModel):
    items: list[WithdrawalWhitelistEntry]


class ExecutionsPayload(ApiModel):
    items: list[InventoryExecution]


HealthResponse = ApiResponse[HealthPayload]
ExchangesResponse = ApiResponse[ExchangesPayload]
MarketLatestResponse = ApiResponse[MarketSnapshot]
OpportunitiesResponse = ApiResponse[OpportunitiesPayload]
OpportunityHistoryResponse = ApiResponse[OpportunityHistoryPayload]
PremiumHistoryResponse = ApiResponse[PremiumHistoryPayload]
AlertRulesResponse = ApiResponse[AlertRulesPayload]
AlertHistoryResponse = ApiResponse[AlertHistoryPayload]
SettingsResponse = ApiResponse[SettingsPayload]
FundingResponse = ApiResponse[FundingPayload]
InventoryResponse = ApiResponse[InventorySnapshot]
InventoryStrategyResponse = ApiResponse[InventorySettings]
ExecutionResponse = ApiResponse[InventoryExecution]
ExecutionsResponse = ApiResponse[ExecutionsPayload]
AuditLogsResponse = ApiResponse[AuditLogsPayload]
WithdrawalResponse = ApiResponse[WithdrawalRequest]
WithdrawalWhitelistResponse = ApiResponse[WithdrawalWhitelistPayload]


class SubscribeMessage(ApiModel):
    action: str
    symbols: list[str] = Field(default_factory=lambda: ["BTC/USDT"])
    exchanges: list[str] = Field(default_factory=list)


class MarketEventPayload(ApiModel):
    exchange: str
    symbol: str
    bid: str
    ask: str
    latency_ms: int
    status: str


class MarketEvent(ApiModel):
    type: str
    sequence: int
    data: MarketEventPayload
    timestamp: datetime


class OpportunityEventPayload(ApiModel):
    symbol: str
    buy_exchange: str
    sell_exchange: str
    estimated_profit_pct: str
    valid: bool


class OpportunityEvent(ApiModel):
    type: str
    sequence: int
    data: OpportunityEventPayload
    timestamp: datetime
