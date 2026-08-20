import logging
from dataclasses import dataclass
from enum import StrEnum
from socket import create_connection
from threading import Lock
from time import perf_counter
from typing import ClassVar
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.routing import APIRoute
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.middleware.base import RequestResponseEndpoint

from arbiscope.models import ExchangeInfo, ExchangeStatus, MarketQuote, utc_now
from arbiscope.responses import HealthPayload
from arbiscope.store import InMemoryStore
from arbiscope.structured_logging import configure_structured_logging

type RequestMetricKey = tuple[str, str, str]


class DependencyStatus(StrEnum):
    OK = "ok"
    DOWN = "down"


class ReadinessStatus(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"


class DependencySettings(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(extra="ignore")

    database_host: str | None = Field(default=None, validation_alias="DATABASE_HOST")
    database_port: int = Field(default=5432, ge=1, le=65535, validation_alias="DATABASE_PORT")
    redis_host: str | None = Field(default=None, validation_alias="REDIS_HOST")
    redis_port: int = Field(default=6379, ge=1, le=65535, validation_alias="REDIS_PORT")
    dependency_timeout_seconds: float = Field(
        default=0.2,
        gt=0,
        validation_alias="DEPENDENCY_TIMEOUT_SECONDS",
    )
    min_healthy_collectors: int = Field(
        default=4,
        ge=1,
        validation_alias="MIN_HEALTHY_COLLECTORS",
    )
    max_collection_age_seconds: float = Field(
        default=120.0,
        gt=0,
        validation_alias="MAX_COLLECTION_AGE_SECONDS",
    )
    # Only meaningful when a collector is supposed to be running. With neither enabled — tests,
    # fixture-only development — the seeded store never advances and the check would report a
    # permanent outage that does not exist.
    market_data_enabled: bool = Field(
        default=False,
        validation_alias="PUBLIC_MARKET_DATA_ENABLED",
    )
    websocket_enabled: bool = Field(
        default=False,
        validation_alias="PUBLIC_MARKET_WEBSOCKET_ENABLED",
    )

    @property
    def collection_expected(self) -> bool:
        return self.market_data_enabled or self.websocket_enabled


@dataclass(frozen=True, slots=True)
class DependencySnapshot:
    database: DependencyStatus
    redis: DependencyStatus


@dataclass(frozen=True, slots=True)
class RequestMetricSnapshot:
    method: str
    route: str
    status: str
    count: int
    total_seconds: float


class RequestMetrics:
    def __init__(self) -> None:
        self._counts: dict[RequestMetricKey, int] = {}
        self._durations: dict[RequestMetricKey, float] = {}
        self._lock: Lock = Lock()

    def record(self, *, method: str, route: str, status: int, duration_seconds: float) -> None:
        key = (method, route, str(status))
        with self._lock:
            self._counts[key] = self._counts.get(key, 0) + 1
            self._durations[key] = self._durations.get(key, 0.0) + duration_seconds

    def snapshot(self) -> list[RequestMetricSnapshot]:
        with self._lock:
            return [
                RequestMetricSnapshot(
                    method=method,
                    route=route,
                    status=status,
                    count=count,
                    total_seconds=self._durations[(method, route, status)],
                )
                for (method, route, status), count in sorted(self._counts.items())
            ]


def install_request_metrics(app: FastAPI, metrics: RequestMetrics) -> None:
    logger = configure_structured_logging()

    @app.middleware("http")
    async def collect_request_metrics(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        started = perf_counter()
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        try:
            response = await call_next(request)
        except Exception:
            _record_request(
                logger=logger,
                metrics=metrics,
                request=request,
                request_id=request_id,
                status=500,
                duration_seconds=perf_counter() - started,
                error_code="INTERNAL_ERROR",
            )
            raise
        _record_request(
            logger=logger,
            metrics=metrics,
            request=request,
            request_id=request_id,
            status=response.status_code,
            duration_seconds=perf_counter() - started,
            error_code=None,
        )
        return response


def _record_request(
    *,
    logger: logging.Logger,
    metrics: RequestMetrics,
    request: Request,
    request_id: str,
    status: int,
    duration_seconds: float,
    error_code: str | None,
) -> None:
    metrics.record(
        method=request.method,
        route=_route_label(request),
        status=status,
        duration_seconds=duration_seconds,
    )
    logger.info(
        "api request completed",
        extra={
            "request_id": request_id,
            "event": "api_request",
            "latency_ms": round(duration_seconds * 1000, 3),
            "error_code": error_code,
        },
    )


def health_payload(*, app_store: InMemoryStore, check_dependencies: bool) -> HealthPayload:
    active, degraded, stale = app_store.health()
    settings = DependencySettings()
    dependencies = (
        dependency_snapshot(settings=settings)
        if check_dependencies
        else DependencySnapshot(database=DependencyStatus.OK, redis=DependencyStatus.OK)
    )
    # Venue status alone cannot see a dead collector: it reports the last attempt's outcome and
    # stays HEALTHY forever once the task is gone. Collection age is what actually moves.
    collection_age = max(
        (utc_now() - app_store.collected_at).total_seconds(),
        0.0,
    )
    collecting = (
        collection_age <= settings.max_collection_age_seconds
        if settings.collection_expected
        else True
    )
    ready = (
        dependencies.database == DependencyStatus.OK
        and dependencies.redis == DependencyStatus.OK
        and active >= settings.min_healthy_collectors
        and collecting
    )
    return HealthPayload(
        status=ReadinessStatus.OK.value if ready else ReadinessStatus.DEGRADED.value,
        database=dependencies.database.value,
        redis=dependencies.redis.value,
        active_collectors=active,
        degraded_collectors=degraded,
        stale_market_count=stale,
        collection_age_seconds=round(collection_age, 1),
    )


def readiness_status_code(payload: HealthPayload) -> int:
    return 200 if payload.status == ReadinessStatus.OK.value else 503


def dependency_snapshot(*, settings: DependencySettings) -> DependencySnapshot:
    return DependencySnapshot(
        database=_dependency_status(
            host=settings.database_host,
            port=settings.database_port,
            timeout_seconds=settings.dependency_timeout_seconds,
        ),
        redis=_dependency_status(
            host=settings.redis_host,
            port=settings.redis_port,
            timeout_seconds=settings.dependency_timeout_seconds,
        ),
    )


def prometheus_metrics(app_store: InMemoryStore, request_metrics: RequestMetrics) -> str:
    dependencies = dependency_snapshot(settings=DependencySettings())
    market = app_store.latest_market(
        symbol="BTC/USDT",
        trade_amount=app_store.settings.default_trade_amount,
        include_stale=True,
    )
    request_snapshot = request_metrics.snapshot()
    opportunities = app_store.opportunities(
        symbol="BTC/USDT",
        trade_amount=app_store.settings.default_trade_amount,
        valid_only=False,
        limit=100,
    )
    lines = [
        "# HELP exchange_up Exchange enabled and healthy status by exchange.",
        "# TYPE exchange_up gauge",
        *_exchange_lines(app_store.exchanges()),
        "# HELP db_up Database dependency readiness status.",
        "# TYPE db_up gauge",
        f"db_up {_up_value(dependencies.database)}",
        "# HELP redis_up Redis dependency readiness status.",
        "# TYPE redis_up gauge",
        f"redis_up {_up_value(dependencies.redis)}",
        "# HELP api_requests_total API request count by method, route, and status.",
        "# TYPE api_requests_total counter",
        *_api_request_count_lines(request_snapshot),
        (
            "# HELP api_request_duration_seconds "
            "API request duration by method, route, and status."
        ),
        "# TYPE api_request_duration_seconds summary",
        *_api_request_duration_lines(request_snapshot),
        "# HELP market_stale_ratio Current stale quote ratio by exchange.",
        "# TYPE market_stale_ratio gauge",
        *_stale_ratio_lines(market.items),
        "# HELP opportunity_count Current opportunity count by symbol and validity.",
        "# TYPE opportunity_count gauge",
        (
            'opportunity_count{symbol="BTC/USDT",valid="true"} '
            f"{sum(1 for item in opportunities if item.valid)}"
        ),
        (
            'opportunity_count{symbol="BTC/USDT",valid="false"} '
            f"{sum(1 for item in opportunities if not item.valid)}"
        ),
        "# HELP ws_clients Connected WebSocket clients by endpoint.",
        "# TYPE ws_clients gauge",
        'ws_clients{endpoint="/ws/markets"} 0',
        'ws_clients{endpoint="/ws/opportunities"} 0',
    ]
    return "\n".join(lines) + "\n"


def _exchange_lines(exchanges: list[ExchangeInfo]) -> list[str]:
    return [
        (
            f'exchange_up{{exchange="{item.code}",status="{item.status}"}} '
            f"{1 if item.enabled and item.status == 'HEALTHY' else 0}"
        )
        for item in exchanges
    ]


def _api_request_count_lines(metrics: list[RequestMetricSnapshot]) -> list[str]:
    return [
        (
            f'api_requests_total{{method="{item.method}",route="{item.route}",'
            f'status="{item.status}"}} {item.count}'
        )
        for item in metrics
    ]


def _api_request_duration_lines(metrics: list[RequestMetricSnapshot]) -> list[str]:
    return [
        (
            f'api_request_duration_seconds_count{{method="{item.method}",route="{item.route}",'
            f'status="{item.status}"}} {item.count}'
        )
        for item in metrics
    ] + [
        (
            f'api_request_duration_seconds_sum{{method="{item.method}",route="{item.route}",'
            f'status="{item.status}"}} {item.total_seconds:.6f}'
        )
        for item in metrics
    ]


def _dependency_status(
    *,
    host: str | None,
    port: int,
    timeout_seconds: float,
) -> DependencyStatus:
    if host is None or host == "":
        return DependencyStatus.OK
    try:
        with create_connection((host, port), timeout=timeout_seconds):
            return DependencyStatus.OK
    except OSError:
        return DependencyStatus.DOWN


def _stale_ratio_lines(quotes: list[MarketQuote]) -> list[str]:
    return [
        (
            f'market_stale_ratio{{exchange="{item.exchange}"}} '
            f"{1 if item.status == ExchangeStatus.STALE else 0}"
        )
        for item in quotes
    ]


def _up_value(status: DependencyStatus) -> int:
    match status:
        case DependencyStatus.OK:
            return 1
        case DependencyStatus.DOWN:
            return 0


def _route_label(request: Request) -> str:
    route = request.scope.get("route")
    if isinstance(route, APIRoute):
        return route.path
    return request.url.path
