from collections.abc import Sequence
from datetime import timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from arbiscope.inventory import InventoryBalance
from arbiscope.main import create_app
from arbiscope.models import utc_now
from arbiscope.responses import (
    AuditLogsResponse,
    ExecutionResponse,
    ExecutionsResponse,
    InventoryResponse,
    InventoryStrategyResponse,
    OpportunitiesResponse,
)
from arbiscope.store import InMemoryStore


def test_inventory_paper_execution_settles_without_live_trading() -> None:
    # Given: a valid opportunity exists and PAPER execution is allowed past emergency stop.
    client = _client()
    settings_response = client.patch("/api/v1/settings", json={"emergency_stop": False})
    opportunity_id = _first_valid_opportunity_id(client)
    before_response = client.get("/api/v1/inventory")
    before_balances = InventoryResponse.model_validate_json(before_response.text).data.balances

    # When: the internal execution service submits the opportunity in PAPER mode.
    response = client.post(
        f"/internal/v1/executions/{opportunity_id}/submit",
        headers={"Idempotency-Key": "inventory-paper-1", "X-Request-ID": "inv-exec-1"},
    )
    executions_response = client.get("/api/v1/executions")
    inventory_response = client.get("/api/v1/inventory")
    audit_response = client.get("/api/v1/audit-logs", params={"resource_type": "execution"})

    # Then: the execution is settled virtually, with no live order side effects.
    execution = ExecutionResponse.model_validate_json(response.text).data
    executions = ExecutionsResponse.model_validate_json(executions_response.text).data.items
    balances = InventoryResponse.model_validate_json(inventory_response.text).data.balances
    audit_items = AuditLogsResponse.model_validate_json(audit_response.text).data.items
    assert settings_response.status_code == 200
    assert response.status_code == 201
    assert execution.status == "SETTLED"
    assert execution.mode == "PAPER"
    assert str(execution.opportunity_id) == opportunity_id
    assert execution.trading_enabled is False
    assert execution.live_order_count == 0
    assert execution.buy_order.txless is True
    assert execution.sell_order.txless is True
    assert execution.matched_qty == execution.buy_filled_qty
    assert execution.matched_qty == execution.sell_filled_qty
    assert execution.realized_pnl > Decimal(0)
    assert executions_response.status_code == 200
    assert executions[0].id == execution.id
    # The buy venue spends quote currency, whichever exchange the engine picked.
    buy_exchange = execution.buy_order.exchange
    assert _available(balances=balances, exchange=buy_exchange, asset="USDT") < _available(
        balances=before_balances,
        exchange=buy_exchange,
        asset="USDT",
    )
    assert audit_items[0].action == "inventory.execution.settled"
    assert audit_items[0].request_id == "inv-exec-1"


def test_inventory_paper_execution_is_idempotent_when_key_is_reused() -> None:
    # Given: a valid opportunity can be submitted in PAPER mode.
    client = _client()
    _ = client.patch("/api/v1/settings", json={"emergency_stop": False})
    opportunity_id = _first_valid_opportunity_id(client)
    headers = {"Idempotency-Key": "inventory-paper-idempotent"}

    # When: the same submit request is retried with the same idempotency key.
    first = client.post(f"/internal/v1/executions/{opportunity_id}/submit", headers=headers)
    second = client.post(f"/internal/v1/executions/{opportunity_id}/submit", headers=headers)
    executions_response = client.get("/api/v1/executions")

    # Then: the original execution is replayed and no duplicate history row is created.
    first_execution = ExecutionResponse.model_validate_json(first.text).data
    second_execution = ExecutionResponse.model_validate_json(second.text).data
    executions = ExecutionsResponse.model_validate_json(executions_response.text).data.items
    assert first.status_code == 201
    assert second.status_code == 200
    assert first_execution.id == second_execution.id
    assert len(executions) == 1


