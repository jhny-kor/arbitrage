from datetime import datetime
from decimal import Decimal

from arbiscope.fx import base_asset_of, to_usdt_quote
from arbiscope.models import ExchangeStatus, FxRate, MarketQuote, MarketSnapshot


def select_market_snapshot(
    *,
    symbol: str,
    trade_amount: Decimal,
    quotes: list[MarketQuote],
    now: datetime,
    stale_ms: int,
    include_stale: bool,
    fx_rate: FxRate | None = None,
) -> MarketSnapshot:
    """Compare every market for one base asset on a single USDT-denominated basis.

    `symbol` selects the base asset, so `BTC/USDT` also pulls in `BTC/KRW` converted to USDT.
    """
    rows = [_with_current_status(quote=quote, now=now, stale_ms=stale_ms) for quote in quotes]
    symbol_rows = _usdt_rows(rows=rows, symbol=symbol, fx_rate=fx_rate)
    visible_rows = symbol_rows if include_stale else _fresh_rows(symbol_rows)
    best_rows = _fresh_rows(symbol_rows)
    lowest_ask = min(best_rows, key=lambda item: item.ask, default=None)
    highest_bid = max(best_rows, key=lambda item: item.bid, default=None)
    items = [
        row.model_copy(
            update={
                "is_lowest_ask": lowest_ask is not None and row.exchange == lowest_ask.exchange,
                "is_highest_bid": (
                    highest_bid is not None and row.exchange == highest_bid.exchange
                ),
            },
        )
        for row in visible_rows
    ]
    return MarketSnapshot(
        symbol=symbol,
        trade_amount=trade_amount,
        lowest_ask_exchange=lowest_ask.exchange if lowest_ask is not None else None,
        highest_bid_exchange=highest_bid.exchange if highest_bid is not None else None,
        fx_rate=fx_rate,
        items=items,
    )


def _usdt_rows(
    *,
    rows: list[MarketQuote],
    symbol: str,
    fx_rate: FxRate | None,
) -> list[MarketQuote]:
    """Keep every market for the requested base asset, priced in USDT.

    A non-USDT market is dropped when no FX rate is available, since it cannot be compared.
    """
    base_asset = base_asset_of(symbol)
    converted_rows: list[MarketQuote] = []
    for row in rows:
        if base_asset_of(row.symbol) != base_asset:
            continue
        converted = to_usdt_quote(quote=row, fx_rate=fx_rate)
        if converted is not None:
            converted_rows.append(converted)
    return converted_rows


def _fresh_rows(rows: list[MarketQuote]) -> list[MarketQuote]:
    return [row for row in rows if row.status == ExchangeStatus.HEALTHY]


def _with_current_status(*, quote: MarketQuote, now: datetime, stale_ms: int) -> MarketQuote:
    """Staleness is measured from when we received the data, not the exchange's own timestamp.

    Exchange timestamps mean different things per venue — Korbit's ticker reports the last trade
    time, which is minutes old on a quiet market even though the quote itself is current. The
    source-to-received gap is already reported separately as `latency_ms`.
    """
    age_ms = int((now - quote.received_timestamp).total_seconds() * 1000)
    status = ExchangeStatus.STALE if age_ms > stale_ms else quote.status
    return quote.model_copy(update={"status": status})
