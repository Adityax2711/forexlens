"""LLM provider abstraction. API keys come from settings/environment only."""
from __future__ import annotations

from abc import ABC, abstractmethod

import httpx

from app.core.config import Settings


class LLMError(Exception):
    pass


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def generate(self, system: str, history: list[dict[str, str]], user: str) -> str:
        """history: [{'role': 'user'|'assistant', 'content': str}, ...]"""


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout: float = 30.0, client: httpx.Client | None = None):
        self._key, self._model = api_key, model
        self._client = client or httpx.Client(timeout=timeout)

    def generate(self, system: str, history: list[dict[str, str]], user: str) -> str:
        contents = [
            {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
            for m in history
        ] + [{"role": "user", "parts": [{"text": user}]}]
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 900},
        }
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self._model}:generateContent"
        try:
            resp = self._client.post(url, json=body, headers={"x-goog-api-key": self._key})
            resp.raise_for_status()
            parts = resp.json()["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts).strip()
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"Gemini request failed: {type(exc).__name__}") from exc
        if not text:
            raise LLMError("Gemini returned an empty answer")
        return text


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str, timeout: float = 30.0, client: httpx.Client | None = None):
        self._key, self._model = api_key, model
        self._client = client or httpx.Client(timeout=timeout)

    def generate(self, system: str, history: list[dict[str, str]], user: str) -> str:
        messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": user}]
        try:
            resp = self._client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {self._key}"},
                json={"model": self._model, "messages": messages, "temperature": 0.2, "max_tokens": 900},
            )
            resp.raise_for_status()
            text = resp.json()["choices"][0]["message"]["content"].strip()
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"OpenAI request failed: {type(exc).__name__}") from exc
        if not text:
            raise LLMError("OpenAI returned an empty answer")
        return text


def build_llm(settings: Settings) -> LLMProvider | None:
    """Returns None when no provider/key is configured (assistant then runs in retrieval-only mode)."""
    name = settings.llm_provider.lower()
    if name == "gemini" and settings.gemini_api_key:
        return GeminiProvider(settings.gemini_api_key, settings.llm_model or "gemini-flash-latest")
    if name == "openai" and settings.openai_api_key:
        return OpenAIProvider(settings.openai_api_key, settings.llm_model or "gpt-4o-mini")
    return None
