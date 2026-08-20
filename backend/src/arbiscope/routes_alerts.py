from typing import cast
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from arbiscope.alerts import AlertStatus
from arbiscope.http_utils import IdempotencyHeader, RequestIdHeader, error_response, meta
from arbiscope.models import AlertRuleInput, AlertRulePatchInput
from arbiscope.persistence_runtime import persist_alert_history, persist_alert_rule
from arbiscope.responses import (
    AlertHistoryPayload,
    AlertHistoryResponse,
    AlertRulesPayload,
    AlertRulesResponse,
)
from arbiscope.store import InMemoryStore
from arbiscope.telegram_transport import TelegramTransport


def register_alert_routes(app: FastAPI, app_store: InMemoryStore) -> None:
    @app.get("/api/v1/alert-rules")
    async def alert_rules(
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> AlertRulesResponse:
        return AlertRulesResponse(
            data=AlertRulesPayload(items=app_store.alert_rules()),
            meta=meta(request=request, request_id=request_id),
        )

    @app.post("/api/v1/alert-rules", status_code=201)
    async def create_alert_rule(
        payload: AlertRuleInput,
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> AlertRulesResponse:
        rule = app_store.create_alert_rule(payload)
        await persist_alert_rule(request, rule)
        return AlertRulesResponse(
            data=AlertRulesPayload(items=[rule]),
            meta=meta(request=request, request_id=request_id),
        )

    @app.patch("/api/v1/alert-rules/{rule_id}", response_model=None)
    async def patch_alert_rule(
        rule_id: UUID,
        payload: AlertRulePatchInput,
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> AlertRulesResponse | JSONResponse:
        rule = app_store.patch_alert_rule(rule_id=rule_id, payload=payload)
        if rule is None:
            return error_response(
                request=request,
                request_id=request_id,
                status_code=404,
                code="NOT_FOUND",
                message="Alert rule not found.",
            )
        await persist_alert_rule(request, rule)
        return AlertRulesResponse(
            data=AlertRulesPayload(items=[rule]),
            meta=meta(request=request, request_id=request_id),
        )

    @app.post("/api/v1/alert-rules/{rule_id}/test", status_code=201, response_model=None)
    async def test_alert_rule(
        rule_id: UUID,
        request: Request,
        request_id: RequestIdHeader = None,
        idempotency_key: IdempotencyHeader = None,
    ) -> AlertHistoryResponse | JSONResponse:
        if idempotency_key is None:
            return error_response(
                request=request,
                request_id=request_id,
                status_code=400,
                code="INVALID_REQUEST",
                message="Idempotency-Key is required.",
            )
        transport = _telegram_transport(request)
        alert = app_store.test_alert_rule(
            rule_id=rule_id,
            idempotency_key=idempotency_key,
            telegram_enabled=transport.enabled and app_store.settings.telegram_enabled,
        )
        if alert is None:
            return error_response(
                request=request,
                request_id=request_id,
                status_code=404,
                code="NOT_FOUND",
                message="Alert rule or matching opportunity not found.",
            )
        if alert.status == AlertStatus.PENDING:
            alert = app_store.replace_alert_history(await transport.deliver(alert))
        await persist_alert_history(request, alert)
        return AlertHistoryResponse(
            data=AlertHistoryPayload(items=[alert]),
            meta=meta(request=request, request_id=request_id),
        )


def _telegram_transport(request: Request) -> TelegramTransport:
    app = cast("FastAPI", request.scope["app"])
    transport = getattr(app.state, "telegram_transport", None)
    if not isinstance(transport, TelegramTransport):
        msg = "Telegram transport is not initialized."
        raise TypeError(msg)
    return transport
