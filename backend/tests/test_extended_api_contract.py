from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from fastapi.testclient import TestClient

from arbiscope.main import create_app
from arbiscope.models import utc_now
from arbiscope.responses import (
    AlertHistoryResponse,
    AlertRulesResponse,
    FundingResponse,
    InventoryResponse,
    MarketLatestResponse,
    OpportunitiesResponse,
    OpportunityEvent,
    SettingsResponse,
    WithdrawalResponse,
    WithdrawalWhitelistResponse,
)
from arbiscope.store import InMemoryStore


def test_exchange_settings_and_opportunity_filters_when_operator_updates_runtime() -> None:
    # Given: the API is running with seeded market data and safe defaults.
    client = TestClient(create_app(InMemoryStore()))

    # When: the operator disables Binance market data and lowers the alert threshold.
    exchange_response = client.patch(
        "/api/v1/exchanges/binance",
        json={"market_data_enabled": False},
    )
    settings_response = client.patch(
        "/api/v1/settings",
        json={"min_profit_pct": "0.20", "telegram_enabled": True},
    )
    latest_response = client.get("/api/v1/markets/latest", params={"symbol": "BTC/USDT"})
    opportunities_response = client.get(
        "/api/v1/opportunities",
        params={
            "symbol": "BTC/USDT",
            "trade_amount": "1000",
            "min_profit_pct": "0.20",
            "valid_only": "true",
            "limit": "1",
        },
    )

    # Then: updates are persisted and filtered market/opportunity data reflects them.
    latest_payload = MarketLatestResponse.model_validate_json(latest_response.text)
    settings_payload = SettingsResponse.model_validate_json(settings_response.text)
    opportunities_payload = OpportunitiesResponse.model_validate_json(
        opportunities_response.text,
    )
    assert exchange_response.status_code == 200
    assert settings_response.status_code == 200
    assert latest_payload.data.lowest_ask_exchange == "bybit"
    assert settings_payload.data.telegram_enabled is True
    assert settings_payload.data.trading_enabled is False
    assert settings_payload.data.withdrawal_enabled is False
    items = opportunities_payload.data.items
    assert len(items) == 1
    assert items[0].valid is True
    assert items[0].estimated_profit_pct >= Decimal("0.20")


def test_market_filters_and_strategy_inputs_when_query_is_invalid() -> None:
    # Given: the API is running with the documented safe market sources.
    client = TestClient(create_app(InMemoryStore()))

    # When: a caller narrows the market to OKX or sends invalid query values.
    filtered = client.get(
        "/api/v1/markets/latest",
        params={"symbol": "BTC/USDT", "exchanges": "okx"},
    )
    zero_amount = client.get(
        "/api/v1/markets/latest",
        params={"symbol": "BTC/USDT", "trade_amount": "0"},
    )
    unknown_strategy = client.get(
        "/api/v1/opportunities",
        params={"symbol": "BTC/USDT", "strategy_type": "UNKNOWN"},
    )

    # Then: documented filters apply and invalid public inputs are rejected.
    filtered_payload = MarketLatestResponse.model_validate_json(filtered.text)
    assert filtered.status_code == 200
    assert [item.exchange for item in filtered_payload.data.items] == ["okx"]
    assert zero_amount.status_code == 422
    assert unknown_strategy.status_code == 422


def test_funding_inventory_and_mock_withdrawal_contracts() -> None:
    # Given: future-stage strategies are exposed only as read-only/PAPER surfaces.
    client = TestClient(create_app(InMemoryStore()))

    # When: funding, inventory, and disabled withdrawal endpoints are exercised.
    funding_response = client.get("/api/v1/funding", params={"symbol": "BTC/USDT"})
    funding_settings_response = client.patch(
        "/api/v1/strategy/funding",
        json={
            "enabled": True,
            "max_leverage": "2",
            "reserve_margin_pct": "35",
            "delta_threshold_pct": "4",
        },
    )
    funding_opportunities = client.get(
        "/api/v1/opportunities",
        params={"symbol": "BTC/USDT", "strategy_type": "FUNDING"},
    )
    inventory_response = client.get("/api/v1/inventory")
    whitelist_response = client.get("/api/v1/withdrawals/whitelist")
    whitelist_payload = WithdrawalWhitelistResponse.model_validate_json(whitelist_response.text)
    withdrawal_response = client.post(
        "/api/v1/withdrawals/prepare",
        headers={"Idempotency-Key": "wd-prepare-1"},
        json={
            "source_exchange": "binance",
            "destination_exchange": "okx",
            "asset": "BTC",
            "network": "BTC",
            "amount": "0.01",
            "whitelist_id": whitelist_payload.data.items[0].id,
        },
    )

    # Then: read-only strategy data is visible while withdrawal remains mock-only.
    funding_payload = FundingResponse.model_validate_json(funding_response.text)
    funding_settings_payload = FundingResponse.model_validate_json(
        funding_settings_response.text,
    )
    funding_opportunity_payload = OpportunitiesResponse.model_validate_json(
        funding_opportunities.text,
    )
    inventory_payload = InventoryResponse.model_validate_json(inventory_response.text)
    withdrawal_payload = WithdrawalResponse.model_validate_json(withdrawal_response.text)
    assert funding_response.status_code == 200
    assert funding_payload.data.items[0].strategy_type == "FUNDING"
    assert funding_settings_response.status_code == 200
    assert funding_settings_payload.data.settings.enabled is True
    assert funding_settings_payload.data.settings.max_leverage == Decimal(2)
    assert funding_settings_payload.data.settings.reserve_margin_pct == Decimal(35)
    assert funding_settings_payload.data.settings.delta_threshold_pct == Decimal(4)
    assert funding_opportunities.status_code == 200
    assert funding_opportunity_payload.data.items[0].strategy_type == "FUNDING"
    assert inventory_response.status_code == 200
    assert inventory_payload.data.mode == "PAPER"
    assert withdrawal_response.status_code == 201
    assert withdrawal_payload.data.status == "WAITING_APPROVAL"


