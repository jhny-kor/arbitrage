from fastapi import FastAPI, WebSocket

from arbiscope.sockets import market_socket, opportunity_socket
from arbiscope.store import InMemoryStore


def register_ws_routes(app: FastAPI, app_store: InMemoryStore) -> None:
    @app.websocket("/ws/markets")
    async def market_socket_route(websocket: WebSocket) -> None:
        await market_socket(websocket=websocket, app_store=app_store)

    @app.websocket("/ws/opportunities")
    async def opportunity_socket_route(websocket: WebSocket) -> None:
        await opportunity_socket(websocket=websocket, app_store=app_store)
