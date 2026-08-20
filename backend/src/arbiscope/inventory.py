from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import Field

from arbiscope.models import ApiModel


class InventoryMode(StrEnum):
    PAPER = "PAPER"
    LIVE = "LIVE"


class RebalanceStatus(StrEnum):
    PROPOSED = "PROPOSED"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    COMPLETED = "COMPLETED"


class InventoryBalance(ApiModel):
    exchange: str
    asset: str
    available: Decimal
    locked: Decimal
    target_ratio: Decimal
    actual_ratio: Decimal
    drift_pct: Decimal
    updated_at: datetime


class RebalanceTask(ApiModel):
    id: UUID
    from_exchange: str
    to_exchange: str
    asset: str
    amount: Decimal
    status: RebalanceStatus
    reason: str
    approval_required: bool = True
    withdrawal_request_id: UUID | None = None


class InventorySettings(ApiModel):
    mode: InventoryMode = InventoryMode.PAPER
    target_base_ratio_pct: Decimal = Field(default=Decimal(50), ge=Decimal(0), le=Decimal(100))
    drift_threshold_pct: Decimal = Field(default=Decimal(10), ge=Decimal(0))
    rebalance_cooldown_seconds: int = Field(default=21600, ge=0)
    rebalance_cost_cap_pct: Decimal = Field(default=Decimal("0.30"), ge=Decimal(0))
    max_rebalance_transfers: int = Field(default=3, ge=1, le=10)
    max_order_amount: Decimal = Field(default=Decimal(1000), gt=Decimal(0))
    min_profit_pct: Decimal = Field(default=Decimal("0.70"), ge=Decimal(0))
    leg_risk_limit_pct: Decimal = Field(default=Decimal("0.50"), ge=Decimal(0))
    leg_risk_abs: Decimal = Field(default=Decimal(50), ge=Decimal(0))


class InventorySettingsPatchInput(ApiModel):
    target_base_ratio_pct: Decimal | None = Field(default=None, ge=Decimal(0), le=Decimal(100))
    drift_threshold_pct: Decimal | None = Field(default=None, ge=Decimal(0))
    rebalance_cooldown_seconds: int | None = Field(default=None, ge=0)
    rebalance_cost_cap_pct: Decimal | None = Field(default=None, ge=Decimal(0))
    max_rebalance_transfers: int | None = Field(default=None, ge=1, le=10)
    max_order_amount: Decimal | None = Field(default=None, gt=Decimal(0))
    min_profit_pct: Decimal | None = Field(default=None, ge=Decimal(0))
    leg_risk_limit_pct: Decimal | None = Field(default=None, ge=Decimal(0))
    leg_risk_abs: Decimal | None = Field(default=None, ge=Decimal(0))


class InventoryModeInput(ApiModel):
    mode: InventoryMode


class InventorySnapshot(ApiModel):
    mode: InventoryMode
    trading_enabled: bool
    emergency_stop: bool
    balances: list[InventoryBalance]
    rebalance_tasks: list[RebalanceTask]


def build_inventory_snapshot(
    *,
    balances: list[InventoryBalance],
    settings: InventorySettings,
    trading_enabled: bool,
    emergency_stop: bool,
) -> InventorySnapshot:
    return InventorySnapshot(
        mode=settings.mode,
        trading_enabled=trading_enabled,
        emergency_stop=emergency_stop,
        balances=balances,
        rebalance_tasks=_rebalance_tasks(
            balances=balances,
            drift_threshold_pct=settings.drift_threshold_pct,
        ),
    )


def _rebalance_tasks(
    *,
    balances: list[InventoryBalance],
    drift_threshold_pct: Decimal,
) -> list[RebalanceTask]:
    candidates = [
        balance for balance in balances if abs(balance.drift_pct) > drift_threshold_pct
    ]
    deficits = sorted(
        (balance for balance in candidates if balance.drift_pct < 0),
        key=lambda balance: balance.drift_pct,
    )
    fallback_destination = deficits[0].exchange if deficits else "treasury"
    return [
        RebalanceTask(
            id=uuid5(
                NAMESPACE_URL,
                f"arbiscope:rebalance:{balance.exchange}:{fallback_destination}:{balance.asset}",
            ),
            from_exchange=balance.exchange,
            to_exchange=fallback_destination,
            asset=balance.asset,
            amount=balance.available * abs(balance.drift_pct) / Decimal(100),
            status=RebalanceStatus.WAITING_APPROVAL,
            reason="DRIFT_THRESHOLD_EXCEEDED",
        )
        for balance in candidates
        if balance.drift_pct > 0
    ]


def patched_inventory_settings(
    *,
    current: InventorySettings,
    payload: InventorySettingsPatchInput,
) -> InventorySettings:
    return current.model_copy(
        update=payload.model_dump(exclude_none=True),
    )
