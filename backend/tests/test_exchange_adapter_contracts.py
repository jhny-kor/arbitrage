import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest

from arbiscope.exchange_adapter_utils import JsonMap, as_list, as_map, quote
from arbiscope.exchange_adapters import (
    ExchangeInvalidDataError,
    FixtureExchangeAdapter,
    normalize_symbol,
)

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "exchanges"


@pytest.mark.parametrize(
    "exchange",
    ["upbit", "bithumb", "coinone", "korbit", "binance", "okx", "bybit"],
)
def test_order_book_ticker_and_network_contracts(exchange: str) -> None:
    # Given: a captured exchange fixture with raw payloads and expected standard fields.
    fixture = _load_fixture(exchange)
    adapter = FixtureExchangeAdapter(exchange)
    order_book_case = as_map(fixture["order_book"])
    ticker_case = as_map(fixture["ticker"])

    # When: raw exchange payloads are parsed into common ArbiScope models.
    order_book = adapter.parse_order_book(as_map(order_book_case["raw"]))
    ticker = adapter.parse_ticker(as_map(ticker_case["raw"]))

    # Then: symbol, ordering, precision, and sequence fields are normalized.
    expected_book = as_map(order_book_case["expected"])
    expected_ticker = as_map(ticker_case["expected"])
    assert order_book.symbol == expected_book["symbol"]
    assert str(order_book.bids[0].price) == expected_book["bid"]
    assert str(order_book.asks[0].price) == expected_book["ask"]
    assert order_book.sequence_id == expected_book["sequence_id"]
    assert order_book.bids[0].price > order_book.bids[1].price
    assert order_book.asks[0].price < order_book.asks[1].price
    assert ticker.symbol == expected_ticker["symbol"]
    assert str(ticker.bid) == expected_ticker["bid"]
    assert str(ticker.ask) == expected_ticker["ask"]
    assert str(ticker.last) == expected_ticker["last"]

    # And: network metadata is checked where it can be captured at all. Some venues expose
    # withdrawal fees only behind a signed key, so a read-only capture cannot include them.
    if "asset_networks" not in fixture:
        return
    networks_case = as_map(fixture["asset_networks"])
    networks = adapter.parse_asset_networks(as_map(networks_case["raw"]))
    expected_network = as_map(as_list(networks_case["expected"])[0])
    assert networks[0].asset == expected_network["asset"]
    assert networks[0].network == expected_network["network"]
    assert str(networks[0].withdrawal_fee) == expected_network["withdrawal_fee"]


def test_adapter_rejects_crossed_order_books_before_standardization() -> None:
    # Given: a fixture order book whose best bid crosses the best ask.
    fixture = _load_fixture("binance")
    order_book_case = as_map(fixture["order_book"])
    raw = dict(as_map(order_book_case["raw"]))
    raw["bids"] = [["104300.00", "0.1"]]
    raw["asks"] = [["104200.00", "0.1"]]

    # When/Then: parsing fails before invalid market data can enter the engine.
    with pytest.raises(ExchangeInvalidDataError):
        _ = FixtureExchangeAdapter("binance").parse_order_book(raw)


def test_symbol_normalization_contracts() -> None:
    # Given/When/Then: exchange-native market symbols map to canonical ArbiScope symbols.
    assert normalize_symbol(exchange="upbit", raw_symbol="KRW-BTC") == "BTC/KRW"
    assert normalize_symbol(exchange="upbit", raw_symbol="KRW-USDT") == "USDT/KRW"
    assert normalize_symbol(exchange="bithumb", raw_symbol="KRW-BTC") == "BTC/KRW"
    assert normalize_symbol(exchange="coinone", raw_symbol="btc_krw") == "BTC/KRW"
    assert normalize_symbol(exchange="korbit", raw_symbol="btc_krw") == "BTC/KRW"
    assert normalize_symbol(exchange="binance", raw_symbol="BTCUSDT") == "BTC/USDT"
    assert normalize_symbol(exchange="okx", raw_symbol="BTC-USDT") == "BTC/USDT"
    assert normalize_symbol(exchange="bybit", raw_symbol="BTCUSDT") == "BTC/USDT"


def test_quote_clamps_negative_latency_from_exchange_clock_skew() -> None:
    # Given: a source exchange timestamp that is slightly ahead of the local receive time.
    received_at = datetime(2026, 7, 21, tzinfo=UTC)

    # When: the quote is standardized for the market API.
    result = quote(
        exchange="bybit",
        symbol="BTC/USDT",
        bid="100",
        bid_qty="1",
        ask="101",
        ask_qty="1",
        last="100.5",
        volume_24h="10",
        source_timestamp=received_at + timedelta(milliseconds=20),
        received_timestamp=received_at,
    )

    # Then: latency remains a non-negative measurement.
    assert result.latency_ms == 0
    assert result.bid == Decimal(100)


def _load_fixture(exchange: str) -> dict[str, object]:
    return cast("JsonMap", json.loads((FIXTURE_DIR / exchange / "contract.json").read_text()))
