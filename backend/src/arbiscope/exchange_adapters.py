from arbiscope.exchange_adapter_utils import (
    AssetNetwork,
    ExchangeInvalidDataError,
    ExchangeUnsupportedFeatureError,
    JsonMap,
    normalize_symbol,
    validate_book,
)
from arbiscope.exchange_networks import NETWORK_PARSERS
from arbiscope.exchange_order_books import ORDER_BOOK_PARSERS
from arbiscope.exchange_tickers import TICKER_PARSERS
from arbiscope.models import MarketQuote, OrderBook


class FixtureExchangeAdapter:
    code: str

    def __init__(self, code: str) -> None:
        self.code = code

    def parse_order_book(self, raw: JsonMap) -> OrderBook:
        parser = ORDER_BOOK_PARSERS.get(self.code)
        if parser is None:
            raise ExchangeUnsupportedFeatureError(self.code)
        book = parser(raw)
        validate_book(book)
        return book

    def parse_ticker(self, raw: JsonMap) -> MarketQuote:
        parser = TICKER_PARSERS.get(self.code)
        if parser is None:
            raise ExchangeUnsupportedFeatureError(self.code)
        return parser(raw)

    def parse_asset_networks(self, raw: JsonMap) -> list[AssetNetwork]:
        parser = NETWORK_PARSERS.get(self.code)
        if parser is None:
            raise ExchangeUnsupportedFeatureError(self.code)
        return parser(raw)


__all__ = [
    "ExchangeInvalidDataError",
    "ExchangeUnsupportedFeatureError",
    "FixtureExchangeAdapter",
    "normalize_symbol",
]
