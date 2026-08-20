import anyio
from fastapi import WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from arbiscope.models import utc_now
from arbiscope.responses import (
    MarketEvent,
    MarketEventPayload,
    OpportunityEvent,
    OpportunityEventPayload,
    SubscribeMessage,
)
from arbiscope.store import InMemoryStore


async def market_socket(*, websocket: WebSocket, app_store: InMemoryStore) -> None:
    await websocket.accept()
    try:
        raw_message = await websocket.receive_text()
        message = SubscribeMessage.model_validate_json(raw_message)
        symbol = message.symbols[0] if len(message.symbols) > 0 else "BTC/USDT"
        while True:
            event = app_store.next_market_event(symbol=symbol)
            if event is None:
                await websocket.close(code=1008, reason="No market data for subscription.")
                return
            sequence, quote = event
            await websocket.send_json(
                MarketEvent(
                    type="market_update",
                    sequence=sequence,
                    data=MarketEventPayload(
                        exchange=quote.exchange,
                        symbol=quote.symbol,
                        bid=str(quote.bid),
                        ask=str(quote.ask),
                        latency_ms=quote.latency_ms,
                        status=quote.status.value,
                    ),
                    timestamp=utc_now(),
                ).model_dump(mode="json"),
            )
            await anyio.sleep(1)
    except ValidationError:
        await websocket.close(code=1008, reason="Invalid subscription message.")
        return
    except WebSocketDisconnect:
        return


async def opportunity_socket(*, websocket: WebSocket, app_store: InMemoryStore) -> None:
    await websocket.accept()
    try:
        raw_message = await websocket.receive_text()
        message = SubscribeMessage.model_validate_json(raw_message)
        symbol = message.symbols[0] if len(message.symbols) > 0 else "BTC/USDT"
        while True:
            event = app_store.next_opportunity_event(symbol=symbol)
            if event is None:
                await websocket.close(code=1008, reason="No opportunities for subscription.")
                return
            sequence, opportunity = event
            await websocket.send_json(
                OpportunityEvent(
                    type="opportunity_update",
                    sequence=sequence,
                    data=OpportunityEventPayload(
                        symbol=opportunity.symbol,
                        buy_exchange=opportunity.buy_exchange,
                        sell_exchange=opportunity.sell_exchange,
                        estimated_profit_pct=str(opportunity.estimated_profit_pct),
                        valid=opportunity.valid,
                    ),
                    timestamp=utc_now(),
                ).model_dump(mode="json"),
            )
            await anyio.sleep(1)
    except ValidationError:
        await websocket.close(code=1008, reason="Invalid subscription message.")
        return
    except WebSocketDisconnect:
        return
