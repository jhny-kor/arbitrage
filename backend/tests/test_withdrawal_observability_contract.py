from decimal import Decimal
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from arbiscope.main import create_app
from arbiscope.responses import (
    AuditLogsResponse,
    ErrorResponse,
    WithdrawalResponse,
    WithdrawalWhitelistResponse,
)
from arbiscope.store import InMemoryStore
from arbiscope.withdrawal_store import WithdrawalStore
from arbiscope.withdrawals import (
    WithdrawalApprovalInput,
    WithdrawalPrepareInput,
    WithdrawalRequest,
)


def test_readiness_and_metrics_share_dependency_state() -> None:
    # Given: the API is running in the default in-memory development mode.
    client = TestClient(create_app(InMemoryStore()))

    # When: liveness, readiness, and Prometheus metrics are queried.
    health_response = client.get("/api/v1/health")
    readiness_response = client.get("/api/v1/readiness")
    metrics_response = client.get("/metrics")

    # Then: all surfaces agree that the service is ready and expose infra gauges.
    assert health_response.status_code == 200
    assert readiness_response.status_code == 200
    assert health_response.json()["data"]["status"] == "ok"
    assert readiness_response.json()["data"]["status"] == "ok"
    assert "db_up 1" in metrics_response.text
    assert "redis_up 1" in metrics_response.text
    assert 'market_stale_ratio{exchange="binance"}' in metrics_response.text
    assert 'api_requests_total{method="GET",route="/api/v1/health",status="200"} 1' in (
        metrics_response.text
    )


def test_readiness_fails_when_configured_database_is_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: dependency probing is configured for an unavailable database socket.
    monkeypatch.setenv("DATABASE_HOST", "127.0.0.1")
    monkeypatch.setenv("DATABASE_PORT", "1")
    monkeypatch.setenv("DEPENDENCY_TIMEOUT_SECONDS", "0.01")
    client = TestClient(create_app(InMemoryStore()))

    # When: readiness and metrics are queried.
    readiness_response = client.get("/api/v1/readiness")
    metrics_response = client.get("/metrics")

    # Then: readiness fails and the same DB state is exported as a metric.
    assert readiness_response.status_code == 503
    assert readiness_response.json()["data"]["status"] == "degraded"
    assert readiness_response.json()["data"]["database"] == "down"
    assert "db_up 0" in metrics_response.text
    assert "redis_up 1" in metrics_response.text


def test_metrics_and_audit_logs_track_safe_operator_actions() -> None:
    # Given: the API starts with seeded exchanges and an empty audit trail.
    client = TestClient(create_app(InMemoryStore()))

    # When: an operator changes runtime settings and reads metrics.
    settings_response = client.patch(
        "/api/v1/settings",
        headers={"X-Request-ID": "settings-audit-1"},
        json={"min_profit_pct": "0.25"},
    )
    metrics_response = client.get("/metrics")
    audit_response = client.get("/api/v1/audit-logs")

    # Then: the action is audited and metrics expose exchange/opportunity state.
    audit_payload = AuditLogsResponse.model_validate_json(audit_response.text)
    assert settings_response.status_code == 200
    assert metrics_response.status_code == 200
    assert 'exchange_up{exchange="binance",status="HEALTHY"} 1' in metrics_response.text
    assert 'opportunity_count{symbol="BTC/USDT",valid="true"}' in metrics_response.text
    assert audit_payload.data.items[0].action == "settings.update"
    assert audit_payload.data.items[0].request_id == "settings-audit-1"


def test_alertmanager_routes_warning_to_separate_disabled_operations_transport() -> None:
    # Given: the operational Telegram credentials are absent by default.
    client = TestClient(create_app(InMemoryStore()))

    # When: Alertmanager sends a warning webhook over the internal route.
    response = client.post(
        "/internal/v1/operations/alertmanager/warning",
        headers={"X-Request-ID": "ops-alert-1"},
        json={
            "status": "firing",
            "alerts": [
                {
                    "status": "firing",
                    "labels": {"alertname": "ArbiScopeMarketStaleRatioHigh"},
                    "annotations": {"summary": "Market stale ratio is above threshold"},
                }
            ],
        },
    )
    audit_response = client.get("/api/v1/audit-logs?resource_type=operations_alert")
    audit_payload = AuditLogsResponse.model_validate_json(audit_response.text)

    # Then: delivery is safely suppressed and the independent operational event is audited.
    assert response.status_code == 200
    assert response.json() == {"received": 1, "sent": 0, "suppressed": 1, "failed": 0}
    assert audit_payload.data.items[0].action == "operations.alertmanager.receive"
    assert audit_payload.data.items[0].resource_id == "warning"


