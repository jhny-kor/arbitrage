from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import ClassVar, Final

import httpx2
from pydantic import Field, TypeAdapter
from pydantic_settings import BaseSettings, SettingsConfigDict

from arbiscope.exchange_adapter_utils import ExchangeAdapterError, JsonMap, as_list, as_map
from arbiscope.funding import FundingRate, enrich_funding_rate

type JsonPayload = JsonMap | list[JsonMap]
type JsonFetcher = Callable[[str], Awaitable[JsonPayload]]

JSON_PAYLOAD_ADAPTER: Final[TypeAdapter[JsonPayload]] = TypeAdapter(JsonPayload)
DEFAULT_FUNDING_INTERVAL_SECONDS: Final[int] = 8 * 60 * 60


@dataclass(frozen=True, slots=True)
class PublicFundingEndpoint:
    code: str
    urls: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FundingCollectionFailure:
    exchange: str
    detail: str


class PublicFundingCollectorSettings(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(extra="ignore")

    enabled: bool = Field(default=False, validation_alias="PUBLIC_FUNDING_DATA_ENABLED")
    refresh_interval_seconds: float = Field(
        default=30.0,
        ge=5.0,
        le=300.0,
        validation_alias="FUNDING_REFRESH_INTERVAL_SECONDS",
    )
    stale_after_seconds: float = Field(
        default=90.0,
        ge=15.0,
        le=900.0,
        validation_alias="FUNDING_STALE_AFTER_SECONDS",
    )


PUBLIC_FUNDING_ENDPOINTS: Final[tuple[PublicFundingEndpoint, ...]] = (
    PublicFundingEndpoint(
        code="binance",
        urls=(
            "https://fapi.binance.com/fapi/v1/premiumIndex?symbol=BTCUSDT",
            "https://fapi.binance.com/fapi/v1/fundingRate?symbol=BTCUSDT&limit=1",
        ),
    ),
    PublicFundingEndpoint(
        code="okx",
        urls=(
            "https://www.okx.com/api/v5/public/funding-rate?instId=BTC-USDT-SWAP",
            "https://www.okx.com/api/v5/public/mark-price?instType=SWAP&instId=BTC-USDT-SWAP",
            "https://www.okx.com/api/v5/market/index-tickers?instId=BTC-USDT",
        ),
    ),
    PublicFundingEndpoint(
        code="bybit",
        urls=("https://api.bybit.com/v5/market/tickers?category=linear&symbol=BTCUSDT",),
    ),
)


class PublicFundingCollector:
    def __init__(self, *, fetch_json: JsonFetcher) -> None:
        self._fetch_json: JsonFetcher = fetch_json

    async def collect(self) -> list[FundingRate]:
        return [await self.collect_exchange(endpoint) for endpoint in PUBLIC_FUNDING_ENDPOINTS]

    async def collect_available(
        self,
    ) -> tuple[list[FundingRate], list[FundingCollectionFailure]]:
        collected: list[FundingRate] = []
        failures: list[FundingCollectionFailure] = []
        for endpoint in PUBLIC_FUNDING_ENDPOINTS:
            try:
                collected.append(await self.collect_exchange(endpoint))
            except (
                ExchangeAdapterError,
                KeyError,
                TypeError,
                ValueError,
                httpx2.HTTPError,
            ) as error:
                failures.append(
                    FundingCollectionFailure(exchange=endpoint.code, detail=str(error))
                )
        return collected, failures

    async def collect_exchange(self, endpoint: PublicFundingEndpoint) -> FundingRate:
        payloads = [await self._fetch_json(url) for url in endpoint.urls]
        collected_at = datetime.now(UTC)
        if endpoint.code == "binance":
            return _binance_rate(payloads, collected_at=collected_at)
        if endpoint.code == "okx":
            return _okx_rate(payloads, collected_at=collected_at)
        if endpoint.code == "bybit":
            return _bybit_rate(payloads, collected_at=collected_at)
        raise ValueError(endpoint.code)


async def collect_public_funding_rates() -> tuple[
    list[FundingRate], list[FundingCollectionFailure]
]:
    timeout = httpx2.Timeout(connect=5.0, read=10.0, write=10.0, pool=10.0)
    async with httpx2.AsyncClient(timeout=timeout, follow_redirects=True) as client:

        async def fetch_json(url: str) -> JsonPayload:
            response = await client.get(url)
            _ = response.raise_for_status()
            return JSON_PAYLOAD_ADAPTER.validate_json(response.content)

        return await PublicFundingCollector(fetch_json=fetch_json).collect_available()


def _binance_rate(payloads: list[JsonPayload], *, collected_at: datetime) -> FundingRate:
    premium = as_map(payloads[0])
    history = as_list(payloads[1])
    latest = as_map(history[-1])
    next_funding_at = _milliseconds_datetime(premium["nextFundingTime"])
    previous_funding_at = _milliseconds_datetime(latest["fundingTime"])
    interval_seconds = max(
        1,
        int((next_funding_at - previous_funding_at).total_seconds()),
    )
    return enrich_funding_rate(
        exchange="binance",
        symbol="BTC/USDT",
        funding_rate=_decimal(premium["lastFundingRate"]),
        interval_seconds=interval_seconds or DEFAULT_FUNDING_INTERVAL_SECONDS,
        next_funding_at=next_funding_at,
        mark_price=_decimal(premium["markPrice"]),
        index_price=_decimal(premium["indexPrice"]),
        collected_at=collected_at,
    )


def _okx_rate(payloads: list[JsonPayload], *, collected_at: datetime) -> FundingRate:
    funding = _single_data(payloads[0])
    mark = _single_data(payloads[1])
    index = _single_data(payloads[2])
    next_funding_at = _milliseconds_datetime(funding["nextFundingTime"])
    previous_funding_at = _milliseconds_datetime(funding["prevFundingTime"])
    return enrich_funding_rate(
        exchange="okx",
        symbol="BTC/USDT",
        funding_rate=_decimal(funding["fundingRate"]),
        interval_seconds=max(1, int((next_funding_at - previous_funding_at).total_seconds())),
        next_funding_at=next_funding_at,
        mark_price=_decimal(mark["markPx"]),
        index_price=_decimal(index["idxPx"]),
        collected_at=collected_at,
    )


def _bybit_rate(payloads: list[JsonPayload], *, collected_at: datetime) -> FundingRate:
    ticker = _single_data(payloads[0], container="result")
    interval_seconds = int(_decimal(ticker["fundingIntervalHour"]) * Decimal(60 * 60))
    return enrich_funding_rate(
        exchange="bybit",
        symbol="BTC/USDT",
        funding_rate=_decimal(ticker["fundingRate"]),
        interval_seconds=max(1, interval_seconds),
        next_funding_at=_milliseconds_datetime(ticker["nextFundingTime"]),
        mark_price=_decimal(ticker["markPrice"]),
        index_price=_decimal(ticker["indexPrice"]),
        collected_at=collected_at,
    )


def _single_data(payload: JsonPayload, *, container: str | None = None) -> JsonMap:
    raw = as_map(payload)
    if container is not None:
        raw = as_map(raw[container])
    return as_map(as_list(raw["data"] if container is None else raw["list"])[0])


def _milliseconds_datetime(value: object) -> datetime:
    return datetime.fromtimestamp(int(str(value)) / 1000, tz=UTC)


def _decimal(value: object) -> Decimal:
    return Decimal(str(value))
