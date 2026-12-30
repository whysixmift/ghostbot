"""Microphone capture, playback, amplitude sampling, and speech interruption."""

from __future__ import annotations

import math
import queue
import select
import struct
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from ghost.tts import AudioClip


class Microphone:
    def __init__(self, *, sample_rate: int = 16000, vad_threshold: float = 0.015):
        self.sample_rate = sample_rate
        self.vad_threshold = vad_threshold

    def record_push_to_talk(self, *, max_seconds: float = 20.0):
        try:
            import numpy as np
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError(
                "microphone support is not installed; run `python -m pip install -e '.[speech]'`"
            ) from exc

        chunks = []
        stop_at = time.monotonic() + max_seconds
        print(f"Push-to-talk recording (up to {max_seconds:.0f}s); press Enter to stop.")

        def capture(indata, _frames, _timing, _status):
            chunks.append(indata.copy())

        with sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=512,
            callback=capture,
        ):
            while time.monotonic() < stop_at:
                ready, _, _ = select.select([sys.stdin], [], [], 0.05)
                if ready:
                    sys.stdin.readline()
                    break

        if not chunks:
            raise RuntimeError("microphone captured no audio")
        return np.concatenate(chunks, axis=0).reshape(-1)

    def capture_utterance(
        self,
        stop_event: threading.Event,
        *,
        max_seconds: float = 15.0,
        silence_seconds: float = 0.45,
    ) -> Any | None:
        """Capture one VAD-bounded utterance for local wake-word transcription."""
        try:
            import numpy as np
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError(
                "wake-word listening needs numpy and sounddevice; "
                "run `python -m pip install -e '.[speech]'`"
            ) from exc

        blocks: queue.Queue[Any] = queue.Queue(maxsize=32)

        def capture(indata, _frames, _timing, _status):
            try:
                blocks.put_nowait(indata.copy())
            except queue.Full:
                try:
                    blocks.get_nowait()
                except queue.Empty:
                    pass
                blocks.put_nowait(indata.copy())

        pre_roll: deque[Any] = deque(maxlen=6)
        utterance: list[Any] = []
        started_at: float | None = None
        last_voice_at: float | None = None
        noise_floor = 0.0
        voice_candidate_blocks = 0
        try:
            with sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                blocksize=512,
                callback=capture,
            ):
                while not stop_event.is_set():
                    try:
                        block = blocks.get(timeout=0.1)
                    except queue.Empty:
                        if (
                            started_at is not None
                            and last_voice_at is not None
                            and time.monotonic() - last_voice_at >= silence_seconds
                        ):
                            break
                        continue

                    now = time.monotonic()
                    rms = float(np.sqrt(np.mean(np.square(block))))
                    if started_at is None:
                        pre_roll.append(block)
                        start_threshold, _ = _adaptive_voice_thresholds(
                            noise_floor,
                            self.vad_threshold,
                        )
                        if rms >= start_threshold:
                            voice_candidate_blocks += 1
                            if voice_candidate_blocks >= 2:
                                utterance.extend(pre_roll)
                                started_at = now
                                last_voice_at = now
                        else:
                            voice_candidate_blocks = 0
                            noise_floor = (
                                rms
                                if noise_floor == 0.0
                                else noise_floor * 0.95 + rms * 0.05
                            )
                        continue

                    utterance.append(block)
                    _, end_threshold = _adaptive_voice_thresholds(
                        noise_floor,
                        self.vad_threshold,
                    )
                    if rms >= end_threshold:
                        last_voice_at = now
                    if now - started_at >= max_seconds:
                        break
        except sd.PortAudioError as exc:
            raise RuntimeError(f"microphone is unavailable for wake-word listening: {exc}") from exc

        if stop_event.is_set() or not utterance:
            return None
        return np.concatenate(utterance, axis=0).reshape(-1)

    def monitor_for_speech(
        self,
        playback_finished: threading.Event,
        interrupted: threading.Event,
        playback_started: threading.Event,
        *,
        consecutive_blocks: int = 4,
        echo_calibration_seconds: float = 0.35,
    ) -> None:
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError(
                "speech interruption needs sounddevice; run `python -m pip install -e '.[speech]'`"
            ) from exc

        loud_blocks = 0
        echo_samples: list[float] = []
        calibration_started_at: float | None = None
        interrupt_threshold: float | None = None

        def detect(indata, _frames, _timing, _status):
            nonlocal loud_blocks, calibration_started_at, interrupt_threshold
            if not playback_started.is_set():
                return

            now = time.monotonic()
            rms = math.sqrt(sum(float(sample) ** 2 for sample in indata.flat) / indata.size)
            if calibration_started_at is None:
                calibration_started_at = now
            if now - calibration_started_at < echo_calibration_seconds:
                echo_samples.append(rms)
                return
            if interrupt_threshold is None:
                interrupt_threshold = _echo_aware_threshold(
                    echo_samples,
                    self.vad_threshold,
                )

            if rms >= interrupt_threshold:
                loud_blocks += 1
                if loud_blocks >= consecutive_blocks:
                    interrupted.set()
            else:
                loud_blocks = 0

        with sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=512,
            callback=detect,
        ):
            while not playback_finished.is_set() and not interrupted.is_set():
                playback_finished.wait(0.02)


