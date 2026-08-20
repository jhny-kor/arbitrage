from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import Field

from arbiscope.inventory import InventoryBalance, InventoryMode, InventorySettings
from arbiscope.models import ApiModel, ArbitrageOpportunity, RuntimeSettings


class ExecutionStatus(StrEnum):
    SETTLED = "SETTLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    LEG_IMBALANCED = "LEG_IMBALANCED"
    ABORTED = "ABORTED"
    REJECTED = "REJECTED"


class ExecutionOrderStatus(StrEnum):
    FILLED = "FILLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    ABORTED = "ABORTED"
    REJECTED = "REJECTED"


class ExecutionOrder(ApiModel):
    exchange: str
    side: str
    quantity: Decimal
    price: Decimal
    notional: Decimal
    fee: Decimal
    status: ExecutionOrderStatus
    txless: bool = True


class InventoryExecution(ApiModel):
    id: UUID
    opportunity_id: UUID
    status: ExecutionStatus
    mode: InventoryMode
    symbol: str
    buy_exchange: str
    sell_exchange: str
    requested_qty: Decimal
    buy_filled_qty: Decimal
    sell_filled_qty: Decimal
    matched_qty: Decimal
    buy_order: ExecutionOrder
    sell_order: ExecutionOrder
    fees: Decimal
    realized_pnl: Decimal
    leg_imbalance_qty: Decimal
    leg_imbalance_notional: Decimal
    abort_reason: str | None
    trading_enabled: bool
    emergency_stop: bool
    live_order_count: int
    created_at: datetime


class InventorySubmission(ApiModel):
    execution: InventoryExecution
    created: bool


class PaperExecutionRequest(ApiModel):
    buy_fill_ratio: Decimal = Field(default=Decimal(1), ge=Decimal(0), le=Decimal(1))
    sell_fill_ratio: Decimal = Field(default=Decimal(1), ge=Decimal(0), le=Decimal(1))


@dataclass(frozen=True, slots=True)
class PaperExecutionInput:
    opportunity: ArbitrageOpportunity
    runtime_settings: RuntimeSettings
    inventory_settings: InventorySettings
    balances: list[InventoryBalance]
    mode: InventoryMode
    submitted_at: datetime
    fill: PaperExecutionRequest
