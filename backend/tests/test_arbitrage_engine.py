from datetime import UTC, datetime
from decimal import Decimal

from arbiscope.arbitrage import build_opportunities, calculate_buy_vwap, calculate_sell_vwap
from arbiscope.models import FeeProfile, FxRate, OrderBook, OrderBookLevel


def test_calculate_buy_vwap_when_first_level_is_insufficient() -> None:
    # Given: a buy book where the first ask level cannot fill the trade amount.
    book = OrderBook(
        exchange="binance",
        symbol="BTC/USDT",
        bids=[OrderBookLevel(price=Decimal(99), quantity=Decimal(5))],
        asks=[
            OrderBookLevel(price=Decimal(100), quantity=Decimal(1)),
            OrderBookLevel(price=Decimal(110), quantity=Decimal(1)),
        ],
        source_timestamp=datetime(2026, 6, 13, 3, 0, tzinfo=UTC),
        received_timestamp=datetime(2026, 6, 13, 3, 0, tzinfo=UTC),
    )

    # When: VWAP is calculated for a 150 USDT buy.
    result = calculate_buy_vwap(book=book, trade_amount=Decimal(150))

    # Then: the calculation consumes multiple asks and returns the purchased quantity.
    assert result.quantity == Decimal("1.454545454545454545")
    assert result.vwap == Decimal("103.125000000000000000")


def test_calculate_sell_vwap_when_liquidity_is_insufficient() -> None:
    # Given: a sell book with less quantity than the required sale.
    book = OrderBook(
        exchange="okx",
        symbol="BTC/USDT",
        bids=[OrderBookLevel(price=Decimal(120), quantity=Decimal("0.5"))],
        asks=[OrderBookLevel(price=Decimal(121), quantity=Decimal(1))],
        source_timestamp=datetime(2026, 6, 13, 3, 0, tzinfo=UTC),
        received_timestamp=datetime(2026, 6, 13, 3, 0, tzinfo=UTC),
    )

    # When: the engine attempts to sell more BTC than the bids can absorb.
    result = calculate_sell_vwap(book=book, quantity=Decimal(1))

    # Then: liquidity failure is explicit.
    assert result.invalid_reason == "INSUFFICIENT_LIQUIDITY"


def test_build_opportunities_when_transfer_profit_is_negative() -> None:
    # Given: two exchanges with common BTC network but fee-adjusted spread below zero.
    detected_at = datetime(2026, 6, 13, 3, 0, tzinfo=UTC)
    books = [
        OrderBook.sample("binance", "BTC/USDT", bid="100", ask="101", at=detected_at),
        OrderBook.sample("okx", "BTC/USDT", bid="101.1", ask="101.2", at=detected_at),
    ]
    fee_profiles = {
        "binance": FeeProfile(taker_fee=Decimal("0.001"), estimated=False),
        "okx": FeeProfile(taker_fee=Decimal("0.001"), estimated=False),
    }
    fx_rate = FxRate(
        pair="USDT/KRW",
        rate=Decimal("1389.50"),
        source="upbit",
        as_of=detected_at,
    )

    # When: opportunities are generated with safety margin and transfer fees.
    opportunities = build_opportunities(
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        books=books,
        fee_profiles=fee_profiles,
        common_networks={("binance", "okx"): ["BTC"]},
        fx_rate=fx_rate,
        safety_margin_pct=Decimal("0.10"),
        execution_buffer_pct=Decimal("0.05"),
        detected_at=detected_at,
    )

    # Then: the pair stays visible under both strategies, each invalid for negative profit —
    # a 0.099% spread does not even cover inventory's fees, let alone a transfer.
    assert {item.strategy_type for item in opportunities} == {"TRANSFER", "INVENTORY"}
    assert all(item.valid is False for item in opportunities)
    assert all(item.invalid_reason == "NEGATIVE_PROFIT" for item in opportunities)
    assert all(item.fx_rate == fx_rate for item in opportunities)
