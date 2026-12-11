"""Provider-agnostic chat client. Ollama (llama3.2) is the default for now.

Agents depend on `ChatClient`, never on a provider SDK, so a hosted model can be
added for complex claims later without touching agent code.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

import httpx


@dataclass(frozen=True)
class ChatResponse:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int


class ChatClient(Protocol):
    def chat(self, system: str, user: str, *, json_mode: bool = False) -> ChatResponse: ...


class OllamaClient:
    def __init__(
        self, model: str | None = None, base_url: str | None = None, timeout_s: float = 120.0
    ) -> None:
        self.model: str = model or os.getenv("LLM_MODEL") or "llama3.2"
        self.base_url: str = base_url or os.getenv("OLLAMA_BASE_URL") or "http://localhost:11434"
        self._http = httpx.Client(base_url=self.base_url, timeout=timeout_s)

    def chat(self, system: str, user: str, *, json_mode: bool = False) -> ChatResponse:
        body: dict[str, object] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": False,
            "options": {"temperature": 0},
        }
        if json_mode:
            body["format"] = "json"
        resp = self._http.post("/api/chat", json=body)
        resp.raise_for_status()
        data = resp.json()
        return ChatResponse(
            text=data["message"]["content"],
            model=data.get("model", self.model),
            prompt_tokens=int(data.get("prompt_eval_count", 0)),
            completion_tokens=int(data.get("eval_count", 0)),
        )


def default_client() -> ChatClient:
    provider = os.getenv("LLM_PROVIDER", "ollama")
    if provider == "ollama":
        return OllamaClient()
    raise ValueError(f"unknown LLM_PROVIDER {provider!r}")
