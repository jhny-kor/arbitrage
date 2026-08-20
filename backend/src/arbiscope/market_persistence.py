from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, ClassVar, Final, Protocol, cast
from uuid import UUID, uuid5

import redis.asyncio as redis
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from arbiscope.alerts import AlertHistory
from arbiscope.audit import AuditLog
from arbiscope.funding import FundingRate, FundingSettings
from arbiscope.fx import base_asset_of
from arbiscope.inventory import InventoryBalance, InventoryMode, InventorySettings
from arbiscope.inventory_execution import InventoryExecution
from arbiscope.models import (
    AlertRule,
    ArbitrageOpportunity,
    CollectionGap,
    ExchangeInfo,
    MarketQuote,
    OpportunityHistoryPoint,
    OrderBook,
    OrderBookLevel,
    PremiumHistoryPoint,
    RuntimeSettings,
)
from arbiscope.strategy_store import PaperStrategyState
from arbiscope.withdrawal_state import PersistedWithdrawalState
from arbiscope.withdrawals import WithdrawalEvent, WithdrawalRequest

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable
    from decimal import Decimal

_EXCHANGE_NAMESPACE: Final[UUID] = UUID("e24f6d43-9d4d-4997-9ad5-52477093fe44")


class RedisPipeline(Protocol):
    def setex(self, name: str, time: int, value: str) -> RedisPipeline: ...

    async def execute(self) -> list[object]: ...


class RedisPipelineContext(Protocol):
    async def __aenter__(self) -> RedisPipeline: ...

    async def __aexit__(self, *args: object) -> None: ...


class RedisClient(Protocol):
    def ping(self) -> Awaitable[bool]: ...

    def aclose(self) -> Awaitable[None]: ...

    def pipeline(self, *, transaction: bool) -> RedisPipelineContext: ...

    def scan_iter(self, *, match: str) -> AsyncIterator[str]: ...

    def mget(self, keys: list[str]) -> Awaitable[list[str | None]]: ...


class MarketPersistenceSettings(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        extra="ignore",
        populate_by_name=True,
    )

    database_url: str | None = Field(default=None, validation_alias="DATABASE_URL")
    redis_url: str | None = Field(default=None, validation_alias="REDIS_URL")
    cache_ttl_seconds: int = Field(
        default=10,
        ge=1,
        le=60,
        validation_alias="MARKET_CACHE_TTL_SECONDS",
    )
    # Retention windows from PROJECT_PRD.md §6.
    snapshot_retention_days: int = Field(
        default=7,
        ge=1,
        validation_alias="SNAPSHOT_RETENTION_DAYS",
    )
    alert_retention_days: int = Field(
        default=365,
        ge=1,
        validation_alias="ALERT_RETENTION_DAYS",
    )
    opportunity_retention_days: int = Field(
        default=365,
        ge=1,
        validation_alias="OPPORTUNITY_RETENTION_DAYS",
    )
    # Deliberately far longer than the snapshots it is derived from: the rollup is ~1,440 rows a
    # day, and answering "is this premium spike routine" needs months of them.
    premium_retention_days: int = Field(
        default=365,
        ge=1,
        validation_alias="PREMIUM_RETENTION_DAYS",
    )
    premium_rollup_interval_seconds: float = Field(
        default=60.0,
        ge=10.0,
        validation_alias="PREMIUM_ROLLUP_INTERVAL_SECONDS",
    )
    # Depth is sampled far slower than quotes: characterising how deep the book is does not need
    # every cycle, and a full book per second per venue would outgrow the quotes several times.
    depth_sample_interval_seconds: float = Field(
        default=10.0,
        ge=1.0,
        validation_alias="DEPTH_SAMPLE_INTERVAL_SECONDS",
    )
    depth_retention_days: int = Field(
        default=14,
        ge=1,
        validation_alias="DEPTH_RETENTION_DAYS",
    )
    retention_interval_seconds: float = Field(
        default=21600.0,
        ge=60.0,
        validation_alias="RETENTION_INTERVAL_SECONDS",
    )

    @property
    def enabled(self) -> bool:
        return self.database_url is not None and self.redis_url is not None


@dataclass(frozen=True, slots=True)
class PersistedMarketData:
    quotes: list[MarketQuote]
    books: list[OrderBook]


@dataclass(frozen=True, slots=True)
class PersistedApplicationState:
    settings: RuntimeSettings | None
    alert_rules: list[AlertRule]
    alert_history: list[AlertHistory]
    audit_logs: list[AuditLog]


