from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from arbiscope.funding import (
    FundingPayload,
    FundingRate,
    FundingSettings,
    FundingSettingsPatchInput,
    FundingStatus,
    build_funding_opportunities,
    patched_funding_settings,
)
from arbiscope.inventory import (
    InventoryBalance,
    InventoryMode,
    InventorySettings,
    InventorySettingsPatchInput,
    InventorySnapshot,
    build_inventory_snapshot,
    patched_inventory_settings,
)
from arbiscope.inventory_balance_updates import apply_execution_to_balances
from arbiscope.inventory_execution import (
    InventoryExecution,
    InventorySubmission,
    PaperExecutionInput,
    PaperExecutionRequest,
    build_paper_execution,
)
from arbiscope.models import ArbitrageOpportunity, FeeProfile, RuntimeSettings, utc_now


@dataclass(frozen=True, slots=True)
class PaperStrategyState:
    funding_settings: FundingSettings
    inventory_settings: InventorySettings
    inventory_balances: list[InventoryBalance]
    inventory_executions: list[InventoryExecution]
    idempotency_keys: dict[str, UUID]


class StrategyStore:
    def __init__(
        self,
        *,
        base_time: datetime,
        funding_rates: list[FundingRate],
        inventory_balances: list[InventoryBalance],
    ) -> None:
        self._base_time: datetime = base_time
        self._funding_settings: FundingSettings = FundingSettings()
        self._funding_rates: list[FundingRate] = funding_rates
        self._inventory_settings: InventorySettings = InventorySettings()
        self._inventory_balances: list[InventoryBalance] = inventory_balances
        self._inventory_executions: list[InventoryExecution] = []
        self._execution_by_key: dict[str, InventoryExecution] = {}

    def funding(self, *, symbol: str, enabled_codes: set[str]) -> FundingPayload:
        return FundingPayload(
            items=[
                rate
                for rate in self._funding_rates
                if rate.symbol == symbol and rate.exchange in enabled_codes
            ],
            settings=self._funding_settings,
        )

    def funding_rates(self) -> list[FundingRate]:
        return list(self._funding_rates)

    def restore_funding_rates(self, rates: list[FundingRate]) -> None:
        self._funding_rates = list(rates)

    def merge_collected_funding_rates(
        self,
        *,
        rates: list[FundingRate],
        failed_codes: set[str],
        stale_after_seconds: float,
        collected_at: datetime,
    ) -> list[FundingRate]:
        replacements = {(rate.exchange, rate.symbol): rate for rate in rates}
        stale_before = collected_at - timedelta(seconds=stale_after_seconds)
        merged: list[FundingRate] = []
        for rate in self._funding_rates:
            key = (rate.exchange, rate.symbol)
            if key in replacements:
                continue
            status = (
                FundingStatus.STALE
                if rate.exchange in failed_codes or rate.collected_at < stale_before
                else rate.status
            )
            merged.append(rate.model_copy(update={"status": status}))
        merged.extend(replacements.values())
        self._funding_rates = sorted(merged, key=lambda rate: (rate.exchange, rate.symbol))
        return list(self._funding_rates)

    def patch_funding_settings(
        self,
        payload: FundingSettingsPatchInput,
    ) -> FundingSettings:
        self._funding_settings = patched_funding_settings(
            current=self._funding_settings,
            payload=payload,
        )
        return self._funding_settings

    def funding_opportunities(
        self,
        *,
        symbol: str,
        trade_amount: Decimal,
        settings: RuntimeSettings,
        fees: dict[str, FeeProfile],
        enabled_codes: set[str],
    ) -> list[ArbitrageOpportunity]:
        return build_funding_opportunities(
            symbol=symbol,
            trade_amount=trade_amount,
            rates=[
                rate
                for rate in self._funding_rates
                if rate.exchange in enabled_codes and rate.status is FundingStatus.HEALTHY
            ],
            fee_profiles=fees,
            safety_margin_pct=settings.safety_margin_pct,
            detected_at=self._base_time + timedelta(seconds=2),
        )

    def inventory(self, *, settings: RuntimeSettings) -> InventorySnapshot:
        return build_inventory_snapshot(
            balances=list(self._inventory_balances),
            settings=self._inventory_settings,
            trading_enabled=settings.trading_enabled,
            emergency_stop=settings.emergency_stop,
        )

    def inventory_settings(self) -> InventorySettings:
        return self._inventory_settings

    def patch_inventory_settings(
        self,
        payload: InventorySettingsPatchInput,
    ) -> InventorySettings:
        self._inventory_settings = patched_inventory_settings(
            current=self._inventory_settings,
            payload=payload,
        )
        return self._inventory_settings

    def set_inventory_mode(self, mode: InventoryMode) -> InventorySettings:
        self._inventory_settings = self._inventory_settings.model_copy(
            update={"mode": mode},
        )
        return self._inventory_settings

    def inventory_executions(self, *, limit: int = 50) -> list[InventoryExecution]:
        return list(reversed(self._inventory_executions))[:limit]

    def paper_strategy_state(self) -> PaperStrategyState:
        return PaperStrategyState(
            funding_settings=self._funding_settings,
            inventory_settings=self._inventory_settings,
            inventory_balances=list(self._inventory_balances),
            inventory_executions=list(self._inventory_executions),
            idempotency_keys={
                key: execution.id for key, execution in self._execution_by_key.items()
            },
        )

    def restore_paper_strategy_state(self, state: PaperStrategyState) -> None:
        if state.inventory_settings.mode != InventoryMode.PAPER:
            message = "persisted strategy state must remain PAPER-only"
            raise ValueError(message)
        executions_by_id = {execution.id: execution for execution in state.inventory_executions}
        self._funding_settings = state.funding_settings
        self._inventory_settings = state.inventory_settings
        self._inventory_balances = list(state.inventory_balances)
        self._inventory_executions = list(state.inventory_executions)
        self._execution_by_key = {
            key: executions_by_id[execution_id]
            for key, execution_id in state.idempotency_keys.items()
            if execution_id in executions_by_id
        }

    def submit_inventory_execution(
        self,
        *,
        opportunity: ArbitrageOpportunity,
        settings: RuntimeSettings,
        idempotency_key: str,
        fill: PaperExecutionRequest,
    ) -> InventorySubmission:
        existing = self._execution_by_key.get(idempotency_key)
        if existing is not None:
            return InventorySubmission(execution=existing, created=False)
        execution = build_paper_execution(
            PaperExecutionInput(
                opportunity=opportunity,
                runtime_settings=settings,
                inventory_settings=self._inventory_settings,
                balances=list(self._inventory_balances),
                mode=self._inventory_settings.mode,
                submitted_at=utc_now(),
                fill=fill,
            ),
        )
        self._inventory_balances = apply_execution_to_balances(
            balances=list(self._inventory_balances),
            execution=execution,
        )
        self._inventory_executions.append(execution)
        self._execution_by_key[idempotency_key] = execution
        return InventorySubmission(execution=execution, created=True)
