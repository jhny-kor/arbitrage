from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field

from arbiscope.models import (
    ApiModel,
    ArbitrageOpportunity,
    CostBreakdown,
    FeeProfile,
)

ONE_HUNDRED = Decimal(100)
SECONDS_PER_DAY = Decimal(86400)
DAYS_PER_YEAR = Decimal(365)
ZERO = Decimal(0)


class FundingStatus(StrEnum):
    HEALTHY = "HEALTHY"
    STALE = "STALE"
    DISABLED = "DISABLED"


class FundingRate(ApiModel):
    exchange: str
    symbol: str
    strategy_type: str = "FUNDING"
    funding_rate: Decimal
    interval_seconds: int
    next_funding_at: datetime
    mark_price: Decimal
    index_price: Decimal
    basis_pct: Decimal
    annualized_rate_pct: Decimal
    collected_at: datetime
    status: FundingStatus


class FundingSettings(ApiModel):
    enabled: bool = False
    max_leverage: Decimal = Field(default=Decimal(3), gt=Decimal(0), le=Decimal(5))
    reserve_margin_pct: Decimal = Field(default=Decimal(30), ge=Decimal(30))
    delta_threshold_pct: Decimal = Field(default=Decimal(5), ge=Decimal(0))


class FundingSettingsPatchInput(ApiModel):
    enabled: bool | None = None
    max_leverage: Decimal | None = Field(default=None, gt=Decimal(0), le=Decimal(5))
    reserve_margin_pct: Decimal | None = Field(default=None, ge=Decimal(30))
    delta_threshold_pct: Decimal | None = Field(default=None, ge=Decimal(0))


class FundingPayload(ApiModel):
    items: list[FundingRate]
    settings: FundingSettings


def enrich_funding_rate(
    *,
    exchange: str,
    symbol: str,
    funding_rate: Decimal,
    interval_seconds: int,
    next_funding_at: datetime,
    mark_price: Decimal,
    index_price: Decimal,
    collected_at: datetime,
) -> FundingRate:
    basis_pct = ((mark_price - index_price) / index_price) * ONE_HUNDRED
    annualized = funding_rate * (SECONDS_PER_DAY / Decimal(interval_seconds)) * DAYS_PER_YEAR
    return FundingRate(
        exchange=exchange,
        symbol=symbol,
        funding_rate=funding_rate,
        interval_seconds=interval_seconds,
        next_funding_at=next_funding_at,
        mark_price=mark_price,
        index_price=index_price,
        basis_pct=basis_pct,
        annualized_rate_pct=annualized * ONE_HUNDRED,
        collected_at=collected_at,
        status=FundingStatus.HEALTHY,
    )


def build_funding_opportunities(
    *,
    symbol: str,
    trade_amount: Decimal,
    rates: Sequence[FundingRate],
    fee_profiles: Mapping[str, FeeProfile],
    safety_margin_pct: Decimal,
    detected_at: datetime,
) -> list[ArbitrageOpportunity]:
    opportunities = [
        _funding_opportunity(
            rate=rate,
            trade_amount=trade_amount,
            fee_profile=fee_profiles[rate.exchange],
            safety_margin_pct=safety_margin_pct,
            detected_at=detected_at,
        )
        for rate in rates
        if rate.symbol == symbol and rate.exchange in fee_profiles
    ]
    return sorted(
        opportunities,
        key=lambda item: (item.valid, item.estimated_profit_pct, item.estimated_profit),
        reverse=True,
    )


def patched_funding_settings(
    *,
    current: FundingSettings,
    payload: FundingSettingsPatchInput,
) -> FundingSettings:
    return current.model_copy(update=payload.model_dump(exclude_none=True))


def _funding_opportunity(
    *,
    rate: FundingRate,
    trade_amount: Decimal,
    fee_profile: FeeProfile,
    safety_margin_pct: Decimal,
    detected_at: datetime,
) -> ArbitrageOpportunity:
    expected_funding = trade_amount * rate.funding_rate
    fee = trade_amount * fee_profile.taker_fee
    safety_margin = trade_amount * safety_margin_pct / ONE_HUNDRED
    costs = CostBreakdown(
        buy_fee=fee,
        sell_fee=fee,
        slippage=trade_amount * Decimal("0.025") / ONE_HUNDRED,
        withdrawal=ZERO,
        fx=ZERO,
        safety_margin=safety_margin,
    )
    total_cost = costs.buy_fee + costs.sell_fee + costs.slippage + costs.safety_margin
    estimated_profit = expected_funding - total_cost
    estimated_profit_pct = (estimated_profit / trade_amount) * ONE_HUNDRED
    invalid_reason = "NEGATIVE_EXPECTED" if estimated_profit <= ZERO else None
    return ArbitrageOpportunity(
        id=uuid5(
            NAMESPACE_URL,
            f"funding:{rate.symbol}:{rate.exchange}:{trade_amount}:{detected_at.isoformat()}",
        ),
        symbol=rate.symbol,
        trade_amount=trade_amount,
        buy_exchange=rate.exchange,
        sell_exchange=f"{rate.exchange}_perp",
        strategy_type="FUNDING",
        buy_vwap=rate.index_price,
        sell_vwap=rate.mark_price,
        gross_spread_pct=rate.basis_pct,
        costs=costs,
        estimated_profit=estimated_profit,
        estimated_profit_pct=estimated_profit_pct,
        common_networks=["internal"],
        fx_rate=None,
        valid=invalid_reason is None,
        invalid_reason=invalid_reason,
        estimated_fields=["funding_rate", "fees"],
        detected_at=detected_at,
    )
