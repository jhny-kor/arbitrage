from functools import partial

from arbiscope.exchange_adapter_utils import (
    BookParser,
    JsonMap,
    as_list,
    as_map,
    as_str,
    levels,
    normalize_symbol,
    pairs,
    parse_time,
    price_qty_rows,
    received,
)
from arbiscope.models import OrderBook


def upbit_style_order_book(exchange: str, raw: JsonMap) -> OrderBook:
    """Shared by Upbit and Bithumb, whose v1 order book payloads are identical."""
    units = [as_map(item) for item in as_list(raw["orderbook_units"])]
    bids = [(as_str(unit["bid_price"]), as_str(unit["bid_size"])) for unit in units]
    asks = [(as_str(unit["ask_price"]), as_str(unit["ask_size"])) for unit in units]
    return OrderBook(
        exchange=exchange,
        symbol=normalize_symbol(exchange=exchange, raw_symbol=as_str(raw["market"])),
        bids=levels(bids, reversed_sort=True),
        asks=levels(asks, reversed_sort=False),
        source_timestamp=parse_time(raw["timestamp"]),
        received_timestamp=received(raw),
        sequence_id=int(as_str(raw["timestamp"])),
    )


def coinone_order_book(raw: JsonMap) -> OrderBook:
    return OrderBook(
        exchange="coinone",
        symbol=normalize_symbol(
            exchange="coinone",
            raw_symbol=f"{as_str(raw['target_currency'])}_{as_str(raw['quote_currency'])}",
        ),
        bids=levels(price_qty_rows(raw["bids"]), reversed_sort=True),
        asks=levels(price_qty_rows(raw["asks"]), reversed_sort=False),
        source_timestamp=parse_time(raw["timestamp"]),
        received_timestamp=received(raw),
        sequence_id=int(as_str(raw["timestamp"])),
    )


def korbit_order_book(raw: JsonMap) -> OrderBook:
    data = as_map(raw["data"])
    # Korbit's order book payload omits the symbol, so the collector injects the requested one.
    return OrderBook(
        exchange="korbit",
        symbol=normalize_symbol(exchange="korbit", raw_symbol=as_str(raw["symbol"])),
        bids=levels(price_qty_rows(data["bids"]), reversed_sort=True),
        asks=levels(price_qty_rows(data["asks"]), reversed_sort=False),
        source_timestamp=parse_time(data["timestamp"]),
        received_timestamp=received(raw),
        sequence_id=int(as_str(data["timestamp"])),
    )


def binance_order_book(raw: JsonMap) -> OrderBook:
    return OrderBook(
        exchange="binance",
        symbol=normalize_symbol(exchange="binance", raw_symbol=as_str(raw["symbol"])),
        bids=levels(pairs(raw["bids"]), reversed_sort=True),
        asks=levels(pairs(raw["asks"]), reversed_sort=False),
        source_timestamp=parse_time(raw["source_timestamp"]),
        received_timestamp=received(raw),
        sequence_id=int(as_str(raw["lastUpdateId"])),
    )


def okx_order_book(raw: JsonMap) -> OrderBook:
    data = as_map(as_list(raw["data"])[0])
    return OrderBook(
        exchange="okx",
        symbol=normalize_symbol(
            exchange="okx",
            raw_symbol=as_str(as_map(raw["arg"])["instId"]),
        ),
        bids=levels(pairs(data["bids"]), reversed_sort=True),
        asks=levels(pairs(data["asks"]), reversed_sort=False),
        source_timestamp=parse_time(int(as_str(data["ts"]))),
        received_timestamp=received(raw),
        sequence_id=int(as_str(data["seqId"])),
    )


def bybit_order_book(raw: JsonMap) -> OrderBook:
    data = as_map(raw["data"])
    return OrderBook(
        exchange="bybit",
        symbol=normalize_symbol(exchange="bybit", raw_symbol=as_str(data["s"])),
        bids=levels(pairs(data["b"]), reversed_sort=True),
        asks=levels(pairs(data["a"]), reversed_sort=False),
        source_timestamp=parse_time(raw["ts"]),
        received_timestamp=received(raw),
        sequence_id=int(as_str(data["u"])),
    )


ORDER_BOOK_PARSERS: dict[str, BookParser] = {
    "upbit": partial(upbit_style_order_book, "upbit"),
    "bithumb": partial(upbit_style_order_book, "bithumb"),
    "coinone": coinone_order_book,
    "korbit": korbit_order_book,
    "binance": binance_order_book,
    "okx": okx_order_book,
    "bybit": bybit_order_book,
}
