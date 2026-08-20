from typing import Annotated, Literal, cast

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.status import HTTP_200_OK

from arbiscope.http_utils import RequestIdHeader, meta
from arbiscope.observability import (
    RequestMetrics,
    health_payload,
    prometheus_metrics,
    readiness_status_code,
)
from arbiscope.operations_alerting import (
    AlertmanagerWebhook,
    OperationsAlertDelivery,
    delivery_alert,
    summarize_delivery,
)
from arbiscope.persistence_runtime import persist_audit_log
from arbiscope.responses import (
    AuditLogsPayload,
    AuditLogsResponse,
    HealthResponse,
)
from arbiscope.store import InMemoryStore
from arbiscope.telegram_transport import TelegramTransport


def register_observability_routes(
    app: FastAPI,
    app_store: InMemoryStore,
    request_metrics: RequestMetrics,
) -> None:
    @app.get("/health")
    async def root_health(
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> HealthResponse:
        return HealthResponse(
            data=health_payload(app_store=app_store, check_dependencies=False),
            meta=meta(request=request, request_id=request_id),
        )

    @app.get("/api/v1/readiness", response_model=None)
    async def readiness(
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> HealthResponse | JSONResponse:
        response = HealthResponse(
            data=health_payload(app_store=app_store, check_dependencies=True),
            meta=meta(request=request, request_id=request_id),
        )
        status_code = readiness_status_code(response.data)
        if status_code == HTTP_200_OK:
            return response
        return JSONResponse(status_code=status_code, content=response.model_dump(mode="json"))

    @app.get("/metrics")
    async def metrics() -> PlainTextResponse:
        return PlainTextResponse(
            prometheus_metrics(app_store, request_metrics),
            media_type="text/plain",
        )

    @app.post("/internal/v1/operations/alertmanager/{channel}")
    async def receive_alertmanager_alert(
        channel: Literal["warning", "critical"],
        payload: AlertmanagerWebhook,
        request: Request,
    ) -> OperationsAlertDelivery:
        transport = _operations_transport(request=request, channel=channel)
        results = [
            await transport.deliver(delivery_alert(channel=channel, alert=alert))
            for alert in payload.alerts
        ]
        delivery = summarize_delivery(received=len(payload.alerts), results=results)
        audit_log = app_store.audit.append(
            action="operations.alertmanager.receive",
            resource_type="operations_alert",
            resource_id=channel,
            request_id=request.headers.get("X-Request-ID"),
            after={
                "received": str(delivery.received),
                "sent": str(delivery.sent),
                "suppressed": str(delivery.suppressed),
                "failed": str(delivery.failed),
            },
            actor="alertmanager",
            actor_role="SYSTEM",
        )
        await persist_audit_log(request, audit_log)
        return delivery

    @app.get("/api/v1/audit-logs")
    async def audit_logs(
        request: Request,
        request_id: RequestIdHeader = None,
        resource_type: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> AuditLogsResponse:
        return AuditLogsResponse(
            data=AuditLogsPayload(
                items=app_store.audit.items(resource_type=resource_type, limit=limit),
            ),
            meta=meta(request=request, request_id=request_id),
        )


def _operations_transport(*, request: Request, channel: str) -> TelegramTransport:
    app = cast("FastAPI", request.scope["app"])
    value = getattr(app.state, f"operations_{channel}_telegram_transport", None)
    if not isinstance(value, TelegramTransport):
        msg = "Operations Telegram transport is not initialized."
        raise TypeError(msg)
    return value
