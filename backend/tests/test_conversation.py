import asyncio
import threading
import unittest

from ghost.app import ConversationAssistant
from ghost.stt import Transcription
from ghost.tts import AudioClip
from ghost.llm import GhostReply


class FakeDevices:
    def __init__(self):
        self.messages = []

    async def set_state(self, state, mood):
        self.messages.append(("state", state, mood))

    async def set_expression(self, expression):
        self.messages.append(("expression", expression))

    async def speech_start(self, mood):
        self.messages.append(("speech_start", mood))

    async def speech_frame(self, amplitude, mood):
        self.messages.append(("speech_frame", amplitude, mood))

    async def speech_stop(self, reason):
        self.messages.append(("speech_stop", reason))


class FakeLLM:
    async def reply(self, messages):
        self.messages = messages
        return GhostReply("Hai!", "happy", "laughing")


class FakeTTS:
    async def synthesize(self, text, language):
        self.call = (text, language)
        return AudioClip(16000, 1, 2, b"\x00\x00" * 160)


class FakeMicrophone:
    def monitor_for_speech(self, playback_finished, interrupted, playback_started):
        playback_started.wait(timeout=2)
        playback_finished.wait(timeout=2)


class FakePlayer:
    def play(self, clip, on_amplitude, interrupted, playback_started):
        playback_started.set()
        on_amplitude(0.4)
        return False


class ConversationTests(unittest.IsolatedAsyncioTestCase):
    async def test_reply_uses_structured_mood_and_streams_playback_levels(self):
        devices = FakeDevices()
        tts = FakeTTS()
        llm = FakeLLM()
        assistant = ConversationAssistant(
            devices=devices,
            stt=None,
            llm=llm,
            tts=tts,
            microphone=FakeMicrophone(),
            player=FakePlayer(),
        )
        await assistant.respond(Transcription("Halo Ghost", "id"))
        self.assertEqual(tts.call, ("Hai!", "id"))
        self.assertEqual(assistant.history[-1], {"role": "assistant", "content": "Hai!"})
        self.assertIn(("expression", "laughing"), devices.messages)
        self.assertIn(("speech_start", "happy"), devices.messages)
        self.assertIn(("speech_frame", 0.4, "happy"), devices.messages)
        self.assertIn(("speech_stop", "complete"), devices.messages)
        self.assertEqual(devices.messages[-1], ("state", "idle", "happy"))


if __name__ == "__main__":
    unittest.main()
