from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import ClassVar, Final

import httpx2
from pydantic import Field, TypeAdapter
from pydantic_settings import BaseSettings, SettingsConfigDict

from arbiscope.exchange_adapter_utils import ExchangeAdapterError, JsonMap, as_list, as_map
from arbiscope.exchange_adapters import FixtureExchangeAdapter
from arbiscope.models import MarketQuote, OrderBook

type JsonPayload = JsonMap | list[JsonMap]
type JsonFetcher = Callable[[str], Awaitable[JsonPayload]]

JSON_PAYLOAD_ADAPTER: Final[TypeAdapter[JsonPayload]] = TypeAdapter(JsonPayload)
HTTP_TOO_MANY_REQUESTS: Final[int] = 429


@dataclass(frozen=True, slots=True)
class PublicMarketEndpoint:
    code: str
    ticker_url: str
    book_url: str


@dataclass(frozen=True, slots=True)
class CollectedMarket:
    quote: MarketQuote
    book: OrderBook


@dataclass(frozen=True, slots=True)
class CollectionFailure:
    exchange: str
    detail: str


class PublicMarketCollectorSettings(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(extra="ignore")

    enabled: bool = Field(default=False, validation_alias="PUBLIC_MARKET_DATA_ENABLED")
    refresh_interval_seconds: float = Field(
        default=1.0,
        ge=0.5,
        le=60.0,
        validation_alias="MARKET_REFRESH_INTERVAL_SECONDS",
    )


PUBLIC_MARKET_ENDPOINTS: Final[tuple[PublicMarketEndpoint, ...]] = (
    PublicMarketEndpoint(
        code="upbit",
        ticker_url="https://api.upbit.com/v1/ticker?markets=KRW-BTC",
        book_url="https://api.upbit.com/v1/orderbook?markets=KRW-BTC",
    ),
    PublicMarketEndpoint(
        # USDT/KRW is the conversion basis for every KRW market, so it is collected like any
        # other public market rather than hardcoded.
        code="upbit",
        ticker_url="https://api.upbit.com/v1/ticker?markets=KRW-USDT",
        book_url="https://api.upbit.com/v1/orderbook?markets=KRW-USDT",
    ),
    PublicMarketEndpoint(
        code="bithumb",
        ticker_url="https://api.bithumb.com/v1/ticker?markets=KRW-BTC",
        book_url="https://api.bithumb.com/v1/orderbook?markets=KRW-BTC",
    ),
    PublicMarketEndpoint(
        code="coinone",
        ticker_url="https://api.coinone.co.kr/public/v2/ticker_new/KRW/BTC",
        book_url="https://api.coinone.co.kr/public/v2/orderbook/KRW/BTC?size=5",
    ),
    PublicMarketEndpoint(
        code="korbit",
        ticker_url="https://api.korbit.co.kr/v2/tickers?symbol=btc_krw",
        book_url="https://api.korbit.co.kr/v2/orderbook?symbol=btc_krw",
    ),
    PublicMarketEndpoint(
        code="binance",
        ticker_url="https://api.binance.com/api/v3/ticker/24hr?symbol=BTCUSDT",
        book_url="https://api.binance.com/api/v3/depth?symbol=BTCUSDT&limit=20",
    ),
    PublicMarketEndpoint(
        code="okx",
        ticker_url="https://www.okx.com/api/v5/market/ticker?instId=BTC-USDT",
        book_url="https://www.okx.com/api/v5/market/books?instId=BTC-USDT&sz=20",
    ),
    PublicMarketEndpoint(
        code="bybit",
        ticker_url="https://api.bybit.com/v5/market/tickers?category=spot&symbol=BTCUSDT",
        book_url="https://api.bybit.com/v5/market/orderbook?category=spot&symbol=BTCUSDT&limit=20",
    ),
)


class PublicMarketCollector:
    def __init__(self, *, fetch_json: JsonFetcher) -> None:
        self._fetch_json: JsonFetcher = fetch_json

    async def collect(self) -> list[CollectedMarket]:
        return [await self.collect_exchange(endpoint) for endpoint in PUBLIC_MARKET_ENDPOINTS]

    async def collect_available(
        self,
        endpoints: Sequence[PublicMarketEndpoint] = PUBLIC_MARKET_ENDPOINTS,
    ) -> tuple[list[CollectedMarket], list[CollectionFailure]]:
        collected: list[CollectedMarket] = []
        failures: list[CollectionFailure] = []
        for endpoint in endpoints:
            try:
                collected.append(await self.collect_exchange(endpoint))
            except (ExchangeAdapterError, KeyError, httpx2.HTTPError) as error:
                failures.append(
                    CollectionFailure(
                        exchange=endpoint.code,
                        detail=collection_failure_detail(error),
                    )
                )
        return collected, failures

    async def collect_exchange(self, endpoint: PublicMarketEndpoint) -> CollectedMarket:
        ticker_payload = await self._fetch_json(endpoint.ticker_url)
        book_payload = await self._fetch_json(endpoint.book_url)
        received_at = datetime.now(UTC)
        adapter = FixtureExchangeAdapter(endpoint.code)
        book_raw = _decorate_book(
            endpoint=endpoint,
            payload=book_payload,
            received_at=received_at,
        )
        ticker = adapter.parse_ticker(
            _decorate_ticker(
                endpoint=endpoint,
                payload=ticker_payload,
                received_at=received_at,
                book=book_raw,
            ),
        )
        book = adapter.parse_order_book(book_raw)
        return CollectedMarket(quote=ticker, book=book)


def rest_fallback_endpoint(code: str) -> PublicMarketEndpoint:
    """The REST endpoint a streaming venue mirrors — its primary market, the first entry.

    A venue can have more than one REST endpoint (Upbit carries both BTC/KRW and the USDT/KRW
    conversion basis) while its WebSocket carries only one. Resolving that here keeps the
    WebSocket fallback and the "what is left for REST" filter from disagreeing.
    """
    return next(item for item in PUBLIC_MARKET_ENDPOINTS if item.code == code)


def endpoints_not_streamed(
    streamed_codes: Collection[str],
) -> tuple[PublicMarketEndpoint, ...]:
    """REST endpoints no WebSocket covers, so both collectors can run side by side.

    Streaming four venues used to switch the REST loop off entirely, which silently dropped
    Bithumb, Coinone, Korbit, and the USDT/KRW market that every KRW price is converted through.
    """
    streamed = {rest_fallback_endpoint(code) for code in streamed_codes}
    return tuple(item for item in PUBLIC_MARKET_ENDPOINTS if item not in streamed)


async def collect_public_markets(
    endpoints: Sequence[PublicMarketEndpoint] = PUBLIC_MARKET_ENDPOINTS,
) -> tuple[list[CollectedMarket], list[CollectionFailure]]:
    timeout = httpx2.Timeout(connect=5.0, read=10.0, write=10.0, pool=10.0)
    limits = httpx2.Limits(
        max_connections=20,
        max_keepalive_connections=8,
        keepalive_expiry=30.0,
    )
    transport = httpx2.AsyncHTTPTransport(http2=True, retries=3, limits=limits)
    async with httpx2.AsyncClient(
        transport=transport,
        timeout=timeout,
        follow_redirects=True,
    ) as client:

        async def fetch_json(url: str) -> JsonPayload:
            response = await client.get(url)
            _ = response.raise_for_status()
            return JSON_PAYLOAD_ADAPTER.validate_json(response.content)

        return await PublicMarketCollector(fetch_json=fetch_json).collect_available(
            endpoints=endpoints,
        )


async def collect_public_market_endpoint(
    endpoint: PublicMarketEndpoint,
) -> CollectedMarket:
    timeout = httpx2.Timeout(connect=5.0, read=10.0, write=10.0, pool=10.0)
    async with httpx2.AsyncClient(timeout=timeout, follow_redirects=True) as client:

        async def fetch_json(url: str) -> JsonPayload:
            response = await client.get(url)
            _ = response.raise_for_status()
            return JSON_PAYLOAD_ADAPTER.validate_json(response.content)

        return await PublicMarketCollector(fetch_json=fetch_json).collect_exchange(endpoint)


def collection_failure_detail(error: Exception) -> str:
    if (
        isinstance(error, httpx2.HTTPStatusError)
        and error.response.status_code == HTTP_TOO_MANY_REQUESTS
    ):
        return "RATE_LIMITED"
    return str(error)


def _decorate_ticker(
    *,
    endpoint: PublicMarketEndpoint,
    payload: JsonPayload,
    received_at: datetime,
    book: JsonMap,
) -> JsonMap:
    decorated = _decorate(
        endpoint=endpoint,
        payload=payload,
        received_at=received_at,
        is_book=False,
    )
    if endpoint.code in {"upbit", "bithumb"}:
        best = as_map(as_list(book["orderbook_units"])[0])
        decorated["bid_price"] = best["bid_price"]
        decorated["bid_size"] = best["bid_size"]
        decorated["ask_price"] = best["ask_price"]
        decorated["ask_size"] = best["ask_size"]
    if endpoint.code == "korbit":
        # Korbit's ticker reports best prices without sizes; take them from the book.
        book_data = as_map(book["data"])
        item = as_map(as_list(decorated["data"])[0])
        decorated["data"] = [
            {
                **item,
                "bid_size": as_map(as_list(book_data["bids"])[0])["qty"],
                "ask_size": as_map(as_list(book_data["asks"])[0])["qty"],
            },
        ]
    return decorated


def _decorate_book(
    *,
    endpoint: PublicMarketEndpoint,
    payload: JsonPayload,
    received_at: datetime,
) -> JsonMap:
    return _decorate(
        endpoint=endpoint,
        payload=payload,
        received_at=received_at,
        is_book=True,
    )


def _decorate(
    *,
    endpoint: PublicMarketEndpoint,
    payload: JsonPayload,
    received_at: datetime,
    is_book: bool,
) -> JsonMap:
    raw = _single_payload(payload)
    decorated = dict(raw)
    decorated["_meta"] = {"received_timestamp": received_at.isoformat()}
    if endpoint.code == "binance" and is_book:
        decorated["symbol"] = "BTCUSDT"
        decorated["source_timestamp"] = received_at.isoformat()
    if endpoint.code == "okx" and is_book:
        decorated["arg"] = {"instId": "BTC-USDT"}
    if endpoint.code == "korbit" and is_book:
        # The order book payload carries no symbol, so record the one that was requested.
        decorated["symbol"] = "btc_krw"
    if endpoint.code == "bybit" and is_book:
        result = as_map(decorated["result"])
        decorated["data"] = result
        decorated["ts"] = result["ts"]
    return decorated


def _single_payload(payload: JsonPayload) -> JsonMap:
    if isinstance(payload, list):
        if len(payload) != 1:
            message = "expected exactly one market payload"
            raise ExchangeAdapterError(message)
        return payload[0]
    return payload
