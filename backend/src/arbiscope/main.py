import logging
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import timedelta

import anyio
import httpx2
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from arbiscope.api_guards import (
    AuthSettings,
    RateLimitSettings,
    SlidingWindowRateLimiter,
    install_api_guards,
)
from arbiscope.market_persistence import MarketPersistence, MarketPersistenceSettings
from arbiscope.models import utc_now
from arbiscope.observability import RequestMetrics, install_request_metrics
from arbiscope.public_funding_collector import (
    PublicFundingCollectorSettings,
    collect_public_funding_rates,
)
from arbiscope.public_market_collector import (
    PUBLIC_MARKET_ENDPOINTS,
    CollectedMarket,
    CollectionFailure,
    PublicMarketCollectorSettings,
    PublicMarketEndpoint,
    collect_public_market_endpoint,
    collect_public_markets,
    endpoints_not_streamed,
)
from arbiscope.public_market_websocket import (
    PUBLIC_WEBSOCKET_ENDPOINTS,
    PublicWebSocketMarketCollector,
    PublicWebSocketSettings,
)
from arbiscope.routes_alerts import register_alert_routes
from arbiscope.routes_core import register_core_routes
from arbiscope.routes_executions import register_execution_routes
from arbiscope.routes_funding_strategy import register_funding_strategy_routes
from arbiscope.routes_inventory_strategy import register_inventory_strategy_routes
from arbiscope.routes_observability import register_observability_routes
from arbiscope.routes_settings import register_settings_routes
from arbiscope.routes_withdrawals import register_withdrawal_routes
from arbiscope.routes_ws import register_ws_routes
from arbiscope.store import InMemoryStore, store
from arbiscope.structured_logging import configure_structured_logging
from arbiscope.telegram_transport import (
    OperationsCriticalTelegramSettings,
    OperationsWarningTelegramSettings,
    TelegramSettings,
    TelegramTransport,
)

logger = logging.getLogger(__name__)


