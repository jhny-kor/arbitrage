from datetime import UTC, datetime

from arbiscope.models import MarketQuote, OrderBook
from arbiscope.public_market_collector import CollectedMarket, CollectionFailure
from arbiscope.store import InMemoryStore


def test_store_refreshes_market_data_without_losing_failure_isolation() -> None:
    # Given: a successful Binance collection and an isolated OKX collection failure.
    collected_at = datetime(2026, 7, 21, 0, 0, tzinfo=UTC)
    quote = MarketQuote.seed("binance", "BTC/USDT", "100", "101", collected_at)
    book = OrderBook.sample("binance", "BTC/USDT", "100", "101", collected_at)
    store = InMemoryStore()

    # When: the collector result replaces the latest market cache.
    store.replace_collected_market_data(
        collected=[CollectedMarket(quote=quote, book=book)],
        failures=[CollectionFailure(exchange="okx", detail="timeout")],
        collected_at=collected_at,
    )

    # Then: live data is served and only the failed exchange becomes degraded.
    snapshot = store.latest_market(
        symbol="BTC/USDT",
        trade_amount=store.settings.default_trade_amount,
        include_stale=False,
    )
    exchanges = {item.code: item for item in store.exchanges()}
    assert [item.exchange for item in snapshot.items] == ["binance"]
    assert exchanges["binance"].latency_ms == quote.latency_ms
    assert exchanges["okx"].status == "DEGRADED"
    assert exchanges["okx"].last_error == "timeout"
    assert store.health() == (3, 1, 0)
