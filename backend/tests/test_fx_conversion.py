from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from arbiscope.arbitrage import build_opportunities
from arbiscope.exchange_adapter_utils import AssetNetwork, network
from arbiscope.fx import base_asset_of, quote_currency_of, to_usdt_book
from arbiscope.main import create_app
from arbiscope.market import select_market_snapshot
from arbiscope.models import (
    ArbitrageOpportunity,
    FeeProfile,
    FxRate,
    MarketQuote,
    OrderBook,
)
from arbiscope.responses import MarketLatestResponse
from arbiscope.store import InMemoryStore

DETECTED_AT = datetime(2026, 6, 13, 3, 0, tzinfo=UTC)
KRW_BID = "148500000"
KRW_ASK = "148600000"


def transfers(
    opportunities: list[ArbitrageOpportunity],
) -> list[ArbitrageOpportunity]:
    """Every pair is now priced under both strategies, so tests must say which they mean."""
    return [item for item in opportunities if item.strategy_type == "TRANSFER"]


def inventories(
    opportunities: list[ArbitrageOpportunity],
) -> list[ArbitrageOpportunity]:
    return [item for item in opportunities if item.strategy_type == "INVENTORY"]


def test_symbol_parsing_separates_base_asset_from_quote_currency() -> None:
    # Given/When/Then: both KRW and USDT markets resolve to the same base asset.
    assert base_asset_of("BTC/KRW") == "BTC"
    assert base_asset_of("BTC/USDT") == "BTC"
    assert quote_currency_of("BTC/KRW") == "KRW"
    assert quote_currency_of("BTC/USDT") == "USDT"


def test_krw_book_is_converted_into_usdt_prices_without_touching_quantities() -> None:
    # Given: a KRW order book and a USDT/KRW rate.
    book = OrderBook.sample("upbit", "BTC/KRW", bid=KRW_BID, ask=KRW_ASK, at=DETECTED_AT)

    # When: the book is converted onto the USDT basis.
    converted = to_usdt_book(book=book, fx_rate=_fx_rate())

    # Then: prices are divided by the rate and base quantities are unchanged.
    assert converted is not None
    assert converted.asks[0].price == (Decimal(KRW_ASK) / Decimal("1389.50")).quantize(
        Decimal("0.000000000000000001")
    )
    assert converted.asks[0].quantity == book.asks[0].quantity
    assert converted.bids[0].price < Decimal(KRW_BID)


def test_usdt_book_passes_through_conversion_unchanged() -> None:
    # Given: a book already denominated in USDT.
    book = OrderBook.sample(
        "binance", "BTC/USDT", bid="104220", ask="104221.20", at=DETECTED_AT
    )

    # When/Then: conversion is a no-op, so no rate is required.
    assert to_usdt_book(book=book, fx_rate=None) == book


def test_kimchi_premium_pairs_a_usdt_buy_with_a_krw_sell() -> None:
    # Given: BTC is materially more expensive on the KRW venue once converted.
    opportunities = build_opportunities(
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        books=[
            OrderBook.sample(
                "binance", "BTC/USDT", bid="104220", ask="104221.20", at=DETECTED_AT
            ),
            OrderBook.sample("upbit", "BTC/KRW", bid=KRW_BID, ask=KRW_ASK, at=DETECTED_AT),
        ],
        fee_profiles=_fee_profiles(),
        asset_networks=_asset_networks(),
        common_networks={("binance", "upbit"): ["BTC"]},
        fx_rate=_fx_rate(),
        safety_margin_pct=Decimal("0.10"),
        execution_buffer_pct=Decimal("0.05"),
        detected_at=DETECTED_AT,
    )

    # Then: the cross-currency pair is produced and priced on the USDT basis.
    transfer = transfers(opportunities)
    assert len(transfer) == 1
    opportunity = transfer[0]
    assert opportunity.buy_exchange == "binance"
    assert opportunity.sell_exchange == "upbit"
    assert opportunity.gross_spread_pct > Decimal(2)
    # The KRW sell leg converts currency, so the FX spread is charged.
    assert opportunity.costs.fx > Decimal(0)
    # A 0.0002 BTC withdrawal fee is worth roughly 20 USDT at this price.
    assert opportunity.costs.withdrawal > Decimal(20)
    assert "withdrawal_fee" in opportunity.estimated_fields

    # And: the same pair priced as inventory pays neither of the per-transfer costs, so it nets
    # more on an identical spread. This is the 0.150% vs 0.490% split from the model doc.
    inventory = inventories(opportunities)
    assert len(inventory) == 1
    assert inventory[0].costs.withdrawal == Decimal(0)
    assert inventory[0].costs.fx == Decimal(0)
    assert inventory[0].gross_spread_pct == opportunity.gross_spread_pct
    assert inventory[0].estimated_profit > opportunity.estimated_profit
    assert "withdrawal_fee" not in inventory[0].estimated_fields


