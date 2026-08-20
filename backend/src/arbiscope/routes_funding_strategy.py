from fastapi import FastAPI, Request

from arbiscope.funding import FundingSettings, FundingSettingsPatchInput
from arbiscope.http_utils import RequestIdHeader, meta
from arbiscope.persistence_runtime import persist_audit_log, persist_paper_strategy_state
from arbiscope.responses import FundingResponse
from arbiscope.store import InMemoryStore


def register_funding_strategy_routes(app: FastAPI, app_store: InMemoryStore) -> None:
    @app.patch("/api/v1/strategy/funding")
    async def patch_funding_strategy(
        payload: FundingSettingsPatchInput,
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> FundingResponse:
        before = app_store.funding(symbol="BTC/USDT").settings
        settings = app_store.patch_funding_settings(payload)
        audit_log = app_store.audit.append(
            action="funding.strategy.update",
            resource_type="funding_strategy",
            resource_id="default",
            request_id=request_id or request.headers.get("X-Request-ID"),
            before=_settings_audit_fields(before),
            after=_settings_audit_fields(settings),
        )
        await persist_audit_log(request, audit_log)
        await persist_paper_strategy_state(request, app_store)
        return FundingResponse(
            data=app_store.funding(symbol="BTC/USDT"),
            meta=meta(request=request, request_id=request_id),
        )


def _settings_audit_fields(settings: FundingSettings) -> dict[str, str]:
    return {
        "enabled": str(settings.enabled),
        "max_leverage": str(settings.max_leverage),
        "reserve_margin_pct": str(settings.reserve_margin_pct),
        "delta_threshold_pct": str(settings.delta_threshold_pct),
    }
