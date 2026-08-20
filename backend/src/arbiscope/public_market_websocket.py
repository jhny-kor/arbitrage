import json
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import ClassVar, Protocol, cast

import anyio
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from arbiscope.models import ExchangeStatus, MarketQuote, OrderBook, OrderBookLevel
from arbiscope.public_market_collector import CollectedMarket, CollectionFailure

type JsonMap = dict[str, object]
type CollectedCallback = Callable[[CollectedMarket], Awaitable[None]]
type FailureCallback = Callable[[CollectionFailure], Awaitable[None]]
type WebSocketConnector = Callable[[str], AbstractAsyncContextManager["PublicWebSocket"]]

MARKET_INVALID_DATA = "MARKET_INVALID_DATA"
PAIR_SIZE = 2


class PublicWebSocket(Protocol):
    async def send(self, message: str) -> None: ...

    async def recv(self) -> str | bytes: ...


@dataclass(frozen=True, slots=True)
class WebSocketEndpoint:
    code: str
    url: str
    subscription: JsonMap | list[JsonMap]


@dataclass(frozen=True, slots=True)
class StreamMarketUpdate:
    market: CollectedMarket
    sequence_id: int
    previous_sequence_id: int | None
    snapshot: bool


class PublicWebSocketSettings(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(extra="ignore")

    enabled: bool = Field(default=False, validation_alias="PUBLIC_MARKET_WEBSOCKET_ENABLED")
    reconnect_initial_seconds: float = Field(
        default=1.0,
        ge=0.1,
        le=10.0,
        validation_alias="MARKET_WS_RECONNECT_INITIAL_SECONDS",
    )
    reconnect_max_seconds: float = Field(
        default=60.0,
        ge=1.0,
        le=60.0,
        validation_alias="MARKET_WS_RECONNECT_MAX_SECONDS",
    )


PUBLIC_WEBSOCKET_ENDPOINTS: tuple[WebSocketEndpoint, ...] = (
    WebSocketEndpoint(
        code="upbit",
        url="wss://api.upbit.com/websocket/v1",
        subscription=[
            {"ticket": "arbiscope-public-market"},
            {"type": "orderbook", "codes": ["KRW-BTC"]},
            {"format": "DEFAULT"},
        ],
    ),
    WebSocketEndpoint(
        code="binance",
        url="wss://stream.binance.com:9443/ws/btcusdt@bookTicker",
        subscription={},
    ),
    WebSocketEndpoint(
        code="okx",
        url="wss://ws.okx.com:8443/ws/v5/public",
        subscription={"op": "subscribe", "args": [{"channel": "books5", "instId": "BTC-USDT"}]},
    ),
    WebSocketEndpoint(
        code="bybit",
        url="wss://stream.bybit.com/v5/public/spot",
        subscription={"op": "subscribe", "args": ["orderbook.1.BTCUSDT"]},
    ),
)


class PublicWebSocketMarketCollector:
    def __init__(
        self,
        *,
        connector: WebSocketConnector | None = None,
        sleep: Callable[[float], Awaitable[None]] = anyio.sleep,
    ) -> None:
        self._connector: WebSocketConnector = connector or _connect_public_websocket
        self._sleep: Callable[[float], Awaitable[None]] = sleep

    async def run_endpoint(
        self,
        *,
        endpoint: WebSocketEndpoint,
        on_collected: CollectedCallback,
        on_failure: FailureCallback,
        settings: PublicWebSocketSettings,
    ) -> None:
        delay = settings.reconnect_initial_seconds
        while True:
            try:
                async with self._connector(endpoint.url) as websocket:
                    if endpoint.subscription:
                        await websocket.send(json.dumps(endpoint.subscription))
                    delay = settings.reconnect_initial_seconds
                    previous_sequence_id: int | None = None
                    while True:
                        payload = _json_map(await websocket.recv())
                        if not _is_market_payload(code=endpoint.code, payload=payload):
                            continue
                        update = parse_websocket_market_update(
                            code=endpoint.code,
                            payload=payload,
                        )
                        if has_stream_gap(
                            update=update,
                            previous_sequence_id=previous_sequence_id,
                        ):
                            await on_failure(
                                CollectionFailure(
                                    exchange=endpoint.code,
                                    detail="MARKET_STREAM_GAP",
                                )
                            )
                            break
                        previous_sequence_id = update.sequence_id
                        await on_collected(update.market)
            except (OSError, KeyError, ValueError, WebSocketException) as error:
                await on_failure(CollectionFailure(exchange=endpoint.code, detail=str(error)))
            await self._sleep(delay)
            delay = min(delay * 2, settings.reconnect_max_seconds)


@asynccontextmanager
async def _connect_public_websocket(url: str) -> AsyncGenerator[PublicWebSocket]:
    async with connect(url, open_timeout=5, close_timeout=5) as websocket:
        yield cast("PublicWebSocket", websocket)


def parse_websocket_market_update(*, code: str, payload: JsonMap) -> StreamMarketUpdate:
    received_at = datetime.now(UTC)
    match code:
        case "upbit":
            return _upbit_update(payload=payload, received_at=received_at)
        case "binance":
            return _binance_update(payload=payload, received_at=received_at)
        case "okx":
            return _okx_update(payload=payload, received_at=received_at)
        case "bybit":
            return _bybit_update(payload=payload, received_at=received_at)
        case _:
            message = f"unsupported public websocket exchange: {code}"
            raise ValueError(message)


def _upbit_update(*, payload: JsonMap, received_at: datetime) -> StreamMarketUpdate:
    units = _maps(payload["orderbook_units"])
    bids = _levels([(unit["bid_price"], unit["bid_size"]) for unit in units], reverse=True)
    asks = _levels([(unit["ask_price"], unit["ask_size"]) for unit in units], reverse=False)
    return _stream_update(
        exchange="upbit",
        symbol="BTC/KRW",
        bids=bids,
        asks=asks,
        source_at=_millis_time(payload["timestamp"]),
        received_at=received_at,
        sequence_id=_integer(payload["timestamp"]),
        previous_sequence_id=None,
        snapshot=str(payload.get("stream_type", "")) == "SNAPSHOT",
    )


def _binance_update(*, payload: JsonMap, received_at: datetime) -> StreamMarketUpdate:
    return _stream_update(
        exchange="binance",
        symbol="BTC/USDT",
        bids=_levels([(payload["b"], payload["B"])], reverse=True),
        asks=_levels([(payload["a"], payload["A"])], reverse=False),
        source_at=received_at,
        received_at=received_at,
        sequence_id=_integer(payload["u"]),
        previous_sequence_id=None,
        snapshot=False,
    )


def _okx_update(*, payload: JsonMap, received_at: datetime) -> StreamMarketUpdate:
    data = _maps(payload["data"])[0]
    return _stream_update(
        exchange="okx",
        symbol="BTC/USDT",
        bids=_levels(_pairs(data["bids"]), reverse=True),
        asks=_levels(_pairs(data["asks"]), reverse=False),
        source_at=_millis_time(data["ts"]),
        received_at=received_at,
        sequence_id=_integer(data.get("seqId", data["ts"])),
        previous_sequence_id=_optional_integer(data.get("prevSeqId")),
        snapshot=data.get("prevSeqId") in (None, -1, "-1"),
    )


def _bybit_update(*, payload: JsonMap, received_at: datetime) -> StreamMarketUpdate:
    data = _map(payload["data"])
    return _stream_update(
        exchange="bybit",
        symbol="BTC/USDT",
        bids=_levels(_pairs(data["b"]), reverse=True),
        asks=_levels(_pairs(data["a"]), reverse=False),
        source_at=_millis_time(payload["ts"]),
        received_at=received_at,
        sequence_id=_integer(data["u"]),
        previous_sequence_id=None,
        snapshot=payload.get("type") == "snapshot",
    )


def _stream_update(
    *,
    exchange: str,
    symbol: str,
    bids: list[OrderBookLevel],
    asks: list[OrderBookLevel],
    source_at: datetime,
    received_at: datetime,
    sequence_id: int,
    previous_sequence_id: int | None,
    snapshot: bool,
) -> StreamMarketUpdate:
    if not bids or not asks:
        raise ValueError(MARKET_INVALID_DATA)
    bid = bids[0]
    ask = asks[0]
    latency_ms = max(0, int((received_at - source_at).total_seconds() * 1000))
    quote = MarketQuote(
        exchange=exchange,
        symbol=symbol,
        bid=bid.price,
        bid_qty=bid.quantity,
        ask=ask.price,
        ask_qty=ask.quantity,
        last=(bid.price + ask.price) / Decimal(2),
        volume_24h=Decimal(0),
        source_timestamp=source_at,
        received_timestamp=received_at,
        latency_ms=latency_ms,
        status=ExchangeStatus.HEALTHY,
    )
    return StreamMarketUpdate(
        market=CollectedMarket(
            quote=quote,
            book=OrderBook(
                exchange=exchange,
                symbol=symbol,
                bids=bids,
                asks=asks,
                source_timestamp=source_at,
                received_timestamp=received_at,
                sequence_id=sequence_id,
            ),
        ),
        sequence_id=sequence_id,
        previous_sequence_id=previous_sequence_id,
        snapshot=snapshot,
    )


def has_stream_gap(*, update: StreamMarketUpdate, previous_sequence_id: int | None) -> bool:
    if update.snapshot or previous_sequence_id is None:
        return False
    if update.previous_sequence_id is not None:
        return update.previous_sequence_id != previous_sequence_id
    return update.sequence_id < previous_sequence_id


def _is_market_payload(*, code: str, payload: JsonMap) -> bool:
    match code:
        case "upbit":
            return "orderbook_units" in payload
        case "binance":
            return "u" in payload and "b" in payload and "a" in payload
        case "okx":
            return "data" in payload and "arg" in payload
        case "bybit":
            return "data" in payload and "topic" in payload
        case _:
            return False


def _json_map(raw: str | bytes) -> JsonMap:
    decoded = raw.decode() if isinstance(raw, bytes) else raw
    return _map(cast("object", json.loads(decoded)))


def _map(value: object) -> JsonMap:
    if not isinstance(value, dict):
        raise TypeError(MARKET_INVALID_DATA)
    return {str(key): item for key, item in cast("dict[object, object]", value).items()}


def _maps(value: object) -> list[JsonMap]:
    if not isinstance(value, list):
        raise TypeError(MARKET_INVALID_DATA)
    return [_map(item) for item in cast("list[object]", value)]


def _pairs(value: object) -> list[tuple[object, object]]:
    if not isinstance(value, list):
        raise TypeError(MARKET_INVALID_DATA)
    return [
        (pair[0], pair[1])
        for item in cast("list[object]", value)
        if isinstance(item, list)
        if (pair := cast("list[object]", item)) and len(pair) >= PAIR_SIZE
    ]


def _levels(values: list[tuple[object, object]], *, reverse: bool) -> list[OrderBookLevel]:
    return sorted(
        [
            OrderBookLevel(price=Decimal(str(price)), quantity=Decimal(str(quantity)))
            for price, quantity in values
        ],
        key=lambda item: item.price,
        reverse=reverse,
    )


def _integer(value: object) -> int:
    return int(str(value))


def _optional_integer(value: object) -> int | None:
    return _integer(value) if value is not None else None


def _millis_time(value: object) -> datetime:
    return datetime.fromtimestamp(_integer(value) / 1000, tz=UTC)
