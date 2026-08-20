from datetime import datetime
from decimal import Decimal

from arbiscope.arbitrage import AssetNetworks, build_opportunities
from arbiscope.fx import USDT, base_asset_of, is_fx_symbol
from arbiscope.market import select_market_snapshot
from arbiscope.models import (
    ArbitrageOpportunity,
    FeeProfile,
    FxRate,
    MarketQuote,
    MarketSnapshot,
    OrderBook,
    RuntimeSettings,
)


def _common_networks(
    *,
    asset_networks: AssetNetworks,
    asset: str,
) -> dict[tuple[str, str], list[str]]:
    """Derive transferable exchange pairs from the network data instead of hardcoding them."""
    exchanges = [code for (code, network_asset) in asset_networks if network_asset == asset]
    return {
        (buy, sell): [asset_networks[(buy, asset)].network]
        for buy in exchanges
        for sell in exchanges
        if buy != sell
        and asset_networks[(buy, asset)].network == asset_networks[(sell, asset)].network
    }


class MarketStore:
    def __init__(
        self,
        *,
        base_time: datetime,
        quotes: list[MarketQuote],
        books: list[OrderBook],
        fees: dict[str, FeeProfile],
        asset_networks: AssetNetworks | None = None,
    ) -> None:
        self._base_time: datetime = base_time
        self._quotes: list[MarketQuote] = quotes
        self._books: list[OrderBook] = books
        self._fees: dict[str, FeeProfile] = fees
        self._asset_networks: AssetNetworks = asset_networks or {}

    @property
    def fees(self) -> dict[str, FeeProfile]:
        return dict(self._fees)

    @property
    def collected_at(self) -> datetime:
        """When the last collection cycle landed — the only honest liveness signal.

        Venue status is not one: it records the outcome of the last attempt and keeps saying
        HEALTHY forever if the collector task dies, which is exactly what happened on
        2026-08-12 when the API served stale data for 25 minutes.
        """
        return self._base_time

    def tracked_symbols(self) -> list[str]:
        """One canonical symbol per base asset, since everything is compared in USDT."""
        bases = {
            base_asset_of(quote.symbol)
            for quote in self._quotes
            if not is_fx_symbol(quote.symbol)
        }
        return sorted(f"{base}/{USDT}" for base in bases)

    def fx_rate(self, *, settings: RuntimeSettings) -> FxRate | None:
        """Live USDT/KRW rate taken from the collected FX market. None when absent or stale."""
        now = self._base_time
        for quote in self._quotes:
            if not is_fx_symbol(quote.symbol):
                continue
            age_ms = int((now - quote.received_timestamp).total_seconds() * 1000)
            if age_ms > settings.market_stale_ms or quote.bid <= Decimal(0):
                return None
            return FxRate(
                pair=quote.symbol,
                rate=(quote.bid + quote.ask) / Decimal(2),
                source=quote.exchange,
                as_of=quote.source_timestamp,
                bid=quote.bid,
                ask=quote.ask,
            )
        return None

    @property
    def quotes(self) -> list[MarketQuote]:
        return list(self._quotes)

    def replace_latest(
        self,
        *,
        quotes: list[MarketQuote],
        books: list[OrderBook],
        collected_at: datetime,
    ) -> None:
        self._quotes = list(quotes)
        self._books = list(books)
        self._base_time = collected_at

    def upsert_latest(
        self,
        *,
        quotes: list[MarketQuote],
        books: list[OrderBook],
        collected_at: datetime,
    ) -> None:
        quote_keys = {(quote.exchange, quote.symbol) for quote in quotes}
        book_keys = {(book.exchange, book.symbol) for book in books}
        self._quotes = [
            quote for quote in self._quotes if (quote.exchange, quote.symbol) not in quote_keys
        ] + list(quotes)
        self._books = [
            book for book in self._books if (book.exchange, book.symbol) not in book_keys
        ] + list(books)
        self._base_time = collected_at

    def latest_market(
        self,
        *,
        symbol: str,
        trade_amount: Decimal,
        include_stale: bool,
        settings: RuntimeSettings,
        enabled_codes: set[str],
        requested_codes: set[str] | None,
        fx_rate: FxRate | None,
    ) -> MarketSnapshot:
        allowed_codes = (
            enabled_codes if requested_codes is None else enabled_codes & requested_codes
        )
        quotes = [quote for quote in self._quotes if quote.exchange in allowed_codes]
        return select_market_snapshot(
            symbol=symbol,
            trade_amount=trade_amount,
            quotes=quotes,
            now=self._base_time,
            stale_ms=settings.market_stale_ms,
            include_stale=include_stale,
            fx_rate=fx_rate,
        )

    def transfer_opportunities(
        self,
        *,
        symbol: str,
        trade_amount: Decimal,
        settings: RuntimeSettings,
        enabled_codes: set[str],
        fx_rate: FxRate | None,
    ) -> list[ArbitrageOpportunity]:
        return build_opportunities(
            symbol=symbol,
            trade_amount=trade_amount,
            books=[
                book
                for book in self._books
                if base_asset_of(book.symbol) == base_asset_of(symbol)
                and book.exchange in enabled_codes
            ],
            fee_profiles=self._fees,
            asset_networks=self._asset_networks,
            common_networks=_common_networks(
                asset_networks=self._asset_networks,
                asset=base_asset_of(symbol),
            ),
            fx_rate=fx_rate,
            safety_margin_pct=settings.safety_margin_pct,
            execution_buffer_pct=Decimal("0.05"),
            detected_at=self._base_time,
        )
