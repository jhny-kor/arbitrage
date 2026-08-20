from datetime import timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse

from arbiscope.http_utils import RequestIdHeader, error_response, meta
from arbiscope.models import (
    CollectionGap,
    ExchangePatchInput,
    PremiumCoverage,
    PremiumHistoryPoint,
    utc_now,
)
from arbiscope.observability import health_payload
from arbiscope.persistence_runtime import (
    load_opportunity_history,
    load_premium_gaps,
    load_premium_history,
    persist_audit_log,
    persist_exchange_flags,
)
from arbiscope.responses import (
    ExchangesPayload,
    ExchangesResponse,
    FundingResponse,
    HealthResponse,
    InventoryResponse,
    MarketLatestResponse,
    OpportunitiesPayload,
    OpportunitiesResponse,
    OpportunityHistoryPayload,
    OpportunityHistoryResponse,
    PremiumHistoryPayload,
    PremiumHistoryResponse,
)
from arbiscope.store import InMemoryStore

DEFAULT_TRADE_AMOUNT = Decimal(1000)
ZERO = Decimal(0)


def _coverage(
    *,
    window_minutes: int,
    points: list[PremiumHistoryPoint],
    gaps: list[CollectionGap],
) -> PremiumCoverage:
    """How much of the window was actually observed.

    Reported with every series because a collection outage and a quiet market look identical
    once the missing minutes are simply absent from the data.
    """
    observed = len(points)
    if window_minutes == 0:
        ratio = ZERO
    else:
        ratio = Decimal(observed) / Decimal(window_minutes) * Decimal(100)
    return PremiumCoverage(
        window_minutes=window_minutes,
        observed_minutes=observed,
        coverage_pct=ratio.quantize(Decimal("0.01")),
        gaps=gaps,
    )


def register_history_routes(app: FastAPI) -> None:
    """The two time-series reads.

    They answer different questions and both are needed: `opportunities/history` is when a trade
    actually cleared its costs, `markets/premium-history` is what the market offered regardless.
    The first is empty whenever nothing was tradeable, which is precisely when you still want
    to see how close it came.
    """

    @app.get("/api/v1/opportunities/history")
    async def opportunity_history(
        request: Request,
        request_id: RequestIdHeader = None,
        symbol: Annotated[str, Query()] = "BTC/USDT",
        hours: Annotated[int, Query(ge=1, le=8760)] = 24,
        limit: Annotated[int, Query(ge=1, le=1000)] = 500,
    ) -> OpportunityHistoryResponse:
        """Recorded valid opportunities, for charting when a trade was actionable."""
        items = await load_opportunity_history(
            request,
            symbol=symbol,
            since=utc_now() - timedelta(hours=hours),
            limit=limit,
        )
        return OpportunityHistoryResponse(
            data=OpportunityHistoryPayload(symbol=symbol, items=items),
            meta=meta(request=request, request_id=request_id),
        )

    @app.get("/api/v1/markets/premium-history")
    async def premium_history(
        request: Request,
        request_id: RequestIdHeader = None,
        symbol: Annotated[str, Query()] = "BTC/USDT",
        hours: Annotated[int, Query(ge=1, le=8760)] = 24,
        limit: Annotated[int, Query(ge=1, le=5000)] = 1440,
    ) -> PremiumHistoryResponse:
        """Per-minute premium, whether or not it was tradeable, with observation coverage."""
        since = utc_now() - timedelta(hours=hours)
        points = await load_premium_history(
            request,
            symbol=symbol,
            since=since,
            limit=limit,
        )
        gaps = await load_premium_gaps(request, symbol=symbol, since=since)
        return PremiumHistoryResponse(
            data=PremiumHistoryPayload(
                symbol=symbol,
                items=points,
                coverage=_coverage(window_minutes=hours * 60, points=points, gaps=gaps),
            ),
            meta=meta(request=request, request_id=request_id),
        )