def test_inventory_clears_a_premium_that_transfer_cannot() -> None:
    """The band between the two break-evens is the whole reason inventory was chosen.

    At a 0.5% premium the transfer form is deep underwater on the BTC withdrawal fee alone,
    while inventory — which moves nothing — clears its fees with room to spare.
    """
    # Given: a 0.5% premium — upbit bid 139,644,750 KRW ÷ 1389.50 = 100,500 vs a 100,000 ask.
    opportunities = build_opportunities(
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        books=[
            OrderBook.sample("binance", "BTC/USDT", bid="99990", ask="100000", at=DETECTED_AT),
            OrderBook.sample(
                "upbit", "BTC/KRW", bid="139644750", ask="139700000", at=DETECTED_AT
            ),
        ],
        fee_profiles=_fee_profiles(),
        asset_networks=_asset_networks(),
        common_networks={("binance", "upbit"): ["BTC"]},
        fx_rate=_fx_rate(),
        safety_margin_pct=Decimal("0.10"),
        execution_buffer_pct=Decimal("0.05"),
        detected_at=DETECTED_AT,
    )

    transfer = transfers(opportunities)[0]
    inventory = inventories(opportunities)[0]

    # Then: both see the same market, and only inventory is actionable.
    assert transfer.gross_spread_pct == inventory.gross_spread_pct
    assert transfer.valid is False
    assert transfer.invalid_reason == "NEGATIVE_PROFIT"
    assert inventory.valid is True
    assert inventory.invalid_reason is None
    # The 20 USDT withdrawal fee is what sinks the transfer; inventory never pays it.
    assert transfer.costs.withdrawal > Decimal(19)
    assert inventory.costs.withdrawal == Decimal(0)
    # Inventory also advertises no transfer route, because it does not use one.
    assert inventory.common_networks == []


def test_reverse_premium_pairs_a_krw_buy_with_a_usdt_sell() -> None:
    # Given: the KRW venue is cheaper than the global venue once converted.
    opportunities = build_opportunities(
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        books=[
            OrderBook.sample(
                "binance", "BTC/USDT", bid="104220", ask="104221.20", at=DETECTED_AT
            ),
            OrderBook.sample(
                "upbit", "BTC/KRW", bid="139000000", ask="139100000", at=DETECTED_AT
            ),
        ],
        fee_profiles=_fee_profiles(),
        asset_networks=_asset_networks(),
        common_networks={("upbit", "binance"): ["BTC"]},
        fx_rate=_fx_rate(),
        safety_margin_pct=Decimal("0.10"),
        execution_buffer_pct=Decimal("0.05"),
        detected_at=DETECTED_AT,
    )

    # Then: the direction flips — buy on the KRW venue, sell on the global venue.
    transfer = transfers(opportunities)
    assert len(transfer) == 1
    assert transfer[0].buy_exchange == "upbit"
    assert transfer[0].sell_exchange == "binance"
    assert transfer[0].costs.fx > Decimal(0)


