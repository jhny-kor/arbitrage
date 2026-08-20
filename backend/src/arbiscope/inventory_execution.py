from decimal import Decimal
from uuid import uuid4

from arbiscope.inventory import InventorySettings
from arbiscope.inventory_execution_models import (
    ExecutionOrder,
    ExecutionOrderStatus,
    ExecutionStatus,
    InventoryExecution,
    InventorySubmission,
    PaperExecutionInput,
    PaperExecutionRequest,
)
from arbiscope.inventory_execution_precheck import (
    execution_notional,
    has_required_balances,
    is_stale_signal,
    scaled_fees,
)

DECIMAL_SCALE = Decimal("0.000000000000000001")
ZERO = Decimal(0)

__all__ = [
    "ExecutionOrder",
    "ExecutionOrderStatus",
    "ExecutionStatus",
    "InventoryExecution",
    "InventorySubmission",
    "PaperExecutionInput",
    "PaperExecutionRequest",
    "build_paper_execution",
]


def build_paper_execution(payload: PaperExecutionInput) -> InventoryExecution:
    if payload.runtime_settings.emergency_stop:
        return _empty_execution(
            payload=payload,
            status=ExecutionStatus.ABORTED,
            reason="EMERGENCY_STOP_ACTIVE",
        )
    if is_stale_signal(
        submitted_at=payload.submitted_at,
        opportunity=payload.opportunity,
        runtime_settings=payload.runtime_settings,
    ):
        return _empty_execution(
            payload=payload,
            status=ExecutionStatus.REJECTED,
            reason="STALE_SIGNAL",
        )
    if not payload.opportunity.valid:
        return _empty_execution(
            payload=payload,
            status=ExecutionStatus.REJECTED,
            reason=payload.opportunity.invalid_reason or "INVALID_SIGNAL",
        )
    notional = execution_notional(
        opportunity=payload.opportunity,
        inventory_settings=payload.inventory_settings,
    )
    quantity = _q(notional / payload.opportunity.buy_vwap)
    buy_fee, sell_fee = scaled_fees(opportunity=payload.opportunity, notional=notional)
    if not has_required_balances(
        balances=payload.balances,
        opportunity=payload.opportunity,
        quantity=quantity,
        buy_notional=_q(quantity * payload.opportunity.buy_vwap),
        buy_fee=buy_fee,
    ):
        return _empty_execution(
            payload=payload,
            status=ExecutionStatus.REJECTED,
            reason="INSUFFICIENT_BALANCE",
        )
    return _settled_execution(
        payload=payload,
        quantity=quantity,
        buy_fee=buy_fee,
        sell_fee=sell_fee,
    )


def _settled_execution(
    payload: PaperExecutionInput,
    *,
    quantity: Decimal,
    buy_fee: Decimal,
    sell_fee: Decimal,
) -> InventoryExecution:
    buy_filled_qty = _q(quantity * payload.fill.buy_fill_ratio)
    sell_filled_qty = _q(quantity * payload.fill.sell_fill_ratio)
    matched_qty = min(buy_filled_qty, sell_filled_qty)
    buy_notional = _q(buy_filled_qty * payload.opportunity.buy_vwap)
    sell_notional = _q(sell_filled_qty * payload.opportunity.sell_vwap)
    actual_buy_fee = _q(buy_fee * payload.fill.buy_fill_ratio)
    actual_sell_fee = _q(sell_fee * payload.fill.sell_fill_ratio)
    fees = _q(actual_buy_fee + actual_sell_fee)
    leg_imbalance_qty = _q(abs(buy_filled_qty - sell_filled_qty))
    leg_imbalance_notional = _leg_imbalance_notional(
        payload=payload,
        buy_filled_qty=buy_filled_qty,
        sell_filled_qty=sell_filled_qty,
    )
    status, abort_reason = _settlement_status(
        payload=payload,
        leg_imbalance_notional=leg_imbalance_notional,
    )
    return InventoryExecution(
        id=uuid4(),
        opportunity_id=payload.opportunity.id,
        status=status,
        mode=payload.mode,
        symbol=payload.opportunity.symbol,
        buy_exchange=payload.opportunity.buy_exchange,
        sell_exchange=payload.opportunity.sell_exchange,
        requested_qty=quantity,
        buy_filled_qty=buy_filled_qty,
        sell_filled_qty=sell_filled_qty,
        matched_qty=matched_qty,
        buy_order=ExecutionOrder(
            exchange=payload.opportunity.buy_exchange,
            side="BUY",
            quantity=buy_filled_qty,
            price=payload.opportunity.buy_vwap,
            notional=buy_notional,
            fee=actual_buy_fee,
            status=_order_status(fill_ratio=payload.fill.buy_fill_ratio),
        ),
        sell_order=ExecutionOrder(
            exchange=payload.opportunity.sell_exchange,
            side="SELL",
            quantity=sell_filled_qty,
            price=payload.opportunity.sell_vwap,
            notional=sell_notional,
            fee=actual_sell_fee,
            status=_order_status(fill_ratio=payload.fill.sell_fill_ratio),
        ),
        fees=fees,
        realized_pnl=_realized_pnl(
            payload=payload,
            matched_qty=matched_qty,
            fees=fees,
        ),
        leg_imbalance_qty=leg_imbalance_qty,
        leg_imbalance_notional=leg_imbalance_notional,
        abort_reason=abort_reason,
        trading_enabled=payload.runtime_settings.trading_enabled,
        emergency_stop=payload.runtime_settings.emergency_stop,
        live_order_count=0,
        created_at=payload.submitted_at,
    )


