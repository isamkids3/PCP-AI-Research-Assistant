"""The ONLY place that talks to the LLM (ILMU API, OpenAI-compatible). Owner: Person A.

Every rule from SPEC.md Section 4.1 lives here. No JSON mode, no tool calling —
chat_json() extracts and validates JSON by hand and retries with the error sent back.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from typing import TYPE_CHECKING

import streamlit as st
from pydantic import BaseModel, ValidationError

from core.cache import cache_get, cache_set

if TYPE_CHECKING:
    from langchain_openai import ChatOpenAI

LLM_TIMEOUT_S = 60
LLM_RETRIES = 2  # retries after the first attempt
JSON_INSTRUCTION = "Reply with ONLY valid JSON matching this schema. No markdown, no commentary."


class LLMError(Exception):
    """Raised when the LLM call or JSON validation fails after all retries."""


def _secrets() -> dict:
    return st.secrets


def _model() -> str:
    return str(_secrets()["LLM_MODEL"])


def _get_client():
    """Build (and memoise) the OpenAI client pointed at the ILMU endpoint."""
    global _client
    if _client is None:
        from openai import OpenAI

        _client = OpenAI(
            base_url=str(_secrets()["LLM_BASE_URL"]),
            api_key=str(_secrets()["LLM_API_KEY"]),
            timeout=LLM_TIMEOUT_S,
            max_retries=0,  # we do our own retries with backoff
        )
    return _client


_client = None


def _cache_key(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _backoff(attempt: int) -> None:
    time.sleep(2**attempt)


def _completion(messages: list[dict], temperature: float, retries: int = LLM_RETRIES) -> str:
    """One chat completion with `retries` retries + exponential backoff. Raises LLMError."""
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = _get_client().chat.completions.create(
                model=_model(),
                messages=messages,
                temperature=temperature,
            )
            return response.choices[0].message.content or ""
        except Exception as exc:  # noqa: BLE001 — never crash the app
            last_exc = exc
            if attempt < retries:
                _backoff(attempt)
    raise LLMError(f"LLM call failed after {retries + 1} attempts: {last_exc}")


def chat(messages: list[dict], temperature: float = 0.0) -> str:
    """Send a chat completion and return the reply text. Cached by
    sha256(model + temperature + json.dumps(messages, sort_keys=True))."""
    key = _cache_key(f"{_model()}|t={temperature}|" + json.dumps(messages, sort_keys=True))
    cached = cache_get(key)
    if cached is not None:
        return cached
    reply = _completion(messages, temperature)
    cache_set(key, reply)
    return reply


def extract_json(text: str) -> str:
    """Extract the outermost JSON object: strip markdown fences, take {...}."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    if start == -1:
        raise ValueError("no JSON object found in reply")
    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    raise ValueError("unbalanced JSON object in reply")


def chat_json(messages: list[dict], schema: type[BaseModel], temperature: float = 0.0) -> BaseModel:
    """Like chat(), but the reply must be JSON matching `schema`.

    Appends the JSON schema + instruction to the system prompt, extracts JSON
    robustly, validates with Pydantic, retries up to 2 times sending the validation
    error back to the model, then raises LLMError. Cached by
    sha256(model + messages + schema name)."""
    schema_text = json.dumps(schema.model_json_schema(), indent=2)
    messages = [dict(m) for m in messages]  # never mutate the caller's list
    if messages and messages[0].get("role") == "system":
        messages[0]["content"] += f"\n\nJSON schema:\n{schema_text}\n{JSON_INSTRUCTION}"
    else:
        messages.insert(
            0, {"role": "system", "content": f"JSON schema:\n{schema_text}\n{JSON_INSTRUCTION}"}
        )

    key = _cache_key(
        f"{_model()}|t={temperature}|" + json.dumps(messages, sort_keys=True) + schema.__name__
    )
    cached = cache_get(key)
    if cached is not None:
        try:
            return schema.model_validate_json(cached)
        except ValidationError:
            pass  # stale/bad cache entry — fall through to a fresh call

    attempt_messages = list(messages)
    last_error: str = ""
    for attempt in range(LLM_RETRIES + 1):
        # Only the first attempt retries network errors; JSON-repair attempts make one
        # call each, so the worst case is 3 + 2 calls instead of 3 x 3.
        reply = _completion(
            attempt_messages, temperature, retries=LLM_RETRIES if attempt == 0 else 0
        )
        try:
            raw = extract_json(reply)
            result = schema.model_validate_json(raw)
        except (ValueError, ValidationError) as exc:
            last_error = str(exc)
            if attempt < LLM_RETRIES:
                attempt_messages = messages + [
                    {"role": "assistant", "content": reply},
                    {
                        "role": "user",
                        "content": f"Your reply was not valid JSON for the schema: {last_error}\n"
                        f"{JSON_INSTRUCTION}",
                    },
                ]
                continue
            raise LLMError(
                f"LLM did not return valid JSON matching {schema.__name__} after "
                f"{LLM_RETRIES + 1} attempts: {last_error}"
            ) from exc
        cache_set(key, result.model_dump_json())
        return result
    raise LLMError(
        f"LLM JSON validation failed: {last_error}"
    )  # unreachable, keeps type checkers happy


def get_chat_model() -> ChatOpenAI:
    """LangChain chat model for the LangGraph agents (Section 4.1)."""
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        base_url=str(_secrets()["LLM_BASE_URL"]),
        api_key=str(_secrets()["LLM_API_KEY"]),
        model=_model(),
        temperature=0,
        timeout=LLM_TIMEOUT_S,
        max_retries=LLM_RETRIES,
    )


def estimate_tokens(text: str) -> int:
    """Conservative token estimate: len(text) // 3."""
    return len(text) // 3