def test_missing_fx_rate_invalidates_krw_pairs_but_keeps_usdt_pairs_working() -> None:
    # Given: no FX rate is available (collection failed or the quote went stale).
    opportunities = build_opportunities(
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        books=[
            OrderBook.sample(
                "binance", "BTC/USDT", bid="104220", ask="104221.20", at=DETECTED_AT
            ),
            OrderBook.sample("okx", "BTC/USDT", bid="106000", ask="106010", at=DETECTED_AT),
            OrderBook.sample("upbit", "BTC/KRW", bid=KRW_BID, ask=KRW_ASK, at=DETECTED_AT),
        ],
        fee_profiles=_fee_profiles(),
        asset_networks=_asset_networks(),
        common_networks={
            ("binance", "okx"): ["BTC"],
            ("binance", "upbit"): ["BTC"],
            ("okx", "upbit"): ["BTC"],
        },
        fx_rate=None,
        safety_margin_pct=Decimal("0.10"),
        execution_buffer_pct=Decimal("0.05"),
        detected_at=DETECTED_AT,
    )

    # Then: KRW pairs are surfaced as MISSING_FX_RATE with zeroed numbers...
    krw_pairs = [
        item for item in opportunities if "upbit" in {item.buy_exchange, item.sell_exchange}
    ]
    assert krw_pairs
    assert all(item.invalid_reason == "MISSING_FX_RATE" for item in krw_pairs)
    assert all(item.estimated_profit == Decimal(0) for item in krw_pairs)
    # ...while the same-currency pair still prices normally.
    usdt_pair = next(
        item
        for item in opportunities
        if item.buy_exchange == "binance" and item.sell_exchange == "okx"
    )
    assert usdt_pair.invalid_reason != "MISSING_FX_RATE"
    assert usdt_pair.gross_spread_pct > Decimal(0)
    assert usdt_pair.costs.fx == Decimal(0)


def test_same_currency_pairs_are_never_charged_an_fx_cost() -> None:
    # Given: two USDT venues with an FX rate available.
    opportunities = build_opportunities(
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        books=[
            OrderBook.sample(
                "binance", "BTC/USDT", bid="104220", ask="104221.20", at=DETECTED_AT
            ),
            OrderBook.sample("okx", "BTC/USDT", bid="106000", ask="106010", at=DETECTED_AT),
        ],
        fee_profiles=_fee_profiles(),
        asset_networks=_asset_networks(),
        common_networks={("binance", "okx"): ["BTC"]},
        fx_rate=_fx_rate(),
        safety_margin_pct=Decimal("0.10"),
        execution_buffer_pct=Decimal("0.05"),
        detected_at=DETECTED_AT,
    )

    # Then: no currency is exchanged, so no FX cost is applied.
    assert transfers(opportunities)[0].costs.fx == Decimal(0)


def test_disabled_withdrawal_network_invalidates_the_transfer() -> None:
    # Given: the buy venue cannot withdraw the asset.
    blocked = {
        ("binance", "BTC"): _network("binance", fee="0.0002", enabled=False),
        ("upbit", "BTC"): _network("upbit", fee="0.0009", enabled=True),
    }

    # When: an otherwise profitable cross-currency pair is evaluated.
    opportunities = build_opportunities(
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        books=[
            OrderBook.sample(
                "binance", "BTC/USDT", bid="104220", ask="104221.20", at=DETECTED_AT
            ),
            OrderBook.sample("upbit", "BTC/KRW", bid=KRW_BID, ask=KRW_ASK, at=DETECTED_AT),
        ],
        fee_profiles=_fee_profiles(),
        asset_networks=blocked,
        common_networks={("binance", "upbit"): ["BTC"]},
        fx_rate=_fx_rate(),
        safety_margin_pct=Decimal("0.10"),
        execution_buffer_pct=Decimal("0.05"),
        detected_at=DETECTED_AT,
    )

    # Then: the transfer is rejected rather than reported as profitable.
    assert transfers(opportunities)[0].valid is False
    assert transfers(opportunities)[0].invalid_reason == "WITHDRAW_DISABLED"

    # But: inventory withdraws nothing, so a withdrawal lock cannot block it.
    assert inventories(opportunities)[0].invalid_reason != "WITHDRAW_DISABLED"


def test_snapshot_shows_krw_market_converted_with_native_prices_preserved() -> None:
    # Given: a KRW quote and a USDT quote for the same base asset.
    quotes = [
        MarketQuote.seed("binance", "BTC/USDT", "104220", "104221.20", DETECTED_AT),
        MarketQuote.seed("upbit", "BTC/KRW", KRW_BID, KRW_ASK, DETECTED_AT),
    ]

    # When: the dashboard snapshot is built for the BTC base asset.
    snapshot = select_market_snapshot(
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        quotes=quotes,
        now=DETECTED_AT + timedelta(milliseconds=200),
        stale_ms=3000,
        include_stale=False,
        fx_rate=_fx_rate(),
    )

    # Then: both venues appear, compared in USDT, with the KRW original still visible.
    assert {item.exchange for item in snapshot.items} == {"binance", "upbit"}
    upbit_row = next(item for item in snapshot.items if item.exchange == "upbit")
    assert upbit_row.native_symbol == "BTC/KRW"
    assert upbit_row.native_bid == Decimal(KRW_BID)
    assert upbit_row.bid == (Decimal(KRW_BID) / Decimal("1389.50")).quantize(
        Decimal("0.000000000000000001")
    )
    assert snapshot.highest_bid_exchange == "upbit"


