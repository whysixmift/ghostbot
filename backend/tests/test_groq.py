import asyncio
import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from ghost.llm import GroqCloudChat


class FakeResponse:
    def __init__(self, value):
        self.value = json.dumps(value).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size=-1):
        return self.value if size < 0 else self.value[:size]


class GroqTests(unittest.TestCase):
    def test_sends_bounded_openai_compatible_chat_request(self):
        provider = GroqCloudChat("test-key")
        response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "reply": "Hai! Aku penasaran.",
                                "mood": "curious",
                                "expression": "confused",
                            }
                        )
                    }
                }
            ]
        }
        with patch("ghost.llm.urllib.request.urlopen", return_value=FakeResponse(response)) as call:
            result = asyncio.run(provider.reply([{"role": "user", "content": "Halo"}]))
        self.assertEqual((result.mood, result.expression), ("curious", "confused"))
        request = call.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        self.assertEqual(request.get_header("User-agent"), "GHOST.exe/0.1.0")
        self.assertEqual(payload["model"], "openai/gpt-oss-20b")
        self.assertEqual(payload["max_completion_tokens"], 256)
        response_format = payload["response_format"]
        self.assertEqual(response_format["type"], "json_schema")
        self.assertEqual(response_format["json_schema"]["name"], "ghost_reply")
        self.assertTrue(response_format["json_schema"]["strict"])
        self.assertEqual(
            response_format["json_schema"]["schema"]["required"],
            ["reply", "mood", "expression"],
        )

    def test_gives_actionable_rate_limit_error(self):
        provider = GroqCloudChat("test-key")
        error = urllib.error.HTTPError(
            provider.endpoint,
            429,
            "Too Many Requests",
            {"Retry-After": "30"},
            io.BytesIO(b'{"error":"rate limited"}'),
        )
        with patch("ghost.llm.urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "Retry after 30 seconds"):
                provider._request({"model": provider.model})

    def test_explains_cloudflare_1010_with_descriptive_client_identity(self):
        provider = GroqCloudChat("test-key")
        error = urllib.error.HTTPError(
            provider.endpoint,
            403,
            "Forbidden",
            {},
            io.BytesIO(b"Cloudflare error code: 1010"),
        )
        with patch("ghost.llm.urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "descriptive User-Agent"):
                provider._request({"model": provider.model})

    def test_requires_an_api_key(self):
        with self.assertRaisesRegex(ValueError, "API key is required"):
            GroqCloudChat("")


if __name__ == "__main__":
    unittest.main()
