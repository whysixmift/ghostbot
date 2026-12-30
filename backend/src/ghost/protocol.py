"""Small, bounded JSON protocol shared with the ESP32-C3 firmware."""

from __future__ import annotations

import json
import math
import re
from typing import Any

MAX_MESSAGE_BYTES = 256
PROTOCOL_VERSION = 1

STATES = {
    "boot",
    "idle",
    "listening",
    "thinking",
    "speaking",
    "happy",
    "sad",
    "confused",
    "surprised",
    "sleeping",
    "dizzy",
    "interrupted",
    "disconnected",
}
MOODS = {"neutral", "happy", "curious", "sad", "frustrated", "excited", "tired"}
EXPRESSIONS = {
    "smile",
    "neutral",
    "sad",
    "dizzy",
    "surprised",
    "laughing",
    "crying",
    "angry",
    "sleeping",
    "confused",
}
MOTION_EVENTS = {"tilt", "shake", "sudden_movement", "stationary", "moved"}
DIRECTIONS = {"left", "right", "forward", "backward", "none"}
ORIENTATIONS = {"face_up", "face_down", "sideways", "unknown"}
_DEVICE_ID = re.compile(r"^[A-Za-z0-9._-]{1,32}$")


class ProtocolError(ValueError):
    """A message is malformed, unsupported, or too large."""


def decode_message(raw: str | bytes, *, incoming_from_device: bool) -> dict[str, Any]:
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ProtocolError("message is not UTF-8") from exc
    if len(raw.encode("utf-8")) > MAX_MESSAGE_BYTES:
        raise ProtocolError("message exceeds 256-byte protocol limit")
    try:
        message = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProtocolError("message is not valid JSON") from exc
    if not isinstance(message, dict) or not isinstance(message.get("type"), str):
        raise ProtocolError("message must be an object with a string type")
    _validate(message, incoming_from_device=incoming_from_device)
    return message


def encode_message(message: dict[str, Any]) -> str:
    _validate(message, incoming_from_device=False)
    try:
        raw = json.dumps(message, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ProtocolError("message cannot be encoded as JSON") from exc
    if len(raw.encode("utf-8")) > MAX_MESSAGE_BYTES:
        raise ProtocolError("message exceeds 256-byte protocol limit")
    return raw


def _validate(message: dict[str, Any], *, incoming_from_device: bool) -> None:
    kind = message["type"]
    allowed = (
        {"hello", "hello_ack", "ping", "pong", "motion"}
        if incoming_from_device
        else {"hello", "hello_ack", "ping", "pong", "state", "expression", "speech_start", "speech_frame", "speech_stop"}
    )
    if kind not in allowed:
        raise ProtocolError(f"unsupported message type: {kind}")

    if kind == "hello":
        version = message.get("version")
        if isinstance(version, bool) or not isinstance(version, int) or version != PROTOCOL_VERSION:
            raise ProtocolError("unsupported protocol version")
        device_id = message.get("device_id")
        if not isinstance(device_id, str) or not _DEVICE_ID.fullmatch(device_id):
            raise ProtocolError("invalid device_id")
        if "state" in message:
            _validate_enum(message["state"], STATES, "device state")
    elif kind in {"ping", "pong"}:
        _validate_sequence(message.get("seq"))
    elif kind == "motion":
        _validate_enum(message.get("event"), MOTION_EVENTS, "motion event")
        _validate_enum(message.get("direction"), DIRECTIONS, "motion direction")
        _validate_enum(message.get("orientation"), ORIENTATIONS, "device orientation")
        _validate_number(message.get("roll"), "roll", -180.0, 180.0)
        _validate_number(message.get("pitch"), "pitch", -180.0, 180.0)
    elif kind == "hello_ack":
        version = message.get("version")
        if isinstance(version, bool) or not isinstance(version, int) or version != PROTOCOL_VERSION:
            raise ProtocolError("unsupported protocol version")
    elif kind == "state":
        _validate_enum(message.get("state"), STATES, "state")
        _validate_enum(message.get("mood"), MOODS, "mood")
    elif kind == "expression":
        _validate_enum(message.get("expression"), EXPRESSIONS, "expression")
    elif kind == "speech_start":
        _validate_enum(message.get("mood"), MOODS, "mood")
    elif kind == "speech_frame":
        _validate_number(message.get("amplitude"), "amplitude", 0.0, 1.0)
        if "mood" in message:
            _validate_enum(message["mood"], MOODS, "mood")
    elif kind == "speech_stop":
        _validate_enum(message.get("reason"), {"complete", "interrupted"}, "speech stop reason")


def _validate_enum(value: Any, choices: set[str], field: str) -> None:
    if not isinstance(value, str) or value not in choices:
        raise ProtocolError(f"invalid {field}")


def _validate_sequence(value: Any) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 0xFFFFFFFF:
        raise ProtocolError("seq must be an unsigned 32-bit integer")


def _validate_number(value: Any, field: str, minimum: float, maximum: float) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProtocolError(f"{field} must be a number")
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise ProtocolError(f"{field} is outside its allowed range")