def test_snapshot_drops_krw_market_when_no_fx_rate_is_available() -> None:
    # Given: a KRW quote alongside a USDT quote but no conversion basis.
    quotes = [
        MarketQuote.seed("binance", "BTC/USDT", "104220", "104221.20", DETECTED_AT),
        MarketQuote.seed("upbit", "BTC/KRW", KRW_BID, KRW_ASK, DETECTED_AT),
    ]

    # When: the snapshot is built without an FX rate.
    snapshot = select_market_snapshot(
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        quotes=quotes,
        now=DETECTED_AT + timedelta(milliseconds=200),
        stale_ms=3000,
        include_stale=False,
        fx_rate=None,
    )

    # Then: the unconvertible KRW row is withheld instead of being compared incorrectly.
    assert [item.exchange for item in snapshot.items] == ["binance"]


def _fx_rate() -> FxRate:
    return FxRate(
        pair="USDT/KRW",
        rate=Decimal("1389.50"),
        source="upbit",
        as_of=DETECTED_AT,
        bid=Decimal("1389.00"),
        ask=Decimal("1390.00"),
    )


def _fee_profiles() -> dict[str, FeeProfile]:
    return {
        "upbit": FeeProfile(taker_fee=Decimal("0.0005"), estimated=True),
        "binance": FeeProfile(taker_fee=Decimal("0.0010"), estimated=True),
        "okx": FeeProfile(taker_fee=Decimal("0.0010"), estimated=True),
    }


def _asset_networks() -> dict[tuple[str, str], AssetNetwork]:
    return {
        ("upbit", "BTC"): _network("upbit", fee="0.0009", enabled=True),
        ("binance", "BTC"): _network("binance", fee="0.0002", enabled=True),
        ("okx", "BTC"): _network("okx", fee="0.00004", enabled=True),
    }


def _network(exchange: str, *, fee: str, enabled: bool) -> AssetNetwork:
    return network(
        exchange=exchange,
        asset="BTC",
        network_name="BTC",
        enabled=enabled,
        fee=fee,
        minimum="0.001",
    ).model_copy(update={"is_estimated": True})


def test_new_venue_ships_disabled_and_joins_comparison_once_enabled() -> None:
    # Given: Bithumb is seeded but disabled, per the staged-rollout rule in PROJECT_PRD.md §14.
    client = TestClient(create_app(InMemoryStore()))
    before = MarketLatestResponse.model_validate_json(
        client.get("/api/v1/markets/latest", params={"symbol": "BTC/USDT"}).text,
    ).data

    # When: an operator enables it.
    patch_response = client.patch(
        "/api/v1/exchanges/bithumb",
        json={"enabled": True, "market_data_enabled": True},
    )
    after = MarketLatestResponse.model_validate_json(
        client.get("/api/v1/markets/latest", params={"symbol": "BTC/USDT"}).text,
    ).data

    # Then: its KRW market joins the USDT comparison, converted like any other venue.
    assert patch_response.status_code == 200
    assert "bithumb" not in {item.exchange for item in before.items}
    bithumb_row = next(item for item in after.items if item.exchange == "bithumb")
    assert bithumb_row.native_symbol == "BTC/KRW"
    assert bithumb_row.native_bid is not None
    assert bithumb_row.bid < bithumb_row.native_bid


def test_enabling_a_venue_clears_its_disabled_status() -> None:
    # Given: a seeded venue that ships disabled.
    client = TestClient(create_app(InMemoryStore()))

    # When: an operator enables it, and later disables it again.
    enabled = client.patch(
        "/api/v1/exchanges/bithumb",
        json={"enabled": True, "market_data_enabled": True},
    )
    disabled = client.patch(
        "/api/v1/exchanges/bithumb",
        json={"enabled": False, "market_data_enabled": False},
    )

    # Then: status tracks the flags instead of contradicting them.
    assert enabled.json()["data"]["items"][0]["status"] == "DISCONNECTED"
    assert disabled.json()["data"]["items"][0]["status"] == "DISABLED"
