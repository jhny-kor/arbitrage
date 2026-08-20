from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from arbiscope.http_utils import RequestIdHeader, error_response, meta
from arbiscope.inventory import (
    InventoryMode,
    InventoryModeInput,
    InventorySettings,
    InventorySettingsPatchInput,
)
from arbiscope.persistence_runtime import persist_audit_log, persist_paper_strategy_state
from arbiscope.responses import InventoryStrategyResponse
from arbiscope.store import InMemoryStore


def register_inventory_strategy_routes(app: FastAPI, app_store: InMemoryStore) -> None:
    @app.get("/api/v1/strategy/inventory")
    async def inventory_strategy(
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> InventoryStrategyResponse:
        return InventoryStrategyResponse(
            data=app_store.inventory_settings(),
            meta=meta(request=request, request_id=request_id),
        )

    @app.patch("/api/v1/strategy/inventory")
    async def patch_inventory_strategy(
        payload: InventorySettingsPatchInput,
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> InventoryStrategyResponse:
        before = app_store.inventory_settings()
        settings = app_store.patch_inventory_settings(payload)
        audit_log = app_store.audit.append(
            action="inventory.strategy.update",
            resource_type="inventory_strategy",
            resource_id="default",
            request_id=request_id or request.headers.get("X-Request-ID"),
            before=_settings_audit_fields(before),
            after=_settings_audit_fields(settings),
        )
        await persist_audit_log(request, audit_log)
        await persist_paper_strategy_state(request, app_store)
        return InventoryStrategyResponse(
            data=settings,
            meta=meta(request=request, request_id=request_id),
        )

    @app.post("/api/v1/strategy/inventory/mode", response_model=None)
    async def set_inventory_mode(
        payload: InventoryModeInput,
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> InventoryStrategyResponse | JSONResponse:
        if payload.mode == InventoryMode.LIVE:
            return error_response(
                request=request,
                request_id=request_id,
                status_code=status.HTTP_409_CONFLICT,
                code="SAFETY_GATE_ACTIVE",
                message=(
                    "Inventory LIVE mode is unavailable until trading keys and "
                    "live execution gates are implemented."
                ),
            )
        before = app_store.inventory_settings()
        settings = app_store.set_inventory_mode(payload.mode)
        audit_log = app_store.audit.append(
            action="inventory.strategy.mode",
            resource_type="inventory_strategy",
            resource_id="default",
            request_id=request_id or request.headers.get("X-Request-ID"),
            before={"mode": str(before.mode)},
            after={"mode": str(settings.mode)},
        )
        await persist_audit_log(request, audit_log)
        await persist_paper_strategy_state(request, app_store)
        return InventoryStrategyResponse(
            data=settings,
            meta=meta(request=request, request_id=request_id),
        )


def _settings_audit_fields(settings: InventorySettings) -> dict[str, str]:
    return {
        "target_base_ratio_pct": str(settings.target_base_ratio_pct),
        "drift_threshold_pct": str(settings.drift_threshold_pct),
        "rebalance_cooldown_seconds": str(settings.rebalance_cooldown_seconds),
        "rebalance_cost_cap_pct": str(settings.rebalance_cost_cap_pct),
        "max_rebalance_transfers": str(settings.max_rebalance_transfers),
        "max_order_amount": str(settings.max_order_amount),
        "min_profit_pct": str(settings.min_profit_pct),
        "leg_risk_limit_pct": str(settings.leg_risk_limit_pct),
        "leg_risk_abs": str(settings.leg_risk_abs),
    }
