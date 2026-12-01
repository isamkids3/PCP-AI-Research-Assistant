"""Tests for core/llm.py. No network: the OpenAI client and core.cache are mocked."""

from unittest.mock import MagicMock, patch

import pytest
from pydantic import BaseModel

from core import llm


class Colour(BaseModel):
    name: str
    value: int


SECRETS = {
    "LLM_BASE_URL": "https://api.ilmu.ai/v1",
    "LLM_API_KEY": "sk-test",
    "LLM_MODEL": "test-model",
}


def response(content: str) -> MagicMock:
    """A fake chat completion whose choices[0].message.content is `content`."""
    msg = MagicMock()
    msg.message.content = content
    resp = MagicMock()
    resp.choices = [msg]
    return resp


def client_returning(contents: list[str]) -> MagicMock:
    """A fake OpenAI client that returns the given contents in order."""
    client = MagicMock()
    client.chat.completions.create.side_effect = [response(content) for content in contents]
    return client


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(llm, "_secrets", lambda: SECRETS)
    # Person D's core.cache is not implemented yet — mock it per Rule 4.
    monkeypatch.setattr(llm, "cache_get", lambda key: None)
    monkeypatch.setattr(llm, "cache_set", lambda key, value: None)
    monkeypatch.setattr(llm, "_backoff", lambda attempt: None)  # no slow tests


def ask() -> list[dict]:
    return [
        {"role": "system", "content": "You are a colour extractor."},
        {"role": "user", "content": "hi"},
    ]


def test_plain_json():
    client = client_returning(['{"name": "red", "value": 1}'])
    with patch.object(llm, "_get_client", return_value=client):
        out = llm.chat_json(ask(), Colour)
    assert out == Colour(name="red", value=1)


def test_fenced_json():
    client = client_returning(['```json\n{"name": "blue", "value": 2}\n```'])
    with patch.object(llm, "_get_client", return_value=client):
        out = llm.chat_json(ask(), Colour)
    assert out == Colour(name="blue", value=2)


def test_json_with_surrounding_text():
    client = client_returning(
        ['Sure! Here you go:\n{"name": "green", "value": 3}\nHope that helps.']
    )
    with patch.object(llm, "_get_client", return_value=client):
        out = llm.chat_json(ask(), Colour)
    assert out == Colour(name="green", value=3)


def test_invalid_then_valid_retry_succeeds():
    client = client_returning(["this is not json", '{"name": "yellow", "value": 4}'])
    with patch.object(llm, "_get_client", return_value=client):
        out = llm.chat_json(ask(), Colour)
    assert out == Colour(name="yellow", value=4)
    assert client.chat.completions.create.call_count == 2
    # The retry must include the validation error sent back to the model.
    retry_messages = client.chat.completions.create.call_args.kwargs["messages"]
    assert any("not valid JSON" in m["content"] for m in retry_messages if m["role"] == "user")


def test_three_invalid_replies_raise_llm_error():
    client = client_returning(["nope", "still nope", '{"wrong": "shape"}'])
    with patch.object(llm, "_get_client", return_value=client), pytest.raises(llm.LLMError):
        llm.chat_json(ask(), Colour)


def test_chat_returns_text_and_system_prompt_gets_schema():
    client = client_returning(["hello there"])
    with patch.object(llm, "_get_client", return_value=client):
        assert llm.chat(ask()) == "hello there"
        sent = client.chat.completions.create.call_args.kwargs["messages"]
        assert sent[0]["content"] == "You are a colour extractor."

    client = client_returning(['{"name": "red", "value": 1}'])
    with patch.object(llm, "_get_client", return_value=client):
        llm.chat_json(ask(), Colour)
        sent = client.chat.completions.create.call_args.kwargs["messages"]
        assert "ONLY valid JSON" in sent[0]["content"]
        assert '"name"' in sent[0]["content"]  # schema fields included


def test_cache_hit_skips_client_call():
    payload = Colour(name="purple", value=6).model_dump_json()
    with (
        patch.object(llm, "_get_client") as client,
        patch.object(llm, "cache_get", return_value=payload),
    ):
        out = llm.chat_json(ask(), Colour)
    assert out == Colour(name="purple", value=6)
    client.chat.completions.create.assert_not_called()


def test_estimate_tokens():
    assert llm.estimate_tokens("abcdef") == 2  # 6 // 3
    assert llm.estimate_tokens("") == 0
