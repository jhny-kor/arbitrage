import json
from pathlib import Path
from typing import cast

import anyio
import httpx2

from arbiscope.public_market_collector import (
    PUBLIC_MARKET_ENDPOINTS,
    PublicMarketCollector,
    collection_failure_detail,
)


def test_public_market_collector_normalizes_all_documented_exchanges() -> None:
    # Given: each public exchange endpoint returns its documented ticker and book payload.
    payloads = _payloads()

    async def fetch_json(url: str) -> dict[str, object] | list[dict[str, object]]:
        return payloads[url]

    # When: the read-only REST fallback collector polls every MVP exchange.
    collected = anyio.run(PublicMarketCollector(fetch_json=fetch_json).collect)

    # Then: the adapter parsers normalize every market, including the USDT/KRW conversion basis.
    assert [item.quote.exchange for item in collected] == [
        "upbit",
        "upbit",
        "bithumb",
        "coinone",
        "korbit",
        "binance",
        "okx",
        "bybit",
    ]
    assert [item.quote.symbol for item in collected] == [
        "BTC/KRW",
        "USDT/KRW",
        "BTC/KRW",
        "BTC/KRW",
        "BTC/KRW",
        "BTC/USDT",
        "BTC/USDT",
        "BTC/USDT",
    ]
    assert all(item.book.bids[0].price < item.book.asks[0].price for item in collected)


def test_public_market_collector_isolates_malformed_exchange_responses() -> None:
    # Given: Upbit returns an error payload while the other public APIs remain valid.
    payloads = _payloads()
    upbit = PUBLIC_MARKET_ENDPOINTS[0]
    payloads[upbit.ticker_url] = {"error": "temporarily unavailable"}

    async def fetch_json(url: str) -> dict[str, object] | list[dict[str, object]]:
        return payloads[url]

    # When: the collector polls every documented exchange.
    collected, failures = anyio.run(
        PublicMarketCollector(fetch_json=fetch_json).collect_available,
    )

    # Then: only the broken Upbit market is dropped; the FX basis and other venues survive.
    assert [item.quote.exchange for item in collected] == [
        "upbit",
        "bithumb",
        "coinone",
        "korbit",
        "binance",
        "okx",
        "bybit",
    ]
    assert [failure.exchange for failure in failures] == ["upbit"]


def test_public_market_rate_limit_is_reported_as_a_distinct_collector_state() -> None:
    # Given: an exchange responds with an HTTP 429 rate-limit response.
    request = httpx2.Request("GET", "https://api.example.invalid/markets")
    response = httpx2.Response(429, request=request)
    error = httpx2.HTTPStatusError("rate limited", request=request, response=response)

    # When: collection failure details are normalized.
    detail = collection_failure_detail(error)

    # Then: the exchange store can expose RATE_LIMITED instead of a generic degradation.
    assert detail == "RATE_LIMITED"


def _payloads() -> dict[str, dict[str, object] | list[dict[str, object]]]:
    payloads: dict[str, dict[str, object] | list[dict[str, object]]] = {}
    fixture_directory = Path(__file__).parent / "fixtures" / "exchanges"
    for endpoint in PUBLIC_MARKET_ENDPOINTS:
        if "KRW-USDT" in endpoint.ticker_url:
            payloads[endpoint.ticker_url] = [_fx_ticker()]
            payloads[endpoint.book_url] = [_fx_book()]
            continue
        fixture = cast(
            "dict[str, object]",
            json.loads((fixture_directory / endpoint.code / "contract.json").read_text()),
        )
        ticker_case = cast("dict[str, object]", fixture["ticker"])
        book_case = cast("dict[str, object]", fixture["order_book"])
        ticker = cast("dict[str, object]", ticker_case["raw"])
        book = cast("dict[str, object]", book_case["raw"])
        if endpoint.code == "upbit":
            upbit_ticker: dict[str, object] = {
                key: value
                for key, value in ticker.items()
                if key not in {"bid_price", "bid_size", "ask_price", "ask_size"}
            }
            ticker = upbit_ticker
        if endpoint.code == "bybit":
            bybit_result: dict[str, object] = {
                **cast("dict[str, object]", book["data"]),
                "ts": book["ts"],
            }
            bybit_book: dict[str, object] = {"result": bybit_result}
            book = bybit_book
        payloads[endpoint.ticker_url] = [ticker] if endpoint.code == "upbit" else ticker
        payloads[endpoint.book_url] = [book] if endpoint.code == "upbit" else book
    return payloads


def _fx_ticker() -> dict[str, object]:
    return {
        "_meta": {"received_timestamp": "2026-06-13T03:00:00.110Z"},
        "market": "KRW-USDT",
        "timestamp": 1781319600000,
        "bid_price": "1389.00",
        "bid_size": "12000",
        "ask_price": "1390.00",
        "ask_size": "9000",
        "trade_price": "1389.50",
        "acc_trade_volume_24h": "1500000",
    }


def _fx_book() -> dict[str, object]:
    return {
        "_meta": {"received_timestamp": "2026-06-13T03:00:00.120Z"},
        "market": "KRW-USDT",
        "timestamp": 1781319600000,
        "orderbook_units": [
            {
                "ask_price": "1390.00",
                "ask_size": "9000",
                "bid_price": "1389.00",
                "bid_size": "12000",
            },
            {
                "ask_price": "1390.50",
                "ask_size": "15000",
                "bid_price": "1388.50",
                "bid_size": "18000",
            },
        ],
    }
