from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from arbiscope.http_utils import (
    RequestIdHeader,
    error_response,
    meta,
    settings_payload,
)
from arbiscope.models import RuntimeSettingsPatchInput
from arbiscope.persistence_runtime import persist_audit_log, persist_runtime_settings
from arbiscope.responses import SettingsResponse
from arbiscope.store import InMemoryStore


def register_settings_routes(app: FastAPI, app_store: InMemoryStore) -> None:
    @app.get("/api/v1/settings")
    async def settings(
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> SettingsResponse:
        return SettingsResponse(
            data=settings_payload(app_store.settings),
            meta=meta(request=request, request_id=request_id),
        )

    @app.patch("/api/v1/settings", response_model=None)
    async def patch_settings(
        payload: RuntimeSettingsPatchInput,
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> SettingsResponse | JSONResponse:
        if payload.trading_enabled is True or payload.withdrawal_enabled is True:
            return error_response(
                request=request,
                request_id=request_id,
                status_code=409,
                code="EMERGENCY_STOP_ACTIVE",
                message=(
                    "Trading and withdrawal enablement require RBAC "
                    "and a separate approval flow."
                ),
            )
        before = settings_payload(app_store.settings)
        updated = app_store.update_settings(payload)
        audit_log = app_store.audit.append(
            action="settings.update",
            resource_type="system_settings",
            resource_id="runtime",
            request_id=request_id or request.headers.get("X-Request-ID"),
            before={"min_profit_pct": str(before.min_profit_pct)},
            after={"min_profit_pct": str(updated.min_profit_pct)},
        )
        await persist_runtime_settings(request, updated)
        await persist_audit_log(request, audit_log)
        return SettingsResponse(
            data=settings_payload(updated),
            meta=meta(request=request, request_id=request_id),
        )
