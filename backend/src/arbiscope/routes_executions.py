from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, Query, Request, status
from fastapi.responses import JSONResponse

from arbiscope.http_utils import IdempotencyHeader, RequestIdHeader, error_response, meta
from arbiscope.inventory_execution import (
    ExecutionStatus,
    InventorySubmission,
    PaperExecutionRequest,
)
from arbiscope.persistence_runtime import persist_audit_log, persist_paper_strategy_state
from arbiscope.responses import ExecutionResponse, ExecutionsPayload, ExecutionsResponse
from arbiscope.store import InMemoryStore


def register_execution_routes(app: FastAPI, app_store: InMemoryStore) -> None:
    @app.get("/api/v1/executions")
    async def executions(
        request: Request,
        request_id: RequestIdHeader = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ExecutionsResponse:
        return ExecutionsResponse(
            data=ExecutionsPayload(items=app_store.inventory_executions(limit=limit)),
            meta=meta(request=request, request_id=request_id),
        )

    @app.post("/internal/v1/executions/{opportunity_id}/submit", response_model=None)
    async def submit_execution(
        opportunity_id: UUID,
        request: Request,
        payload: PaperExecutionRequest | None = None,
        request_id: RequestIdHeader = None,
        idempotency_key: IdempotencyHeader = None,
    ) -> JSONResponse:
        if idempotency_key is None:
            return error_response(
                request=request,
                request_id=request_id,
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_REQUEST",
                message="Idempotency-Key is required.",
            )
        opportunity = app_store.find_opportunity(opportunity_id)
        if opportunity is None:
            return error_response(
                request=request,
                request_id=request_id,
                status_code=status.HTTP_404_NOT_FOUND,
                code="NOT_FOUND",
                message="Execution opportunity not found.",
            )
        submission = app_store.submit_inventory_execution(
            opportunity=opportunity,
            idempotency_key=idempotency_key,
            fill=payload or PaperExecutionRequest(),
        )
        if submission.created:
            audit_log = app_store.audit.append(
                action=_audit_action(submission.execution.status),
                resource_type="execution",
                resource_id=str(submission.execution.id),
                request_id=request_id or request.headers.get("X-Request-ID"),
                after={
                    "status": str(submission.execution.status),
                    "opportunity_id": str(submission.execution.opportunity_id),
                },
            )
            await persist_audit_log(request, audit_log)
            await persist_paper_strategy_state(request, app_store)
        return _execution_response(
            request=request,
            request_id=request_id,
            submission=submission,
        )


def _execution_response(
    *,
    request: Request,
    request_id: str | None,
    submission: InventorySubmission,
) -> JSONResponse:
    response_status = status.HTTP_201_CREATED if submission.created else status.HTTP_200_OK
    return JSONResponse(
        status_code=response_status,
        content=ExecutionResponse(
            data=submission.execution,
            meta=meta(request=request, request_id=request_id),
        ).model_dump(mode="json"),
    )


def _audit_action(execution_status: ExecutionStatus) -> str:
    match execution_status:
        case ExecutionStatus.SETTLED:
            return "inventory.execution.settled"
        case ExecutionStatus.PARTIALLY_FILLED:
            return "inventory.execution.partially_filled"
        case ExecutionStatus.LEG_IMBALANCED:
            return "inventory.execution.leg_imbalanced"
        case ExecutionStatus.ABORTED:
            return "inventory.execution.aborted"
        case ExecutionStatus.REJECTED:
            return "inventory.execution.rejected"
