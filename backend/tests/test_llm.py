import asyncio
import json
import unittest
from unittest.mock import patch

from ghost.llm import OllamaChat


class FakeResponse:
    def __init__(self, value):
        self.value = json.dumps(value).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, *_args):
        return self.value


class OllamaTests(unittest.TestCase):
    def test_validates_structured_reply_and_uses_local_bounded_settings(self):
        provider = OllamaChat()
        response = {
            "message": {
                "content": json.dumps(
                    {"reply": "Halo, manusia.", "mood": "curious", "expression": "confused"}
                )
            }
        }
        with patch("ghost.llm.urllib.request.urlopen", return_value=FakeResponse(response)) as open_url:
            result = asyncio.run(provider.reply([{"role": "user", "content": "Halo"}]))
        self.assertEqual((result.text, result.mood, result.expression), ("Halo, manusia.", "curious", "confused"))
        request = open_url.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual(payload["options"]["num_ctx"], 2048)
        self.assertEqual(payload["options"]["num_predict"], 128)
        self.assertEqual(payload["think"], False)

    def test_rejects_invalid_expression_or_oversized_reply(self):
        provider = OllamaChat()
        for value in (
            {"reply": "Hi", "mood": "happy", "expression": "shell"},
            {"reply": "x" * 501, "mood": "happy", "expression": "smile"},
        ):
            with self.subTest(value=value["expression"]):
                response = {"message": {"content": json.dumps(value)}}
                with patch("ghost.llm.urllib.request.urlopen", return_value=FakeResponse(response)):
                    with self.assertRaises(RuntimeError):
                        provider._request({})


if __name__ == "__main__":
    unittest.main()
