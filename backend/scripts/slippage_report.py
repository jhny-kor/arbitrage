"""Replay historical order books to measure slippage by trade size.

The engine already walks the live book, so its opportunity numbers reflect real depth. What it
could not answer was the counterfactual: how much worse would the fill be at 5,000 or 20,000
USDT rather than the configured 1,000? That needs stored depth, which `order_book_depth` keeps.

Slippage here is the gap between the best price on screen and the average price actually paid:

    buy  slippage % = (buy VWAP - best ask) / best ask * 100
    sell slippage % = (best bid - sell VWAP) / best bid * 100

Both are costs, so both are reported positive. KRW venues are converted with the USDT/KRW rate
from the same moment, so every figure sits on one basis.

Usage:
    cd backend
    DATABASE_URL="postgresql+asyncpg://arbiscope:arbiscope@127.0.0.1:5432/arbiscope" \\
      uv run python scripts/slippage_report.py --hours 24 --sizes 1000,5000,20000
"""

from __future__ import annotations

import argparse
import asyncio
import bisect
import json
from datetime import timedelta
from decimal import Decimal, localcontext
from typing import TYPE_CHECKING, cast

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from arbiscope.market_persistence import MarketPersistenceSettings

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

DEFAULT_SIZES = (Decimal(1000), Decimal(5000), Decimal(20000), Decimal(50000))
KRW_VENUES = frozenset({"upbit", "bithumb", "coinone", "korbit"})

type Levels = list[tuple[Decimal, Decimal]]


def buy_vwap(levels: Levels, notional: Decimal) -> Decimal | None:
    """Average price paid spending `notional`, or None when the book is too thin."""
    remaining, quantity = notional, Decimal(0)
    with localcontext() as context:
        context.prec = 50
        for price, size in levels:
            capacity = price * size
            if remaining <= capacity:
                quantity += remaining / price
                return notional / quantity
            quantity += size
            remaining -= capacity
    return None


def sell_vwap(levels: Levels, quantity: Decimal) -> Decimal | None:
    """Average price received selling `quantity`, or None when the book is too thin."""
    remaining, proceeds = quantity, Decimal(0)
    with localcontext() as context:
        context.prec = 50
        for price, size in levels:
            if remaining <= size:
                proceeds += remaining * price
                return proceeds / quantity
            proceeds += size * price
            remaining -= size
    return None


def _levels(raw: object, rate: Decimal) -> Levels:
    """Levels as (price, quantity), prices divided by `rate` to land on the USDT basis."""
    parsed = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(parsed, list):
        return []
    return [(Decimal(str(item[0])) / rate, Decimal(str(item[1]))) for item in parsed]


async def _fetch(hours: int) -> list[dict[str, object]]:
    settings = MarketPersistenceSettings()
    if settings.database_url is None:
        raise SystemExit("DATABASE_URL is required")
    engine = create_async_engine(settings.database_url)
    try:
        async with engine.connect() as connection:
            result = await connection.execute(
                text(
                    """
                    SELECT e.code AS venue, s.canonical_symbol AS symbol,
                           d.bids, d.asks, d.received_timestamp AS ts
                    FROM order_book_depth d
                    JOIN exchanges e ON e.id = d.exchange_id
                    JOIN exchange_symbols s ON s.id = d.symbol_id
                    WHERE d.received_timestamp > now() - make_interval(hours => :hours)
                    ORDER BY d.received_timestamp
                    """
                ),
                {"hours": hours},
            )
            return [dict(row) for row in result.mappings()]
    finally:
        await engine.dispose()


def _fx_series(rows: Sequence[dict[str, object]]) -> list[tuple[datetime, Decimal]]:
    """USDT/KRW mid over time, sorted, so a KRW book converts at the rate of its own moment."""
    series: list[tuple[datetime, Decimal]] = []
    for row in rows:
        if row["symbol"] != "USDT/KRW":
            continue
        bids = _levels(row["bids"], Decimal(1))
        asks = _levels(row["asks"], Decimal(1))
        if bids and asks:
            ts = cast("datetime", row["ts"])
            series.append((ts, (bids[0][0] + asks[0][0]) / Decimal(2)))
    series.sort(key=lambda item: item[0])
    return series


