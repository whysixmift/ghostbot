"""USB CDC serial device transport using the same bounded JSON messages."""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any

import serial

from ghost.protocol import (
    MAX_MESSAGE_BYTES,
    PROTOCOL_VERSION,
    ProtocolError,
    decode_message,
    encode_message,
)

LOGGER = logging.getLogger(__name__)
DEVICE_ID = "ghost-c3"


class SerialDeviceLink:
    def __init__(self, port: str = "/dev/ttyACM0", baud: int = 115200):
        self.port = port
        self.baud = baud
        self.connections: dict[str, object] = {}
        self.motion_events: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue(maxsize=32)
        self._states: dict[str, tuple[str, str]] = {}
        self._serial: serial.Serial | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._reader: asyncio.Task[None] | None = None
        self._handshake: asyncio.Task[None] | None = None
        self._write_lock = asyncio.Lock()
        self._connected = asyncio.Event()
        self._stopping = threading.Event()

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        try:
            self._serial = await asyncio.to_thread(
                serial.Serial,
                self.port,
                self.baud,
                timeout=0.2,
                write_timeout=1,
            )
        except serial.SerialException as exc:
            raise RuntimeError(f"cannot open ESP32 serial port {self.port}: {exc}") from exc
        self._reader = asyncio.create_task(asyncio.to_thread(self._read_loop))
        self._handshake = asyncio.create_task(self._handshake_loop())
        try:
            await asyncio.wait_for(self._connected.wait(), timeout=12)
        except TimeoutError as exc:
            await self.close()
            raise RuntimeError(
                f"no GHOST.exe hello received from {self.port}; check the cable and firmware"
            ) from exc
        await self.set_state("idle", "neutral")
        LOGGER.info("GHOST.exe connected over USB serial %s at %d baud", self.port, self.baud)

    async def close(self) -> None:
        self._stopping.set()
        if self._handshake is not None:
            self._handshake.cancel()
            await asyncio.gather(self._handshake, return_exceptions=True)
            self._handshake = None
        if self._serial is not None:
            await asyncio.to_thread(self._serial.close)
            self._serial = None
        if self._reader is not None:
            await asyncio.gather(self._reader, return_exceptions=True)
            self._reader = None
        self.connections.clear()
        self._connected.clear()

    async def set_state(self, state: str, mood: str) -> int:
        self._states[DEVICE_ID] = (state, mood)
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
        if self._serial is None or not self._connected.is_set():
            return 0
        raw = encode_message(message).encode("utf-8") + b"\n"
        if len(raw) > MAX_MESSAGE_BYTES + 1:
            raise ProtocolError("serial message exceeds protocol line limit")
        async with self._write_lock:
            await asyncio.to_thread(self._write, raw)
        return 1

    def _write(self, raw: bytes) -> None:
        if self._serial is None or not self._serial.is_open:
            raise RuntimeError(f"ESP32 serial port {self.port} closed during write")
        self._serial.write(raw)
        self._serial.flush()
        LOGGER.debug("USB serial sent %d bytes", len(raw))

    async def _handshake_loop(self) -> None:
        hello = encode_message(
            {
                "type": "hello",
                "version": PROTOCOL_VERSION,
                "device_id": DEVICE_ID,
                "state": "idle",
            }
        ).encode("utf-8") + b"\n"
        while not self._connected.is_set() and not self._stopping.is_set():
            async with self._write_lock:
                await asyncio.to_thread(self._write, hello)
            try:
                await asyncio.wait_for(self._connected.wait(), timeout=1.0)
            except TimeoutError:
                continue

    def _read_loop(self) -> None:
        while not self._stopping.is_set() and self._serial is not None:
            try:
                raw = self._serial.readline(MAX_MESSAGE_BYTES + 2)
            except (serial.SerialException, OSError) as exc:
                LOGGER.error("ESP32 serial read failed: %s", exc)
                return
            if not raw:
                continue
            LOGGER.debug("USB serial received %r", raw)
            if len(raw) > MAX_MESSAGE_BYTES + 1 or not raw.endswith(b"\n"):
                LOGGER.warning("ignoring oversized or unterminated ESP32 serial line")
                continue
            line = raw.rstrip(b"\r\n")
            if not line.startswith(b"{"):
                continue
            LOGGER.debug("USB serial JSON received: %s", line.decode("utf-8", errors="replace"))
            try:
                message = decode_message(line, incoming_from_device=True)
            except ProtocolError as exc:
                LOGGER.warning("ignoring invalid ESP32 serial JSON: %s", exc)
                continue
            if self._loop is None:
                return
            if message["type"] == "hello_ack":
                self._loop.call_soon_threadsafe(self._mark_connected)
            elif message["type"] == "motion":
                self._loop.call_soon_threadsafe(self._queue_motion, message)
            elif message["type"] == "ping":
                self._loop.call_soon_threadsafe(self._schedule_pong, message["seq"])

    def _mark_connected(self) -> None:
        if self._connected.is_set():
            return
        self.connections[DEVICE_ID] = self._serial or object()
        self._connected.set()

    def _queue_motion(self, message: dict[str, Any]) -> None:
        try:
            self.motion_events.put_nowait((DEVICE_ID, message))
        except asyncio.QueueFull:
            LOGGER.warning("dropping motion event: event queue full")

    def _schedule_pong(self, sequence: int) -> None:
        asyncio.create_task(self.broadcast({"type": "pong", "seq": sequence}))
