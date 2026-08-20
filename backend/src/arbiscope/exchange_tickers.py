from functools import partial

from arbiscope.exchange_adapter_utils import (
    JsonMap,
    TickerParser,
    as_list,
    as_map,
    as_str,
    normalize_symbol,
    parse_time,
    quote,
    received,
)
from arbiscope.models import MarketQuote


def upbit_style_ticker(exchange: str, raw: JsonMap) -> MarketQuote:
    """Shared by Upbit and Bithumb.

    Neither ticker payload carries best bid/ask, so the collector injects them from the book.
    """
    return quote(
        exchange=exchange,
        symbol=normalize_symbol(exchange=exchange, raw_symbol=as_str(raw["market"])),
        bid=as_str(raw["bid_price"]),
        bid_qty=as_str(raw["bid_size"]),
        ask=as_str(raw["ask_price"]),
        ask_qty=as_str(raw["ask_size"]),
        last=as_str(raw["trade_price"]),
        volume_24h=as_str(raw["acc_trade_volume_24h"]),
        source_timestamp=parse_time(raw["timestamp"]),
        received_timestamp=received(raw),
    )


def coinone_ticker(raw: JsonMap) -> MarketQuote:
    item = as_map(as_list(raw["tickers"])[0])
    best_bid = as_map(as_list(item["best_bids"])[0])
    best_ask = as_map(as_list(item["best_asks"])[0])
    return quote(
        exchange="coinone",
        symbol=normalize_symbol(
            exchange="coinone",
            raw_symbol=f"{as_str(item['target_currency'])}_{as_str(item['quote_currency'])}",
        ),
        bid=as_str(best_bid["price"]),
        bid_qty=as_str(best_bid["qty"]),
        ask=as_str(best_ask["price"]),
        ask_qty=as_str(best_ask["qty"]),
        last=as_str(item["last"]),
        volume_24h=as_str(item["target_volume"]),
        source_timestamp=parse_time(item["timestamp"]),
        received_timestamp=received(raw),
    )


def korbit_ticker(raw: JsonMap) -> MarketQuote:
    # Korbit reports best prices without sizes, so the collector injects them from the book.
    item = as_map(as_list(raw["data"])[0])
    return quote(
        exchange="korbit",
        symbol=normalize_symbol(exchange="korbit", raw_symbol=as_str(item["symbol"])),
        bid=as_str(item["bestBidPrice"]),
        bid_qty=as_str(item["bid_size"]),
        ask=as_str(item["bestAskPrice"]),
        ask_qty=as_str(item["ask_size"]),
        last=as_str(item["close"]),
        volume_24h=as_str(item["volume"]),
        source_timestamp=parse_time(item["lastTradedAt"]),
        received_timestamp=received(raw),
    )


def binance_ticker(raw: JsonMap) -> MarketQuote:
    return quote(
        exchange="binance",
        symbol=normalize_symbol(exchange="binance", raw_symbol=as_str(raw["symbol"])),
        bid=as_str(raw["bidPrice"]),
        bid_qty=as_str(raw["bidQty"]),
        ask=as_str(raw["askPrice"]),
        ask_qty=as_str(raw["askQty"]),
        last=as_str(raw["lastPrice"]),
        volume_24h=as_str(raw["volume"]),
        source_timestamp=parse_time(raw["closeTime"]),
        received_timestamp=received(raw),
    )


def okx_ticker(raw: JsonMap) -> MarketQuote:
    item = as_map(as_list(raw["data"])[0])
    return quote(
        exchange="okx",
        symbol=normalize_symbol(exchange="okx", raw_symbol=as_str(item["instId"])),
        bid=as_str(item["bidPx"]),
        bid_qty=as_str(item["bidSz"]),
        ask=as_str(item["askPx"]),
        ask_qty=as_str(item["askSz"]),
        last=as_str(item["last"]),
        volume_24h=as_str(item["vol24h"]),
        source_timestamp=parse_time(int(as_str(item["ts"]))),
        received_timestamp=received(raw),
    )


def bybit_ticker(raw: JsonMap) -> MarketQuote:
    result = as_map(raw["result"])
    item = as_map(as_list(result["list"])[0])
    return quote(
        exchange="bybit",
        symbol=normalize_symbol(exchange="bybit", raw_symbol=as_str(item["symbol"])),
        bid=as_str(item["bid1Price"]),
        bid_qty=as_str(item["bid1Size"]),
        ask=as_str(item["ask1Price"]),
        ask_qty=as_str(item["ask1Size"]),
        last=as_str(item["lastPrice"]),
        volume_24h=as_str(item["volume24h"]),
        source_timestamp=parse_time(raw["time"]),
        received_timestamp=received(raw),
    )


TICKER_PARSERS: dict[str, TickerParser] = {
    "upbit": partial(upbit_style_ticker, "upbit"),
    "bithumb": partial(upbit_style_ticker, "bithumb"),
    "coinone": coinone_ticker,
    "korbit": korbit_ticker,
    "binance": binance_ticker,
    "okx": okx_ticker,
    "bybit": bybit_ticker,
}
