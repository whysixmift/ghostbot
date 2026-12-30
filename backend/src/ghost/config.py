"""Environment-backed configuration; no credentials or model paths are bundled."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def load_local_env() -> None:
    """Load project-local .env without overriding explicit shell environment."""
    load_dotenv(dotenv_path=Path.cwd() / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    voice_backend: str
    xiaozhi_ota_url: str
    xiaozhi_device_id: str | None
    websocket_host: str
    websocket_port: int
    websocket_path: str
    device_transport: str
    serial_port: str
    serial_baud: int
    llm_provider: str
    ollama_url: str
    llm_model: str
    groq_api_key: str | None
    groq_url: str
    whisper_model: str
    whisper_language: str | None
    cpu_threads: int
    wake_word_enabled: bool
    tts_provider: str
    espeak_executable: str
    allow_espeak_robotic: bool
    piper_executable: str
    piper_id_model: str | None
    piper_id_license: str | None
    piper_en_model: str | None
    piper_en_license: str | None
    allow_noncommercial_voice: bool
    vad_threshold: float

    @classmethod
    def from_env(cls) -> Settings:
        port = _int_env("GHOST_WS_PORT", 8765, minimum=1, maximum=65535)
        serial_baud = _int_env("GHOST_SERIAL_BAUD", 115200, minimum=9600, maximum=921600)
        cpu_threads = _int_env("GHOST_CPU_THREADS", 2, minimum=1, maximum=16)
        language = os.getenv("GHOST_STT_LANGUAGE", "auto").strip().lower()
        if language not in {"auto", "id", "en"}:
            raise ValueError("GHOST_STT_LANGUAGE must be auto, id, or en")
        provider = os.getenv("GHOST_TTS_PROVIDER", "disabled").strip().lower()
        if provider not in {"disabled", "espeak", "piper"}:
            raise ValueError("GHOST_TTS_PROVIDER must be disabled, espeak, or piper")
        transport = os.getenv("GHOST_DEVICE_TRANSPORT", "websocket").strip().lower()
        if transport not in {"serial", "websocket"}:
            raise ValueError("GHOST_DEVICE_TRANSPORT must be serial or websocket")
        llm_provider = os.getenv("GHOST_LLM_PROVIDER", "groq").strip().lower()
        if llm_provider not in {"ollama", "groq"}:
            raise ValueError("GHOST_LLM_PROVIDER must be ollama or groq")
        voice_backend = os.getenv("GHOST_VOICE_BACKEND", "xiaozhi").strip().lower()
        if voice_backend not in {"local", "xiaozhi"}:
            raise ValueError("GHOST_VOICE_BACKEND must be local or xiaozhi")
        vad_threshold = float(os.getenv("GHOST_VAD_THRESHOLD", "0.015"))
        if not 0.001 <= vad_threshold <= 1.0:
            raise ValueError("GHOST_VAD_THRESHOLD must be between 0.001 and 1")
        return cls(
            voice_backend=voice_backend,
            xiaozhi_ota_url=os.getenv(
                "GHOST_XIAOZHI_OTA_URL",
                "https://api.tenclass.net/xiaozhi/ota/",
            ),
            xiaozhi_device_id=os.getenv("GHOST_XIAOZHI_DEVICE_ID") or None,
            websocket_host=os.getenv("GHOST_WS_HOST", "0.0.0.0"),
            websocket_port=port,
            websocket_path=os.getenv("GHOST_WS_PATH", "/ghost/ws"),
            device_transport=transport,
            serial_port=os.getenv("GHOST_SERIAL_PORT", "/dev/ttyACM0"),
            serial_baud=serial_baud,
            llm_provider=llm_provider,
            ollama_url=os.getenv("GHOST_OLLAMA_URL", "http://127.0.0.1:11434"),
            llm_model=os.getenv(
                "GHOST_LLM_MODEL",
                "openai/gpt-oss-20b" if llm_provider == "groq" else "qwen3:1.7b",
            ),
            groq_api_key=os.getenv("GROQ_API_KEY") or None,
            groq_url=os.getenv("GHOST_GROQ_URL", "https://api.groq.com/openai/v1"),
            whisper_model=os.getenv("GHOST_WHISPER_MODEL", "tiny"),
            whisper_language=None if language == "auto" else language,
            cpu_threads=cpu_threads,
            wake_word_enabled=_bool_env("GHOST_WAKE_WORD_ENABLED", default=True),
            tts_provider=provider,
            espeak_executable=os.getenv("GHOST_ESPEAK", "espeak-ng"),
            allow_espeak_robotic=_bool_env("GHOST_ALLOW_ESPEAK_ROBOTIC"),
            piper_executable=os.getenv("GHOST_PIPER", "piper"),
            piper_id_model=os.getenv("GHOST_PIPER_ID_MODEL") or None,
            piper_id_license=os.getenv("GHOST_PIPER_ID_LICENSE") or None,
            piper_en_model=os.getenv("GHOST_PIPER_EN_MODEL") or None,
            piper_en_license=os.getenv("GHOST_PIPER_EN_LICENSE") or None,
            allow_noncommercial_voice=_bool_env("GHOST_ALLOW_NONCOMMERCIAL_VOICE"),
            vad_threshold=vad_threshold,
        )


def _int_env(name: str, default: int, *, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def _bool_env(name: str, *, default: bool = False) -> bool:
    value = os.getenv(name, "").strip().lower()
    if value not in {"", "0", "1", "false", "true", "no", "yes"}:
        raise ValueError(f"{name} must be a boolean value")
    if not value:
        return default
    return value in {"1", "true", "yes"}
