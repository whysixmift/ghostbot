import asyncio
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from ghost.app import _watch_wake_word, extract_wake_word_remainder
from ghost.stt import Transcription


class FakeMicrophone:
    def __init__(self, audio):
        self.audio = iter(audio)

    def capture_utterance(self, _stop_event):
        return next(self.audio)


class FakeSTT:
    def __init__(self, transcriptions):
        self.transcriptions = iter(transcriptions)

    async def transcribe(self, _audio):
        return next(self.transcriptions)


class FakeDevices:
    def __init__(self):
        self.states = []

    async def set_state(self, state, mood):
        self.states.append((state, mood))


class FakeAssistant:
    def __init__(self, audio, transcriptions):
        self.microphone = FakeMicrophone(audio)
        self.stt = FakeSTT(transcriptions)
        self.devices = FakeDevices()
        self.xiaozhi = None
        self.respond = AsyncMock()

    async def handle_audio(self, audio):
        await self.xiaozhi.handle_utterance(audio)


class WakeWordTests(unittest.TestCase):
    def test_returns_text_after_english_or_indonesian_wake_phrase(self):
        self.assertEqual(
            extract_wake_word_remainder("Halo Ghost, ceritakan sesuatu!"),
            "ceritakan sesuatu!",
        )
        self.assertEqual(
            extract_wake_word_remainder("Hello Ghost tell me a joke"),
            "tell me a joke",
        )

    def test_returns_empty_remainder_for_wake_phrase_alone(self):
        self.assertEqual(extract_wake_word_remainder("Hello, Ghost!"), "")
        self.assertEqual(extract_wake_word_remainder("Ghost!"), "")

    def test_ignores_speech_without_wake_phrase(self):
        self.assertIsNone(extract_wake_word_remainder("Apa kabar hari ini?"))

    def test_wake_phrase_with_request_sends_only_following_words(self):
        assistant = FakeAssistant(
            ["wake", None],
            [Transcription("Hello Ghost, tell me a joke", "en")],
        )
        asyncio.run(_watch_wake_word(assistant, threading.Event()))
        assistant.respond.assert_awaited_once_with(Transcription("tell me a joke", "en"))

    def test_wake_phrase_alone_opens_follow_up_capture(self):
        assistant = FakeAssistant(
            ["wake", "follow-up", None],
            [
                Transcription("Hello Ghost", "en"),
                Transcription("Apa kabar?", "id"),
            ],
        )
        asyncio.run(_watch_wake_word(assistant, threading.Event()))
        assistant.respond.assert_awaited_once_with(Transcription("Apa kabar?", "id"))
        self.assertIn(("listening", "curious"), assistant.devices.states)

    def test_xiaozhi_receives_follow_up_after_standalone_wake_phrase(self):
        assistant = FakeAssistant(
            ["wake", "follow-up", None],
            [Transcription("Hello Ghost", "en")],
        )
        assistant.xiaozhi = SimpleNamespace(handle_utterance=AsyncMock())

        asyncio.run(_watch_wake_word(assistant, threading.Event()))

        assistant.xiaozhi.handle_utterance.assert_awaited_once_with("follow-up")

    def test_xiaozhi_receives_single_utterance_when_request_follows_wake_phrase(self):
        assistant = FakeAssistant(
            ["wake-with-request", None],
            [Transcription("Hello Ghost, tell me a joke", "en")],
        )
        assistant.xiaozhi = SimpleNamespace(handle_utterance=AsyncMock())

        asyncio.run(_watch_wake_word(assistant, threading.Event()))

        assistant.xiaozhi.handle_utterance.assert_awaited_once_with("wake-with-request")

    def test_xiaozhi_keeps_listening_without_another_wake_phrase(self):
        assistant = FakeAssistant(
            ["wake", "first question", "second question", None],
            [Transcription("Ghost!", "en")],
        )
        assistant.xiaozhi = SimpleNamespace(handle_utterance=AsyncMock())

        asyncio.run(_watch_wake_word(assistant, threading.Event()))

        self.assertEqual(
            [call.args[0] for call in assistant.xiaozhi.handle_utterance.await_args_list],
            ["first question", "second question"],
        )

    def test_local_mode_keeps_listening_without_another_wake_phrase(self):
        assistant = FakeAssistant(
            ["wake", "first question", "second question", None],
            [
                Transcription("Ghost!", "en"),
                Transcription("How are you?", "en"),
                Transcription("Tell me a joke.", "en"),
            ],
        )

        asyncio.run(_watch_wake_word(assistant, threading.Event()))

        self.assertEqual(
            [call.args[0] for call in assistant.respond.await_args_list],
            [
                Transcription("How are you?", "en"),
                Transcription("Tell me a joke.", "en"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
