"""WebSocket server for the ESP32-C3 device link."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from ghost.protocol import (
    MAX_MESSAGE_BYTES,
    PROTOCOL_VERSION,
    ProtocolError,
    decode_message,
    encode_message,
)

LOGGER = logging.getLogger(__name__)


class DeviceServer:
    def __init__(self, host: str = "0.0.0.0", port: int = 8765, path: str = "/ghost/ws"):
        self.host = host
        self.port = port
        self.path = path
        self.connections: dict[str, ServerConnection] = {}
        self.motion_events: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue(maxsize=32)
        self._states: dict[str, tuple[str, str]] = {}
        self._server: Any = None

    async def start(self) -> None:
        self._server = await serve(
            self._handle_connection,
            self.host,
            self.port,
            max_size=MAX_MESSAGE_BYTES,
            ping_interval=20,
            ping_timeout=20,
        )
        LOGGER.info("device WebSocket listening on ws://%s:%d%s", self.host, self.port, self.path)

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        self.connections.clear()

    async def set_state(self, state: str, mood: str) -> int:
        self._states["ghost-c3"] = (state, mood)
        return await self.broadcast({"type": "state", "state": state, "mood": mood})

    async def set_expression(self, expression: str) -> int:
        return await self.broadcast({"type": "expression", "expression": expression})

    async def speech_start(self, mood: str) -> int:
        return await self.broadcast({"type": "speech_start", "mood": mood})

    async def speech_frame(self, amplitude: float, mood: str) -> int:
        return await self.broadcast(
            {"type": "speech_frame", "amplitude": amplitude, "mood": mood}
        )

    async def speech_stop(self, reason: str) -> int:
        return await self.broadcast({"type": "speech_stop", "reason": reason})

    async def broadcast(self, message: dict[str, Any]) -> int:
        raw = encode_message(message)
        sent = 0
        stale: list[str] = []
        for device_id, websocket in tuple(self.connections.items()):
            try:
                await websocket.send(raw)
                sent += 1
            except ConnectionClosed:
                stale.append(device_id)
        for device_id in stale:
            self.connections.pop(device_id, None)
        return sent

    async def _handle_connection(self, websocket: ServerConnection) -> None:
        if websocket.request.path != self.path:
            await websocket.close(code=1008, reason="unsupported path")
            return

        device_id: str | None = None
        try:
            raw_hello = await asyncio.wait_for(websocket.recv(), timeout=5.0)
            if not isinstance(raw_hello, str):
                raise ProtocolError("device hello must be a text message")
            hello = decode_message(raw_hello, incoming_from_device=True)
            if hello["type"] != "hello":
                raise ProtocolError("first message must be hello")
            device_id = hello["device_id"]

            old_connection = self.connections.get(device_id)
            self.connections[device_id] = websocket
            await websocket.send(encode_message({"type": "hello_ack", "version": PROTOCOL_VERSION}))
            state, mood = self._states.get(device_id, ("idle", "neutral"))
            await websocket.send(encode_message({"type": "state", "state": state, "mood": mood}))
            LOGGER.info("device %s connected", device_id)
            if old_connection is not None and old_connection is not websocket:
                await old_connection.close(code=4001, reason="replaced by reconnect")

            async for raw_message in websocket:
                if not isinstance(raw_message, str):
                    raise ProtocolError("device messages must be text")
                message = decode_message(raw_message, incoming_from_device=True)
                if message["type"] == "ping":
                    await websocket.send(encode_message({"type": "pong", "seq": message["seq"]}))
                elif message["type"] == "motion":
                    try:
                        self.motion_events.put_nowait((device_id, message))
                    except asyncio.QueueFull:
                        LOGGER.warning("dropping motion event from %s: event queue full", device_id)
                elif message["type"] == "pong":
                    LOGGER.debug("heartbeat acknowledged by %s (seq=%d)", device_id, message["seq"])
        except (ProtocolError, asyncio.TimeoutError) as exc:
            LOGGER.warning("closing invalid or inactive device connection: %s", exc)
            await websocket.close(code=1008, reason="invalid protocol message")
        except ConnectionClosed:
            pass
        finally:
            if device_id is not None and self.connections.get(device_id) is websocket:
                self.connections.pop(device_id, None)
                LOGGER.info("device %s disconnected", device_id)
