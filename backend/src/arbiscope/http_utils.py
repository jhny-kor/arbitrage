from typing import Annotated
from uuid import uuid4

from fastapi import Header, Request
from fastapi.responses import JSONResponse

from arbiscope.models import RuntimeSettings, utc_now
from arbiscope.responses import ErrorPayload, ErrorResponse, ResponseMeta, SettingsPayload

RequestIdHeader = Annotated[str | None, Header(alias="X-Request-ID")]
IdempotencyHeader = Annotated[str | None, Header(alias="Idempotency-Key")]


def meta(*, request: Request, request_id: str | None) -> ResponseMeta:
    return ResponseMeta(
        request_id=request_id or request.headers.get("X-Request-ID") or str(uuid4()),
        timestamp=utc_now(),
    )


def error_response(
    *,
    request: Request,
    request_id: str | None,
    status_code: int,
    code: str,
    message: str,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=ErrorResponse(
            error=ErrorPayload(code=code, message=message),
            meta=meta(request=request, request_id=request_id),
        ).model_dump(mode="json"),
    )


def settings_payload(settings: RuntimeSettings) -> SettingsPayload:
    return SettingsPayload(
        market_stale_ms=settings.market_stale_ms,
        default_trade_amount=settings.default_trade_amount,
        min_profit_pct=settings.min_profit_pct,
        safety_margin_pct=settings.safety_margin_pct,
        telegram_enabled=settings.telegram_enabled,
        trading_enabled=settings.trading_enabled,
        withdrawal_enabled=settings.withdrawal_enabled,
        emergency_stop=settings.emergency_stop,
    )
