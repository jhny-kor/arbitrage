from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(frozen=True)


class ExchangeStatus(StrEnum):
    HEALTHY = "HEALTHY"
    STALE = "STALE"
    DEGRADED = "DEGRADED"
    RATE_LIMITED = "RATE_LIMITED"
    MAINTENANCE = "MAINTENANCE"
    DISCONNECTED = "DISCONNECTED"
    DISABLED = "DISABLED"


class ExchangeInfo(ApiModel):
    code: str
    name: str
    enabled: bool
    market_data_enabled: bool
    trading_enabled: bool
    withdrawal_enabled: bool
    status: ExchangeStatus
    latency_ms: int | None
    last_error: str | None


class ExchangePatchInput(ApiModel):
    enabled: bool | None = None
    market_data_enabled: bool | None = None


class FxRate(ApiModel):
    pair: str
    rate: Decimal
    source: str
    as_of: datetime
    # Best bid/ask of the FX market itself; drives the conversion cost in CostBreakdown.fx.
    bid: Decimal = Decimal(0)
    ask: Decimal = Decimal(0)


class MarketQuote(ApiModel):
    exchange: str
    symbol: str
    bid: Decimal
    bid_qty: Decimal
    ask: Decimal
    ask_qty: Decimal
    last: Decimal
    volume_24h: Decimal
    source_timestamp: datetime
    received_timestamp: datetime
    latency_ms: int
    status: ExchangeStatus
    is_lowest_ask: bool = False
    is_highest_bid: bool = False
    # Set only when bid/ask above were converted into USDT; keeps the native market visible.
    native_symbol: str | None = None
    native_bid: Decimal | None = None
    native_ask: Decimal | None = None

    @classmethod
    def seed(
        cls,
        exchange: str,
        symbol: str,
        bid: str,
        ask: str,
        at: datetime,
    ) -> "MarketQuote":
        bid_price = Decimal(bid)
        ask_price = Decimal(ask)
        return cls(
            exchange=exchange,
            symbol=symbol,
            bid=bid_price,
            bid_qty=Decimal("0.75"),
            ask=ask_price,
            ask_qty=Decimal("0.75"),
            last=(bid_price + ask_price) / Decimal(2),
            volume_24h=Decimal("12345.67"),
            source_timestamp=at,
            received_timestamp=at + timedelta(milliseconds=110),
            latency_ms=110,
            status=ExchangeStatus.HEALTHY,
        )


class MarketSnapshot(ApiModel):
    symbol: str
    trade_amount: Decimal
    lowest_ask_exchange: str | None
    highest_bid_exchange: str | None
    fx_rate: FxRate | None
    items: list[MarketQuote]


class OrderBookLevel(ApiModel):
    price: Decimal
    quantity: Decimal


class OrderBook(ApiModel):
    exchange: str
    symbol: str
    bids: list[OrderBookLevel]
    asks: list[OrderBookLevel]
    source_timestamp: datetime
    received_timestamp: datetime
    sequence_id: int = 1

    @classmethod
    def sample(
        cls,
        exchange: str,
        symbol: str,
        bid: str,
        ask: str,
        at: datetime,
    ) -> "OrderBook":
        return cls(
            exchange=exchange,
            symbol=symbol,
            bids=[
                OrderBookLevel(price=Decimal(bid), quantity=Decimal(25)),
                OrderBookLevel(price=Decimal(bid) - Decimal(5), quantity=Decimal(25)),
            ],
            asks=[
                OrderBookLevel(price=Decimal(ask), quantity=Decimal(25)),
                OrderBookLevel(price=Decimal(ask) + Decimal(5), quantity=Decimal(25)),
            ],
            source_timestamp=at,
            received_timestamp=at + timedelta(milliseconds=120),
        )


class FeeProfile(ApiModel):
    taker_fee: Decimal
    estimated: bool


class CostBreakdown(ApiModel):
    buy_fee: Decimal
    sell_fee: Decimal
    slippage: Decimal
    withdrawal: Decimal
    fx: Decimal
    safety_margin: Decimal


