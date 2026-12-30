import importlib.util
import json
import queue
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

from ghost.xiaozhi import FRAME_MS, FRAME_SAMPLES, SAMPLE_RATE, XiaozhiVoiceClient


class FakeDevices:
    def __init__(self):
        self.messages = []

    async def set_state(self, state, mood):
        self.messages.append(("state", state, mood))
        return 1

    async def set_expression(self, expression):
        self.messages.append(("expression", expression))
        return 1

    async def speech_start(self, mood):
        self.messages.append(("speech_start", mood))
        return 1

    async def speech_frame(self, amplitude, mood):
        self.messages.append(("speech_frame", amplitude, mood))
        return 1

    async def speech_stop(self, reason):
        self.messages.append(("speech_stop", reason))
        return 1


class FakePlayer:
    def __init__(self):
        self.received_audio = []

    def play_stream(self, pcm_queue, _sample_rate, on_amplitude, stop_event):
        while not stop_event.is_set():
            try:
                pcm = pcm_queue.get(timeout=1)
            except queue.Empty:
                continue
            if pcm is None:
                return
            self.received_audio.append(pcm)
            on_amplitude(0.25)


class FakeWebSocket:
    def __init__(self, incoming):
        self.incoming = iter(incoming)
        self.sent = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def send(self, value):
        self.sent.append(value)

    async def recv(self):
        return next(self.incoming)


@unittest.skipUnless(
    importlib.util.find_spec("numpy") and importlib.util.find_spec("opuslib"),
    "install the project's speech extra to test Opus",
)
class XiaozhiTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        import numpy as np
        import opuslib

        cls.np = np
        cls.opuslib = opuslib

    async def test_rejects_insecure_ota_and_websocket_endpoints(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                XiaozhiVoiceClient(
                    devices=FakeDevices(),
                    player=FakePlayer(),
                    ota_url="http://service.example/ota",
                    client_id_path=Path(directory) / "insecure-ota-id",
                )

            client = XiaozhiVoiceClient(
                devices=FakeDevices(),
                player=FakePlayer(),
                client_id_path=Path(directory) / "client-id",
            )
            client._query_ota = Mock(
                return_value={"websocket": {"url": "ws://service.example/ws", "token": "private"}}
            )
            with self.assertRaisesRegex(RuntimeError, "secure WebSocket"):
                await client.provision()

    async def test_provisions_by_polling_activation_then_uses_server_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            client = XiaozhiVoiceClient(
                devices=FakeDevices(),
                player=FakePlayer(),
                client_id_path=Path(directory) / "client-id",
            )
            client._query_ota = Mock(
                side_effect=[
                    {"activation": {"code": "123456"}},
                    {"websocket": {"url": "wss://service.example/ws", "token": "private"}},
                ]
            )
            client._activate = Mock(return_value=200)
            with redirect_stdout(StringIO()):
                await client.provision()
            self.assertEqual(client._websocket_url, "wss://service.example/ws")
            self.assertEqual(client._token, "private")
            self.assertEqual(client._query_ota.call_count, 2)

    async def test_sends_opus_and_routes_server_speech_to_player_and_esp32(self):
        sample_rate = 24000
        encoder = self.opuslib.Encoder(sample_rate, 1, self.opuslib.APPLICATION_VOIP)
        frame_samples = sample_rate * FRAME_MS // 1000
        response_packet = encoder.encode(bytes(frame_samples * 2), frame_samples)
        websocket = FakeWebSocket(
            [
                json.dumps(
                    {
                        "type": "hello",
                        "transport": "websocket",
                        "session_id": "session-1",
                        "audio_params": {"sample_rate": sample_rate},
                    }
                ),
                json.dumps({"type": "stt", "text": "Apa kabar?"}),
                json.dumps({"type": "llm", "emotion": "happy", "text": "Hai!"}),
                json.dumps({"type": "tts", "state": "start"}),
                response_packet,
                json.dumps({"type": "tts", "state": "stop"}),
            ]
        )
        devices = FakeDevices()
        player = FakePlayer()
        with tempfile.TemporaryDirectory() as directory:
            client = XiaozhiVoiceClient(
                devices=devices,
                player=player,
                client_id_path=Path(directory) / "client-id",
            )
            client._websocket_url = "wss://service.example/ws"
            client._token = "private"
            with patch("websockets.connect", return_value=websocket) as connect:
                await client.handle_utterance(
                    self.np.zeros(FRAME_SAMPLES, dtype=self.np.float32)
                )

        headers = connect.call_args.kwargs["additional_headers"]
        self.assertEqual(headers["Authorization"], "Bearer private")
        self.assertEqual(headers["Protocol-Version"], "1")
        sent_json = [json.loads(value) for value in websocket.sent if isinstance(value, str)]
        self.assertEqual(sent_json[0]["type"], "hello")
        self.assertEqual(sent_json[0]["audio_params"]["frame_duration"], FRAME_MS)
        self.assertEqual(sent_json[1]["state"], "start")
        self.assertEqual(sent_json[-1]["state"], "stop")
        self.assertTrue(any(isinstance(value, bytes) for value in websocket.sent))
        self.assertTrue(player.received_audio)
        self.assertIn(("expression", "laughing"), devices.messages)
        self.assertIn(("speech_start", "happy"), devices.messages)
        self.assertIn(("speech_stop", "complete"), devices.messages)
        self.assertTrue(
            any(message[0] == "speech_frame" and message[1] == 0.25 for message in devices.messages)
        )


if __name__ == "__main__":
    unittest.main()
