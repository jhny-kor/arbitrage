from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import cast

from arbiscope.models import ApiModel, ExchangeStatus, MarketQuote, OrderBook, OrderBookLevel

type JsonMap = dict[str, object]
type BookParser = Callable[[JsonMap], OrderBook]
type TickerParser = Callable[[JsonMap], MarketQuote]
type NetworkParser = Callable[[JsonMap], list["AssetNetwork"]]


class ExchangeAdapterError(Exception):
    pass


class ExchangeInvalidDataError(ExchangeAdapterError):
    pass


class ExchangeUnsupportedFeatureError(ExchangeAdapterError):
    pass


class AssetNetwork(ApiModel):
    exchange: str
    asset: str
    network: str
    deposit_enabled: bool
    withdraw_enabled: bool
    min_withdrawal: Decimal
    withdrawal_fee: Decimal
    memo_required: bool
    confirmations: int
    contract_address: str | None
    is_estimated: bool


def normalize_symbol(*, exchange: str, raw_symbol: str) -> str:
    # Korbit uses btc_krw; Coinone parsers pre-join their split currency fields the same way.
    if exchange in {"korbit", "coinone"} and "_" in raw_symbol:
        base, quote_currency = raw_symbol.split("_", maxsplit=1)
        return f"{base.upper()}/{quote_currency.upper()}"
    # Bithumb's v1 API mirrors Upbit's KRW-BTC convention.
    if exchange in {"upbit", "bithumb"} and "-" in raw_symbol:
        quote, base = raw_symbol.split("-", maxsplit=1)
        return f"{base}/{quote}"
    if exchange == "okx" and "-" in raw_symbol:
        return raw_symbol.replace("-", "/")
    if exchange in {"binance", "bybit"} and raw_symbol.endswith("USDT"):
        return f"{raw_symbol[:-4]}/USDT"
    raise ExchangeUnsupportedFeatureError(raw_symbol)


def parse_time(value: object) -> datetime:
    if isinstance(value, int):
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    parsed = datetime.fromisoformat(as_str(value))
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def received(raw: JsonMap) -> datetime:
    meta = as_map(raw.get("_meta"))
    if "received_timestamp" not in meta:
        message = "missing received timestamp"
        raise ExchangeInvalidDataError(message)
    return parse_time(meta["received_timestamp"])


def as_map(value: object) -> JsonMap:
    if isinstance(value, dict):
        return cast("JsonMap", value)
    message = "expected object"
    raise ExchangeInvalidDataError(message)


def as_list(value: object) -> list[object]:
    if isinstance(value, list):
        return cast("list[object]", value)
    message = "expected list"
    raise ExchangeInvalidDataError(message)


def as_str(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, int | float | Decimal):
        return str(value)
    message = "expected scalar"
    raise ExchangeInvalidDataError(message)


def as_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    message = "expected boolean"
    raise ExchangeInvalidDataError(message)


def pairs(value: object) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    for item in as_list(value):
        row = as_list(item)
        result.append((as_str(row[0]), as_str(row[1])))
    return result


def price_qty_rows(
    value: object, *, price_key: str = "price", qty_key: str = "qty"
) -> list[tuple[str, str]]:
    """Rows shaped like [{"price": ..., "qty": ...}] — used by Coinone and Korbit."""
    return [
        (as_str(entry[price_key]), as_str(entry[qty_key]))
        for entry in [as_map(item) for item in as_list(value)]
    ]


def levels(rows: list[tuple[str, str]], *, reversed_sort: bool) -> list[OrderBookLevel]:
    parsed = [
        OrderBookLevel(price=Decimal(price), quantity=Decimal(quantity))
        for price, quantity in rows
    ]
    return sorted(parsed, key=lambda level: level.price, reverse=reversed_sort)


def validate_book(book: OrderBook) -> None:
    if len(book.bids) == 0 or len(book.asks) == 0:
        message = "empty order book"
        raise ExchangeInvalidDataError(message)
    if book.bids[0].price >= book.asks[0].price:
        message = "crossed order book"
        raise ExchangeInvalidDataError(message)


def quote(
    *,
    exchange: str,
    symbol: str,
    bid: str,
    bid_qty: str,
    ask: str,
    ask_qty: str,
    last: str,
    volume_24h: str,
    source_timestamp: datetime,
    received_timestamp: datetime,
) -> MarketQuote:
    return MarketQuote(
        exchange=exchange,
        symbol=symbol,
        bid=Decimal(bid),
        bid_qty=Decimal(bid_qty),
        ask=Decimal(ask),
        ask_qty=Decimal(ask_qty),
        last=Decimal(last),
        volume_24h=Decimal(volume_24h),
        source_timestamp=source_timestamp,
        received_timestamp=received_timestamp,
        latency_ms=max(0, int((received_timestamp - source_timestamp).total_seconds() * 1000)),
        status=ExchangeStatus.HEALTHY,
    )


def network(
    *,
    exchange: str,
    asset: str,
    network_name: str,
    enabled: bool,
    fee: str,
    minimum: str,
    memo_required: bool = False,
) -> AssetNetwork:
    return AssetNetwork(
        exchange=exchange,
        asset=asset,
        network=network_name,
        deposit_enabled=enabled,
        withdraw_enabled=enabled,
        min_withdrawal=Decimal(minimum),
        withdrawal_fee=Decimal(fee),
        memo_required=memo_required,
        confirmations=1,
        contract_address=None,
        is_estimated=False,
    )
