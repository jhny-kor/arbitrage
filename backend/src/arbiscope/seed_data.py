from datetime import UTC, datetime, timedelta
from decimal import Decimal

from arbiscope.exchange_adapter_utils import AssetNetwork, network
from arbiscope.funding import FundingRate, enrich_funding_rate
from arbiscope.fx import FX_PAIR
from arbiscope.inventory import InventoryBalance
from arbiscope.models import (
    ExchangeInfo,
    ExchangeStatus,
    FeeProfile,
    FxRate,
    MarketQuote,
    OrderBook,
)


def seed_exchanges() -> list[ExchangeInfo]:
    # New venues ship disabled (PROJECT_PRD.md §14); an operator enables them explicitly.
    return [
        ExchangeInfo(
            code=code,
            name=name,
            enabled=enabled,
            market_data_enabled=enabled,
            trading_enabled=False,
            withdrawal_enabled=False,
            status=ExchangeStatus.HEALTHY if enabled else ExchangeStatus.DISABLED,
            latency_ms=latency,
            last_error=None,
        )
        for code, name, latency, enabled in [
            ("upbit", "Upbit", 118, True),
            ("binance", "Binance", 92, True),
            ("okx", "OKX", 104, True),
            ("bybit", "Bybit", 111, True),
            ("bithumb", "Bithumb", 121, False),
            ("coinone", "Coinone", 126, False),
            ("korbit", "Korbit", 133, False),
        ]
    ]


def seed_quotes(base_time: datetime) -> list[MarketQuote]:
    now = base_time
    # Upbit is a KRW-only venue; its BTC price is compared after conversion into USDT.
    return [
        MarketQuote.seed("binance", "BTC/USDT", "104220", "104221.20", now),
        MarketQuote.seed("okx", "BTC/USDT", "104260", "104280.50", now),
        MarketQuote.seed("bybit", "BTC/USDT", "104210", "104250.40", now),
        MarketQuote.seed("upbit", "BTC/KRW", "148500000", "148600000", now),
        MarketQuote.seed("upbit", FX_PAIR, "1389.00", "1390.00", now),
        MarketQuote.seed("bithumb", "BTC/KRW", "148400000", "148520000", now),
        MarketQuote.seed("coinone", "BTC/KRW", "148350000", "148480000", now),
        MarketQuote.seed("korbit", "BTC/KRW", "148300000", "148450000", now),
    ]


def seed_books(base_time: datetime) -> list[OrderBook]:
    now = base_time
    # Prices mirror seed_quotes so the table and the opportunity list agree.
    return [
        OrderBook.sample("binance", "BTC/USDT", bid="104220", ask="104221.20", at=now),
        OrderBook.sample("okx", "BTC/USDT", bid="104260", ask="104280.50", at=now),
        OrderBook.sample("bybit", "BTC/USDT", bid="104240", ask="104250.40", at=now),
        OrderBook.sample("upbit", "BTC/KRW", bid="148500000", ask="148600000", at=now),
        OrderBook.sample("bithumb", "BTC/KRW", bid="148400000", ask="148520000", at=now),
        OrderBook.sample("coinone", "BTC/KRW", bid="148350000", ask="148480000", at=now),
        OrderBook.sample("korbit", "BTC/KRW", bid="148300000", ask="148450000", at=now),
    ]


def seed_fx_rate(base_time: datetime) -> FxRate:
    return FxRate(
        pair=FX_PAIR,
        rate=Decimal("1389.50"),
        source="upbit",
        as_of=base_time + timedelta(milliseconds=150),
        bid=Decimal("1389.00"),
        ask=Decimal("1390.00"),
    )


def seed_asset_networks() -> dict[tuple[str, str], AssetNetwork]:
    """Operator-supplied withdrawal costs.

    Withdrawal-fee endpoints require signed API keys, so a read-only deployment cannot collect
    these; they stay operator-configured and are always reported as estimated.
    """
    return {
        (exchange, "BTC"): network(
            exchange=exchange,
            asset="BTC",
            network_name="BTC",
            enabled=True,
            fee=fee,
            minimum="0.001",
        ).model_copy(update={"is_estimated": True})
        for exchange, fee in [
            ("upbit", "0.0009"),
            ("bithumb", "0.001"),
            ("coinone", "0.001"),
            ("korbit", "0.001"),
            ("binance", "0.0002"),
            ("okx", "0.00004"),
            ("bybit", "0.0005"),
        ]
    }