class AudioPlayer:
    def __init__(self, *, blocksize: int = 512):
        self.blocksize = blocksize

    def play(
        self,
        clip: AudioClip,
        on_amplitude: Callable[[float], None],
        interrupted: threading.Event,
        playback_started: threading.Event,
    ) -> bool:
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError(
                "speaker playback needs sounddevice; run `python -m pip install -e '.[speech]'`"
            ) from exc
        if clip.channels != 1 or clip.sample_width != 2 or len(clip.pcm) % 2:
            raise ValueError("playback requires mono 16-bit PCM")

        offset = 0
        finished = threading.Event()
        bytes_per_frame = clip.channels * clip.sample_width

        def playback(outdata, frames, _timing, _status):
            nonlocal offset
            expected = frames * bytes_per_frame
            if interrupted.is_set():
                outdata[:] = bytes(len(outdata))
                finished.set()
                raise sd.CallbackStop
            chunk = clip.pcm[offset : offset + expected]
            offset += len(chunk)
            outdata[: len(chunk)] = chunk
            if len(chunk) < len(outdata):
                outdata[len(chunk) :] = bytes(len(outdata) - len(chunk))
            if chunk:
                on_amplitude(pcm16_rms(chunk))
            if offset >= len(clip.pcm):
                finished.set()
                raise sd.CallbackStop

        with sd.RawOutputStream(
            samplerate=clip.sample_rate,
            channels=clip.channels,
            dtype="int16",
            blocksize=self.blocksize,
            callback=playback,
        ):
            playback_started.set()
            while not finished.wait(0.05):
                if interrupted.is_set():
                    break
        return interrupted.is_set()

    def play_stream(
        self,
        pcm_queue: queue.Queue[bytes | None],
        sample_rate: int,
        on_amplitude: Callable[[float], None],
        stop_event: threading.Event,
    ) -> None:
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError(
                "speaker playback needs sounddevice; run `python -m pip install -e '.[speech]'`"
            ) from exc

        pending = bytearray()
        stream_ended = False
        finished = threading.Event()

        def playback(outdata, frames, _timing, _status):
            nonlocal stream_ended
            expected = frames * 2
            if stop_event.is_set():
                outdata[:] = bytes(len(outdata))
                finished.set()
                raise sd.CallbackStop

            while len(pending) < expected and not stream_ended:
                try:
                    chunk = pcm_queue.get_nowait()
                except queue.Empty:
                    break
                if chunk is None:
                    stream_ended = True
                else:
                    pending.extend(chunk)

            chunk = pending[:expected]
            del pending[: len(chunk)]
            outdata[: len(chunk)] = chunk
            if len(chunk) < len(outdata):
                outdata[len(chunk) :] = bytes(len(outdata) - len(chunk))
            if chunk:
                on_amplitude(pcm16_rms(bytes(chunk)))
            if stream_ended and not pending:
                finished.set()
                raise sd.CallbackStop

        with sd.RawOutputStream(
            samplerate=sample_rate,
            channels=1,
            dtype="int16",
            blocksize=self.blocksize,
            callback=playback,
        ):
            while not finished.wait(0.05):
                if stop_event.is_set():
                    break


def pcm16_rms(pcm: bytes) -> float:
    if len(pcm) % 2:
        raise ValueError("16-bit PCM byte count must be even")
    if not pcm:
        return 0.0
    square_sum = sum(sample[0] * sample[0] for sample in struct.iter_unpack("<h", pcm))
    return min(1.0, math.sqrt(square_sum / (len(pcm) // 2)) / 32768.0)


def _echo_aware_threshold(echo_samples: list[float], vad_threshold: float) -> float:
    if not echo_samples:
        return vad_threshold
    median_echo = sorted(echo_samples)[len(echo_samples) // 2]
    return max(vad_threshold, median_echo * 2.0)


def _adaptive_voice_thresholds(noise_floor: float, base_threshold: float) -> tuple[float, float]:
    start_threshold = max(base_threshold, noise_floor * 2.5, noise_floor + 0.008)
    end_threshold = max(base_threshold * 0.65, noise_floor * 1.8, noise_floor + 0.004)
    return start_threshold, end_threshold
