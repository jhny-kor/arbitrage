from decimal import Decimal

from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient

from arbiscope.main import create_app
from arbiscope.responses import MarketEvent, MarketLatestResponse
from arbiscope.store import InMemoryStore


def test_read_only_api_contract() -> None:
    # Given: the FastAPI app is running with seeded read-only market data.
    client = TestClient(create_app(InMemoryStore()))

    # When: the documented core REST endpoints are queried.
    health = client.get("/api/v1/health")
    exchanges = client.get("/api/v1/exchanges")
    latest = client.get("/api/v1/markets/latest", params={"symbol": "BTC/USDT"})
    opportunities = client.get("/api/v1/opportunities", params={"symbol": "BTC/USDT"})

    # Then: the API returns wrapped data and keeps trading/withdrawals disabled.
    assert health.status_code == 200
    assert health.json()["data"]["status"] == "ok"
    assert exchanges.status_code == 200
    assert latest.status_code == 200
    assert opportunities.status_code == 200
    assert exchanges.json()["data"]["items"][0]["trading_enabled"] is False
    assert exchanges.json()["data"]["items"][0]["withdrawal_enabled"] is False
    assert latest.json()["data"]["lowest_ask_exchange"] == "binance"
    # Upbit is a KRW venue: it only wins the best bid once every price is compared in USDT.
    assert latest.json()["data"]["highest_bid_exchange"] == "upbit"
    assert opportunities.json()["data"]["items"][0]["symbol"] == "BTC/USDT"

    # And: the KRW row is converted with the collected USDT/KRW rate, keeping native prices.
    snapshot = MarketLatestResponse.model_validate_json(latest.text).data
    upbit_row = next(row for row in snapshot.items if row.exchange == "upbit")
    assert snapshot.fx_rate is not None
    assert snapshot.fx_rate.pair == "USDT/KRW"
    assert upbit_row.native_symbol == "BTC/KRW"
    assert upbit_row.native_bid is not None
    expected_bid = upbit_row.native_bid / snapshot.fx_rate.rate
    assert abs(upbit_row.bid - expected_bid) < Decimal("0.0001")
    assert upbit_row.bid < upbit_row.native_bid


def test_market_websocket_contract() -> None:
    # Given: the FastAPI app exposes the documented market WebSocket.
    client = TestClient(create_app(InMemoryStore()))

    # When: a client subscribes to BTC/USDT updates.
    with client.websocket_connect("/ws/markets") as websocket:
        websocket.send_json(
            {
                "action": "subscribe",
                "symbols": ["BTC/USDT"],
                "exchanges": ["upbit", "binance", "okx", "bybit"],
            },
        )
        event = MarketEvent.model_validate_json(websocket.receive_text())

    # Then: the stream emits a market_update event with decimal fields as strings.
    assert event.type == "market_update"
    assert event.data.symbol == "BTC/USDT"
    assert isinstance(event.data.ask, str)


def test_websockets_close_cleanly_when_subscription_has_no_data() -> None:
    # Given: the API is running without any market data for an unknown symbol.
    client = TestClient(create_app(InMemoryStore()))
    market_close_code: int | None = None
    opportunity_close_code: int | None = None

    # When: a client subscribes to market and opportunity updates for that symbol.
    with client.websocket_connect("/ws/markets") as websocket:
        websocket.send_json({"action": "subscribe", "symbols": ["UNKNOWN/USDT"]})
        try:
            _ = websocket.receive_text()
        except WebSocketDisconnect as error:
            market_close_code = error.code
    with client.websocket_connect("/ws/opportunities") as websocket:
        websocket.send_json({"action": "subscribe", "symbols": ["UNKNOWN/USDT"]})
        try:
            _ = websocket.receive_text()
        except WebSocketDisconnect as error:
            opportunity_close_code = error.code

    # Then: neither subscription crashes the server process.
    assert market_close_code == 1008
    assert opportunity_close_code == 1008


def test_websockets_reject_malformed_subscriptions_cleanly() -> None:
    # Given: a connected client sends invalid JSON instead of a subscription.
    client = TestClient(create_app(InMemoryStore()))
    market_close_code: int | None = None
    opportunity_close_code: int | None = None

    # When: both WebSocket routes parse the malformed payload.
    with client.websocket_connect("/ws/markets") as websocket:
        websocket.send_text("{invalid")
        try:
            _ = websocket.receive_text()
        except WebSocketDisconnect as error:
            market_close_code = error.code
    with client.websocket_connect("/ws/opportunities") as websocket:
        websocket.send_text("{invalid")
        try:
            _ = websocket.receive_text()
        except WebSocketDisconnect as error:
            opportunity_close_code = error.code

    # Then: the client receives a policy close, not an unhandled validation error.
    assert market_close_code == 1008
    assert opportunity_close_code == 1008
