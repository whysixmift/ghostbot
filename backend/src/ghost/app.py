"""Interactive voice application wiring local audio and replaceable providers."""

from __future__ import annotations

import asyncio
import logging
import os
import queue
import re
import threading
from collections import deque
from pathlib import Path

from ghost.audio import AudioPlayer, Microphone
from ghost.config import Settings, load_local_env
from ghost.device_server import DeviceServer
from ghost.llm import GroqCloudChat, LLMProvider, OllamaChat
from ghost.serial_device import SerialDeviceLink
from ghost.stt import FasterWhisperSTT, STTProvider, Transcription
from ghost.tts import EspeakNGTTS, PiperTTS, PiperVoice, TTSProvider
from ghost.xiaozhi import XiaozhiVoiceClient

LOGGER = logging.getLogger("ghost")
_WAKE_PATTERN = re.compile(
    r"\b(?:(?:hello|halo|helo)[\s,!?]+)?(?:ghost|gos|gosh)\b",
    re.IGNORECASE,
)


def extract_wake_word_remainder(text: str) -> str | None:
    """Return speech after a supported wake phrase, or None when absent."""
    match = _WAKE_PATTERN.search(text)
    if match is None:
        return None
    return text[match.end() :].lstrip(" \t,.;:!?-")


def create_tts(settings: Settings) -> TTSProvider | None:
    if settings.tts_provider == "disabled":
        return None
    if settings.tts_provider == "espeak":
        print(
            "TTS: eSpeak NG selected explicitly. Its Indonesian and English voices are "
            "functional but noticeably robotic (GPL-3.0-or-later)."
        )
        return EspeakNGTTS(
            settings.espeak_executable,
            accepted_robotic_voice=settings.allow_espeak_robotic,
        )
    voices: dict[str, PiperVoice] = {}
    if settings.piper_id_model and settings.piper_id_license:
        voices["id"] = PiperVoice(Path(settings.piper_id_model), settings.piper_id_license)
    if settings.piper_en_model and settings.piper_en_license:
        voices["en"] = PiperVoice(Path(settings.piper_en_model), settings.piper_en_license)
    return PiperTTS(
        voices,
        executable=settings.piper_executable,
        allow_noncommercial=settings.allow_noncommercial_voice,
    )


