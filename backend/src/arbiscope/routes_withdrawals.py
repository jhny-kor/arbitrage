from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from arbiscope.http_utils import IdempotencyHeader, RequestIdHeader, error_response, meta
from arbiscope.persistence_runtime import persist_audit_log, persist_withdrawal_state
from arbiscope.responses import (
    WithdrawalResponse,
    WithdrawalWhitelistPayload,
    WithdrawalWhitelistResponse,
)
from arbiscope.store import InMemoryStore
from arbiscope.withdrawals import (
    WithdrawalApprovalInput,
    WithdrawalPrepareInput,
    WithdrawalRequest,
    WithdrawalStoreError,
)


def register_withdrawal_routes(app: FastAPI, app_store: InMemoryStore) -> None:
    _register_withdrawal_read_routes(app=app, app_store=app_store)
    _register_withdrawal_prepare_route(app=app, app_store=app_store)
    _register_withdrawal_approval_route(app=app, app_store=app_store)
    _register_withdrawal_execute_route(app=app, app_store=app_store)


def _register_withdrawal_read_routes(app: FastAPI, app_store: InMemoryStore) -> None:
    @app.get("/api/v1/withdrawals/whitelist")
    async def withdrawal_whitelist(
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> WithdrawalWhitelistResponse:
        return WithdrawalWhitelistResponse(
            data=WithdrawalWhitelistPayload(items=app_store.withdrawals.whitelist()),
            meta=meta(request=request, request_id=request_id),
        )

    @app.get("/api/v1/withdrawals/{withdrawal_id}", response_model=None)
    async def get_withdrawal(
        withdrawal_id: UUID,
        request: Request,
        request_id: RequestIdHeader = None,
    ) -> WithdrawalResponse | JSONResponse:
        withdrawal = app_store.withdrawals.get(withdrawal_id)
        if withdrawal is None:
            return error_response(
                request=request,
                request_id=request_id,
                status_code=404,
                code="NOT_FOUND",
                message="Withdrawal request not found.",
            )
        return WithdrawalResponse(
            data=withdrawal,
            meta=meta(request=request, request_id=request_id),
        )


def _register_withdrawal_prepare_route(app: FastAPI, app_store: InMemoryStore) -> None:
    @app.post("/api/v1/withdrawals/prepare", response_model=None)
    async def prepare_withdrawal(
        payload: WithdrawalPrepareInput,
        request: Request,
        request_id: RequestIdHeader = None,
        idempotency_key: IdempotencyHeader = None,
    ) -> WithdrawalResponse | JSONResponse:
        if idempotency_key is None:
            return _missing_idempotency(request=request, request_id=request_id)
        result = app_store.withdrawals.prepare(
            payload=payload,
            idempotency_key=idempotency_key,
        )
        if isinstance(result, WithdrawalStoreError):
            await _record_withdrawal_audit(
                app_store=app_store,
                action="withdrawal.prepare.rejected",
                request=request,
                request_id=request_id,
                resource_id=None,
                after={"error": result.code},
            )
            return _withdrawal_error(request=request, request_id=request_id, result=result)
        await _record_withdrawal_audit(
            app_store=app_store,
            action="withdrawal.prepare",
            request=request,
            request_id=request_id,
            resource_id=str(result.id),
            after={"status": str(result.status)},
        )
        await persist_withdrawal_state(request, app_store)
        return _withdrawal_response(
            request=request,
            request_id=request_id,
            result=result,
            status=201,
        )


def _register_withdrawal_approval_route(app: FastAPI, app_store: InMemoryStore) -> None:
    @app.post("/api/v1/withdrawals/{withdrawal_id}/approve", response_model=None)
    async def approve_withdrawal(
        withdrawal_id: UUID,
        payload: WithdrawalApprovalInput,
        request: Request,
        request_id: RequestIdHeader = None,
        idempotency_key: IdempotencyHeader = None,
    ) -> WithdrawalResponse | JSONResponse:
        if idempotency_key is None:
            return _missing_idempotency(request=request, request_id=request_id)
        result = app_store.withdrawals.approve(
            withdrawal_id=withdrawal_id,
            payload=payload,
            idempotency_key=idempotency_key,
        )
        if result is None:
            return _not_found(request=request, request_id=request_id)
        if isinstance(result, WithdrawalStoreError):
            return _withdrawal_error(request=request, request_id=request_id, result=result)
        await _record_withdrawal_audit(
            app_store=app_store,
            action="withdrawal.approve",
            request=request,
            request_id=request_id,
            resource_id=str(result.id),
            after={"status": str(result.status)},
        )
        await persist_withdrawal_state(request, app_store)
        return WithdrawalResponse(
            data=result,
            meta=meta(request=request, request_id=request_id),
        )


def _register_withdrawal_execute_route(app: FastAPI, app_store: InMemoryStore) -> None:
    @app.post("/internal/v1/withdrawals/{withdrawal_id}/execute", response_model=None)
    async def execute_withdrawal(
        withdrawal_id: UUID,
        request: Request,
        request_id: RequestIdHeader = None,
        idempotency_key: IdempotencyHeader = None,
    ) -> WithdrawalResponse | JSONResponse:
        if idempotency_key is None:
            return _missing_idempotency(request=request, request_id=request_id)
        result = app_store.withdrawals.execute(
            withdrawal_id=withdrawal_id,
            settings=app_store.settings,
        )
        if result is None:
            return _not_found(request=request, request_id=request_id)
        if isinstance(result, WithdrawalStoreError):
            audit_log = app_store.audit.append(
                action="withdrawal.execute.blocked",
                resource_type="withdrawal",
                resource_id=str(withdrawal_id),
                request_id=request_id or request.headers.get("X-Request-ID"),
                after={"error": result.code},
            )
            await persist_audit_log(request, audit_log)
            await persist_withdrawal_state(request, app_store)
            return _withdrawal_error(request=request, request_id=request_id, result=result)
        await _record_withdrawal_audit(
            app_store=app_store,
            action="withdrawal.execute",
            request=request,
            request_id=request_id,
            resource_id=str(result.id),
            after={"status": str(result.status)},
        )
        await persist_withdrawal_state(request, app_store)
        return WithdrawalResponse(
            data=result,
            meta=meta(request=request, request_id=request_id),
        )


def _withdrawal_response(
    *,
    request: Request,
    request_id: str | None,
    result: WithdrawalRequest,
    status: int,
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=WithdrawalResponse(
            data=result,
            meta=meta(request=request, request_id=request_id),
        ).model_dump(mode="json"),
    )


def _withdrawal_error(
    *,
    request: Request,
    request_id: str | None,
    result: WithdrawalStoreError,
) -> JSONResponse:
    return error_response(
        request=request,
        request_id=request_id,
        status_code=result.status_code,
        code=result.code,
        message=result.message,
    )


def _missing_idempotency(*, request: Request, request_id: str | None) -> JSONResponse:
    return error_response(
        request=request,
        request_id=request_id,
        status_code=400,
        code="INVALID_REQUEST",
        message="Idempotency-Key is required.",
    )


def _not_found(*, request: Request, request_id: str | None) -> JSONResponse:
    return error_response(
        request=request,
        request_id=request_id,
        status_code=404,
        code="NOT_FOUND",
        message="Withdrawal request not found.",
    )


async def _record_withdrawal_audit(
    *,
    app_store: InMemoryStore,
    action: str,
    request: Request,
    request_id: str | None,
    resource_id: str | None,
    after: dict[str, str],
) -> None:
    audit_log = app_store.audit.append(
        action=action,
        resource_type="withdrawal",
        resource_id=resource_id,
        request_id=request_id or request.headers.get("X-Request-ID"),
        after=after,
    )
    await persist_audit_log(request, audit_log)