class MarketPersistence:
    def __init__(self, *, settings: MarketPersistenceSettings) -> None:
        self._settings: MarketPersistenceSettings = settings
        self._engine: AsyncEngine | None = None
        self._redis: RedisClient | None = None
        self._last_depth_write: datetime | None = None

    @property
    def enabled(self) -> bool:
        return self._settings.enabled

    async def start(self) -> None:
        if not self.enabled:
            return
        database_url = self._settings.database_url
        redis_url = self._settings.redis_url
        if database_url is None or redis_url is None:
            message = "market persistence requires both database and Redis URLs"
            raise RuntimeError(message)
        self._engine = create_async_engine(database_url, pool_pre_ping=True)
        self._redis = cast(
            "RedisClient",
            cast("object", redis.from_url(redis_url, decode_responses=True)),
        )
        try:
            async with self._engine.connect() as connection:
                _ = await connection.execute(text("SELECT 1"))
            _ = await self._redis.ping()
        except Exception:
            await self.close()
            raise

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None

    @property
    def retention_interval_seconds(self) -> float:
        return self._settings.retention_interval_seconds

    @property
    def premium_rollup_interval_seconds(self) -> float:
        return self._settings.premium_rollup_interval_seconds

    @property
    def snapshot_retention_days(self) -> int:
        return self._settings.snapshot_retention_days

    async def purge_expired(self, *, now: datetime) -> dict[str, int]:
        """Delete history past its retention window (PROJECT_PRD.md §6).

        `audit_logs` and `withdrawal_events` are deliberately excluded: a database trigger makes
        them append-only, so trimming them needs a privileged migration rather than this job.
        """
        if self._engine is None:
            return {}
        windows = (
            ("market_snapshots", "received_timestamp", self._settings.snapshot_retention_days),
            ("funding_rates", "collected_at", self._settings.snapshot_retention_days),
            ("alert_history", "created_at", self._settings.alert_retention_days),
            (
                "arbitrage_opportunities",
                "detected_at",
                self._settings.opportunity_retention_days,
            ),
            ("premium_minutes", "bucket", self._settings.premium_retention_days),
            (
                "order_book_depth",
                "received_timestamp",
                self._settings.depth_retention_days,
            ),
        )
        deleted: dict[str, int] = {}
        async with self._engine.begin() as connection:
            for table, column, days in windows:
                # Table and column names are module-level literals, never caller input.
                statement = text(f"DELETE FROM {table} WHERE {column} < :cutoff")  # noqa: S608
                result = await connection.execute(
                    statement,
                    {"cutoff": now - timedelta(days=days)},
                )
                deleted[table] = result.rowcount
        return deleted

    async def write_latest(
        self,
        *,
        quotes: list[MarketQuote],
        books: list[OrderBook],
    ) -> None:
        if not quotes:
            return
        engine = self._require_engine()
        redis_client = self._require_redis()
        async with engine.begin() as connection:
            for quote in quotes:
                exchange_id = await _upsert_exchange(connection=connection, quote=quote)
                symbol_id = await _upsert_symbol(
                    connection=connection,
                    exchange_id=exchange_id,
                    quote=quote,
                )
                _ = await connection.execute(
                    text(
                        """
                        INSERT INTO market_snapshots (
                            exchange_id, symbol_id, bid, bid_qty, ask, ask_qty, last,
                            volume_24h, source_timestamp, received_timestamp, latency_ms, status
                        ) VALUES (
                            :exchange_id, :symbol_id, :bid, :bid_qty, :ask, :ask_qty, :last,
                            :volume_24h, :source_timestamp, :received_timestamp,
                            :latency_ms, :status
                        )
                        """
                    ),
                    _snapshot_values(
                        quote=quote,
                        exchange_id=exchange_id,
                        symbol_id=symbol_id,
                    ),
                )
        await self._write_cache(redis_client=redis_client, quotes=quotes, books=books)

    async def load_latest(self) -> PersistedMarketData | None:
        try:
            cached = await self._load_cached()
        except RedisError:
            cached = None
        if cached is not None:
            return cached
        return await self._load_database_quotes()

    async def save_runtime_settings(self, settings: RuntimeSettings) -> None:
        engine = self._require_engine()
        values = _runtime_setting_values(settings)
        async with engine.begin() as connection:
            for key, value, value_type in values:
                _ = await connection.execute(
                    text(
                        """
                        INSERT INTO system_settings (key, value, value_type, updated_by)
                        VALUES (:key, CAST(:value AS jsonb), :value_type, 'local-operator')
                        ON CONFLICT (key) DO UPDATE SET
                            value = EXCLUDED.value,
                            value_type = EXCLUDED.value_type,
                            updated_by = EXCLUDED.updated_by,
                            updated_at = now()
                        """
                    ),
                    {
                        "key": key,
                        "value": _json_value(value),
                        "value_type": value_type,
                    },
                )

    async def save_alert_rule(self, rule: AlertRule) -> None:
        engine = self._require_engine()
        async with engine.begin() as connection:
            _ = await connection.execute(
                text(
                    """
                    INSERT INTO alert_rules (
                        id, name, symbol, min_profit_pct, min_duration_seconds,
                        cooldown_seconds,
                        improvement_threshold_pct, telegram_enabled, enabled
                    ) VALUES (
                        :id, :name, :symbol, :min_profit_pct, :min_duration_seconds,
                        :cooldown_seconds, :improvement_threshold_pct, :telegram_enabled,
                        :enabled
                    ) ON CONFLICT (id) DO UPDATE SET
                        name = EXCLUDED.name,
                        min_profit_pct = EXCLUDED.min_profit_pct,
                        min_duration_seconds = EXCLUDED.min_duration_seconds,
                        cooldown_seconds = EXCLUDED.cooldown_seconds,
                        improvement_threshold_pct = EXCLUDED.improvement_threshold_pct,
                        telegram_enabled = EXCLUDED.telegram_enabled,
                        enabled = EXCLUDED.enabled,
                        updated_at = now()
                    """
                ),
                rule.model_dump(),
            )

    async def save_alert_history(self, alert: AlertHistory) -> None:
        engine = self._require_engine()
        async with engine.begin() as connection:
            _ = await connection.execute(
                text(
                    """
                    INSERT INTO alert_history (
                        id, rule_id, opportunity_id, dedup_key, status, estimated_profit_pct,
                        sent_at, error, message
                    ) VALUES (
                        :id, :rule_id, :opportunity_id, :duplicate_key, :status, :profit_pct,
                        :sent_at, :failure_reason, :message
                    ) ON CONFLICT (id) DO UPDATE SET
                        status = EXCLUDED.status,
                        sent_at = EXCLUDED.sent_at,
                        error = EXCLUDED.error,
                        message = EXCLUDED.message
                    """
                ),
                alert.model_dump(),
            )

    async def save_audit_log(self, audit_log: AuditLog) -> None:
        engine = self._require_engine()
        async with engine.begin() as connection:
            _ = await connection.execute(
                text(
                    """
                    INSERT INTO audit_logs (
                        actor, actor_role, action, resource_type, resource_id, request_id,
                        before, after, created_at
                    ) VALUES (
                        :actor, :actor_role, :action, :resource_type, :resource_id, :request_id,
                        CAST(:before AS jsonb), CAST(:after AS jsonb), :created_at
                    )
                    """
                ),
                {
                    "actor": audit_log.actor,
                    "actor_role": audit_log.actor_role,
                    "action": audit_log.action,
                    "resource_type": audit_log.resource_type,
                    "resource_id": audit_log.resource_id,
                    "request_id": audit_log.request_id,
                    "before": _json_value(audit_log.before),
                    "after": _json_value(audit_log.after),
                    "created_at": audit_log.created_at,
                },
            )

    async def load_application_state(
        self,
        *,
        defaults: RuntimeSettings,
    ) -> PersistedApplicationState:
        engine = self._require_engine()
        async with engine.connect() as connection:
            settings_rows = await connection.execute(
                text("SELECT key, value FROM system_settings")
            )
            rules_rows = await connection.execute(
                text("SELECT * FROM alert_rules ORDER BY created_at")
            )
            history_rows = await connection.execute(
                text(
                    """
                    SELECT id, rule_id, opportunity_id, dedup_key AS duplicate_key, status,
                        estimated_profit_pct AS profit_pct, sent_at,
                        error AS failure_reason, message
                    FROM alert_history ORDER BY created_at
                    """
                )
            )
            audit_rows = await connection.execute(
                text(
                    """
                    SELECT id, actor, actor_role, action, resource_type, resource_id,
                        request_id,
                        before, after, created_at
                    FROM audit_logs ORDER BY id
                    """
                )
            )
            settings_values: dict[str, object] = {}
            for row in settings_rows.mappings():
                setting = cast("dict[str, object]", dict(row))
                settings_values[str(setting["key"])] = setting["value"]
            settings = (
                RuntimeSettings.model_validate({**defaults.model_dump(), **settings_values})
                if settings_values
                else None
            )
            rules = [
                AlertRule.model_validate(cast("object", dict(row)))
                for row in rules_rows.mappings()
            ]
            history = [
                AlertHistory.model_validate(cast("object", dict(row)))
                for row in history_rows.mappings()
            ]
            audits = [
                AuditLog.model_validate(cast("object", dict(row)))
                for row in audit_rows.mappings()
            ]
        return PersistedApplicationState(
            settings=settings,
            alert_rules=rules,
            alert_history=history,
            audit_logs=audits,
        )

    async def save_paper_strategy_state(self, state: PaperStrategyState) -> None:
        if state.inventory_settings.mode != InventoryMode.PAPER:
            message = "only PAPER strategy state can be persisted"
            raise ValueError(message)
        engine = self._require_engine()
        async with engine.begin() as connection:
            _ = await connection.execute(
                text(
                    """
                    INSERT INTO paper_strategy_state (
                        key, funding_settings, inventory_settings, inventory_balances,
                        inventory_executions, idempotency_keys
                    ) VALUES (
                        'paper', CAST(:funding_settings AS jsonb),
                        CAST(:inventory_settings AS jsonb), CAST(:inventory_balances AS jsonb),
                        CAST(:inventory_executions AS jsonb), CAST(:idempotency_keys AS jsonb)
                    ) ON CONFLICT (key) DO UPDATE SET
                        funding_settings = EXCLUDED.funding_settings,
                        inventory_settings = EXCLUDED.inventory_settings,
                        inventory_balances = EXCLUDED.inventory_balances,
                        inventory_executions = EXCLUDED.inventory_executions,
                        idempotency_keys = EXCLUDED.idempotency_keys,
                        updated_at = now()
                    """
                ),
                _paper_strategy_values(state),
            )

    async def load_paper_strategy_state(self) -> PaperStrategyState | None:
        engine = self._require_engine()
        async with engine.connect() as connection:
            result = await connection.execute(
                text(
                    """
                    SELECT funding_settings, inventory_settings, inventory_balances,
                        inventory_executions, idempotency_keys
                    FROM paper_strategy_state WHERE key = 'paper'
                    """
                )
            )
            row = result.mappings().one_or_none()
        if row is None:
            return None
        values = cast("dict[str, object]", dict(row))
        inventory_settings = InventorySettings.model_validate(values["inventory_settings"])
        if inventory_settings.mode != InventoryMode.PAPER:
            message = "persisted strategy state is not PAPER-only"
            raise ValueError(message)
        return PaperStrategyState(
            funding_settings=FundingSettings.model_validate(values["funding_settings"]),
            inventory_settings=inventory_settings,
            inventory_balances=[
                InventoryBalance.model_validate(item)
                for item in _json_list(values["inventory_balances"])
            ],
            inventory_executions=[
                InventoryExecution.model_validate(item)
                for item in _json_list(values["inventory_executions"])
            ],
            idempotency_keys={
                str(key): UUID(str(value))
                for key, value in _json_mapping(values["idempotency_keys"]).items()
            },
        )

    async def save_opportunities(self, opportunities: list[ArbitrageOpportunity]) -> None:
        """Record valid opportunities so the premium trend can be charted later.

        Invalid combinations are skipped on purpose: every cycle produces one row per exchange
        pair, and keeping the rejected ones would dominate the table without adding signal.
        """
        recordable = [item for item in opportunities if item.valid]
        if not recordable:
            return
        engine = self._require_engine()
        async with engine.begin() as connection:
            for opportunity in recordable:
                _ = await connection.execute(
                    text(
                        """
                        INSERT INTO arbitrage_opportunities (
                            id, symbol, trade_amount, buy_exchange, sell_exchange,
                            strategy_type, buy_vwap, sell_vwap, gross_spread_pct, costs,
                            estimated_profit, estimated_profit_pct, common_networks,
                            fx_pair, fx_rate, fx_source, fx_as_of, estimated_fields,
                            calculation_version, detected_at
                        ) VALUES (
                            :id, :symbol, :trade_amount, :buy_exchange, :sell_exchange,
                            :strategy_type, :buy_vwap, :sell_vwap, :gross_spread_pct, :costs,
                            :estimated_profit, :estimated_profit_pct, :common_networks,
                            :fx_pair, :fx_rate, :fx_source, :fx_as_of, :estimated_fields,
                            :calculation_version, :detected_at
                        )
                        ON CONFLICT (id) DO NOTHING
                        """
                    ),
                    _opportunity_values(opportunity),
                )

    async def load_opportunity_history(
        self,
        *,
        symbol: str,
        since: datetime,
        limit: int,
    ) -> list[OpportunityHistoryPoint]:
        if self._engine is None:
            return []
        async with self._engine.connect() as connection:
            result = await connection.execute(
                text(
                    """
                    SELECT symbol, buy_exchange, sell_exchange, gross_spread_pct,
                           estimated_profit, estimated_profit_pct, detected_at
                    FROM arbitrage_opportunities
                    WHERE symbol = :symbol AND detected_at >= :since
                    ORDER BY detected_at DESC
                    LIMIT :limit
                    """
                ),
                {"symbol": symbol, "since": since, "limit": limit},
            )
            return [
                OpportunityHistoryPoint(
                    symbol=cast("str", row.symbol),
                    buy_exchange=cast("str", row.buy_exchange),
                    sell_exchange=cast("str", row.sell_exchange),
                    gross_spread_pct=cast("Decimal", row.gross_spread_pct),
                    estimated_profit=cast("Decimal", row.estimated_profit),
                    estimated_profit_pct=cast("Decimal", row.estimated_profit_pct),
                    detected_at=cast("datetime", row.detected_at),
                )
                for row in result
            ]

    async def write_depth(self, *, books: list[OrderBook], now: datetime) -> int:
        """Store full order books, but only once per sample interval.

        Returns the number of books written, 0 when the interval has not elapsed. Quotes are
        collected every couple of seconds; depth at that rate would dwarf them for no analytical
        gain, since what it answers — how far a given size walks the book — moves slowly.
        """
        if self._engine is None or not books:
            return 0
        interval = self._settings.depth_sample_interval_seconds
        if self._last_depth_write is not None:
            elapsed = (now - self._last_depth_write).total_seconds()
            if elapsed < interval:
                return 0
        self._last_depth_write = now
        written = 0
        async with self._engine.begin() as connection:
            for book in books:
                exchange_id = uuid5(_EXCHANGE_NAMESPACE, book.exchange)
                symbol_id = await _symbol_id(
                    connection=connection,
                    exchange=book.exchange,
                    symbol=book.symbol,
                )
                if symbol_id is None:
                    # The quote writer creates exchange and symbol rows; skip until it has.
                    continue
                _ = await connection.execute(
                    text(
                        """
                        INSERT INTO order_book_depth (
                            exchange_id, symbol_id, bids, asks,
                            source_timestamp, received_timestamp
                        ) VALUES (
                            :exchange_id, :symbol_id, :bids, :asks,
                            :source_timestamp, :received_timestamp
                        )
                        """
                    ),
                    {
                        "exchange_id": exchange_id,
                        "symbol_id": symbol_id,
                        "bids": _levels_json(book.bids),
                        "asks": _levels_json(book.asks),
                        "source_timestamp": book.source_timestamp,
                        "received_timestamp": book.received_timestamp,
                    },
                )
                written += 1
        return written

    async def save_exchange_flags(self, exchange: ExchangeInfo) -> None:
        """Persist the operator's enable/disable decision.

        Only the two operator-controlled flags are written. `status`, latency, and last error
        belong to the collector and are maintained by `_upsert_exchange` on every write;
        touching them here would overwrite live health with whatever the store held.
        """
        engine = self._require_engine()
        async with engine.begin() as connection:
            _ = await connection.execute(
                text(
                    """
                    INSERT INTO exchanges (
                        id, code, name, enabled, market_data_enabled,
                        trading_enabled, withdrawal_enabled, status
                    ) VALUES (
                        :id, :code, :name, :enabled, :market_data_enabled,
                        FALSE, FALSE, :status
                    ) ON CONFLICT (code) DO UPDATE SET
                        enabled = EXCLUDED.enabled,
                        market_data_enabled = EXCLUDED.market_data_enabled,
                        updated_at = now()
                    """
                ),
                {
                    "id": uuid5(_EXCHANGE_NAMESPACE, exchange.code),
                    "code": exchange.code,
                    "name": exchange.name,
                    "enabled": exchange.enabled,
                    "market_data_enabled": exchange.market_data_enabled,
                    "status": exchange.status.value,
                },
            )

    async def load_exchange_flags(self) -> dict[str, tuple[bool, bool]]:
        """Operator enable/disable state by exchange code, for rehydrating on startup."""
        if self._engine is None:
            return {}
        async with self._engine.connect() as connection:
            result = await connection.execute(
                text("SELECT code, enabled, market_data_enabled FROM exchanges"),
            )
            return {
                cast("str", row.code): (
                    cast("bool", row.enabled),
                    cast("bool", row.market_data_enabled),
                )
                for row in result
            }

    async def roll_up_premium_minutes(self, *, symbol: str, since: datetime) -> int:
        """Fold raw snapshots into one premium row per minute.

        Idempotent by `(bucket, base_asset)`, so re-running over an overlapping window is safe
        and a restart backfills whatever snapshots survive. That matters because the raw
        snapshots are deleted after a week while this rollup is kept for a year — it is the only
        durable record of what the market offered.

        Mirrors `backend/scripts/premium_report.sql`; keep the two in step.
        """
        if self._engine is None:
            return 0
        base = base_asset_of(symbol)
        async with self._engine.begin() as connection:
            result = await connection.execute(
                text(
                    """
                    WITH minute_bars AS (
                        SELECT date_trunc('minute', ms.received_timestamp) AS bucket,
                               e.code                                      AS venue,
                               s.canonical_symbol                          AS symbol,
                               avg(ms.bid)                                 AS bid,
                               avg(ms.ask)                                 AS ask
                        FROM market_snapshots ms
                        JOIN exchanges e ON e.id = ms.exchange_id
                        JOIN exchange_symbols s ON s.id = ms.symbol_id
                        WHERE ms.received_timestamp >= :since
                          AND s.canonical_symbol IN (:krw_symbol, :usdt_symbol, :fx_symbol)
                        GROUP BY 1, 2, 3
                    ),
                    fx AS (
                        SELECT bucket, (bid + ask) / 2 AS krw_per_usdt
                        FROM minute_bars
                        WHERE symbol = :fx_symbol
                    ),
                    korea AS (
                        SELECT DISTINCT ON (bucket) bucket, venue, bid
                        FROM minute_bars
                        WHERE symbol = :krw_symbol
                        ORDER BY bucket, bid DESC
                    ),
                    world AS (
                        SELECT DISTINCT ON (bucket) bucket, venue, ask
                        FROM minute_bars
                        WHERE symbol = :usdt_symbol
                        ORDER BY bucket, ask ASC
                    )
                    INSERT INTO premium_minutes (
                        bucket, base_asset, premium_pct,
                        buy_exchange, sell_exchange, krw_per_usdt, computed_at
                    )
                    SELECT k.bucket,
                           :base_asset,
                           ((k.bid / f.krw_per_usdt) - w.ask) / w.ask * 100,
                           w.venue,
                           k.venue,
                           f.krw_per_usdt,
                           now()
                    FROM korea k
                    JOIN fx f USING (bucket)
                    JOIN world w USING (bucket)
                    WHERE w.ask > 0 AND f.krw_per_usdt > 0
                    ON CONFLICT (bucket, base_asset) DO UPDATE SET
                        premium_pct = EXCLUDED.premium_pct,
                        buy_exchange = EXCLUDED.buy_exchange,
                        sell_exchange = EXCLUDED.sell_exchange,
                        krw_per_usdt = EXCLUDED.krw_per_usdt,
                        computed_at = EXCLUDED.computed_at
                    """
                ),
                {
                    "since": since,
                    "base_asset": base,
                    "krw_symbol": f"{base}/KRW",
                    "usdt_symbol": f"{base}/USDT",
                    "fx_symbol": "USDT/KRW",
                },
            )
            return result.rowcount

    async def load_premium_history(
        self,
        *,
        symbol: str,
        since: datetime,
        limit: int,
    ) -> list[PremiumHistoryPoint]:
        """Read the durable rollup, not the raw snapshots.

        The opportunity table only holds combinations that cleared their costs, so it is empty
        whenever nothing is tradeable — which is exactly when you still want to see how close
        the market came. This series survives snapshot retention.
        """
        if self._engine is None:
            return []
        async with self._engine.connect() as connection:
            result = await connection.execute(
                text(
                    """
                    SELECT bucket, premium_pct, buy_exchange, sell_exchange
                    FROM premium_minutes
                    WHERE base_asset = :base_asset AND bucket >= :since
                    ORDER BY bucket DESC
                    LIMIT :limit
                    """
                ),
                {"base_asset": base_asset_of(symbol), "since": since, "limit": limit},
            )
            return [
                PremiumHistoryPoint(
                    bucket=cast("datetime", row.bucket),
                    premium_pct=cast("Decimal", row.premium_pct),
                    buy_exchange=cast("str", row.buy_exchange),
                    sell_exchange=cast("str", row.sell_exchange),
                )
                for row in result
            ]

    async def load_premium_gaps(
        self,
        *,
        symbol: str,
        since: datetime,
        minimum_minutes: int = 3,
    ) -> list[CollectionGap]:
        """Stretches where nothing was collected.

        Without this a gap masquerades as a quiet market: the averages are computed over the
        minutes that survived and nothing says the rest are missing rather than uneventful.
        """
        if self._engine is None:
            return []
        async with self._engine.connect() as connection:
            result = await connection.execute(
                text(
                    """
                    WITH ordered AS (
                        SELECT bucket, lag(bucket) OVER (ORDER BY bucket) AS previous
                        FROM premium_minutes
                        WHERE base_asset = :base_asset AND bucket >= :since
                    )
                    SELECT previous AS started_at,
                           bucket    AS ended_at,
                           EXTRACT(EPOCH FROM (bucket - previous)) / 60 AS minutes
                    FROM ordered
                    WHERE previous IS NOT NULL
                      AND bucket - previous > make_interval(mins => :minimum_minutes)
                    ORDER BY minutes DESC
                    LIMIT 20
                    """
                ),
                {
                    "base_asset": base_asset_of(symbol),
                    "since": since,
                    "minimum_minutes": minimum_minutes,
                },
            )
            return [
                CollectionGap(
                    started_at=cast("datetime", row.started_at),
                    ended_at=cast("datetime", row.ended_at),
                    minutes=int(cast("float", row.minutes)),
                )
                for row in result
            ]

    async def save_funding_rates(self, rates: list[FundingRate]) -> None:
        if not rates:
            return
        engine = self._require_engine()
        redis_client = self._require_redis()
        async with engine.begin() as connection:
            for rate in rates:
                _ = await connection.execute(
                    text(
                        """
                        INSERT INTO funding_rates (
                            exchange, symbol, rate, interval_seconds, next_funding_at,
                            mark_price, index_price, basis_pct, annualized_rate_pct,
                            collected_at, status
                        ) VALUES (
                            :exchange, :symbol, :funding_rate, :interval_seconds,
                            :next_funding_at, :mark_price, :index_price, :basis_pct,
                            :annualized_rate_pct, :collected_at, :status
                        )
                        """
                    ),
                    rate.model_dump(),
                )
        async with redis_client.pipeline(transaction=True) as pipeline:
            for rate in rates:
                _ = pipeline.setex(
                    funding_rate_cache_key(rate),
                    self._settings.cache_ttl_seconds,
                    rate.model_dump_json(),
                )
            _ = await pipeline.execute()

    async def load_funding_rates(self) -> list[FundingRate]:
        try:
            cached = await self._load_cached_funding_rates()
        except RedisError:
            cached = None
        if cached is not None:
            return cached
        engine = self._require_engine()
        async with engine.connect() as connection:
            result = await connection.execute(
                text(
                    """
                    SELECT DISTINCT ON (exchange, symbol)
                        exchange, symbol, rate AS funding_rate, interval_seconds,
                        next_funding_at, mark_price, index_price, basis_pct,
                        annualized_rate_pct, collected_at, status
                    FROM funding_rates
                    ORDER BY exchange, symbol, collected_at DESC
                    """
                )
            )
            return [
                FundingRate.model_validate(cast("object", dict(row)))
                for row in result.mappings()
            ]

    async def save_withdrawal_state(self, state: PersistedWithdrawalState) -> None:
        engine = self._require_engine()
        async with engine.begin() as connection:
            for idempotency_key, withdrawal_id in state.prepare_idempotency.items():
                request = _withdrawal_by_id(state, withdrawal_id)
                await _upsert_withdrawal_request(
                    connection=connection,
                    request=request,
                    idempotency_key=idempotency_key,
                )
            for operation, entries in (
                ("prepare", state.prepare_idempotency),
                ("approve", state.approve_idempotency),
            ):
                for idempotency_key, withdrawal_id in entries.items():
                    _ = await connection.execute(
                        text(
                            """
                            INSERT INTO withdrawal_idempotency (
                                operation, idempotency_key, withdrawal_id, created_at
                            ) VALUES (:operation, :idempotency_key, :withdrawal_id, now())
                            ON CONFLICT (operation, idempotency_key) DO UPDATE SET
                                withdrawal_id = EXCLUDED.withdrawal_id
                            """
                        ),
                        {
                            "operation": operation,
                            "idempotency_key": idempotency_key,
                            "withdrawal_id": withdrawal_id,
                        },
                    )

    async def load_withdrawal_state(self) -> PersistedWithdrawalState:
        engine = self._require_engine()
        async with engine.connect() as connection:
            requests_result = await connection.execute(
                text("SELECT * FROM withdrawal_requests")
            )
            events_result = await connection.execute(
                text(
                    """
                    SELECT withdrawal_id, status, detail, created_at
                    FROM withdrawal_events ORDER BY id
                    """
                )
            )
            idempotency_result = await connection.execute(
                text(
                    """
                    SELECT operation, idempotency_key, withdrawal_id
                    FROM withdrawal_idempotency
                    """
                )
            )
            events_by_request: dict[UUID, list[WithdrawalEvent]] = {}
            for row in events_result.mappings():
                values = cast("dict[str, object]", dict(row))
                withdrawal_id = UUID(str(values["withdrawal_id"]))
                detail = _json_mapping(values["detail"]) if values["detail"] is not None else {}
                events_by_request.setdefault(withdrawal_id, []).append(
                    WithdrawalEvent.model_validate(
                        {
                            "status": values["status"],
                            "actor": detail.get("actor", "local-operator"),
                            "reason": detail.get("reason"),
                            "created_at": _timestamp_string(values["created_at"]),
                        }
                    )
                )
            requests: list[WithdrawalRequest] = []
            for row in requests_result.mappings():
                values = cast("dict[str, object]", dict(row))
                withdrawal_id = UUID(str(values["id"]))
                requests.append(
                    _withdrawal_request_from_row(
                        row=values,
                        events=events_by_request.get(withdrawal_id, []),
                    )
                )
            prepare_idempotency: dict[str, UUID] = {}
            approve_idempotency: dict[str, UUID] = {}
            for row in idempotency_result.mappings():
                values = cast("dict[str, object]", dict(row))
                target = (
                    prepare_idempotency
                    if values["operation"] == "prepare"
                    else approve_idempotency
                )
                target[str(values["idempotency_key"])] = UUID(str(values["withdrawal_id"]))
        return PersistedWithdrawalState(
            requests=requests,
            prepare_idempotency=prepare_idempotency,
            approve_idempotency=approve_idempotency,
        )

    async def _write_cache(
        self,
        *,
        redis_client: RedisClient,
        quotes: list[MarketQuote],
        books: list[OrderBook],
    ) -> None:
        async with redis_client.pipeline(transaction=True) as pipeline:
            for quote in quotes:
                _ = pipeline.setex(
                    market_quote_cache_key(quote),
                    self._settings.cache_ttl_seconds,
                    quote.model_dump_json(),
                )
            for book in books:
                _ = pipeline.setex(
                    market_book_cache_key(book),
                    self._settings.cache_ttl_seconds,
                    book.model_dump_json(),
                )
            _ = await pipeline.execute()

    async def _load_cached_funding_rates(self) -> list[FundingRate] | None:
        redis_client = self._require_redis()
        keys = [key async for key in redis_client.scan_iter(match="funding:*")]
        if not keys:
            return None
        payloads = await redis_client.mget(keys)
        if any(payload is None for payload in payloads):
            return None
        return [
            FundingRate.model_validate_json(payload)
            for payload in payloads
            if payload is not None
        ]

    async def _load_cached(self) -> PersistedMarketData | None:
        redis_client = self._require_redis()
        quote_keys = [key async for key in redis_client.scan_iter(match="market:*")]
        if not quote_keys:
            return None
        book_keys = [key async for key in redis_client.scan_iter(match="book:*")]
        quote_payloads = await redis_client.mget(quote_keys)
        book_payloads = await redis_client.mget(book_keys) if book_keys else []
        quotes = [
            MarketQuote.model_validate_json(payload)
            for payload in quote_payloads
            if payload is not None
        ]
        books = [
            OrderBook.model_validate_json(payload)
            for payload in book_payloads
            if payload is not None
        ]
        return PersistedMarketData(quotes=quotes, books=books) if quotes else None

    async def _load_database_quotes(self) -> PersistedMarketData | None:
        engine = self._require_engine()
        async with engine.connect() as connection:
            result = await connection.execute(
                text(
                    """
                    SELECT DISTINCT ON (e.code, s.canonical_symbol)
                        e.code AS exchange, s.canonical_symbol AS symbol,
                        m.bid, m.bid_qty, m.ask, m.ask_qty, m.last, m.volume_24h,
                        m.source_timestamp, m.received_timestamp, m.latency_ms, m.status
                    FROM market_snapshots AS m
                    JOIN exchanges AS e ON e.id = m.exchange_id
                    JOIN exchange_symbols AS s ON s.id = m.symbol_id
                    ORDER BY e.code, s.canonical_symbol, m.received_timestamp DESC
                    """
                )
            )
            quotes = [
                MarketQuote.model_validate(cast("object", dict(row)))
                for row in result.mappings()
            ]
        return PersistedMarketData(quotes=quotes, books=[]) if quotes else None

    def _require_engine(self) -> AsyncEngine:
        if self._engine is None:
            message = "market persistence has not been started"
            raise RuntimeError(message)
        return self._engine

    def _require_redis(self) -> RedisClient:
        if self._redis is None:
            message = "market persistence has not been started"
            raise RuntimeError(message)
        return self._redis