def _rate_at(
    series: list[tuple[datetime, Decimal]],
    when: datetime,
    tolerance: timedelta = timedelta(seconds=30),
) -> Decimal | None:
    """Nearest FX sample to `when`, or None when none is close enough.

    Exact timestamp matching does not work: every venue is written with its own
    `received_timestamp`, so the FX book and a KRW book from the same cycle differ by
    milliseconds and never share a key.
    """
    if not series:
        return None
    stamps = [item[0] for item in series]
    index = bisect.bisect_left(stamps, when)
    candidates = [i for i in (index - 1, index) if 0 <= i < len(series)]
    best = min(candidates, key=lambda i: abs(series[i][0] - when), default=None)
    if best is None or abs(series[best][0] - when) > tolerance:
        return None
    return series[best][1]


def _measure(
    rows: Sequence[dict[str, object]],
    sizes: tuple[Decimal, ...],
) -> tuple[
    dict[tuple[str, Decimal], list[tuple[Decimal, Decimal]]],
    dict[tuple[str, Decimal], int],
]:
    """Per (venue, size): the slippage samples, and how often the book was too thin to fill."""
    fx = _fx_series(rows)
    stats: dict[tuple[str, Decimal], list[tuple[Decimal, Decimal]]] = {}
    thin: dict[tuple[str, Decimal], int] = {}
    for row in rows:
        venue = str(row["venue"])
        if row["symbol"] == "USDT/KRW":
            continue
        if venue in KRW_VENUES:
            found = _rate_at(fx, cast("datetime", row["ts"]))
            if found is None or found == 0:
                continue
            rate = found
        else:
            rate = Decimal(1)
        asks = _levels(row["asks"], rate)
        bids = _levels(row["bids"], rate)
        if not asks or not bids:
            continue
        best_ask, best_bid = asks[0][0], bids[0][0]
        for size in sizes:
            key = (venue, size)
            bought = buy_vwap(asks, size)
            sold = sell_vwap(bids, size / best_bid)
            if bought is None or sold is None:
                thin[key] = thin.get(key, 0) + 1
                continue
            stats.setdefault(key, []).append(
                (
                    (bought - best_ask) / best_ask * Decimal(100),
                    (best_bid - sold) / best_bid * Decimal(100),
                )
            )
    return stats, thin


def _report(rows: Sequence[dict[str, object]], sizes: tuple[Decimal, ...], hours: int) -> None:
    stats, thin = _measure(rows, sizes)

    print(f"\nSlippage vs best quoted price — last {hours}h, {len(rows)} depth snapshots\n")
    print(
        f"{'venue':9} {'size':>7} {'n':>6} {'buy avg%':>9} {'buy p95%':>9} "
        f"{'sell avg%':>10} {'round trip%':>12} {'too thin':>9}"
    )
    print("-" * 78)
    for venue in sorted({key[0] for key in stats} | {key[0] for key in thin}):
        for size in sizes:
            key = (venue, size)
            samples = stats.get(key, [])
            missing = thin.get(key, 0)
            if not samples:
                print(
                    f"{venue:9} {int(size):>7} {'—':>6} {'':>9} {'':>9} "
                    f"{'':>10} {'':>12} {missing:>9}"
                )
                continue
            buys = sorted(item[0] for item in samples)
            sells = sorted(item[1] for item in samples)
            buy_avg = sum(buys) / len(buys)
            sell_avg = sum(sells) / len(sells)
            buy_p95 = buys[min(len(buys) - 1, int(len(buys) * 0.95))]
            print(
                f"{venue:9} {int(size):>7} {len(samples):>6} {buy_avg:>9.4f} {buy_p95:>9.4f} "
                f"{sell_avg:>10.4f} {buy_avg + sell_avg:>12.4f} {missing:>9}"
            )
    print(
        "\nround trip = buy + sell slippage: what a two-leg cycle pays on top of the quoted"
        "\nprices, on top of fees. 'too thin' counts moments the book could not fill that size."
        "\nCompare against the engine's 0.05% execution buffer.\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Slippage by trade size from stored depth.")
    _ = parser.add_argument("--hours", type=int, default=24)
    _ = parser.add_argument("--sizes", type=str, default="")
    args = parser.parse_args()
    sizes = (
        tuple(Decimal(value) for value in str(args.sizes).split(","))
        if args.sizes
        else DEFAULT_SIZES
    )
    rows = asyncio.run(_fetch(int(args.hours)))
    if not rows:
        raise SystemExit(
            "No depth rows yet. Depth starts once the collector runs with migration "
            "20260812_08 applied; give it a few minutes."
        )
    _report(rows, sizes, int(args.hours))


if __name__ == "__main__":
    main()