def test_inventory_execution_records_abort_when_emergency_stop_is_active() -> None:
    # Given: the system starts with the emergency stop enabled.
    client = _client()
    opportunity_id = _first_valid_opportunity_id(client)

    # When: the internal execution service attempts to submit the opportunity.
    response = client.post(
        f"/internal/v1/executions/{opportunity_id}/submit",
        headers={"Idempotency-Key": "inventory-paper-aborted"},
    )
    executions_response = client.get("/api/v1/executions")

    # Then: the attempt is recorded as aborted and still performs no live orders.
    execution = ExecutionResponse.model_validate_json(response.text).data
    executions = ExecutionsResponse.model_validate_json(executions_response.text).data.items
    assert response.status_code == 201
    assert execution.status == "ABORTED"
    assert execution.abort_reason == "EMERGENCY_STOP_ACTIVE"
    assert execution.live_order_count == 0
    assert executions[0].id == execution.id


def test_inventory_execution_rejects_stale_signal_before_settlement() -> None:
    # Given: a valid signal detected 30s ago, older than the operator's stale threshold.
    client = TestClient(create_app(InMemoryStore(base_time=utc_now() - timedelta(seconds=30))))
    _ = client.patch(
        "/api/v1/settings",
        json={"emergency_stop": False, "market_stale_ms": 1000},
    )
    opportunity_id = _first_valid_opportunity_id(client)

    # When: the internal execution service submits the stale signal.
    response = client.post(
        f"/internal/v1/executions/{opportunity_id}/submit",
        headers={"Idempotency-Key": "inventory-paper-stale"},
    )

    # Then: PAPER execution records a rejected attempt and keeps live orders closed.
    execution = ExecutionResponse.model_validate_json(response.text).data
    assert response.status_code == 201
    assert execution.status == "REJECTED"
    assert execution.abort_reason == "STALE_SIGNAL"
    assert execution.live_order_count == 0


def test_inventory_execution_rejects_when_balances_are_insufficient() -> None:
    # Given: the operator requests a notional larger than the PAPER inventory can fund.
    client = _client()
    _ = client.patch(
        "/api/v1/settings",
        json={"emergency_stop": False, "default_trade_amount": "10000"},
    )
    _ = client.patch(
        "/api/v1/strategy/inventory",
        json={"max_order_amount": "10000"},
    )
    opportunity_id = _first_valid_opportunity_id(client, trade_amount="10000")

    # When: the internal execution service submits the oversized opportunity.
    response = client.post(
        f"/internal/v1/executions/{opportunity_id}/submit",
        headers={"Idempotency-Key": "inventory-paper-insufficient"},
    )

    # Then: precheck fails before settlement and no live orders are emitted.
    execution = ExecutionResponse.model_validate_json(response.text).data
    assert response.status_code == 201
    assert execution.status == "REJECTED"
    assert execution.abort_reason == "INSUFFICIENT_BALANCE"
    assert execution.live_order_count == 0


def test_inventory_partial_fill_settles_matched_quantity_inside_leg_limit() -> None:
    # Given: a PAPER fill has a small sell-leg shortfall within the leg-risk limit.
    client = _client()
    _ = client.patch("/api/v1/settings", json={"emergency_stop": False})
    _ = client.patch("/api/v1/strategy/inventory", json={"leg_risk_abs": "100"})
    opportunity_id = _first_valid_opportunity_id(client)

    # When: the internal execution service receives partial fill ratios.
    response = client.post(
        f"/internal/v1/executions/{opportunity_id}/submit",
        headers={"Idempotency-Key": "inventory-paper-partial"},
        json={"buy_fill_ratio": "1", "sell_fill_ratio": "0.99"},
    )

    # Then: it settles only the matched quantity and records no live order.
    execution = ExecutionResponse.model_validate_json(response.text).data
    assert response.status_code == 201
    assert execution.status == "PARTIALLY_FILLED"
    assert execution.buy_order.status == "FILLED"
    assert execution.sell_order.status == "PARTIALLY_FILLED"
    assert execution.matched_qty == execution.sell_filled_qty
    assert execution.buy_filled_qty > execution.sell_filled_qty
    assert execution.leg_imbalance_notional < Decimal(100)
    assert execution.live_order_count == 0


