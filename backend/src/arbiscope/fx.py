from decimal import Decimal, localcontext
from typing import Final

from arbiscope.models import FxRate, MarketQuote, OrderBook, OrderBookLevel

USDT: Final[str] = "USDT"
FX_PAIR: Final[str] = "USDT/KRW"
CONVERSION_PRECISION: Final[int] = 50
ZERO: Final[Decimal] = Decimal(0)
# Matches DB NUMERIC(38,18) and the arbitrage engine's scale.
DECIMAL_SCALE: Final[Decimal] = Decimal("0.000000000000000001")


def base_asset_of(symbol: str) -> str:
    return symbol.split("/", maxsplit=1)[0]


def quote_currency_of(symbol: str) -> str:
    parts = symbol.split("/", maxsplit=1)
    return parts[1] if len(parts) > 1 else ""


def is_usdt_quoted(symbol: str) -> bool:
    return quote_currency_of(symbol) == USDT


def is_fx_symbol(symbol: str) -> bool:
    return symbol == FX_PAIR


def fx_spread_pct(fx_rate: FxRate) -> Decimal:
    """Round-trip conversion cost implied by the USDT/KRW order book spread."""
    if fx_rate.bid <= ZERO or fx_rate.ask <= ZERO:
        return ZERO
    with localcontext() as context:
        context.prec = CONVERSION_PRECISION
        mid = (fx_rate.bid + fx_rate.ask) / Decimal(2)
        return (fx_rate.ask - fx_rate.bid) / mid


def to_usdt_book(*, book: OrderBook, fx_rate: FxRate | None) -> OrderBook | None:
    """Convert a non-USDT book into USDT prices. None means conversion is impossible."""
    if is_usdt_quoted(book.symbol):
        return book
    if fx_rate is None:
        return None
    with localcontext() as context:
        context.prec = CONVERSION_PRECISION
        return book.model_copy(
            update={
                "bids": [_converted_level(level, fx_rate.rate) for level in book.bids],
                "asks": [_converted_level(level, fx_rate.rate) for level in book.asks],
            },
        )


def to_usdt_quote(*, quote: MarketQuote, fx_rate: FxRate | None) -> MarketQuote | None:
    """Convert a non-USDT quote into USDT prices, keeping the native values visible."""
    if is_usdt_quoted(quote.symbol):
        return quote
    if fx_rate is None:
        return None
    with localcontext() as context:
        context.prec = CONVERSION_PRECISION
        rate = fx_rate.rate
        return quote.model_copy(
            update={
                "bid": _converted_price(quote.bid, rate),
                "ask": _converted_price(quote.ask, rate),
                "last": _converted_price(quote.last, rate),
                "native_symbol": quote.symbol,
                "native_bid": quote.bid,
                "native_ask": quote.ask,
            },
        )


def _converted_level(level: OrderBookLevel, rate: Decimal) -> OrderBookLevel:
    # ponytail: price only — quantity stays denominated in the base asset.
    return level.model_copy(update={"price": _converted_price(level.price, rate)})


def _converted_price(price: Decimal, rate: Decimal) -> Decimal:
    return (price / rate).quantize(DECIMAL_SCALE)
