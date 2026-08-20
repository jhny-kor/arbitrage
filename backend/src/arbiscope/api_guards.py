"""Auth tiers and rate limiting at the API edge.

`AUTH_MODE` follows references/AUTH_AND_ACCESS.md §3:

- `none`  — MVP default. No app auth; the service must sit behind a VPN/tunnel.
- `token` — a single shared token guards write routes, for when the API is exposed.
- `rbac`  — reserved for the trading/withdrawal rollout; refused until it is built.

Rate limits come from API_SPEC.md §12. The read budget is deliberately higher than the 120/min
the spec first stated: the dashboard's WebSocket events invalidate the market and opportunity
queries every second (~120 req/min on their own) and its other panels poll ~40 req/min, so 120
throttled the dashboard against itself.
"""

from collections import deque
from time import monotonic
from typing import ClassVar, Final

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.middleware.base import RequestResponseEndpoint

from arbiscope.models import utc_now

READ_METHODS: Final[frozenset[str]] = frozenset({"GET", "HEAD", "OPTIONS"})
PUBLIC_PATHS: Final[frozenset[str]] = frozenset({"/health", "/metrics", "/api/v1/health"})
HIGH_RISK_PREFIXES: Final[tuple[str, ...]] = ("/internal/", "/api/v1/withdrawals")
SECONDS_PER_MINUTE: Final[float] = 60.0


class AuthSettings(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(extra="ignore")

    mode: str = Field(default="none", validation_alias="AUTH_MODE")
    token: str | None = Field(default=None, validation_alias="API_TOKEN")

    @property
    def requires_token(self) -> bool:
        return self.mode == "token"

    @property
    def is_supported(self) -> bool:
        # `rbac` is documented but unimplemented; fail closed rather than silently allowing all.
        return self.mode in {"none", "token"}


class RateLimitSettings(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(extra="ignore")

    enabled: bool = Field(default=True, validation_alias="RATE_LIMIT_ENABLED")
    read_per_minute: int = Field(
        default=600, ge=1, validation_alias="RATE_LIMIT_READ_PER_MINUTE"
    )
    write_per_minute: int = Field(
        default=20, ge=1, validation_alias="RATE_LIMIT_WRITE_PER_MINUTE"
    )
    high_risk_per_minute: int = Field(
        default=5,
        ge=1,
        validation_alias="RATE_LIMIT_HIGH_RISK_PER_MINUTE",
    )


class SlidingWindowRateLimiter:
    """Per-app in-memory limiter.

    ponytail: a single-process personal deployment needs no shared store; move the counters to
    Redis only if the API is ever run with more than one worker.
    """

    def __init__(self, settings: RateLimitSettings) -> None:
        self._settings: RateLimitSettings = settings
        self._hits: dict[tuple[str, str], deque[float]] = {}

    def allow(self, *, bucket: str, client: str, now: float) -> bool:
        if not self._settings.enabled:
            return True
        limit = self._limit_for(bucket)
        window = self._hits.setdefault((bucket, client), deque())
        cutoff = now - SECONDS_PER_MINUTE
        while window and window[0] < cutoff:
            _ = window.popleft()
        if len(window) >= limit:
            return False
        window.append(now)
        return True

    def _limit_for(self, bucket: str) -> int:
        if bucket == "high_risk":
            return self._settings.high_risk_per_minute
        if bucket == "write":
            return self._settings.write_per_minute
        return self._settings.read_per_minute


def request_bucket(*, method: str, path: str) -> str:
    if path.startswith(HIGH_RISK_PREFIXES):
        return "high_risk"
    return "read" if method in READ_METHODS else "write"


def install_api_guards(
    app: FastAPI,
    *,
    auth: AuthSettings,
    limiter: SlidingWindowRateLimiter,
) -> None:
    @app.middleware("http")
    async def guard_request(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        if not auth.is_supported:
            return _error(
                status=503,
                code="AUTH_MODE_UNSUPPORTED",
                message=f"AUTH_MODE '{auth.mode}' is not implemented.",
                request=request,
            )
        path = request.url.path
        bucket = request_bucket(method=request.method, path=path)
        if path not in PUBLIC_PATHS and not limiter.allow(
            bucket=bucket,
            client=request.client.host if request.client else "unknown",
            now=monotonic(),
        ):
            return _error(
                status=429,
                code="RATE_LIMITED",
                message="요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.",
                request=request,
            )
        if auth.requires_token and bucket != "read" and not _has_valid_token(request, auth):
            return _error(
                status=401,
                code="UNAUTHORIZED",
                message="유효한 인증 토큰이 필요합니다.",
                request=request,
            )
        return await call_next(request)


def _has_valid_token(request: Request, auth: AuthSettings) -> bool:
    if auth.token is None:
        return False
    header = request.headers.get("Authorization", "")
    prefix = "Bearer "
    return header.startswith(prefix) and header[len(prefix) :] == auth.token


def _error(*, status: int, code: str, message: str, request: Request) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {"code": code, "message": message, "details": {}},
            "meta": {
                "request_id": request.headers.get("X-Request-ID") or "unknown",
                "timestamp": utc_now().isoformat(),
            },
        },
    )