def test_inventory_partial_fill_blocks_when_leg_limit_is_exceeded() -> None:
    # Given: a PAPER fill would leave one leg materially exposed.
    client = _client()
    _ = client.patch("/api/v1/settings", json={"emergency_stop": False})
    opportunity_id = _first_valid_opportunity_id(client)

    # When: the sell leg only partially fills.
    response = client.post(
        f"/internal/v1/executions/{opportunity_id}/submit",
        headers={"Idempotency-Key": "inventory-paper-leg-risk"},
        json={"buy_fill_ratio": "1", "sell_fill_ratio": "0.50"},
    )
    audit_response = client.get("/api/v1/audit-logs", params={"resource_type": "execution"})

    # Then: the execution is marked leg-imbalanced and the audit trail records it.
    execution = ExecutionResponse.model_validate_json(response.text).data
    audit_items = AuditLogsResponse.model_validate_json(audit_response.text).data.items
    assert response.status_code == 201
    assert execution.status == "LEG_IMBALANCED"
    assert execution.abort_reason == "LEG_RISK_LIMIT_EXCEEDED"
    assert execution.matched_qty == execution.sell_filled_qty
    assert execution.leg_imbalance_notional > Decimal(50)
    assert execution.live_order_count == 0
    assert audit_items[0].action == "inventory.execution.leg_imbalanced"


def test_inventory_strategy_settings_and_live_mode_gate() -> None:
    # Given: inventory strategy settings are PAPER-only by default.
    client = _client()

    # When: the operator adjusts conservative PAPER parameters and then asks for LIVE.
    settings_response = client.patch(
        "/api/v1/strategy/inventory",
        headers={"X-Request-ID": "inventory-settings-1"},
        json={
            "drift_threshold_pct": "15",
            "max_order_amount": "500",
            "max_rebalance_transfers": 1,
            "leg_risk_limit_pct": "0.25",
            "leg_risk_abs": "25",
        },
    )
    inventory_response = client.get("/api/v1/inventory")
    live_response = client.post("/api/v1/strategy/inventory/mode", json={"mode": "LIVE"})

    # Then: settings persist, rebalance proposals respect the threshold, and LIVE is blocked.
    settings = InventoryStrategyResponse.model_validate_json(settings_response.text).data
    inventory = InventoryResponse.model_validate_json(inventory_response.text).data
    assert settings_response.status_code == 200
    assert settings.drift_threshold_pct == Decimal(15)
    assert settings.max_order_amount == Decimal(500)
    assert settings.max_rebalance_transfers == 1
    assert settings.leg_risk_limit_pct == Decimal("0.25")
    assert settings.leg_risk_abs == Decimal(25)
    assert inventory.rebalance_tasks == []
    assert live_response.status_code == 409


def _first_valid_opportunity_id(client: TestClient, trade_amount: str = "1000") -> str:
    response = client.get(
        "/api/v1/opportunities",
        params={
            "symbol": "BTC/USDT",
            "trade_amount": trade_amount,
            "valid_only": "true",
            "limit": "1",
        },
    )
    items = OpportunitiesResponse.model_validate_json(response.text).data.items
    assert response.status_code == 200
    assert len(items) == 1
    return str(items[0].id)


def _client() -> TestClient:
    return TestClient(create_app(InMemoryStore()))


def _available(
    *,
    balances: Sequence[InventoryBalance],
    exchange: str,
    asset: str,
) -> Decimal:
    matching = [
        balance.available
        for balance in balances
        if balance.exchange == exchange and balance.asset == asset
    ]
    assert len(matching) == 1
    return matching[0]