def register_core_routes(app: FastAPI, app_store: InMemoryStore) -> None:
    register_history_routes(app)

    @app.get("/api/v1/health")
    async def health(request: Request, request_id: RequestIdHeader = None) -> HealthResponse:
        return HealthResponse(
            data=health_payload(app_store=app_store, check_dependencies=False),
            meta=meta(request=request, request_id=request_id),
        )

    @app.get("/api/v1/exchanges")
    async def exchanges(
        request: Request,
        request_id: RequestIdHeader = None,
        enabled: Annotated[bool | None, Query()] = None,
        status: Annotated[str | None, Query()] = None,
        market_data_enabled: Annotated[bool | None, Query()] = None,
    ) -> ExchangesResponse:
        items = [
            item
            for item in app_store.exchanges()
            if (enabled is None or item.enabled == enabled)
            and (status is None or item.status == status)
            and (market_data_enabled is None or item.market_data_enabled == market_data_enabled)
        ]
        return ExchangesResponse(
            data=ExchangesPayload(items=items),
            meta=meta(request=request, request_id=request_id),
        )

    @app.patch("/api/v1/exchanges/{code}", response_model=None)
    async def patch_exchange(
        code: str,
        payload: ExchangePatchInput,
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> ExchangesResponse | JSONResponse:
        before = next((item for item in app_store.exchanges() if item.code == code), None)
        exchange = app_store.update_exchange(code=code, payload=payload)
        if exchange is None:
            return error_response(
                request=request,
                request_id=request_id,
                status_code=404,
                code="NOT_FOUND",
                message="Exchange not found.",
            )
        audit_log = app_store.audit.append(
            action="exchange.update",
            resource_type="exchange",
            resource_id=code,
            request_id=request_id or request.headers.get("X-Request-ID"),
            before={"market_data_enabled": str(before.market_data_enabled)}
            if before is not None
            else None,
            after={"market_data_enabled": str(exchange.market_data_enabled)},
        )
        await persist_audit_log(request, audit_log)
        await persist_exchange_flags(request, exchange)
        return ExchangesResponse(
            data=ExchangesPayload(items=[exchange]),
            meta=meta(request=request, request_id=request_id),
        )

    @app.get("/api/v1/markets/latest")
    async def latest_market(
        request: Request,
        request_id: RequestIdHeader = None,
        symbol: Annotated[str, Query()] = "BTC/USDT",
        trade_amount: Annotated[Decimal, Query(gt=0)] = DEFAULT_TRADE_AMOUNT,
        include_stale: Annotated[bool, Query()] = False,
        exchanges: Annotated[str | None, Query()] = None,
    ) -> MarketLatestResponse:
        snapshot = app_store.latest_market(
            symbol=symbol,
            trade_amount=trade_amount,
            include_stale=include_stale,
            requested_codes=_exchange_codes(exchanges),
        )
        return MarketLatestResponse(
            data=snapshot,
            meta=meta(request=request, request_id=request_id),
        )

    @app.get("/api/v1/opportunities")
    async def opportunities(
        request: Request,
        request_id: RequestIdHeader = None,
        symbol: Annotated[str, Query()] = "BTC/USDT",
        trade_amount: Annotated[Decimal, Query(gt=0)] = DEFAULT_TRADE_AMOUNT,
        min_profit_pct: Annotated[Decimal | None, Query()] = None,
        strategy_type: Annotated[Literal["TRANSFER", "FUNDING"] | None, Query()] = None,
        valid_only: Annotated[bool, Query()] = False,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> OpportunitiesResponse:
        return OpportunitiesResponse(
            data=OpportunitiesPayload(
                items=app_store.opportunities(
                    symbol=symbol,
                    trade_amount=trade_amount,
                    strategy_type=strategy_type,
                    min_profit_pct=min_profit_pct,
                    valid_only=valid_only,
                    limit=limit,
                ),
            ),
            meta=meta(request=request, request_id=request_id),
        )

    @app.get("/api/v1/funding")
    async def funding(
        request: Request,
        request_id: RequestIdHeader = None,
        symbol: Annotated[str, Query()] = "BTC/USDT",
    ) -> FundingResponse:
        return FundingResponse(
            data=app_store.funding(symbol=symbol),
            meta=meta(request=request, request_id=request_id),
        )

    @app.get("/api/v1/inventory")
    async def inventory(
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> InventoryResponse:
        return InventoryResponse(
            data=app_store.inventory(),
            meta=meta(request=request, request_id=request_id),
        )


def _exchange_codes(value: str | None) -> set[str] | None:
    if value is None:
        return None
    return {code.strip() for code in value.split(",") if code.strip()}