async def _upsert_exchange(*, connection: AsyncConnection, quote: MarketQuote) -> UUID:
    exchange_id = uuid5(_EXCHANGE_NAMESPACE, quote.exchange)
    result = await connection.execute(
        text(
            """
            INSERT INTO exchanges (
                id, code, name, enabled, market_data_enabled, trading_enabled,
                withdrawal_enabled, status, last_latency_ms, last_error
            ) VALUES (
                :id, :code, :name, TRUE, TRUE, FALSE, FALSE, :status, :latency_ms, NULL
            ) ON CONFLICT (code) DO UPDATE SET
                status = EXCLUDED.status,
                last_latency_ms = EXCLUDED.last_latency_ms,
                last_error = NULL,
                updated_at = now()
            RETURNING id
            """
        ),
        {
            "id": exchange_id,
            "code": quote.exchange,
            "name": quote.exchange.title(),
            "status": quote.status.value,
            "latency_ms": quote.latency_ms,
        },
    )
    return cast("UUID", result.scalar_one())


def _levels_json(levels: list[OrderBookLevel]) -> str:
    """Serialise levels as [[price, quantity], ...] strings, preserving Decimal precision."""
    return json.dumps([[str(level.price), str(level.quantity)] for level in levels])


async def _symbol_id(
    *,
    connection: AsyncConnection,
    exchange: str,
    symbol: str,
) -> UUID | None:
    """Existing symbol row id; None when the quote writer has not created it yet.

    The id is derived the same way as in `_upsert_symbol`, but this only reads: depth must never
    create rows the quote path owns, and the foreign key would reject an invented id anyway.
    """
    symbol_id = uuid5(_EXCHANGE_NAMESPACE, f"{exchange}:{symbol}")
    result = await connection.execute(
        text("SELECT 1 FROM exchange_symbols WHERE id = :id"),
        {"id": symbol_id},
    )
    return symbol_id if result.first() is not None else None