def seed_fees() -> dict[str, FeeProfile]:
    return {
        "upbit": FeeProfile(taker_fee=Decimal("0.0005"), estimated=True),
        "bithumb": FeeProfile(taker_fee=Decimal("0.0004"), estimated=True),
        "coinone": FeeProfile(taker_fee=Decimal("0.0005"), estimated=True),
        "korbit": FeeProfile(taker_fee=Decimal("0.002"), estimated=True),
        "binance": FeeProfile(taker_fee=Decimal("0.0010"), estimated=True),
        "okx": FeeProfile(taker_fee=Decimal("0.0010"), estimated=True),
        "bybit": FeeProfile(taker_fee=Decimal("0.0010"), estimated=True),
    }


def seed_funding_rates(base_time: datetime) -> list[FundingRate]:
    collected_at = base_time
    next_funding_at = datetime(2026, 6, 13, 8, 0, tzinfo=UTC)
    return [
        enrich_funding_rate(
            exchange="binance",
            symbol="BTC/USDT",
            funding_rate=Decimal("0.0040"),
            interval_seconds=28800,
            next_funding_at=next_funding_at,
            mark_price=Decimal(104620),
            index_price=Decimal(104220),
            collected_at=collected_at,
        ),
        enrich_funding_rate(
            exchange="okx",
            symbol="BTC/USDT",
            funding_rate=Decimal("0.0025"),
            interval_seconds=28800,
            next_funding_at=next_funding_at,
            mark_price=Decimal(104500),
            index_price=Decimal(104260),
            collected_at=collected_at,
        ),
        enrich_funding_rate(
            exchange="bybit",
            symbol="BTC/USDT",
            funding_rate=Decimal("-0.0002"),
            interval_seconds=28800,
            next_funding_at=next_funding_at,
            mark_price=Decimal(104180),
            index_price=Decimal(104210),
            collected_at=collected_at,
        ),
    ]


def seed_inventory_balances(base_time: datetime) -> list[InventoryBalance]:
    updated_at = base_time
    return [
        InventoryBalance(
            exchange="binance",
            asset="USDT",
            available=Decimal(6200),
            locked=Decimal(0),
            target_ratio=Decimal(50),
            actual_ratio=Decimal(62),
            drift_pct=Decimal(12),
            updated_at=updated_at,
        ),
        InventoryBalance(
            exchange="binance",
            asset="BTC",
            available=Decimal("0.036"),
            locked=Decimal(0),
            target_ratio=Decimal(50),
            actual_ratio=Decimal(38),
            drift_pct=Decimal(-12),
            updated_at=updated_at,
        ),
        InventoryBalance(
            exchange="okx",
            asset="USDT",
            available=Decimal(3800),
            locked=Decimal(0),
            target_ratio=Decimal(50),
            actual_ratio=Decimal(38),
            drift_pct=Decimal(-12),
            updated_at=updated_at,
        ),
        InventoryBalance(
            exchange="okx",
            asset="BTC",
            available=Decimal("0.041"),
            locked=Decimal(0),
            target_ratio=Decimal(50),
            actual_ratio=Decimal(62),
            drift_pct=Decimal(12),
            updated_at=updated_at,
        ),
        # Inventory strategy needs funds on both sides of a pair, Upbit included.
        InventoryBalance(
            exchange="upbit",
            asset="USDT",
            available=Decimal(5000),
            locked=Decimal(0),
            target_ratio=Decimal(50),
            actual_ratio=Decimal(50),
            drift_pct=Decimal(0),
            updated_at=updated_at,
        ),
        InventoryBalance(
            exchange="upbit",
            asset="BTC",
            available=Decimal("0.048"),
            locked=Decimal(0),
            target_ratio=Decimal(50),
            actual_ratio=Decimal(50),
            drift_pct=Decimal(0),
            updated_at=updated_at,
        ),
    ]