def create_llm(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "groq":
        if not settings.groq_api_key:
            raise RuntimeError(
                "GROQ_API_KEY is missing. Create a Groq API key and add it to the ignored "
                ".env file; do not paste it into chat."
            )
        return GroqCloudChat(
            api_key=settings.groq_api_key,
            model=settings.llm_model,
            base_url=settings.groq_url,
        )
    return OllamaChat(
        model=settings.llm_model,
        base_url=settings.ollama_url,
        num_thread=settings.cpu_threads,
    )


class ConversationAssistant:
    def __init__(
        self,
        *,
        devices: DeviceServer | SerialDeviceLink,
        stt: STTProvider,
        llm: LLMProvider | None,
        tts: TTSProvider | None,
        microphone: Microphone,
        player: AudioPlayer,
        xiaozhi: XiaozhiVoiceClient | None = None,
    ):
        self.devices = devices
        self.stt = stt
        self.llm = llm
        self.tts = tts
        self.microphone = microphone
        self.player = player
        self.xiaozhi = xiaozhi
        self.history: deque[dict[str, str]] = deque(maxlen=8)

    async def listen_once(self) -> None:
        await self.devices.set_state("listening", "curious")
        try:
            audio = await asyncio.to_thread(self.microphone.record_push_to_talk)
            await self.handle_audio(audio)
        except (OSError, RuntimeError, ValueError) as exc:
            await self.devices.set_state("idle", "neutral")
            print(f"Conversation step failed: {exc}")

    async def handle_audio(self, audio) -> None:
        if self.xiaozhi is not None:
            await self.xiaozhi.handle_utterance(audio)
            return
        transcription = await self.stt.transcribe(audio)
        if not transcription.text:
            print("No speech recognized.")
            await self.devices.set_state("idle", "neutral")
            return
        print(f"You: {transcription.text}")
        await self.respond(transcription)

    async def respond(self, transcription: Transcription) -> None:
        if self.llm is None:
            raise RuntimeError("the local voice backend has no configured LLM")
        self.history.append({"role": "user", "content": transcription.text})
        await self.devices.set_state("thinking", "curious")
        reply = await self.llm.reply(list(self.history))
        self.history.append({"role": "assistant", "content": reply.text})
        print(f"Ghost: {reply.text}")

        if self.tts is None:
            print(
                "Speech output is disabled. Choose a TTS provider explicitly; "
                "see backend/README.md for Indonesian voice and license notes."
            )
            await self.devices.set_state("idle", reply.mood)
            await self.devices.set_expression(reply.expression)
            return
        language = transcription.language
        if language not in {"id", "en"}:
            raise RuntimeError(f"STT did not identify a supported speech language: {language!r}")

        clip = await self.tts.synthesize(reply.text, language)
        await self.devices.speech_start(reply.mood)
        await self.devices.set_expression(reply.expression)
        interrupted = await self._play_and_stream(clip, reply.mood)
        if interrupted:
            await self.devices.set_state("interrupted", reply.mood)
            await asyncio.sleep(0.5)
        await self.devices.set_state("idle", reply.mood)

    async def _play_and_stream(self, clip, mood: str) -> bool:
        levels: queue.Queue[float | None] = queue.Queue(maxsize=16)
        playback_finished = threading.Event()
        playback_started = threading.Event()
        interruption = threading.Event()

        def enqueue_level(amplitude: float | None) -> None:
            while True:
                try:
                    levels.put_nowait(amplitude)
                    return
                except queue.Full:
                    try:
                        levels.get_nowait()
                    except queue.Empty:
                        pass

        async def send_levels() -> None:
            while True:
                amplitude = await asyncio.to_thread(levels.get)
                if amplitude is None:
                    return
                await self.devices.speech_frame(amplitude, mood)

        level_task = asyncio.create_task(send_levels())
        monitor_task = asyncio.create_task(
            asyncio.to_thread(
                self.microphone.monitor_for_speech,
                playback_finished,
                interruption,
                playback_started,
            )
        )
        reason = "complete"
        try:
            interrupted = await asyncio.to_thread(
                self.player.play,
                clip,
                enqueue_level,
                interruption,
                playback_started,
            )
            if interrupted:
                reason = "interrupted"
            return interrupted
        except (OSError, RuntimeError, ValueError):
            reason = "interrupted"
            raise
        finally:
            playback_finished.set()
            interruption.set()
            enqueue_level(None)
            try:
                await monitor_task
            finally:
                try:
                    await level_task
                finally:
                    await self.devices.speech_stop(reason)


async def _log_motion_events(devices: DeviceServer | SerialDeviceLink) -> None:
    while True:
        device_id, event = await devices.motion_events.get()
        try:
            LOGGER.info(
                "motion from %s: %s (%s, %s)",
                device_id,
                event["event"],
                event["direction"],
                event["orientation"],
            )
        finally:
            devices.motion_events.task_done()


async def _watch_wake_word(assistant: ConversationAssistant, stop_event: threading.Event) -> None:
    conversation_active = False

    async def respond(transcription: Transcription) -> None:
        try:
            await assistant.respond(transcription)
        except (OSError, RuntimeError, ValueError) as exc:
            await assistant.devices.set_state("idle", "neutral")
            print(f"Conversation step failed: {exc}")

    async def process_audio(audio) -> None:
        try:
            await assistant.handle_audio(audio)
        except (OSError, RuntimeError, ValueError) as exc:
            await assistant.devices.set_state("idle", "neutral")
            print(f"Conversation step failed: {exc}")

    print("Say 'Ghost' to start. After activation, speak normally; Ghost keeps listening.")
    while not stop_event.is_set():
        try:
            if conversation_active:
                await assistant.devices.set_state("listening", "curious")
            audio = await asyncio.to_thread(assistant.microphone.capture_utterance, stop_event)
            if audio is None:
                return
            if not conversation_active:
                transcription = await assistant.stt.transcribe(audio)
                if stop_event.is_set():
                    return
                remainder = extract_wake_word_remainder(transcription.text)
                if remainder is None:
                    continue
                conversation_active = True
                print("Wake word heard; conversation listening is active.")
                if remainder:
                    if assistant.xiaozhi is not None:
                        await process_audio(audio)
                    else:
                        transcription = Transcription(remainder, transcription.language)
                        print(f"You: {remainder}")
                        await respond(transcription)
                    continue

                print("I'm listening; speak normally.")
                await assistant.devices.set_state("listening", "curious")
                continue

            if assistant.xiaozhi is not None:
                await process_audio(audio)
                continue

            transcription = await assistant.stt.transcribe(audio)
            if stop_event.is_set():
                return
            if transcription.text:
                print(f"You: {transcription.text}")
                await respond(transcription)
            else:
                print("No speech recognized.")
                await assistant.devices.set_state("idle", "neutral")
        except (OSError, RuntimeError, ValueError) as exc:
            if not stop_event.is_set():
                LOGGER.error("wake-word listening stopped: %s", exc)
            return


async def run() -> None:
    load_local_env()
    settings = Settings.from_env()
    if settings.device_transport == "serial":
        devices = SerialDeviceLink(settings.serial_port, settings.serial_baud)
    else:
        devices = DeviceServer(
            settings.websocket_host,
            settings.websocket_port,
            settings.websocket_path,
        )
    player = AudioPlayer()
    assistant = ConversationAssistant(
        devices=devices,
        stt=FasterWhisperSTT(
            settings.whisper_model,
            language=settings.whisper_language,
            cpu_threads=settings.cpu_threads,
        ),
        llm=create_llm(settings) if settings.voice_backend == "local" else None,
        tts=create_tts(settings) if settings.voice_backend == "local" else None,
        microphone=Microphone(vad_threshold=settings.vad_threshold),
        player=player,
        xiaozhi=(
            XiaozhiVoiceClient(
                devices=devices,
                player=player,
                ota_url=settings.xiaozhi_ota_url,
                device_id=settings.xiaozhi_device_id,
            )
            if settings.voice_backend == "xiaozhi"
            else None
        ),
    )
    await devices.start()
    motion_task = asyncio.create_task(_log_motion_events(devices))
    wake_stop = threading.Event()
    wake_task = None
    try:
        if assistant.xiaozhi is not None:
            await assistant.xiaozhi.provision()
        if settings.wake_word_enabled:
            wake_task = asyncio.create_task(_watch_wake_word(assistant, wake_stop))
        print("GHOST.exe backend ready. Type 'listen', 'status', or 'quit'.")
        while True:
            try:
                command = (await asyncio.to_thread(input, "ghost> ")).strip().lower()
            except EOFError:
                break
            if command in {"quit", "exit"}:
                break
            if command == "status":
                print(f"Connected device(s): {', '.join(devices.connections) or 'none'}")
                print(
                    "Voice listener: "
                    + ("active" if wake_task and not wake_task.done() else "disabled")
                )
            elif command == "listen":
                if wake_task and not wake_task.done():
                    wake_stop.set()
                    await wake_task
                await assistant.listen_once()
                if settings.wake_word_enabled:
                    wake_stop = threading.Event()
                    wake_task = asyncio.create_task(_watch_wake_word(assistant, wake_stop))
            elif command:
                print("Commands: listen, status, quit")
    finally:
        wake_stop.set()
        if wake_task:
            await asyncio.gather(wake_task, return_exceptions=True)
        motion_task.cancel()
        await asyncio.gather(motion_task, return_exceptions=True)
        await devices.close()


def main() -> None:
    logging.basicConfig(
        level=os.getenv("GHOST_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\nGHOST.exe backend stopped.")


if __name__ == "__main__":
    main()