async def _upsert_symbol(
    *,
    connection: AsyncConnection,
    exchange_id: UUID,
    quote: MarketQuote,
) -> UUID:
    symbol_id = uuid5(_EXCHANGE_NAMESPACE, f"{quote.exchange}:{quote.symbol}")
    base_asset, quote_asset = quote.symbol.split("/", maxsplit=1)
    result = await connection.execute(
        text(
            """
            INSERT INTO exchange_symbols (
                id, exchange_id, canonical_symbol, exchange_symbol, base_asset, quote_asset,
                active
            ) VALUES (
                :id, :exchange_id, :canonical_symbol, :exchange_symbol, :base_asset,
                :quote_asset, TRUE
            ) ON CONFLICT (exchange_id, canonical_symbol) DO UPDATE SET
                active = TRUE,
                updated_at = now()
            RETURNING id
            """
        ),
        {
            "id": symbol_id,
            "exchange_id": exchange_id,
            "canonical_symbol": quote.symbol,
            "exchange_symbol": quote.symbol.replace("/", ""),
            "base_asset": base_asset,
            "quote_asset": quote_asset,
        },
    )
    return cast("UUID", result.scalar_one())


def _snapshot_values(
    *,
    quote: MarketQuote,
    exchange_id: UUID,
    symbol_id: UUID,
) -> dict[str, object]:
    return {
        "exchange_id": exchange_id,
        "symbol_id": symbol_id,
        "bid": quote.bid,
        "bid_qty": quote.bid_qty,
        "ask": quote.ask,
        "ask_qty": quote.ask_qty,
        "last": quote.last,
        "volume_24h": quote.volume_24h,
        "source_timestamp": quote.source_timestamp,
        "received_timestamp": quote.received_timestamp,
        "latency_ms": quote.latency_ms,
        "status": quote.status.value,
    }


