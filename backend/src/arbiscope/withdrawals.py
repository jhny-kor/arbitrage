from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import Field

from arbiscope.models import ApiModel


class WithdrawalStatus(StrEnum):
    REQUESTED = "REQUESTED"
    VALIDATING = "VALIDATING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    APPROVED = "APPROVED"
    PROCESSING = "PROCESSING"
    TXID_ISSUED = "TXID_ISSUED"
    BLOCKCHAIN_CONFIRMING = "BLOCKCHAIN_CONFIRMING"
    DEPOSIT_DETECTED = "DEPOSIT_DETECTED"
    COMPLETED = "COMPLETED"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    DELAYED = "DELAYED"


class WithdrawalPrepareInput(ApiModel):
    source_exchange: str
    destination_exchange: str
    asset: str
    network: str
    amount: Decimal
    whitelist_id: str
    opportunity_id: str | None = None


class WithdrawalApprovalInput(ApiModel):
    approval_token: str = Field(min_length=6, max_length=12)


class WithdrawalWhitelistEntry(ApiModel):
    id: str
    source_exchange: str
    destination_exchange: str
    asset: str
    network: str
    address_masked: str
    memo: str | None
    min_amount: Decimal
    max_amount: Decimal
    withdrawal_fee: Decimal
    enabled: bool


class WithdrawalEvent(ApiModel):
    status: WithdrawalStatus
    actor: str
    reason: str | None
    created_at: str


class WithdrawalRequest(ApiModel):
    id: UUID
    source_exchange: str
    destination_exchange: str
    asset: str
    network: str
    amount: Decimal
    whitelist_id: str
    status: WithdrawalStatus
    fee: Decimal
    net_amount: Decimal
    txid: str | None
    failure_reason: str | None
    approval_expires_at: str | None
    created_at: str
    updated_at: str
    events: list[WithdrawalEvent]


class WithdrawalStoreError(ApiModel):
    status_code: int
    code: str
    message: str
