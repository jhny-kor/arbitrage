from datetime import datetime
from decimal import Decimal
from uuid import UUID

from arbiscope.alert_store import AlertStore
from arbiscope.alerts import AlertHistory
from arbiscope.audit import AuditLog
from arbiscope.audit_store import AuditStore
from arbiscope.exchange_store import ExchangeStore
from arbiscope.funding import (
    FundingPayload,
    FundingRate,
    FundingSettings,
    FundingSettingsPatchInput,
)
from arbiscope.inventory import (
    InventoryMode,
    InventorySettings,
    InventorySettingsPatchInput,
    InventorySnapshot,
)
from arbiscope.inventory_execution import (
    InventoryExecution,
    InventorySubmission,
    PaperExecutionRequest,
)
from arbiscope.market_store import MarketStore
from arbiscope.models import (
    AlertRule,
    AlertRuleInput,
    AlertRulePatchInput,
    ArbitrageOpportunity,
    ExchangeInfo,
    ExchangePatchInput,
    FxRate,
    MarketQuote,
    MarketSnapshot,
    OrderBook,
    RuntimeSettings,
    RuntimeSettingsPatchInput,
    utc_now,
)
from arbiscope.public_funding_collector import FundingCollectionFailure
from arbiscope.public_market_collector import CollectedMarket, CollectionFailure
from arbiscope.runtime_settings import default_settings, patched_settings
from arbiscope.seed_data import (
    seed_asset_networks,
    seed_books,
    seed_exchanges,
    seed_fees,
    seed_funding_rates,
    seed_inventory_balances,
    seed_quotes,
)
from arbiscope.strategy_store import PaperStrategyState, StrategyStore
from arbiscope.withdrawal_state import PersistedWithdrawalState
from arbiscope.withdrawal_store import WithdrawalStore