def _opportunity_values(opportunity: ArbitrageOpportunity) -> dict[str, object]:
    fx_rate = opportunity.fx_rate
    return {
        "id": opportunity.id,
        "symbol": opportunity.symbol,
        "trade_amount": opportunity.trade_amount,
        "buy_exchange": opportunity.buy_exchange,
        "sell_exchange": opportunity.sell_exchange,
        "strategy_type": opportunity.strategy_type,
        "buy_vwap": opportunity.buy_vwap,
        "sell_vwap": opportunity.sell_vwap,
        "gross_spread_pct": opportunity.gross_spread_pct,
        "costs": opportunity.costs.model_dump_json(),
        "estimated_profit": opportunity.estimated_profit,
        "estimated_profit_pct": opportunity.estimated_profit_pct,
        "common_networks": json.dumps(opportunity.common_networks),
        "fx_pair": fx_rate.pair if fx_rate is not None else None,
        "fx_rate": fx_rate.rate if fx_rate is not None else None,
        "fx_source": fx_rate.source if fx_rate is not None else None,
        "fx_as_of": fx_rate.as_of if fx_rate is not None else None,
        "estimated_fields": json.dumps(opportunity.estimated_fields),
        "calculation_version": opportunity.calculation_version,
        "detected_at": opportunity.detected_at,
    }


