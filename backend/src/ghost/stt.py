"""Lazy-loaded CPU-only faster-whisper speech recognition."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class Transcription:
    text: str
    language: str | None


class STTProvider(Protocol):
    async def transcribe(self, audio: Any) -> Transcription: ...


class FasterWhisperSTT:
    def __init__(self, model_size: str = "tiny", *, language: str | None = None, cpu_threads: int = 2):
        self.model_size = model_size
        self.language = language
        self.cpu_threads = cpu_threads
        self._model: Any = None

    async def transcribe(self, audio: Any) -> Transcription:
        return await asyncio.to_thread(self._transcribe, audio)

    def _transcribe(self, audio: Any) -> Transcription:
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise RuntimeError(
                    "faster-whisper is not installed; install the speech extra with "
                    "`python -m pip install -e '.[speech]'`"
                ) from exc
            self._model = WhisperModel(
                self.model_size,
                device="cpu",
                compute_type="int8",
                cpu_threads=self.cpu_threads,
                num_workers=1,
            )
        segments, info = self._model.transcribe(
            audio,
            language=self.language,
            beam_size=2,
            initial_prompt="The user speaks Indonesian or English and may code-switch. The name is Ghost.",
            vad_filter=False,
            condition_on_previous_text=False,
        )
        text = " ".join(segment.text.strip() for segment in segments if segment.text.strip()).strip()
        return Transcription(text=text, language=info.language)