class ArbitrageOpportunity(ApiModel):
    id: UUID
    symbol: str
    trade_amount: Decimal
    buy_exchange: str
    sell_exchange: str
    strategy_type: str
    buy_vwap: Decimal
    sell_vwap: Decimal
    gross_spread_pct: Decimal
    costs: CostBreakdown
    estimated_profit: Decimal
    estimated_profit_pct: Decimal
    common_networks: list[str]
    fx_rate: FxRate | None
    valid: bool
    invalid_reason: str | None
    estimated_fields: list[str]
    detected_at: datetime
    calculation_version: str = "v1"


class OpportunityHistoryPoint(ApiModel):
    """One recorded valid opportunity, for charting the premium over time."""

    symbol: str
    buy_exchange: str
    sell_exchange: str
    gross_spread_pct: Decimal
    estimated_profit: Decimal
    estimated_profit_pct: Decimal
    detected_at: datetime


class CollectionGap(ApiModel):
    """A stretch where nothing was collected."""

    started_at: datetime
    ended_at: datetime
    minutes: int


class PremiumCoverage(ApiModel):
    """How much of the requested window actually has data.

    Reported alongside every premium series because a gap and a quiet market produce the same
    shape once the missing minutes are dropped — averages computed over a partially observed
    window are misleading without it.
    """

    window_minutes: int
    observed_minutes: int
    coverage_pct: Decimal
    gaps: list[CollectionGap]


class PremiumHistoryPoint(ApiModel):
    """One minute of market-wide premium, reconstructed from stored snapshots.

    Distinct from `OpportunityHistoryPoint`, which only exists when a trade actually cleared its
    costs. The premium is what the market offered whether or not it was actionable, so this is
    the series that stays populated — and the one that shows a spike building before it pays.
    """

    bucket: datetime
    premium_pct: Decimal
    buy_exchange: str
    sell_exchange: str


class VwapResult(ApiModel):
    quantity: Decimal
    vwap: Decimal
    notional: Decimal
    invalid_reason: str | None = None


class AlertRule(ApiModel):
    id: UUID
    name: str
    symbol: str
    min_profit_pct: Decimal
    min_duration_seconds: int
    cooldown_seconds: int
    improvement_threshold_pct: Decimal
    telegram_enabled: bool
    enabled: bool


class AlertRuleInput(ApiModel):
    name: str
    symbol: str
    min_profit_pct: Decimal
    min_duration_seconds: int = Field(default=10, ge=1)
    cooldown_seconds: int = Field(default=300, ge=1)
    improvement_threshold_pct: Decimal = Decimal("0.20")
    telegram_enabled: bool = False
    enabled: bool = True


class AlertRulePatchInput(ApiModel):
    name: str | None = None
    min_profit_pct: Decimal | None = None
    min_duration_seconds: int | None = Field(default=None, ge=1)
    cooldown_seconds: int | None = Field(default=None, ge=1)
    improvement_threshold_pct: Decimal | None = None
    telegram_enabled: bool | None = None
    enabled: bool | None = None


class RuntimeSettings(ApiModel):
    market_stale_ms: int
    default_trade_amount: Decimal
    min_profit_pct: Decimal
    safety_margin_pct: Decimal
    telegram_enabled: bool
    trading_enabled: bool
    withdrawal_enabled: bool
    emergency_stop: bool


class RuntimeSettingsPatchInput(ApiModel):
    market_stale_ms: int | None = Field(default=None, ge=1000)
    default_trade_amount: Decimal | None = Field(default=None, gt=Decimal(0))
    min_profit_pct: Decimal | None = None
    safety_margin_pct: Decimal | None = None
    telegram_enabled: bool | None = None
    trading_enabled: bool | None = None
    withdrawal_enabled: bool | None = None
    emergency_stop: bool | None = None


def utc_now() -> datetime:
    return datetime.now(UTC)
