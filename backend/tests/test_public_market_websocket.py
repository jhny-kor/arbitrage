import json
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import cast

import pytest

from arbiscope.public_market_collector import CollectionFailure
from arbiscope.public_market_websocket import (
    PublicWebSocketMarketCollector,
    PublicWebSocketSettings,
    WebSocketEndpoint,
    has_stream_gap,
    parse_websocket_market_update,
)


def test_public_websocket_adapters_normalize_live_orderbook_messages() -> None:
    # Given: one public orderbook message from each supported exchange stream.
    messages = {
        "upbit": {
            "timestamp": 1_700_000_000_000,
            "stream_type": "REALTIME",
            "orderbook_units": [
                {"bid_price": "100", "bid_size": "2", "ask_price": "101", "ask_size": "3"}
            ],
        },
        "binance": {"u": 10, "b": "100", "B": "2", "a": "101", "A": "3"},
        "okx": {
            "data": [
                {
                    "bids": [["100", "2", "0", "1"]],
                    "asks": [["101", "3", "0", "1"]],
                    "ts": "1700000000000",
                    "seqId": "11",
                    "prevSeqId": "10",
                }
            ]
        },
        "bybit": {
            "type": "snapshot",
            "ts": 1_700_000_000_000,
            "data": {"u": 12, "b": [["100", "2"]], "a": [["101", "3"]]},
        },
    }

    # When: the public WebSocket adapters normalize the messages.
    updates = {
        code: parse_websocket_market_update(
            code=code,
            payload=cast("dict[str, object]", payload),
        )
        for code, payload in messages.items()
    }

    # Then: each stream supplies a typed top-of-book quote and sequence identifier.
    assert updates["upbit"].market.quote.symbol == "BTC/KRW"
    assert updates["binance"].market.quote.symbol == "BTC/USDT"
    assert updates["okx"].market.book.sequence_id == 11
    assert updates["bybit"].market.quote.bid == 100


def test_okx_stream_gap_is_detected_but_snapshot_resets_sequence() -> None:
    # Given: an incremental OKX message has a previous sequence that does not match local state.
    gap = parse_websocket_market_update(
        code="okx",
        payload={
            "data": [
                {
                    "bids": [["100", "2"]],
                    "asks": [["101", "3"]],
                    "ts": "1700000000000",
                    "seqId": "21",
                    "prevSeqId": "19",
                }
            ]
        },
    )
    snapshot = parse_websocket_market_update(
        code="bybit",
        payload={
            "type": "snapshot",
            "ts": 1_700_000_000_000,
            "data": {"u": 1, "b": [["100", "2"]], "a": [["101", "3"]]},
        },
    )

    # When: continuity checks compare the messages with prior stream state.
    gap_detected = has_stream_gap(update=gap, previous_sequence_id=20)
    snapshot_resets = has_stream_gap(update=snapshot, previous_sequence_id=20)

    # Then: only the broken incremental sequence requests fallback recovery.
    assert gap_detected is True
    assert snapshot_resets is False


def test_recorded_okx_gap_fixture_requires_per_exchange_recovery() -> None:
    # Given: a captured OKX books5 snapshot and its discontinuous incremental update.
    fixture_path = Path(__file__).parent / "fixtures" / "streams" / "okx_gap.json"
    snapshot_payload, gap_payload = json.loads(fixture_path.read_text())
    snapshot = parse_websocket_market_update(code="okx", payload=snapshot_payload)
    gap = parse_websocket_market_update(code="okx", payload=gap_payload)

    # When: the later sequence is compared against the local snapshot sequence.
    requires_recovery = has_stream_gap(update=gap, previous_sequence_id=snapshot.sequence_id)

    # Then: recovery is required only for the affected OKX stream.
    assert requires_recovery is True


class _StopStreamError(Exception):
    pass


class _FakeWebSocket:
    def __init__(self, messages: list[str]) -> None:
        self._messages: Iterator[str] = iter(messages)
        self.sent: list[str] = []

    async def send(self, message: str) -> None:
        self.sent.append(message)

    async def recv(self) -> str:
        return next(self._messages)


@pytest.mark.anyio
async def test_websocket_runner_isolates_gap_and_requests_exchange_fallback() -> None:
    # Given: an OKX stream emits a snapshot followed by a discontinuous incremental update.
    websocket = _FakeWebSocket(
        [
            '{"arg":{"channel":"books5"},"data":[{"bids":[["100","2"]],"asks":[["101","3"]],"ts":"1700000000000","seqId":"10"}]}',
            '{"arg":{"channel":"books5"},"data":[{"bids":[["100","2"]],"asks":[["101","3"]],"ts":"1700000000100","seqId":"12","prevSeqId":"9"}]}',
        ]
    )
    collected: list[str] = []
    failures: list[CollectionFailure] = []

    @asynccontextmanager
    async def connector(_url: str) -> AsyncGenerator[_FakeWebSocket]:
        yield websocket

    async def on_collected(market: object) -> None:
        collected.append(str(market))

    async def on_failure(failure: CollectionFailure) -> None:
        failures.append(failure)

    async def stop_after_recovery(_seconds: float) -> None:
        raise _StopStreamError

    collector = PublicWebSocketMarketCollector(connector=connector, sleep=stop_after_recovery)

    # When: the runner sees the sequence discontinuity.
    with pytest.raises(_StopStreamError):
        await collector.run_endpoint(
            endpoint=WebSocketEndpoint(
                code="okx",
                url="wss://example.invalid",
                subscription={"op": "subscribe"},
            ),
            on_collected=on_collected,
            on_failure=on_failure,
            settings=PublicWebSocketSettings(),
        )

    # Then: the healthy snapshot is delivered and only that exchange asks for recovery.
    assert len(collected) == 1
    assert [failure.detail for failure in failures] == ["MARKET_STREAM_GAP"]
    assert websocket.sent == ['{"op": "subscribe"}']