def market_quote_cache_key(quote: MarketQuote) -> str:
    return f"market:{quote.exchange}:{quote.symbol}"


def market_book_cache_key(book: OrderBook) -> str:
    return f"book:{book.exchange}:{book.symbol}"


def funding_rate_cache_key(rate: FundingRate) -> str:
    return f"funding:{rate.exchange}:{rate.symbol}"


def _withdrawal_by_id(
    state: PersistedWithdrawalState,
    withdrawal_id: UUID,
) -> WithdrawalRequest:
    for request in state.requests:
        if request.id == withdrawal_id:
            return request
    message = "withdrawal idempotency references an unknown request"
    raise ValueError(message)


async def _upsert_withdrawal_request(
    *,
    connection: AsyncConnection,
    request: WithdrawalRequest,
    idempotency_key: str,
) -> None:
    _ = await connection.execute(
        text(
            """
            INSERT INTO withdrawal_requests (
                id, source_exchange, destination_exchange, asset, network, amount,
                whitelist_id, status, fee, net_amount, txid, failure_reason,
                approval_expires_at, idempotency_key, created_at, updated_at
            ) VALUES (
                :id, :source_exchange, :destination_exchange, :asset, :network, :amount,
                :whitelist_id, :status, :fee, :net_amount, :txid, :failure_reason,
                CAST(:approval_expires_at AS timestamptz), :idempotency_key,
                CAST(:created_at AS timestamptz), CAST(:updated_at AS timestamptz)
            ) ON CONFLICT (id) DO UPDATE SET
                status = EXCLUDED.status,
                fee = EXCLUDED.fee,
                net_amount = EXCLUDED.net_amount,
                txid = EXCLUDED.txid,
                failure_reason = EXCLUDED.failure_reason,
                approval_expires_at = EXCLUDED.approval_expires_at,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {
            **request.model_dump(exclude={"events"}),
            "idempotency_key": idempotency_key,
            "approval_expires_at": _timestamp_value(request.approval_expires_at),
            "created_at": _timestamp_value(request.created_at),
            "updated_at": _timestamp_value(request.updated_at),
        },
    )
    for event_index, event in enumerate(request.events):
        _ = await connection.execute(
            text(
                """
                INSERT INTO withdrawal_events (
                    withdrawal_id, event_index, status, detail, created_at
                ) VALUES (
                    :withdrawal_id, :event_index, :status,
                    CAST(:detail AS jsonb), CAST(:created_at AS timestamptz)
                ) ON CONFLICT (withdrawal_id, event_index) DO NOTHING
                """
            ),
            {
                "withdrawal_id": request.id,
                "event_index": event_index,
                "status": event.status.value,
                "detail": _json_value({"actor": event.actor, "reason": event.reason}),
                "created_at": _timestamp_value(event.created_at),
            },
        )


def _withdrawal_request_from_row(
    *,
    row: dict[str, object],
    events: list[WithdrawalEvent],
) -> WithdrawalRequest:
    return WithdrawalRequest.model_validate(
        {
            "id": row["id"],
            "source_exchange": row["source_exchange"],
            "destination_exchange": row["destination_exchange"],
            "asset": row["asset"],
            "network": row["network"],
            "amount": row["amount"],
            "whitelist_id": row["whitelist_id"],
            "status": row["status"],
            "fee": row["fee"],
            "net_amount": row["net_amount"],
            "txid": row["txid"],
            "failure_reason": row["failure_reason"],
            "approval_expires_at": _timestamp_string(row["approval_expires_at"]),
            "created_at": _timestamp_string(row["created_at"]),
            "updated_at": _timestamp_string(row["updated_at"]),
            "events": events,
        }
    )


def _timestamp_string(value: object) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def _timestamp_value(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value is not None else None


def _json_value(value: object) -> str:
    return json.dumps(value, separators=(",", ":"))


def _value_type(value: object) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, str):
        return "decimal"
    return "string"


def _runtime_setting_values(
    settings: RuntimeSettings,
) -> list[tuple[str, str | int | bool, str]]:
    return [
        ("market_stale_ms", settings.market_stale_ms, "int"),
        ("default_trade_amount", str(settings.default_trade_amount), "decimal"),
        ("min_profit_pct", str(settings.min_profit_pct), "decimal"),
        ("safety_margin_pct", str(settings.safety_margin_pct), "decimal"),
        ("telegram_enabled", settings.telegram_enabled, "bool"),
        ("trading_enabled", settings.trading_enabled, "bool"),
        ("withdrawal_enabled", settings.withdrawal_enabled, "bool"),
        ("emergency_stop", settings.emergency_stop, "bool"),
    ]


def _paper_strategy_values(state: PaperStrategyState) -> dict[str, str]:
    return {
        "funding_settings": _json_value(state.funding_settings.model_dump(mode="json")),
        "inventory_settings": _json_value(state.inventory_settings.model_dump(mode="json")),
        "inventory_balances": _json_value(
            [balance.model_dump(mode="json") for balance in state.inventory_balances]
        ),
        "inventory_executions": _json_value(
            [execution.model_dump(mode="json") for execution in state.inventory_executions]
        ),
        "idempotency_keys": _json_value(
            {key: str(value) for key, value in state.idempotency_keys.items()}
        ),
    }


def _json_list(value: object) -> list[object]:
    if not isinstance(value, list):
        message = "persisted strategy value must be a list"
        raise TypeError(message)
    return cast("list[object]", value)


def _json_mapping(value: object) -> dict[object, object]:
    if not isinstance(value, dict):
        message = "persisted strategy value must be an object"
        raise TypeError(message)
    return cast("dict[object, object]", value)
