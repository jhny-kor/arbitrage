from datetime import UTC, datetime, timedelta
from decimal import Decimal

import anyio

from arbiscope.funding import FundingStatus
from arbiscope.public_funding_collector import (
    PUBLIC_FUNDING_ENDPOINTS,
    PublicFundingCollector,
)
from arbiscope.store import InMemoryStore


def test_public_funding_collector_normalizes_documented_perpetual_responses() -> None:
    # Given: each supported perpetual market returns its public funding payloads.
    payloads = _payloads()

    async def fetch_json(url: str) -> dict[str, object] | list[dict[str, object]]:
        return payloads[url]

    # When: the read-only collector polls Binance, OKX, and Bybit.
    collected = anyio.run(PublicFundingCollector(fetch_json=fetch_json).collect)

    # Then: every exchange produces a healthy BTC/USDT funding record.
    assert [rate.exchange for rate in collected] == ["binance", "okx", "bybit"]
    assert all(rate.symbol == "BTC/USDT" for rate in collected)
    assert all(rate.status is FundingStatus.HEALTHY for rate in collected)
    assert [rate.interval_seconds for rate in collected] == [28_800, 28_800, 28_800]


def test_failed_funding_source_is_stale_and_excluded_from_opportunities() -> None:
    # Given: the in-memory state already contains healthy seed funding data.
    app_store = InMemoryStore()
    now = datetime.now(UTC)

    # When: Binance fails in a later polling cycle while the others are refreshed.
    rates = app_store.merge_collected_funding_rates(
        rates=[],
        failures=[],
        stale_after_seconds=30,
        collected_at=now + timedelta(seconds=31),
    )

    # Then: stale records remain inspectable but no longer generate funding opportunities.
    assert all(rate.status is FundingStatus.STALE for rate in rates)
    assert (
        app_store._strategy_store.funding_opportunities(
            symbol="BTC/USDT",
            trade_amount=Decimal(100000),
            settings=app_store.settings,
            fees=app_store._market_store.fees,
            enabled_codes={"binance", "okx", "bybit"},
        )
        == []
    )


def _payloads() -> dict[str, dict[str, object] | list[dict[str, object]]]:
    binance, okx, bybit = PUBLIC_FUNDING_ENDPOINTS
    return {
        binance.urls[0]: {
            "lastFundingRate": "0.0001",
            "markPrice": "101.0",
            "indexPrice": "100.0",
            "nextFundingTime": 1_728_028_800_000,
        },
        binance.urls[1]: [{"fundingTime": 1_728_000_000_000}],
        okx.urls[0]: {
            "data": [
                {
                    "fundingRate": "0.0002",
                    "prevFundingTime": "1728000000000",
                    "nextFundingTime": "1728028800000",
                }
            ]
        },
        okx.urls[1]: {"data": [{"markPx": "102.0"}]},
        okx.urls[2]: {"data": [{"idxPx": "100.0"}]},
        bybit.urls[0]: {
            "result": {
                "list": [
                    {
                        "fundingRate": "0.0003",
                        "fundingIntervalHour": "8",
                        "nextFundingTime": "1728028800000",
                        "markPrice": "103.0",
                        "indexPrice": "100.0",
                    }
                ]
            }
        },
    }