def test_funding_strategy_rejects_unsafe_leverage_and_margin() -> None:
    # Given: funding remains a read-only detection surface.
    client = TestClient(create_app(InMemoryStore()))

    # When: a caller attempts to set values outside the documented risk envelope.
    excessive_leverage = client.patch(
        "/api/v1/strategy/funding",
        json={"max_leverage": "6"},
    )
    insufficient_reserve = client.patch(
        "/api/v1/strategy/funding",
        json={"reserve_margin_pct": "29.99"},
    )

    # Then: the API rejects both values before they can affect settings.
    assert excessive_leverage.status_code == 422
    assert insufficient_reserve.status_code == 422


def test_funding_opportunities_exclude_disabled_market_sources() -> None:
    # Given: Binance is disabled for market data collection.
    client = TestClient(create_app(InMemoryStore()))
    _ = client.patch("/api/v1/exchanges/binance", json={"market_data_enabled": False})

    # When: funding opportunities are requested.
    response = client.get(
        "/api/v1/opportunities",
        params={"symbol": "BTC/USDT", "strategy_type": "FUNDING"},
    )

    # Then: no opportunity uses the disabled exchange.
    payload = OpportunitiesResponse.model_validate_json(response.text)
    assert response.status_code == 200
    assert all(item.buy_exchange != "binance" for item in payload.data.items)


def test_alert_rule_patch_test_message_and_opportunity_websocket_contract() -> None:
    # Given: a Telegram rule, and a seeded opportunity old enough to clear min_duration.
    client = TestClient(create_app(InMemoryStore(base_time=utc_now() - timedelta(seconds=30))))
    created = client.post(
        "/api/v1/alert-rules",
        json={
            "name": "BTC spread",
            "symbol": "BTC/USDT",
            "min_profit_pct": "0.20",
            "telegram_enabled": True,
            "enabled": True,
        },
    )
    created_payload = AlertRulesResponse.model_validate_json(created.text)
    rule_id = created_payload.data.items[0].id

    # When: the rule is patched and a test message is sent with an idempotency key.
    patched = client.patch(
        f"/api/v1/alert-rules/{rule_id}",
        json={"cooldown_seconds": 60, "improvement_threshold_pct": "0.05"},
    )
    test_message = client.post(
        f"/api/v1/alert-rules/{rule_id}/test",
        headers={"Idempotency-Key": "alert-test-1"},
    )

    # Then: alert state is suppressed without exposing sensitive Telegram credentials.
    alert_payload = AlertHistoryResponse.model_validate_json(test_message.text)
    alert = alert_payload.data.items[0]
    assert patched.status_code == 200
    assert test_message.status_code == 201
    assert isinstance(alert.id, UUID)
    assert alert.status == "SUPPRESSED"
    assert alert.failure_reason == "TELEGRAM_DISABLED"
    assert "token" not in alert.message.lower()

    # When: a client subscribes to opportunity updates.
    with client.websocket_connect("/ws/opportunities") as websocket:
        websocket.send_json({"action": "subscribe", "symbols": ["BTC/USDT"]})
        event = OpportunityEvent.model_validate_json(websocket.receive_text())

    # Then: the stream emits a typed opportunity event with a sequence number.
    assert event.type == "opportunity_update"
    assert event.sequence >= 1
    assert event.data.symbol == "BTC/USDT"