class InMemoryStore:
    def __init__(self, base_time: datetime | None = None) -> None:
        """Seed data sits on the current clock so staleness behaves as it does with live data.

        `base_time` lets a test place the seeded snapshot in the past, which is the only way to
        exercise duration-dependent behaviour (alert min-duration, stale signals) without
        waiting in real time.
        """
        self._base_time: datetime = base_time or utc_now()
        self._settings: RuntimeSettings = default_settings()
        self._exchange_store: ExchangeStore = ExchangeStore(seed_exchanges())
        self._market_store: MarketStore = MarketStore(
            base_time=self._base_time,
            quotes=seed_quotes(self._base_time),
            books=seed_books(self._base_time),
            fees=seed_fees(),
            asset_networks=seed_asset_networks(),
        )
        self._strategy_store: StrategyStore = StrategyStore(
            base_time=self._base_time,
            funding_rates=seed_funding_rates(self._base_time),
            inventory_balances=seed_inventory_balances(self._base_time),
        )
        self._alert_store: AlertStore = AlertStore()
        self._audit_store: AuditStore = AuditStore()
        self._withdrawal_store: WithdrawalStore = WithdrawalStore()
        self._sequence: int = 0

    @property
    def settings(self) -> RuntimeSettings:
        return self._settings

    @property
    def audit(self) -> AuditStore:
        return self._audit_store

    @property
    def withdrawals(self) -> WithdrawalStore:
        return self._withdrawal_store

    def exchanges(self) -> list[ExchangeInfo]:
        return self._exchange_store.items()

    def update_exchange(self, *, code: str, payload: ExchangePatchInput) -> ExchangeInfo | None:
        return self._exchange_store.update(code=code, payload=payload)

    def update_settings(self, payload: RuntimeSettingsPatchInput) -> RuntimeSettings:
        self._settings = patched_settings(current=self._settings, payload=payload)
        return self._settings

    def replace_collected_market_data(
        self,
        *,
        collected: list[CollectedMarket],
        failures: list[CollectionFailure],
        collected_at: datetime,
    ) -> None:
        if collected:
            self._market_store.replace_latest(
                quotes=[item.quote for item in collected],
                books=[item.book for item in collected],
                collected_at=collected_at,
            )
        for item in collected:
            self._exchange_store.record_collection_success(item.quote)
        for failure in failures:
            self._exchange_store.record_collection_failure(
                code=failure.exchange,
                detail=failure.detail,
            )

    def merge_collected_market_data(
        self,
        *,
        collected: list[CollectedMarket],
        failures: list[CollectionFailure],
        collected_at: datetime,
    ) -> None:
        if collected:
            self._market_store.upsert_latest(
                quotes=[item.quote for item in collected],
                books=[item.book for item in collected],
                collected_at=collected_at,
            )
        for item in collected:
            self._exchange_store.record_collection_success(item.quote)
        for failure in failures:
            self._exchange_store.record_collection_failure(
                code=failure.exchange,
                detail=failure.detail,
            )

    def replace_persisted_market_data(
        self,
        *,
        quotes: list[MarketQuote],
        books: list[OrderBook],
        restored_at: datetime,
    ) -> None:
        self._market_store.replace_latest(
            quotes=quotes,
            books=books,
            collected_at=restored_at,
        )
        for quote in quotes:
            self._exchange_store.record_collection_success(quote)

    def replace_persisted_application_state(
        self,
        *,
        settings: RuntimeSettings | None,
        alert_rules: list[AlertRule],
        alert_history: list[AlertHistory],
        audit_logs: list[AuditLog],
    ) -> None:
        if settings is not None:
            self._settings = settings
        self._alert_store.restore(rules=alert_rules, history=alert_history)
        self._audit_store.restore(audit_logs)

    def paper_strategy_state(self) -> PaperStrategyState:
        return self._strategy_store.paper_strategy_state()

    def replace_persisted_exchange_flags(self, flags: dict[str, tuple[bool, bool]]) -> None:
        self._exchange_store.restore_flags(flags)

    def replace_persisted_paper_strategy_state(self, state: PaperStrategyState) -> None:
        self._strategy_store.restore_paper_strategy_state(state)

    def funding_rates(self) -> list[FundingRate]:
        return self._strategy_store.funding_rates()

    def replace_persisted_funding_rates(self, rates: list[FundingRate]) -> None:
        self._strategy_store.restore_funding_rates(rates)

    def merge_collected_funding_rates(
        self,
        *,
        rates: list[FundingRate],
        failures: list[FundingCollectionFailure],
        stale_after_seconds: float,
        collected_at: datetime,
    ) -> list[FundingRate]:
        return self._strategy_store.merge_collected_funding_rates(
            rates=rates,
            failed_codes={failure.exchange for failure in failures},
            stale_after_seconds=stale_after_seconds,
            collected_at=collected_at,
        )

    def replace_persisted_withdrawal_state(self, state: PersistedWithdrawalState) -> None:
        self._withdrawal_store.restore(state)

    def latest_market(
        self,
        *,
        symbol: str,
        trade_amount: Decimal,
        include_stale: bool,
        requested_codes: set[str] | None = None,
    ) -> MarketSnapshot:
        return self._market_store.latest_market(
            symbol=symbol,
            trade_amount=trade_amount,
            include_stale=include_stale,
            settings=self._settings,
            enabled_codes=self._exchange_store.enabled_codes(),
            requested_codes=requested_codes,
            fx_rate=self.fx_rate(),
        )

    def opportunities(
        self,
        *,
        symbol: str,
        trade_amount: Decimal,
        strategy_type: str | None = None,
        min_profit_pct: Decimal | None = None,
        valid_only: bool = False,
        limit: int = 20,
    ) -> list[ArbitrageOpportunity]:
        opportunities = self._opportunities_for_strategy(
            symbol=symbol,
            trade_amount=trade_amount,
            strategy_type=(strategy_type or "TRANSFER").upper(),
        )
        filtered = [
            item
            for item in opportunities
            if (not valid_only or item.valid)
            and (min_profit_pct is None or item.estimated_profit_pct >= min_profit_pct)
        ]
        return filtered[:limit]

    def alert_rules(self) -> list[AlertRule]:
        return self._alert_store.rules()

    def create_alert_rule(self, payload: AlertRuleInput) -> AlertRule:
        return self._alert_store.create_rule(payload)

    def patch_alert_rule(
        self,
        *,
        rule_id: UUID,
        payload: AlertRulePatchInput,
    ) -> AlertRule | None:
        return self._alert_store.patch_rule(rule_id=rule_id, payload=payload)

    def test_alert_rule(
        self,
        *,
        rule_id: UUID,
        idempotency_key: str,
        telegram_enabled: bool,
    ) -> AlertHistory | None:
        return self._alert_store.test_rule(
            rule_id=rule_id,
            idempotency_key=idempotency_key,
            opportunities=self.opportunities(
                symbol="BTC/USDT",
                trade_amount=self._settings.default_trade_amount,
                strategy_type="TRANSFER",
                valid_only=True,
                limit=5,
            ),
            telegram_enabled=telegram_enabled,
        )

    def replace_alert_history(self, alert: AlertHistory) -> AlertHistory:
        return self._alert_store.replace_history(alert)

    def funding(self, *, symbol: str) -> FundingPayload:
        return self._strategy_store.funding(
            symbol=symbol,
            enabled_codes=self._exchange_store.enabled_codes(),
        )

    def patch_funding_settings(
        self,
        payload: FundingSettingsPatchInput,
    ) -> FundingSettings:
        return self._strategy_store.patch_funding_settings(payload)

    def inventory(self) -> InventorySnapshot:
        return self._strategy_store.inventory(settings=self._settings)

    def inventory_settings(self) -> InventorySettings:
        return self._strategy_store.inventory_settings()

    def patch_inventory_settings(
        self,
        payload: InventorySettingsPatchInput,
    ) -> InventorySettings:
        return self._strategy_store.patch_inventory_settings(payload)

    def set_inventory_mode(self, mode: InventoryMode) -> InventorySettings:
        return self._strategy_store.set_inventory_mode(mode)

    def inventory_executions(self, *, limit: int = 50) -> list[InventoryExecution]:
        return self._strategy_store.inventory_executions(limit=limit)

    def find_opportunity(self, opportunity_id: UUID) -> ArbitrageOpportunity | None:
        return next(
            (
                opportunity
                for opportunity in self.opportunities(
                    symbol="BTC/USDT",
                    trade_amount=self._settings.default_trade_amount,
                    valid_only=False,
                    limit=100,
                )
                if opportunity.id == opportunity_id
            ),
            None,
        )

    def submit_inventory_execution(
        self,
        *,
        opportunity: ArbitrageOpportunity,
        idempotency_key: str,
        fill: PaperExecutionRequest,
    ) -> InventorySubmission:
        return self._strategy_store.submit_inventory_execution(
            opportunity=opportunity,
            settings=self._settings,
            idempotency_key=idempotency_key,
            fill=fill,
        )

    def tracked_symbols(self) -> list[str]:
        return self._market_store.tracked_symbols()

    def fx_rate(self) -> FxRate | None:
        return self._market_store.fx_rate(settings=self._settings)

    def next_market_event(self, *, symbol: str) -> tuple[int, MarketQuote] | None:
        snapshot = self.latest_market(
            symbol=symbol,
            trade_amount=self._settings.default_trade_amount,
            include_stale=False,
        )
        first_quote = snapshot.items[0] if snapshot.items else None
        if first_quote is None:
            return None
        self._sequence += 1
        return self._sequence, first_quote

    def next_opportunity_event(self, *, symbol: str) -> tuple[int, ArbitrageOpportunity] | None:
        opportunities = self.opportunities(
            symbol=symbol,
            trade_amount=self._settings.default_trade_amount,
            valid_only=False,
            limit=1,
        )
        first_opportunity = opportunities[0] if opportunities else None
        if first_opportunity is None:
            return None
        self._sequence += 1
        return self._sequence, first_opportunity

    def health(self) -> tuple[int, int, int]:
        return self._exchange_store.health(quotes=self._market_store.quotes)

    @property
    def collected_at(self) -> datetime:
        """When the last collection cycle landed."""
        return self._market_store.collected_at

    def _opportunities_for_strategy(
        self,
        *,
        symbol: str,
        trade_amount: Decimal,
        strategy_type: str,
    ) -> list[ArbitrageOpportunity]:
        if strategy_type == "FUNDING":
            return self._strategy_store.funding_opportunities(
                symbol=symbol,
                trade_amount=trade_amount,
                settings=self._settings,
                fees=self._market_store.fees,
                enabled_codes=self._exchange_store.enabled_codes(),
            )
        return self._market_store.transfer_opportunities(
            symbol=symbol,
            trade_amount=trade_amount,
            settings=self._settings,
            enabled_codes=self._exchange_store.enabled_codes(),
            fx_rate=self.fx_rate(),
        )


store = InMemoryStore()


def runtime_started_at() -> datetime:
    return utc_now()
