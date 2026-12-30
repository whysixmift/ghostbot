"""Replaceable local TTS providers and the shared PCM audio format."""

from __future__ import annotations

import asyncio
import io
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class AudioClip:
    sample_rate: int
    channels: int
    sample_width: int
    pcm: bytes


class TTSProvider(Protocol):
    async def synthesize(self, text: str, language: str) -> AudioClip: ...


class EspeakNGTTS:
    def __init__(self, executable: str = "espeak-ng", *, accepted_robotic_voice: bool = False):
        if not accepted_robotic_voice:
            raise ValueError(
                "eSpeak NG is deliberately robotic; set GHOST_ALLOW_ESPEAK_ROBOTIC=1 "
                "to explicitly accept it as a local fallback"
            )
        self.executable = executable

    async def synthesize(self, text: str, language: str) -> AudioClip:
        voice = {"id": "id", "en": "en-us"}.get(language)
        if voice is None:
            raise ValueError(f"eSpeak NG has no configured voice mapping for language {language!r}")
        process = await asyncio.create_subprocess_exec(
            self.executable,
            "--stdout",
            "-v",
            voice,
            "-s",
            "150",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate(text.encode("utf-8"))
        if process.returncode != 0:
            detail = stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"eSpeak NG failed with exit code {process.returncode}: {detail}")
        return _decode_wav(stdout)


@dataclass(frozen=True)
class PiperVoice:
    model: Path
    license_id: str


class PiperTTS:
    def __init__(
        self,
        voices: dict[str, PiperVoice],
        *,
        executable: str = "piper",
        allow_noncommercial: bool = False,
    ):
        if not voices:
            raise ValueError("configure at least one separately licensed Piper voice")
        for language, voice in voices.items():
            if language not in {"id", "en"}:
                raise ValueError(f"unsupported Piper voice language: {language}")
            if not voice.model.is_file():
                raise FileNotFoundError(f"Piper model does not exist: {voice.model}")
            if not voice.license_id.strip():
                raise ValueError(f"license identifier is required for Piper voice {voice.model}")
            license_text = voice.license_id.lower().replace("_", "-").replace(" ", "-")
            if ("-nc" in license_text or "non-commercial" in license_text) and not allow_noncommercial:
                raise ValueError(
                    f"Piper voice {voice.model} declares a non-commercial license; "
                    "set GHOST_ALLOW_NONCOMMERCIAL_VOICE=1 only if its terms fit your use"
                )
        self.voices = voices
        self.executable = executable

    async def synthesize(self, text: str, language: str) -> AudioClip:
        voice = self.voices.get(language)
        if voice is None:
            raise RuntimeError(f"no explicitly licensed Piper voice configured for {language!r}")
        return await asyncio.to_thread(self._synthesize, text, voice)

    def _synthesize(self, text: str, voice: PiperVoice) -> AudioClip:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="ghost-piper-") as directory:
            output_path = Path(directory) / "speech.wav"
            try:
                process = subprocess.run(
                    [
                        self.executable,
                        "--model",
                        str(voice.model),
                        "--output_file",
                        str(output_path),
                    ],
                    input=text.encode("utf-8"),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    check=False,
                    timeout=90,
                )
            except FileNotFoundError as exc:
                raise RuntimeError(f"Piper executable not found: {self.executable}") from exc
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("Piper did not finish synthesis within 90 seconds") from exc
            if process.returncode != 0:
                detail = process.stderr.decode("utf-8", errors="replace").strip()
                raise RuntimeError(f"Piper failed with exit code {process.returncode}: {detail}")
            if not output_path.is_file():
                raise RuntimeError("Piper exited successfully but did not create its WAV output")
            return _decode_wav(output_path.read_bytes())


def _decode_wav(data: bytes) -> AudioClip:
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            if wav.getcomptype() != "NONE" or wav.getsampwidth() != 2 or wav.getnchannels() != 1:
                raise RuntimeError("TTS WAV must be uncompressed, mono, signed 16-bit PCM")
            pcm = wav.readframes(wav.getnframes())
            sample_rate = wav.getframerate()
    except (wave.Error, EOFError) as exc:
        raise RuntimeError("TTS provider did not return a valid WAV file") from exc
    if sample_rate < 8000 or sample_rate > 48000 or not pcm:
        raise RuntimeError("TTS provider returned unsupported or empty audio")
    return AudioClip(sample_rate=sample_rate, channels=1, sample_width=2, pcm=pcm)