def _empty_execution(
    *,
    payload: PaperExecutionInput,
    status: ExecutionStatus,
    reason: str,
) -> InventoryExecution:
    order_status = _empty_order_status(status)
    return InventoryExecution(
        id=uuid4(),
        opportunity_id=payload.opportunity.id,
        status=status,
        mode=payload.mode,
        symbol=payload.opportunity.symbol,
        buy_exchange=payload.opportunity.buy_exchange,
        sell_exchange=payload.opportunity.sell_exchange,
        requested_qty=ZERO,
        buy_filled_qty=ZERO,
        sell_filled_qty=ZERO,
        matched_qty=ZERO,
        buy_order=ExecutionOrder(
            exchange=payload.opportunity.buy_exchange,
            side="BUY",
            quantity=ZERO,
            price=payload.opportunity.buy_vwap,
            notional=ZERO,
            fee=ZERO,
            status=order_status,
        ),
        sell_order=ExecutionOrder(
            exchange=payload.opportunity.sell_exchange,
            side="SELL",
            quantity=ZERO,
            price=payload.opportunity.sell_vwap,
            notional=ZERO,
            fee=ZERO,
            status=order_status,
        ),
        fees=ZERO,
        realized_pnl=ZERO,
        leg_imbalance_qty=ZERO,
        leg_imbalance_notional=ZERO,
        abort_reason=reason,
        trading_enabled=payload.runtime_settings.trading_enabled,
        emergency_stop=payload.runtime_settings.emergency_stop,
        live_order_count=0,
        created_at=payload.submitted_at,
    )


def _empty_order_status(status: ExecutionStatus) -> ExecutionOrderStatus:
    match status:
        case ExecutionStatus.ABORTED:
            return ExecutionOrderStatus.ABORTED
        case ExecutionStatus.REJECTED:
            return ExecutionOrderStatus.REJECTED
        case (
            ExecutionStatus.SETTLED
            | ExecutionStatus.PARTIALLY_FILLED
            | ExecutionStatus.LEG_IMBALANCED
        ):
            return ExecutionOrderStatus.FILLED


def _settlement_status(
    *,
    payload: PaperExecutionInput,
    leg_imbalance_notional: Decimal,
) -> tuple[ExecutionStatus, str | None]:
    if leg_imbalance_notional == ZERO:
        return ExecutionStatus.SETTLED, None
    if leg_imbalance_notional > _leg_risk_limit(payload.inventory_settings):
        return ExecutionStatus.LEG_IMBALANCED, "LEG_RISK_LIMIT_EXCEEDED"
    return ExecutionStatus.PARTIALLY_FILLED, None


def _leg_risk_limit(settings: InventorySettings) -> Decimal:
    pct_limit = settings.max_order_amount * settings.leg_risk_limit_pct / Decimal(100)
    return max(pct_limit, settings.leg_risk_abs)


def _leg_imbalance_notional(
    *,
    payload: PaperExecutionInput,
    buy_filled_qty: Decimal,
    sell_filled_qty: Decimal,
) -> Decimal:
    if buy_filled_qty > sell_filled_qty:
        return _q((buy_filled_qty - sell_filled_qty) * payload.opportunity.buy_vwap)
    return _q((sell_filled_qty - buy_filled_qty) * payload.opportunity.sell_vwap)


def _realized_pnl(
    *,
    payload: PaperExecutionInput,
    matched_qty: Decimal,
    fees: Decimal,
) -> Decimal:
    matched_buy = matched_qty * payload.opportunity.buy_vwap
    matched_sell = matched_qty * payload.opportunity.sell_vwap
    return _q(matched_sell - matched_buy - fees)


def _order_status(*, fill_ratio: Decimal) -> ExecutionOrderStatus:
    if fill_ratio == Decimal(1):
        return ExecutionOrderStatus.FILLED
    return ExecutionOrderStatus.PARTIALLY_FILLED


def _q(value: Decimal) -> Decimal:
    return value.quantize(DECIMAL_SCALE)
