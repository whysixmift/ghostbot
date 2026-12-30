"""XiaoZhi cloud audio client; the laptop owns audio and the ESP32 owns the face."""

from __future__ import annotations

import asyncio
import json
import os
import queue
import re
import threading
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Protocol

SAMPLE_RATE = 16000
FRAME_SAMPLES = 960
FRAME_MS = 60
MAX_AUDIO_QUEUE = 128

_MOOD_MAP = {
    "happy": ("happy", "laughing"),
    "excited": ("excited", "surprised"),
    "sad": ("sad", "sad"),
    "angry": ("frustrated", "angry"),
    "curious": ("curious", "confused"),
    "tired": ("tired", "sleeping"),
    "neutral": ("neutral", "smile"),
}


class XiaozhiDevices(Protocol):
    async def set_state(self, state: str, mood: str) -> int: ...

    async def set_expression(self, expression: str) -> int: ...

    async def speech_start(self, mood: str) -> int: ...

    async def speech_frame(self, amplitude: float, mood: str) -> int: ...

    async def speech_stop(self, reason: str) -> int: ...


class XiaozhiVoiceClient:
    def __init__(
        self,
        *,
        devices: XiaozhiDevices,
        player: Any,
        ota_url: str = "https://api.tenclass.net/xiaozhi/ota/",
        device_id: str | None = None,
        client_id_path: Path | None = None,
    ):
        self.devices = devices
        self.player = player
        self.ota_url = ota_url.rstrip("/") + "/"
        self.device_id = device_id or _host_mac()
        if not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", self.device_id):
            raise ValueError("XiaoZhi device ID must be a colon-separated MAC address")
        if not self.ota_url.startswith("https://"):
            raise ValueError("XiaoZhi OTA URL must use HTTPS")
        self.client_id_path = client_id_path or (
            Path.home() / ".config" / "ghost" / "xiaozhi-client-id"
        )
        self.client_id = _load_client_id(self.client_id_path)
        self._websocket_url: str | None = None
        self._token: str | None = None

    async def provision(self) -> None:
        """Fetch XiaoZhi connection details and wait for first-time account binding."""
        response = await asyncio.to_thread(self._query_ota)
        activation = response.get("activation")
        if isinstance(activation, dict):
            code = activation.get("code")
            display_code = (
                code
                if isinstance(code, str) and re.fullmatch(r"\d{6}", code)
                else "(invalid activation code)"
            )
            print(
                "XiaoZhi device activation required: open https://xiaozhi.me, "
                f"add a device, and enter code {display_code}."
            )
            while True:
                status = await asyncio.to_thread(self._activate)
                if status == 200:
                    response = await asyncio.to_thread(self._query_ota)
                    activation = response.get("activation")
                    if not isinstance(activation, dict):
                        break
                elif status == 202:
                    await asyncio.sleep(3)
                else:
                    raise RuntimeError(f"XiaoZhi activation returned HTTP {status}")

        websocket = response.get("websocket")
        if not isinstance(websocket, dict):
            raise RuntimeError("XiaoZhi OTA response did not include WebSocket settings")
        url = websocket.get("url")
        token = websocket.get("token")
        if not isinstance(url, str) or not url.startswith("wss://"):
            raise RuntimeError("XiaoZhi OTA response must provide a secure WebSocket URL")
        if not isinstance(token, str) or not token.strip():
            raise RuntimeError("XiaoZhi OTA response did not include a WebSocket token")
        self._websocket_url = url
        self._token = token

    async def handle_utterance(self, audio: Any) -> None:
        if self._websocket_url is None or self._token is None:
            raise RuntimeError("XiaoZhi client has not completed activation")
        packets = await asyncio.to_thread(_encode_opus, audio)
        if not packets:
            raise RuntimeError("no microphone audio was captured")

        import websockets

        headers = {
            "Authorization": f"Bearer {self._token}",
            "Protocol-Version": "1",
            "Device-Id": self.device_id,
            "Client-Id": self.client_id,
            "User-Agent": "GHOST.exe/0.1.0",
        }
        try:
            async with websockets.connect(
                self._websocket_url,
                additional_headers=headers,
                open_timeout=15,
                close_timeout=3,
                max_size=1_048_576,
                ping_interval=20,
            ) as websocket:
                await websocket.send(
                    json.dumps(
                        {
                            "type": "hello",
                            "version": 1,
                            "transport": "websocket",
                            "features": {"mcp": False, "aec": False},
                            "audio_params": {
                                "format": "opus",
                                "sample_rate": SAMPLE_RATE,
                                "channels": 1,
                                "frame_duration": FRAME_MS,
                            },
                        },
                        separators=(",", ":"),
                    )
                )
                server_hello = await asyncio.wait_for(websocket.recv(), timeout=10)
                session_id, output_rate = _parse_server_hello(server_hello)
                await self.devices.set_state("listening", "curious")
                await websocket.send(
                    _json_message("listen", "start", session_id, mode="manual")
                )
                for packet in packets:
                    await websocket.send(packet)
                await websocket.send(_json_message("listen", "stop", session_id))
                await self.devices.set_state("thinking", "curious")
                await self._receive_reply(websocket, session_id, output_rate)
        except (OSError, TimeoutError, websockets.WebSocketException) as exc:
            raise RuntimeError(f"XiaoZhi voice session failed: {exc}") from exc

    async def _receive_reply(self, websocket, session_id: str, sample_rate: int) -> None:
        import opuslib

        decoder = opuslib.Decoder(sample_rate, 1)
        frame_samples = sample_rate * FRAME_MS // 1000
        mood = "neutral"
        expression = "smile"
        pcm_queue: queue.Queue[bytes | None] | None = None
        level_queue: queue.Queue[float | None] | None = None
        player_stop: threading.Event | None = None
        player_task: asyncio.Task | None = None
        level_task: asyncio.Task | None = None
        speech_started = False

        def enqueue_level(amplitude: float | None) -> None:
            if level_queue is None:
                return
            while True:
                try:
                    level_queue.put_nowait(amplitude)
                    return
                except queue.Full:
                    try:
                        level_queue.get_nowait()
                    except queue.Empty:
                        pass

        async def send_levels() -> None:
            while level_queue is not None:
                amplitude = await asyncio.to_thread(level_queue.get)
                if amplitude is None:
                    return
                await self.devices.speech_frame(amplitude, mood)

        async def start_speech() -> None:
            nonlocal pcm_queue, level_queue, player_stop, player_task, level_task, speech_started
            if speech_started:
                return
            speech_started = True
            await self.devices.set_state("speaking", mood)
            await self.devices.set_expression(expression)
            await self.devices.speech_start(mood)
            pcm_queue = queue.Queue(maxsize=MAX_AUDIO_QUEUE)
            level_queue = queue.Queue(maxsize=16)
            player_stop = threading.Event()
            level_task = asyncio.create_task(send_levels())

        async def finish_speech(reason: str) -> None:
            nonlocal pcm_queue, level_queue, player_stop, player_task, level_task, speech_started
            if pcm_queue is not None and player_task is not None:
                if reason == "interrupted" and player_stop is not None:
                    player_stop.set()
                elif player_task.done():
                    await player_task
                else:
                    await asyncio.to_thread(pcm_queue.put, None)
                await player_task
            if level_queue is not None and level_task is not None:
                if level_task.done():
                    await level_task
                else:
                    await asyncio.to_thread(level_queue.put, None)
                await level_task
            if speech_started:
                await self.devices.speech_stop(reason)
            pcm_queue = None
            level_queue = None
            player_stop = None
            player_task = None
            level_task = None
            speech_started = False

        try:
            while True:
                incoming = await asyncio.wait_for(websocket.recv(), timeout=60)
                if isinstance(incoming, bytes):
                    if not speech_started:
                        await start_speech()
                    try:
                        pcm = decoder.decode(incoming, frame_samples, False)
                    except opuslib.OpusError as exc:
                        raise RuntimeError("XiaoZhi sent an invalid Opus audio packet") from exc
                    if pcm_queue is None:
                        raise RuntimeError("XiaoZhi audio arrived without an output queue")
                    try:
                        pcm_queue.put_nowait(pcm)
                    except queue.Full as exc:
                        raise RuntimeError("XiaoZhi audio stream exceeded the playback buffer") from exc
                    if player_task is None:
                        player_task = asyncio.create_task(
                            asyncio.to_thread(
                                self.player.play_stream,
                                pcm_queue,
                                sample_rate,
                                enqueue_level,
                                player_stop,
                            )
                        )
                    continue

                event = _parse_json_message(incoming)
                kind = event.get("type")
                if kind == "stt" and isinstance(event.get("text"), str):
                    print(f"You: {event['text'][:1000]}")
                elif kind == "llm":
                    text = event.get("text")
                    if isinstance(text, str) and text.strip():
                        print(f"Ghost: {text[:1000]}")
                    new_mood, new_expression = _map_emotion(event.get("emotion"))
                    mood, expression = new_mood, new_expression
                    if speech_started:
                        await self.devices.set_state("speaking", mood)
                        await self.devices.set_expression(expression)
                elif kind == "tts":
                    state = event.get("state")
                    if state == "start":
                        await start_speech()
                    elif state == "stop":
                        await finish_speech("complete")
                        await self.devices.set_state("idle", mood)
                        return
                elif kind == "abort":
                    if player_stop is not None:
                        player_stop.set()
                    await finish_speech("interrupted")
                    await self.devices.set_state("idle", mood)
                    return
        finally:
            if player_stop is not None:
                player_stop.set()
            if pcm_queue is not None and player_task is not None:
                try:
                    pcm_queue.put_nowait(None)
                except queue.Full:
                    pass
                await asyncio.gather(player_task, return_exceptions=True)
            if level_queue is not None and level_task is not None:
                try:
                    level_queue.put_nowait(None)
                except queue.Full:
                    pass
                await asyncio.gather(level_task, return_exceptions=True)
            if speech_started:
                await self.devices.speech_stop("interrupted")

    def _query_ota(self) -> dict[str, Any]:
        body = {
            "version": 2,
            "language": "en-US",
            "mac_address": self.device_id,
            "uuid": self.client_id,
            "chip_model_name": "linux",
            "chip_info": {"model": 0, "cores": os.cpu_count() or 1, "revision": 0, "features": 0},
            "application": {
                "name": "ghost-exe",
                "version": "0.1.0",
                "compile_time": "2026-12-30T00:00:00Z",
                "idf_version": "linux",
            },
            "display": {"monochrome": True, "width": 128, "height": 64},
            "board": {
                "type": "ghost-linux",
                "name": "GHOST.exe laptop audio client",
                "manufacturer": "GHOST.exe",
                "mac": self.device_id,
            },
            "protocol": {"features": {"mcp": False, "aec": False}},
        }
        status, response = self._post_json(self.ota_url, body)
        if status != 200:
            raise RuntimeError(f"XiaoZhi OTA query returned HTTP {status}")
        return response

    def _activate(self) -> int:
        return self._post_json(self.ota_url + "activate", {})[0]

    def _post_json(self, url: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        request = urllib.request.Request(
            url,
            data=json.dumps(body, separators=(",", ":")).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Device-Id": self.device_id,
                "Client-Id": self.client_id,
                "User-Agent": "GHOST.exe/0.1.0",
                "Accept-Language": "en-US",
                "Activation-Version": "1",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                status = response.status
                data = response.read(65537)
        except urllib.error.HTTPError as exc:
            if exc.code == 202:
                return 202, {}
            raise RuntimeError(f"XiaoZhi OTA request returned HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"cannot reach XiaoZhi OTA service: {exc.reason}") from exc
        try:
            parsed = json.loads(data)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise RuntimeError("XiaoZhi OTA service returned invalid JSON") from exc
        if not isinstance(parsed, dict):
            raise RuntimeError("XiaoZhi OTA service response must be a JSON object")
        return status, parsed


def _encode_opus(audio: Any) -> list[bytes]:
    try:
        import numpy as np
        import opuslib
    except (ImportError, OSError) as exc:
        raise RuntimeError(
            "XiaoZhi voice needs opuslib and the system libopus library; "
            "install the project's speech extra and libopus runtime"
        ) from exc

    samples = np.asarray(audio, dtype=np.float32).reshape(-1)
    if samples.size == 0:
        return []
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
    encoder = opuslib.Encoder(SAMPLE_RATE, 1, opuslib.APPLICATION_VOIP)
    frame_bytes = FRAME_SAMPLES * 2
    packets = []
    for offset in range(0, len(pcm), frame_bytes):
        frame = pcm[offset : offset + frame_bytes]
        if len(frame) < frame_bytes:
            frame += bytes(frame_bytes - len(frame))
        packets.append(encoder.encode(frame, FRAME_SAMPLES))
    return packets


def _parse_server_hello(message: Any) -> tuple[str, int]:
    parsed = _parse_json_message(message)
    if parsed.get("type") != "hello" or parsed.get("transport") != "websocket":
        raise RuntimeError("XiaoZhi server did not complete the WebSocket hello handshake")
    session_id = parsed.get("session_id", "")
    if not isinstance(session_id, str):
        raise RuntimeError("XiaoZhi server returned an invalid session ID")
    audio_params = parsed.get("audio_params", {})
    sample_rate = audio_params.get("sample_rate", 24000) if isinstance(audio_params, dict) else 24000
    if sample_rate not in {8000, 12000, 16000, 24000, 48000}:
        raise RuntimeError(f"XiaoZhi server selected unsupported Opus rate: {sample_rate}")
    return session_id, sample_rate


def _parse_json_message(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str):
        raise RuntimeError("XiaoZhi expected a WebSocket JSON text message")
    try:
        message = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("XiaoZhi server sent invalid JSON") from exc
    if not isinstance(message, dict) or not isinstance(message.get("type"), str):
        raise RuntimeError("XiaoZhi server message is missing a type")
    return message


def _json_message(kind: str, state: str, session_id: str, **fields: Any) -> str:
    message: dict[str, Any] = {"type": kind, "state": state}
    if session_id:
        message["session_id"] = session_id
    message.update(fields)
    return json.dumps(message, separators=(",", ":"))


def _map_emotion(value: Any) -> tuple[str, str]:
    if not isinstance(value, str):
        return "neutral", "smile"
    return _MOOD_MAP.get(value.lower(), ("neutral", "smile"))


def _host_mac() -> str:
    return ":".join(f"{(uuid.getnode() >> shift) & 0xFF:02x}" for shift in range(40, -1, -8))


def _load_client_id(path: Path) -> str:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.exists():
        try:
            client_id = str(uuid.UUID(path.read_text(encoding="ascii").strip()))
        except (ValueError, OSError) as exc:
            raise RuntimeError(f"invalid XiaoZhi client ID file: {path}") from exc
        path.chmod(0o600)
        return client_id

    client_id = str(uuid.uuid4())
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="ascii") as output:
        output.write(client_id + "\n")
    return client_id
