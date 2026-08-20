from datetime import UTC, datetime, timedelta
from decimal import Decimal

from arbiscope.market import select_market_snapshot
from arbiscope.models import ExchangeStatus, MarketQuote


def test_select_market_snapshot_when_one_quote_is_stale() -> None:
    # Given: four exchange quotes where Upbit is older than the stale window.
    now = datetime(2026, 6, 13, 3, 0, 4, tzinfo=UTC)
    quotes = [
        MarketQuote.seed("upbit", "BTC/USDT", "104300", "104420", now - timedelta(seconds=4)),
        MarketQuote.seed("binance", "BTC/USDT", "104180", "104210", now),
        MarketQuote.seed("okx", "BTC/USDT", "104260", "104300", now),
        MarketQuote.seed("bybit", "BTC/USDT", "104220", "104250", now),
    ]

    # When: stale quotes are excluded from the latest-market snapshot.
    snapshot = select_market_snapshot(
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        quotes=quotes,
        now=now,
        stale_ms=3000,
        include_stale=False,
    )

    # Then: Upbit is marked stale and excluded from best-price highlighting.
    exchanges = [item.exchange for item in snapshot.items]
    assert exchanges == ["binance", "okx", "bybit"]
    assert snapshot.lowest_ask_exchange == "binance"
    assert snapshot.highest_bid_exchange == "okx"
    assert snapshot.items[0].is_lowest_ask is True
    assert snapshot.items[1].is_highest_bid is True


def test_select_market_snapshot_when_include_stale_is_true() -> None:
    # Given: a stale quote and a healthy quote for the same symbol.
    now = datetime(2026, 6, 13, 3, 0, 4, tzinfo=UTC)
    quotes = [
        MarketQuote.seed("upbit", "BTC/USDT", "104300", "104420", now - timedelta(seconds=4)),
        MarketQuote.seed("binance", "BTC/USDT", "104180", "104210", now),
    ]

    # When: stale quotes are requested for display.
    snapshot = select_market_snapshot(
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        quotes=quotes,
        now=now,
        stale_ms=3000,
        include_stale=True,
    )

    # Then: stale rows remain visible but are not selected as best prices.
    by_exchange = {item.exchange: item for item in snapshot.items}
    assert by_exchange["upbit"].status == ExchangeStatus.STALE
    assert by_exchange["upbit"].is_lowest_ask is False
    assert snapshot.lowest_ask_exchange == "binance"
