"""The ONLY place that talks to the LLM. Owner: Person A."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel

if TYPE_CHECKING:
    from langchain_openai import ChatOpenAI


class LLMError(Exception):
    """Raised when the LLM call or JSON validation fails after retries."""


def chat(messages: list[dict], temperature: float = 0.0) -> str:
    """Send a chat completion to the ILMU API and return the reply text.

    messages: OpenAI-style [{"role": ..., "content": ...}] dicts.
    Timeout 120 s, 2 retries with backoff; cached in the DB."""
    raise NotImplementedError("owner: A")


def chat_json(messages: list[dict], schema: type[BaseModel], temperature: float = 0.0) -> BaseModel:
    """Like chat(), but the reply must be JSON matching `schema` (a Pydantic model).

    Appends the JSON schema + "Reply with ONLY valid JSON..." to the system prompt,
    extracts JSON robustly (strip fences, take outermost {...}), validates with
    Pydantic, retries up to 2 times with the validation error sent back, then
    raises LLMError. Cached by sha256(model + messages + schema name)."""
    raise NotImplementedError("owner: A")


def get_chat_model() -> ChatOpenAI:
    """LangChain chat model for LangGraph agents:
    ChatOpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY, model=LLM_MODEL,
    temperature=0, timeout=120, max_retries=2)."""
    raise NotImplementedError("owner: A")


def estimate_tokens(text: str) -> int:
    """Conservative token estimate: len(text) // 3."""
    raise NotImplementedError("owner: A")
