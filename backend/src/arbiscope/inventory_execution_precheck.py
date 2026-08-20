from datetime import datetime
from decimal import Decimal

from arbiscope.inventory import InventoryBalance, InventorySettings
from arbiscope.models import ArbitrageOpportunity, RuntimeSettings

DECIMAL_SCALE = Decimal("0.000000000000000001")
ZERO = Decimal(0)


def execution_notional(
    *,
    opportunity: ArbitrageOpportunity,
    inventory_settings: InventorySettings,
) -> Decimal:
    return min(opportunity.trade_amount, inventory_settings.max_order_amount)


def is_stale_signal(
    *,
    submitted_at: datetime,
    opportunity: ArbitrageOpportunity,
    runtime_settings: RuntimeSettings,
) -> bool:
    age_seconds = Decimal(str((submitted_at - opportunity.detected_at).total_seconds()))
    return age_seconds * Decimal(1000) > Decimal(runtime_settings.market_stale_ms)


def scaled_fees(
    *,
    opportunity: ArbitrageOpportunity,
    notional: Decimal,
) -> tuple[Decimal, Decimal]:
    ratio = notional / opportunity.trade_amount
    return (
        q(opportunity.costs.buy_fee * ratio),
        q(opportunity.costs.sell_fee * ratio),
    )


def has_required_balances(
    *,
    balances: list[InventoryBalance],
    opportunity: ArbitrageOpportunity,
    quantity: Decimal,
    buy_notional: Decimal,
    buy_fee: Decimal,
) -> bool:
    base_asset, quote_asset = opportunity.symbol.split("/", maxsplit=1)
    return (
        _available(
            balances=balances,
            exchange=opportunity.buy_exchange,
            asset=quote_asset,
        )
        >= buy_notional + buy_fee
        and _available(
            balances=balances,
            exchange=opportunity.sell_exchange,
            asset=base_asset,
        )
        >= quantity
    )


def q(value: Decimal) -> Decimal:
    return value.quantize(DECIMAL_SCALE)


def _available(
    *,
    balances: list[InventoryBalance],
    exchange: str,
    asset: str,
) -> Decimal:
    return next(
        (
            balance.available
            for balance in balances
            if balance.exchange == exchange and balance.asset == asset
        ),
        ZERO,
    )
