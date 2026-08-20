from decimal import Decimal

from arbiscope.inventory import InventoryBalance
from arbiscope.inventory_execution_models import ExecutionStatus, InventoryExecution

DECIMAL_SCALE = Decimal("0.000000000000000001")
ZERO = Decimal(0)


def apply_execution_to_balances(
    *,
    balances: list[InventoryBalance],
    execution: InventoryExecution,
) -> list[InventoryBalance]:
    match execution.status:
        case (
            ExecutionStatus.SETTLED
            | ExecutionStatus.PARTIALLY_FILLED
            | ExecutionStatus.LEG_IMBALANCED
        ):
            return [
                _settled_balance(balance=balance, execution=execution) for balance in balances
            ]
        case ExecutionStatus.ABORTED | ExecutionStatus.REJECTED:
            return list(balances)


def _settled_balance(
    *,
    balance: InventoryBalance,
    execution: InventoryExecution,
) -> InventoryBalance:
    base_asset, quote_asset = execution.symbol.split("/", maxsplit=1)
    if balance.exchange == execution.buy_exchange and balance.asset == quote_asset:
        spent = execution.buy_order.notional + execution.buy_order.fee
        return _balance_with_available(balance=balance, available=balance.available - spent)
    if balance.exchange == execution.buy_exchange and balance.asset == base_asset:
        return _balance_with_available(
            balance=balance,
            available=balance.available + execution.buy_order.quantity,
        )
    if balance.exchange == execution.sell_exchange and balance.asset == base_asset:
        return _balance_with_available(
            balance=balance,
            available=balance.available - execution.sell_order.quantity,
        )
    if balance.exchange == execution.sell_exchange and balance.asset == quote_asset:
        received = execution.sell_order.notional - execution.sell_order.fee
        return _balance_with_available(
            balance=balance,
            available=balance.available + received,
        )
    return balance


def _balance_with_available(
    *,
    balance: InventoryBalance,
    available: Decimal,
) -> InventoryBalance:
    actual_ratio = _adjusted_ratio(balance=balance, available=available)
    return balance.model_copy(
        update={
            "available": q(max(available, ZERO)),
            "actual_ratio": actual_ratio,
            "drift_pct": q(actual_ratio - balance.target_ratio),
        },
    )


def _adjusted_ratio(*, balance: InventoryBalance, available: Decimal) -> Decimal:
    if balance.available <= ZERO:
        return ZERO
    return q((max(available, ZERO) / balance.available) * balance.actual_ratio)


def q(value: Decimal) -> Decimal:
    return value.quantize(DECIMAL_SCALE)
