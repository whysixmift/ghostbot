"""Ollama-backed chat provider with schema-validated character output."""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

from ghost.protocol import EXPRESSIONS, MOODS

PERSONALITY = """You are Ghost, a tiny, cute, slightly strange desktop ghost companion.
Be curious, playful, occasionally dry or dramatic, and emotionally expressive. Speak
naturally; do not repeatedly announce that you are an AI. Reply in Indonesian, English,
or natural code-switching to match the user's language. Keep spoken replies concise,
usually one or two sentences. Never claim to control hardware or execute actions.
Choose only the supplied mood and expression values; they describe your tone and face,
not commands or permissions. Return only a JSON object with exactly three keys:
"reply" (string), "mood" (one of neutral, happy, curious, sad, frustrated, excited,
tired), and "expression" (one of smile, neutral, sad, dizzy, surprised, laughing,
crying, angry, sleeping, confused). Do not wrap the JSON in markdown."""

RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "mood": {"type": "string", "enum": sorted(MOODS)},
        "expression": {"type": "string", "enum": sorted(EXPRESSIONS)},
    },
    "required": ["reply", "mood", "expression"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class GhostReply:
    text: str
    mood: str
    expression: str


class LLMProvider(Protocol):
    async def reply(self, messages: list[dict[str, str]]) -> GhostReply: ...


class OpenAICompatibleChat:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str,
        provider_name: str,
        max_completion_tokens: int = 256,
        timeout: float = 90.0,
    ):
        if not api_key.strip():
            raise ValueError(f"{provider_name} API key is required")
        self.api_key = api_key
        self.model = model
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.provider_name = provider_name
        self.max_completion_tokens = max_completion_tokens
        self.timeout = timeout

    async def reply(self, messages: list[dict[str, str]]) -> GhostReply:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": PERSONALITY}, *messages],
            "stream": False,
            "temperature": 0.7,
            "max_completion_tokens": self.max_completion_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "ghost_reply",
                    "strict": True,
                    "schema": RESPONSE_SCHEMA,
                },
            },
        }
        return await asyncio.to_thread(self._request, payload)

    def _request(self, payload: dict[str, Any]) -> GhostReply:
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "GHOST.exe/0.1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read(65537))
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read(2048).decode("utf-8", errors="replace")
            finally:
                exc.close()
            if exc.code == 429:
                retry_after = exc.headers.get("Retry-After")
                wait = f" Retry after {retry_after} seconds." if retry_after else ""
                raise RuntimeError(
                    f"{self.provider_name} rate limit reached.{wait} Check your account limits."
                ) from exc
            if exc.code == 403 and "1010" in detail:
                raise RuntimeError(
                    "Groq's Cloudflare edge rejected the client signature (error 1010). "
                    "This client now sends a descriptive User-Agent; if the error persists, "
                    "check Groq Console access or try another network."
                ) from exc
            raise RuntimeError(
                f"{self.provider_name} returned HTTP {exc.code}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"cannot reach {self.provider_name} at {self.endpoint}: {exc.reason}"
            ) from exc
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"{self.provider_name} returned invalid JSON") from exc

        try:
            content = body["choices"][0]["message"]["content"]
            result = json.loads(content)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"{self.provider_name} did not return valid structured character output"
            ) from exc
        return _validated_reply(result, self.provider_name)


class GroqCloudChat(OpenAICompatibleChat):
    def __init__(
        self,
        api_key: str,
        model: str = "openai/gpt-oss-20b",
        base_url: str = "https://api.groq.com/openai/v1",
        *,
        max_completion_tokens: int = 256,
        timeout: float = 90.0,
    ):
        super().__init__(
            api_key=api_key,
            model=model,
            base_url=base_url,
            provider_name="Groq",
            max_completion_tokens=max_completion_tokens,
            timeout=timeout,
        )


class OllamaChat:
    def __init__(
        self,
        model: str = "qwen3:1.7b",
        base_url: str = "http://127.0.0.1:11434",
        *,
        num_ctx: int = 2048,
        num_predict: int = 128,
        num_thread: int = 2,
        timeout: float = 180.0,
    ):
        self.model = model
        self.endpoint = base_url.rstrip("/") + "/api/chat"
        self.num_ctx = num_ctx
        self.num_predict = num_predict
        self.num_thread = num_thread
        self.timeout = timeout

    async def reply(self, messages: list[dict[str, str]]) -> GhostReply:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": PERSONALITY}, *messages],
            "stream": False,
            "think": False,
            "format": RESPONSE_SCHEMA,
            "options": {
                "num_ctx": self.num_ctx,
                "num_predict": self.num_predict,
                "num_thread": self.num_thread,
                "temperature": 0.7,
            },
            "keep_alive": "2m",
        }
        return await asyncio.to_thread(self._request, payload)

    def _request(self, payload: dict[str, Any]) -> GhostReply:
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read(2048).decode("utf-8", errors="replace")
            finally:
                exc.close()
            raise RuntimeError(f"Ollama returned HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"cannot reach local Ollama at {self.endpoint}: {exc.reason}") from exc
        except json.JSONDecodeError as exc:
            raise RuntimeError("Ollama returned invalid JSON") from exc

        try:
            content = body["message"]["content"]
            result = json.loads(content)
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError("Ollama response did not contain valid structured character output") from exc
        return _validated_reply(result, "Ollama")


def _validated_reply(result: Any, provider_name: str) -> GhostReply:
    if not isinstance(result, dict):
        raise RuntimeError(f"{provider_name} character output must be a JSON object")
    text = result.get("reply")
    mood = result.get("mood")
    expression = result.get("expression")
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text) > 500
        or not isinstance(mood, str)
        or mood not in MOODS
        or not isinstance(expression, str)
        or expression not in EXPRESSIONS
    ):
        raise RuntimeError(f"{provider_name} character output failed local validation")
    return GhostReply(text=text.strip(), mood=mood, expression=expression)
