from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from arbiscope.models import RuntimeSettings, utc_now
from arbiscope.withdrawal_state import PersistedWithdrawalState
from arbiscope.withdrawals import (
    WithdrawalApprovalInput,
    WithdrawalEvent,
    WithdrawalPrepareInput,
    WithdrawalRequest,
    WithdrawalStatus,
    WithdrawalStoreError,
    WithdrawalWhitelistEntry,
)


class WithdrawalStore:
    def __init__(self) -> None:
        self._whitelist: list[WithdrawalWhitelistEntry] = [_seed_btc_whitelist()]
        self._requests: dict[UUID, WithdrawalRequest] = {}
        self._prepare_idempotency: dict[str, WithdrawalRequest] = {}
        self._approve_idempotency: dict[str, WithdrawalRequest] = {}

    def whitelist(self) -> list[WithdrawalWhitelistEntry]:
        return list(self._whitelist)

    def persisted_state(self) -> PersistedWithdrawalState:
        return PersistedWithdrawalState(
            requests=list(self._requests.values()),
            prepare_idempotency={
                key: request.id for key, request in self._prepare_idempotency.items()
            },
            approve_idempotency={
                key: request.id for key, request in self._approve_idempotency.items()
            },
        )

    def restore(self, state: PersistedWithdrawalState) -> None:
        self._requests = {request.id: request for request in state.requests}
        self._prepare_idempotency = {
            key: request
            for key, request_id in state.prepare_idempotency.items()
            if (request := self._requests.get(request_id)) is not None
        }
        self._approve_idempotency = {
            key: request
            for key, request_id in state.approve_idempotency.items()
            if (request := self._requests.get(request_id)) is not None
        }

    def get(self, withdrawal_id: UUID) -> WithdrawalRequest | None:
        return self._requests.get(withdrawal_id)

    def prepare(
        self,
        *,
        payload: WithdrawalPrepareInput,
        idempotency_key: str,
    ) -> WithdrawalRequest | WithdrawalStoreError:
        if idempotency_key in self._prepare_idempotency:
            return self._prepare_idempotency[idempotency_key]
        whitelist = self._matching_whitelist(payload)
        if whitelist is None:
            return _error(
                status_code=409,
                code="WHITELIST_MISMATCH",
                message="Withdrawal destination is not whitelisted for the requested network.",
            )
        if payload.amount < whitelist.min_amount or payload.amount > whitelist.max_amount:
            return _error(
                status_code=409,
                code="LIMIT_EXCEEDED",
                message="Withdrawal amount is outside the configured whitelist limits.",
            )
        now = utc_now()
        request = WithdrawalRequest(
            id=uuid4(),
            source_exchange=payload.source_exchange,
            destination_exchange=payload.destination_exchange,
            asset=payload.asset,
            network=payload.network,
            amount=payload.amount,
            whitelist_id=payload.whitelist_id,
            status=WithdrawalStatus.WAITING_APPROVAL,
            fee=whitelist.withdrawal_fee,
            net_amount=payload.amount - whitelist.withdrawal_fee,
            txid=None,
            failure_reason=None,
            approval_expires_at=(now + timedelta(minutes=5)).isoformat(),
            created_at=now.isoformat(),
            updated_at=now.isoformat(),
            events=[
                _event(WithdrawalStatus.REQUESTED, reason="prepare_requested"),
                _event(WithdrawalStatus.VALIDATING, reason="whitelist_and_limits_checked"),
                _event(WithdrawalStatus.WAITING_APPROVAL, reason="awaiting_admin_2fa"),
            ],
        )
        self._requests[request.id] = request
        self._prepare_idempotency[idempotency_key] = request
        return request

    def approve(
        self,
        *,
        withdrawal_id: UUID,
        payload: WithdrawalApprovalInput,
        idempotency_key: str,
    ) -> WithdrawalRequest | WithdrawalStoreError | None:
        if idempotency_key in self._approve_idempotency:
            return self._approve_idempotency[idempotency_key]
        request = self._requests.get(withdrawal_id)
        if request is None:
            return None
        if request.status != WithdrawalStatus.WAITING_APPROVAL:
            return _error(
                status_code=409,
                code="CONFLICT",
                message="Withdrawal is not waiting for approval.",
            )
        approved = _with_event(
            request=request,
            status=WithdrawalStatus.APPROVED,
            reason=f"mock_2fa_token_len_{len(payload.approval_token)}",
            failure_reason=None,
        )
        self._requests[withdrawal_id] = approved
        self._approve_idempotency[idempotency_key] = approved
        return approved

    def execute(
        self,
        *,
        withdrawal_id: UUID,
        settings: RuntimeSettings,
    ) -> WithdrawalRequest | WithdrawalStoreError | None:
        request = self._requests.get(withdrawal_id)
        if request is None:
            return None
        if settings.emergency_stop or not settings.withdrawal_enabled:
            blocked = _with_event(
                request=request,
                status=WithdrawalStatus.MANUAL_REVIEW,
                reason="execution_blocked_by_safety_guard",
                failure_reason="EMERGENCY_STOP_ACTIVE",
            )
            self._requests[withdrawal_id] = blocked
            return _error(
                status_code=409,
                code="EMERGENCY_STOP_ACTIVE",
                message=(
                    "Withdrawal execution is blocked by emergency stop or disabled rollout."
                ),
            )
        processing = _with_event(
            request=request,
            status=WithdrawalStatus.PROCESSING,
            reason="mock_internal_executor_started",
            failure_reason=None,
        )
        self._requests[withdrawal_id] = processing
        return processing

    def _matching_whitelist(
        self,
        payload: WithdrawalPrepareInput,
    ) -> WithdrawalWhitelistEntry | None:
        for entry in self._whitelist:
            if (
                entry.enabled
                and entry.id == payload.whitelist_id
                and entry.source_exchange == payload.source_exchange
                and entry.destination_exchange == payload.destination_exchange
                and entry.asset == payload.asset
                and entry.network == payload.network
            ):
                return entry
        return None


def _seed_btc_whitelist() -> WithdrawalWhitelistEntry:
    return WithdrawalWhitelistEntry(
        id="cold-okx-btc",
        source_exchange="binance",
        destination_exchange="okx",
        asset="BTC",
        network="BTC",
        address_masked="bc1q9...7m2k",
        memo=None,
        min_amount=Decimal("0.001"),
        max_amount=Decimal("0.05"),
        withdrawal_fee=Decimal("0.0002"),
        enabled=True,
    )


def _event(status: WithdrawalStatus, *, reason: str) -> WithdrawalEvent:
    return WithdrawalEvent(
        status=status,
        actor="local-operator",
        reason=reason,
        created_at=utc_now().isoformat(),
    )


def _with_event(
    *,
    request: WithdrawalRequest,
    status: WithdrawalStatus,
    reason: str,
    failure_reason: str | None,
) -> WithdrawalRequest:
    return request.model_copy(
        update={
            "status": status,
            "failure_reason": failure_reason,
            "updated_at": utc_now().isoformat(),
            "events": [*request.events, _event(status, reason=reason)],
        },
    )


def _error(*, status_code: int, code: str, message: str) -> WithdrawalStoreError:
    return WithdrawalStoreError(status_code=status_code, code=code, message=message)