def _lifespan(
    app_store: InMemoryStore,
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        _ = configure_structured_logging()
        collector_settings = PublicMarketCollectorSettings()
        websocket_settings = PublicWebSocketSettings()
        funding_collector_settings = PublicFundingCollectorSettings()
        persistence = MarketPersistence(settings=MarketPersistenceSettings())
        async with anyio.create_task_group() as task_group:
            app.state.market_persistence = persistence
            await persistence.start()
            persisted = await persistence.load_latest() if persistence.enabled else None
            if persisted is not None:
                app_store.replace_persisted_market_data(
                    quotes=persisted.quotes,
                    books=persisted.books,
                    restored_at=utc_now(),
                )
            if persistence.enabled:
                await _restore_persisted_state(app_store=app_store, persistence=persistence)
            # The two collectors are complementary, not alternatives: the WebSocket path streams
            # BTC from four venues, while Bithumb, Coinone, Korbit, and the USDT/KRW conversion
            # basis exist only over REST. Running them as either/or dropped those four markets
            # with nothing in the log to say so.
            streamed_codes: set[str] = set()
            if websocket_settings.enabled:
                streamed_codes = {endpoint.code for endpoint in PUBLIC_WEBSOCKET_ENDPOINTS}
                for endpoint in PUBLIC_WEBSOCKET_ENDPOINTS:
                    task_group.start_soon(
                        _run_public_market_websocket,
                        app_store,
                        collector_settings,
                        websocket_settings,
                        persistence,
                        endpoint.code,
                    )
            if collector_settings.enabled:
                rest_endpoints = endpoints_not_streamed(streamed_codes)
                if rest_endpoints:
                    task_group.start_soon(
                        _refresh_public_market_data,
                        app_store,
                        collector_settings,
                        persistence,
                        rest_endpoints,
                    )
            if funding_collector_settings.enabled:
                task_group.start_soon(
                    _refresh_public_funding_rates,
                    app_store,
                    funding_collector_settings,
                    persistence,
                )
            if persistence.enabled:
                task_group.start_soon(
                    _purge_expired_history,
                    persistence,
                    persistence.retention_interval_seconds,
                )
                task_group.start_soon(_roll_up_premium_minutes, app_store, persistence)
            try:
                yield
            finally:
                task_group.cancel_scope.cancel()
                await persistence.close()

    return lifespan


async def _restore_persisted_state(
    *,
    app_store: InMemoryStore,
    persistence: MarketPersistence,
) -> None:
    """Rehydrate exchanges, settings, alerts, audit, PAPER strategy, funding, withdrawals."""
    exchange_flags = await persistence.load_exchange_flags()
    if exchange_flags:
        app_store.replace_persisted_exchange_flags(exchange_flags)
    application_state = await persistence.load_application_state(defaults=app_store.settings)
    app_store.replace_persisted_application_state(
        settings=application_state.settings,
        alert_rules=application_state.alert_rules,
        alert_history=application_state.alert_history,
        audit_logs=application_state.audit_logs,
    )
    paper_strategy_state = await persistence.load_paper_strategy_state()
    if paper_strategy_state is not None:
        app_store.replace_persisted_paper_strategy_state(paper_strategy_state)
    funding_rates = await persistence.load_funding_rates()
    if funding_rates:
        app_store.replace_persisted_funding_rates(funding_rates)
    else:
        await persistence.save_funding_rates(app_store.funding_rates())
    app_store.replace_persisted_withdrawal_state(await persistence.load_withdrawal_state())


async def _refresh_public_market_data(
    app_store: InMemoryStore,
    settings: PublicMarketCollectorSettings,
    persistence: MarketPersistence,
    endpoints: Sequence[PublicMarketEndpoint] = PUBLIC_MARKET_ENDPOINTS,
) -> None:
    while True:
        collected, failures = await collect_public_markets(endpoints)
        # Merge rather than replace: this loop may now be collecting only the endpoints the
        # WebSocket path does not stream, and replacing would erase the streamed venues on
        # every cycle. A venue that stops responding ages out through the staleness rules
        # instead of vanishing, which is what the WebSocket path already does.
        app_store.merge_collected_market_data(
            collected=collected,
            failures=failures,
            collected_at=utc_now(),
        )
        if persistence.enabled and collected:
            try:
                await persistence.write_latest(
                    quotes=[item.quote for item in collected],
                    books=[item.book for item in collected],
                )
                # Depth throttles itself to its own sample interval, so calling it every cycle
                # is cheap and keeps the cadence in one place.
                _ = await persistence.write_depth(
                    books=[item.book for item in collected],
                    now=utc_now(),
                )
                await _record_opportunity_history(app_store=app_store, persistence=persistence)
            # Broad on purpose: this loop must outlive any transient failure. A driver
            # error during connect (asyncpg CannotConnectNowError while Postgres is in
            # recovery) is not a SQLAlchemyError, escaped the narrow handler, and took
            # the whole task group down while uvicorn kept serving stale data.
            except Exception:
                logger.exception("market persistence write failed")
        await anyio.sleep(settings.refresh_interval_seconds)


async def _record_opportunity_history(
    *,
    app_store: InMemoryStore,
    persistence: MarketPersistence,
) -> None:
    """Append the currently valid opportunities so the premium trend is queryable."""
    for symbol in app_store.tracked_symbols():
        await persistence.save_opportunities(
            app_store.opportunities(
                symbol=symbol,
                trade_amount=app_store.settings.default_trade_amount,
            ),
        )


async def _purge_expired_history(
    persistence: MarketPersistence, interval_seconds: float
) -> None:
    """Enforce the retention windows so history cannot grow without bound."""
    while True:
        try:
            deleted = await persistence.purge_expired(now=utc_now())
        except Exception:
            logger.exception("history retention purge failed")
        else:
            if any(deleted.values()):
                logger.info("history retention purge removed rows", extra={"deleted": deleted})
        await anyio.sleep(interval_seconds)


async def _roll_up_premium_minutes(
    app_store: InMemoryStore,
    persistence: MarketPersistence,
) -> None:
    """Fold snapshots into the durable per-minute premium record.

    The first pass covers the whole snapshot retention window so a restart backfills everything
    still on disk; after that a short overlapping window is enough, and re-running is safe
    because the rollup upserts on `(bucket, base_asset)`.
    """
    window = timedelta(days=persistence.snapshot_retention_days)
    while True:
        for symbol in app_store.tracked_symbols():
            try:
                rows = await persistence.roll_up_premium_minutes(
                    symbol=symbol,
                    since=utc_now() - window,
                )
            except Exception:
                logger.exception("premium rollup failed", extra={"symbol": symbol})
            else:
                if rows:
                    logger.info(
                        "premium rollup wrote minutes",
                        extra={"symbol": symbol, "rows": rows},
                    )
        window = timedelta(minutes=10)
        await anyio.sleep(persistence.premium_rollup_interval_seconds)


async def _refresh_public_funding_rates(
    app_store: InMemoryStore,
    settings: PublicFundingCollectorSettings,
    persistence: MarketPersistence,
) -> None:
    while True:
        collected, failures = await collect_public_funding_rates()
        rates = app_store.merge_collected_funding_rates(
            rates=collected,
            failures=failures,
            stale_after_seconds=settings.stale_after_seconds,
            collected_at=utc_now(),
        )
        if failures:
            logger.warning(
                "public funding collection degraded",
                extra={"exchanges": [failure.exchange for failure in failures]},
            )
        if persistence.enabled and rates:
            try:
                await persistence.save_funding_rates(rates)
            except Exception:
                logger.exception("funding persistence write failed")
        await anyio.sleep(settings.refresh_interval_seconds)


async def _run_public_market_websocket(
    app_store: InMemoryStore,
    collector_settings: PublicMarketCollectorSettings,
    websocket_settings: PublicWebSocketSettings,
    persistence: MarketPersistence,
    exchange_code: str,
) -> None:
    endpoint = next(item for item in PUBLIC_WEBSOCKET_ENDPOINTS if item.code == exchange_code)
    rest_endpoint = next(item for item in PUBLIC_MARKET_ENDPOINTS if item.code == exchange_code)

    async def on_collected(collected: CollectedMarket) -> None:
        await _apply_collected_market(
            app_store=app_store,
            persistence=persistence,
            collected=collected,
            failures=[],
        )

    async def on_failure(failure: CollectionFailure) -> None:
        try:
            fallback = await collect_public_market_endpoint(rest_endpoint)
        except (OSError, ValueError, KeyError, httpx2.HTTPError) as error:
            fallback_failures = [
                failure,
                CollectionFailure(exchange=exchange_code, detail=str(error)),
            ]
            app_store.replace_collected_market_data(
                collected=[],
                failures=fallback_failures,
                collected_at=utc_now(),
            )
        else:
            await _apply_collected_market(
                app_store=app_store,
                persistence=persistence,
                collected=fallback,
                failures=[failure],
            )

    if not collector_settings.enabled:
        return
    await PublicWebSocketMarketCollector().run_endpoint(
        endpoint=endpoint,
        on_collected=on_collected,
        on_failure=on_failure,
        settings=websocket_settings,
    )


async def _apply_collected_market(
    *,
    app_store: InMemoryStore,
    persistence: MarketPersistence,
    collected: CollectedMarket,
    failures: list[CollectionFailure],
) -> None:
    app_store.merge_collected_market_data(
        collected=[collected],
        failures=failures,
        collected_at=utc_now(),
    )
    if not persistence.enabled:
        return
    try:
        await persistence.write_latest(quotes=[collected.quote], books=[collected.book])
    except (OSError, RedisError, SQLAlchemyError):
        logger.exception("market persistence write failed")


def create_app(app_store: InMemoryStore = store) -> FastAPI:
    app = FastAPI(
        title="ArbiScope API",
        version="0.1.0",
        lifespan=_lifespan(app_store),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["*"],
    )
    request_metrics = RequestMetrics()
    app.state.telegram_transport = TelegramTransport(settings=TelegramSettings())
    app.state.operations_warning_telegram_transport = TelegramTransport(
        settings=OperationsWarningTelegramSettings().transport_settings()
    )
    app.state.operations_critical_telegram_transport = TelegramTransport(
        settings=OperationsCriticalTelegramSettings().transport_settings()
    )
    install_request_metrics(app=app, metrics=request_metrics)
    # Installed after metrics so rejected requests are still measured.
    install_api_guards(
        app=app,
        auth=AuthSettings(),
        limiter=SlidingWindowRateLimiter(RateLimitSettings()),
    )
    register_observability_routes(
        app=app,
        app_store=app_store,
        request_metrics=request_metrics,
    )
    register_core_routes(app=app, app_store=app_store)
    register_alert_routes(app=app, app_store=app_store)
    register_execution_routes(app=app, app_store=app_store)
    register_funding_strategy_routes(app=app, app_store=app_store)
    register_inventory_strategy_routes(app=app, app_store=app_store)
    register_settings_routes(app=app, app_store=app_store)
    register_withdrawal_routes(app=app, app_store=app_store)
    register_ws_routes(app=app, app_store=app_store)
    return app


app = create_app()
