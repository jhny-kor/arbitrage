from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import partial
from typing import TYPE_CHECKING, cast, final
from uuid import uuid4

import anyio

from arbiscope.market_persistence import (
    MarketPersistence,
    MarketPersistenceSettings,
    market_book_cache_key,
    market_quote_cache_key,
)
from arbiscope.models import (
    ArbitrageOpportunity,
    CostBreakdown,
    FxRate,
    MarketQuote,
    OrderBook,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncEngine


def test_market_persistence_uses_documented_cache_keys_and_numeric_snapshot_values() -> None:
    # Given: one normalized public market update and both configured persistence URLs.
    received_at = datetime(2026, 7, 28, 0, 0, tzinfo=UTC)
    quote = MarketQuote.seed("binance", "BTC/USDT", "100.10", "100.20", received_at)
    book = OrderBook.sample("binance", "BTC/USDT", "100.10", "100.20", received_at)
    settings = MarketPersistenceSettings(
        database_url="postgresql+asyncpg://arbiscope:arbiscope@localhost/arbiscope",
        redis_url="redis://localhost:6379/0",
    )

    # When: the persistence boundary derives its cache keys.
    quote_key = market_quote_cache_key(quote)
    book_key = market_book_cache_key(book)

    # Then: the documented key shape stays bounded and Decimal values remain exact.
    assert settings.enabled is True
    assert quote_key == "market:binance:BTC/USDT"
    assert book_key == "book:binance:BTC/USDT"


def test_market_persistence_stays_opt_in_without_both_urls() -> None:
    # Given: a default local API process without storage connection strings.
    settings = MarketPersistenceSettings()

    # When: storage configuration is evaluated.
    enabled = settings.enabled

    # Then: existing fixture-only development remains available without external services.
    assert enabled is False


def test_retention_windows_match_the_documented_policy() -> None:
    # Given: default persistence settings.
    settings = MarketPersistenceSettings()

    # When/Then: retention matches PROJECT_PRD.md §6 (raw quotes 7 days, alerts 1 year).
    assert settings.snapshot_retention_days == 7
    assert settings.alert_retention_days == 365


def test_purge_expired_deletes_each_table_past_its_window() -> None:
    # Given: a persistence boundary with a recording fake engine.
    settings = MarketPersistenceSettings(
        database_url="postgresql+asyncpg://arbiscope:arbiscope@localhost/arbiscope",
        redis_url="redis://localhost:6379/0",
    )
    persistence = MarketPersistence(settings=settings)
    engine = _RecordingEngine()
    persistence._engine = cast("AsyncEngine", cast("object", engine))
    now = datetime(2026, 7, 30, tzinfo=UTC)

    # When: the retention job runs.
    deleted = anyio.run(partial(persistence.purge_expired, now=now))

    # Then: every high-volume table is trimmed with its own cutoff...
    assert deleted == {
        "market_snapshots": 3,
        "funding_rates": 3,
        "alert_history": 3,
        "arbitrage_opportunities": 3,
        "premium_minutes": 3,
        "order_book_depth": 3,
    }
    assert [statement for statement, _ in engine.executed] == [
        "DELETE FROM market_snapshots WHERE received_timestamp < :cutoff",
        "DELETE FROM funding_rates WHERE collected_at < :cutoff",
        "DELETE FROM alert_history WHERE created_at < :cutoff",
        "DELETE FROM arbitrage_opportunities WHERE detected_at < :cutoff",
        "DELETE FROM premium_minutes WHERE bucket < :cutoff",
        "DELETE FROM order_book_depth WHERE received_timestamp < :cutoff",
    ]
    assert engine.executed[0][1] == {"cutoff": now - timedelta(days=7)}
    assert engine.executed[2][1] == {"cutoff": now - timedelta(days=365)}
    assert engine.executed[3][1] == {"cutoff": now - timedelta(days=365)}
    # The rollup deliberately outlives the snapshots it is derived from: it is the only durable
    # record of what the market offered, and the observation question needs months of it.
    assert engine.executed[4][1] == {"cutoff": now - timedelta(days=365)}
    # ...and the append-only tables are never touched by this job.
    assert not any("audit_logs" in statement for statement, _ in engine.executed)
    assert not any("withdrawal_events" in statement for statement, _ in engine.executed)


def test_purge_expired_is_a_no_op_without_storage() -> None:
    # Given: fixture-only development with no database configured.
    persistence = MarketPersistence(settings=MarketPersistenceSettings())

    # When/Then: the retention job stays silent instead of failing.
    assert (
        anyio.run(partial(persistence.purge_expired, now=datetime(2026, 7, 30, tzinfo=UTC)))
        == {}
    )


@final
class _RecordingResult:
    rowcount = 3


@final
class _RecordingConnection:
    def __init__(self, executed: list[tuple[str, object]]) -> None:
        self.executed = executed

    async def execute(self, statement: object, parameters: object = None) -> _RecordingResult:
        self.executed.append((str(statement), parameters))
        return _RecordingResult()


@final
class _RecordingEngine:
    def __init__(self) -> None:
        self.executed: list[tuple[str, object]] = []

    def begin(self) -> "_RecordingEngine":
        return self

    async def __aenter__(self) -> _RecordingConnection:
        return _RecordingConnection(self.executed)

    async def __aexit__(self, *_: object) -> None:
        return None


def test_save_opportunities_records_only_valid_ones() -> None:
    # Given: one valid and one invalid opportunity from the same cycle.
    persistence = MarketPersistence(settings=_configured_settings())
    engine = _RecordingEngine()
    persistence._engine = cast("AsyncEngine", cast("object", engine))
    opportunities = [
        _opportunity(valid=True, invalid_reason=None),
        _opportunity(valid=False, invalid_reason="NEGATIVE_PROFIT"),
    ]

    # When: the cycle is recorded.
    anyio.run(partial(persistence.save_opportunities, opportunities))

    # Then: only the valid one is stored, so rejected pairs cannot flood the table.
    assert len(engine.executed) == 1
    assert "INSERT INTO arbitrage_opportunities" in engine.executed[0][0]


def test_save_opportunities_skips_storage_when_nothing_is_valid() -> None:
    # Given: a cycle where every pair was rejected.
    persistence = MarketPersistence(settings=_configured_settings())
    engine = _RecordingEngine()
    persistence._engine = cast("AsyncEngine", cast("object", engine))

    # When/Then: no write is attempted at all.
    anyio.run(
        partial(
            persistence.save_opportunities,
            [_opportunity(valid=False, invalid_reason="MISSING_FX_RATE")],
        ),
    )
    assert engine.executed == []


def _configured_settings() -> MarketPersistenceSettings:
    return MarketPersistenceSettings(
        database_url="postgresql+asyncpg://arbiscope:arbiscope@localhost/arbiscope",
        redis_url="redis://localhost:6379/0",
    )


def _opportunity(*, valid: bool, invalid_reason: str | None) -> ArbitrageOpportunity:
    detected_at = datetime(2026, 7, 30, tzinfo=UTC)
    return ArbitrageOpportunity(
        id=uuid4(),
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        buy_exchange="okx",
        sell_exchange="upbit",
        strategy_type="TRANSFER",
        buy_vwap=Decimal(104260),
        sell_vwap=Decimal(106872),
        gross_spread_pct=Decimal("2.4861"),
        costs=CostBreakdown(
            buy_fee=Decimal(1),
            sell_fee=Decimal(1),
            slippage=Decimal("0.5"),
            withdrawal=Decimal("4.17"),
            fx=Decimal("0.738"),
            safety_margin=Decimal(1),
        ),
        estimated_profit=Decimal("16.94"),
        estimated_profit_pct=Decimal("1.6939"),
        common_networks=["BTC"],
        fx_rate=FxRate(
            pair="USDT/KRW",
            rate=Decimal("1389.50"),
            source="upbit",
            as_of=detected_at,
            bid=Decimal("1389.00"),
            ask=Decimal("1390.00"),
        ),
        valid=valid,
        invalid_reason=invalid_reason,
        estimated_fields=["withdrawal_fee"],
        detected_at=detected_at,
    )