def test_approved_withdrawal_mock_flow_stops_before_live_execution() -> None:
    # Given: a whitelisted mock destination exists and live withdrawals are disabled.
    client = TestClient(create_app(InMemoryStore()))
    whitelist_response = client.get("/api/v1/withdrawals/whitelist")
    whitelist_payload = WithdrawalWhitelistResponse.model_validate_json(whitelist_response.text)
    whitelist_id = whitelist_payload.data.items[0].id

    # When: a withdrawal is prepared, approved, and then sent to the internal executor.
    prepare_response = client.post(
        "/api/v1/withdrawals/prepare",
        headers={"Idempotency-Key": "withdrawal-prepare-1", "X-Request-ID": "wd-1"},
        json={
            "source_exchange": "binance",
            "destination_exchange": "okx",
            "asset": "BTC",
            "network": "BTC",
            "amount": "0.01",
            "whitelist_id": whitelist_id,
        },
    )
    prepare_payload = WithdrawalResponse.model_validate_json(prepare_response.text)
    withdrawal_id = prepare_payload.data.id
    approve_response = client.post(
        f"/api/v1/withdrawals/{withdrawal_id}/approve",
        headers={"Idempotency-Key": "withdrawal-approve-1"},
        json={"approval_token": "123456"},
    )
    execute_response = client.post(
        f"/internal/v1/withdrawals/{withdrawal_id}/execute",
        headers={"Idempotency-Key": "withdrawal-execute-1"},
    )
    fetch_response = client.get(f"/api/v1/withdrawals/{withdrawal_id}")
    audit_response = client.get("/api/v1/audit-logs", params={"resource_type": "withdrawal"})

    # Then: the request has a timeline, but execution is blocked by the safety guard.
    approved_payload = WithdrawalResponse.model_validate_json(approve_response.text)
    execution_error = ErrorResponse.model_validate_json(execute_response.text)
    fetched_payload = WithdrawalResponse.model_validate_json(fetch_response.text)
    audit_payload = AuditLogsResponse.model_validate_json(audit_response.text)
    assert prepare_response.status_code == 201
    assert isinstance(withdrawal_id, UUID)
    assert prepare_payload.data.status == "WAITING_APPROVAL"
    assert approve_response.status_code == 200
    assert approved_payload.data.status == "APPROVED"
    assert execute_response.status_code == 409
    assert execution_error.error.code == "EMERGENCY_STOP_ACTIVE"
    assert fetched_payload.data.txid is None
    assert [event.status for event in fetched_payload.data.events] == [
        "REQUESTED",
        "VALIDATING",
        "WAITING_APPROVAL",
        "APPROVED",
        "MANUAL_REVIEW",
    ]
    assert audit_payload.data.items[0].action == "withdrawal.execute.blocked"


def test_withdrawal_prepare_rejects_non_whitelisted_network() -> None:
    # Given: withdrawals can only target exact whitelist entries.
    client = TestClient(create_app(InMemoryStore()))

    # When: an operator prepares a transfer with a missing whitelist id.
    response = client.post(
        "/api/v1/withdrawals/prepare",
        headers={"Idempotency-Key": "withdrawal-prepare-bad-1"},
        json={
            "source_exchange": "binance",
            "destination_exchange": "okx",
            "asset": "BTC",
            "network": "USDT-TRC20",
            "amount": "0.01",
            "whitelist_id": "not-whitelisted",
        },
    )

    # Then: no request is created outside the whitelist boundary.
    payload = ErrorResponse.model_validate_json(response.text)
    assert response.status_code == 409
    assert payload.error.code == "WHITELIST_MISMATCH"


def test_withdrawal_review_state_restore_keeps_idempotency_and_timeline() -> None:
    # Given: a safe mock withdrawal has been prepared and approved.
    original = WithdrawalStore()
    prepared = original.prepare(
        payload=WithdrawalPrepareInput(
            source_exchange="binance",
            destination_exchange="okx",
            asset="BTC",
            network="BTC",
            amount=Decimal("0.01"),
            whitelist_id="cold-okx-btc",
        ),
        idempotency_key="restore-prepare-key",
    )
    assert isinstance(prepared, WithdrawalRequest)
    approval_token = str(123456)
    approved = original.approve(
        withdrawal_id=prepared.id,
        payload=WithdrawalApprovalInput(approval_token=approval_token),
        idempotency_key="restore-approve-key",
    )
    assert isinstance(approved, WithdrawalRequest)

    # When: the persisted review state is loaded into a fresh store.
    restored = WithdrawalStore()
    restored.restore(original.persisted_state())
    duplicate = restored.prepare(
        payload=WithdrawalPrepareInput(
            source_exchange="binance",
            destination_exchange="okx",
            asset="BTC",
            network="BTC",
            amount=Decimal("0.01"),
            whitelist_id="cold-okx-btc",
        ),
        idempotency_key="restore-prepare-key",
    )

    # Then: the approved timeline and prepare key survive without enabling execution.
    assert isinstance(duplicate, WithdrawalRequest)
    assert duplicate.id == prepared.id
    restored_request = restored.get(prepared.id)
    assert restored_request is not None
    assert restored_request.status == "APPROVED"
    assert len(restored_request.events) == 4
