from dataclasses import dataclass
from uuid import UUID

from arbiscope.withdrawals import WithdrawalRequest


@dataclass(frozen=True, slots=True)
class PersistedWithdrawalState:
    requests: list[WithdrawalRequest]
    prepare_idempotency: dict[str, UUID]
    approve_idempotency: dict[str, UUID]
