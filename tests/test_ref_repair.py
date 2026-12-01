"""Tests for features/ref_repair_agent.py. Owner: Person C.

The chat model is a fake BaseChatModel that scripts tool calls and a final JSON
reply; the Crossref/OpenAlex/Tavily dependencies are mocked (B's and C's own
stubs, plus Person D's settings/flag). No network, no LLM.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import BaseModel

from core.schemas import ParsedRef
from features import ref_repair_agent as rra

REF = ParsedRef(
    raw=(
        "Smith, J. (2020). The effects of rainfall on rice yields. "
        "Journal of Agriculture, 12(1), 1-20."
    ),
    first_author_surname="Smith",
    authors=["Smith, J."],
    year="2020",
    title="The effects of rainfall on rice yields",
    venue="Journal of Agriculture",
    doi=None,
)

CROSSREF_ITEM = {
    "title": ["The effects of rainfall on rice yields"],
    "issued": {"date-parts": [[2020]]},
    "DOI": "10.1000/fake",
    "author": [{"family": "Smith", "given": "J."}],
}


class ScriptedModel(BaseChatModel):
    """Fake chat model: serves one scripted AIMessage per _generate call."""

    script: list[dict] = []
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted-test-model"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedModel":
        self._bound = tools  # noqa: SLF001 - test hook
        return self

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs):
        reply = self.script[self.calls]
        self.calls += 1
        message = AIMessage(
            content=reply.get("content", ""), tool_calls=reply.get("tool_calls", [])
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


class FakeModel(BaseModel):
    """Schemas never validated here; placeholder to keep imports tidy."""


def make_ref(**overrides) -> ParsedRef:
    data = REF.model_dump()
    data.update(overrides)
    return ParsedRef.model_validate(data)


def patch_model(script: list[dict]):
    """Patch _get_model with a scripted fake model that runs at most the script."""
    model = ScriptedModel(script=script)
    return (
        patch.object(rra, "_get_model", return_value=model),
        model,
    )


def fake_settings_flag(name: str, default: bool = False) -> bool:
    """web_search_refs flag off by default in tests."""
    return False if name == "web_search_refs" else default


def run_repair(script: list[dict], ref: ParsedRef = REF) -> tuple:
    with (
        patch.object(rra, "_get_model", return_value=ScriptedModel(script=script)) as _p,
        patch.object(rra, "_flag", side_effect=fake_settings_flag),
        patch.object(rra, "_log_step"),
    ):
        model = ScriptedModel(script=script)
        with patch.object(rra, "_get_model", return_value=model):
            return rra.repair_reference(ref), model


FINAL_VERIFIED = {
    "content": (
        '{"status": "verified", "matched": {"title": "The effects of rainfall on rice '
        'yields", "year": 2020, "doi": "10.1000/fake", "url": "https://doi.org/10.1000/fake", '
        '"source": "crossref"}, "evidence": "Found via crossref_search."}'
    )
}


def test_correct_match_becomes_verified():
    result, _ = run_repair(
        [
            {
                "content": "",
                "tool_calls": [
                    {
                        "name": "crossref_search",
                        "args": {"query": "rainfall rice yields"},
                        "id": "c1",
                        "type": "tool_call",
                    }
                ],
            },
            FINAL_VERIFIED,
        ]
    )
    assert result.status == "verified"
    assert result.matched["source"] == "crossref"
    assert "Verified" in result.evidence


def test_agent_claiming_match_with_low_title_score_is_overridden():
    """The agent proposes a match; the code-side token_set_ratio check overrides it."""
    proposal = {
        "content": (
            '{"status": "verified", "matched": {"title": "Completely unrelated paper '
            'about quantum computing", "year": 2020, "doi": "10.1000/other", '
            '"url": "https://doi.org/10.1000/other", '
            '"source": "crossref"}, "evidence": "I am confident this is it."}'
        )
    }
    result, _ = run_repair([proposal])
    assert result.status == "not_found"
    assert result.matched is None
    assert "similarity" in result.evidence


def test_web_match_never_verified():
    """A web-sourced match with a high title score can only be found_online."""
    proposal = {
        "content": (
            '{"status": "verified", "matched": {"title": "The effects of rainfall on rice '
            'yields", "year": 2020, "doi": null, "url": "https://example.edu/thesis", '
            '"source": "web"}, "evidence": "Found on a university repository."}'
        )
    }
    result, _ = run_repair([proposal])
    assert result.status == "found_online"
    assert result.matched["url"] == "https://example.edu/thesis"
    assert "please confirm" in result.evidence


def test_web_match_below_threshold_is_not_found():
    proposal = {
        "content": (
            '{"status": "found_online", "matched": {"title": "Some other thesis", '
            '"year": 2019, "doi": null, "url": "https://example.edu/other", '
            '"source": "web"}, "evidence": "Maybe this one."}'
        )
    }
    result, _ = run_repair([proposal])
    assert result.status == "not_found"


def test_wrong_year_becomes_mismatch():
    proposal = {
        "content": (
            '{"status": "verified", "matched": {"title": "The effects of rainfall on rice '
            'yields", "year": 2019, "doi": null, "url": "", "source": "crossref"}, '
            '"evidence": "Found."}'
        )
    }
    result, _ = run_repair([proposal])
    assert result.status == "mismatch"
    assert "2019" in result.evidence


def test_possible_match_band():
    proposal = {
        "content": (
            '{"status": "verified", "matched": {"title": "Effects of rainfall on the '
            'yields of rice", "year": 2020, "doi": null, "url": "", "source": "crossref"}, '
            '"evidence": "Close."}'
        )
    }
    result, _ = run_repair([proposal])
    assert result.status == "possible_match"
    assert "Please check" in result.evidence


def test_step_limit_is_respected():
    """A model that keeps requesting tools until the recursion limit is hit must
    end in not_found (never an unhandled exception, never a hang)."""
    endless_tools = [
        {
            "content": "",
            "tool_calls": [
                {
                    "name": "crossref_search",
                    "args": {"query": f"try {i}"},
                    "id": f"c{i}",
                    "type": "tool_call",
                }
            ],
        }
        for i in range(50)
    ]
    result, model = run_repair(endless_tools)
    assert result.status == "not_found"
    assert model.calls <= rra.STEP_LIMIT + 2  # the loop stopped at the step limit


def test_exception_returns_not_found():
    def explode(ref):
        raise RuntimeError("agent exploded")

    with (
        patch.object(rra, "_get_model", side_effect=RuntimeError("no model")),
        patch.object(rra, "_flag", side_effect=fake_settings_flag),
        patch.object(rra, "_log_step"),
    ):
        result = rra.repair_reference(REF)
    assert result.status == "not_found"
    assert result.evidence.startswith("repair failed:")
    assert "no model" in result.evidence


def test_no_json_final_message_returns_not_found():
    result, _ = run_repair([{"content": "I could not find anything, sorry."}])
    assert result.status == "not_found"
    assert result.matched is None


def test_web_search_tool_hard_cap():
    """Even a looping model can never make a 4th web search: the tool refuses."""
    rra._run_state["web_searches"] = 0
    rra._run_state["ref_title"] = REF.title or ""

    from features import web_search as web_search_module

    web_calls: list[str] = []

    class RecordingTool:
        def invoke(self, args: dict) -> str:
            web_calls.append(args["query"])
            return "title | https://x | snippet"

    with patch.object(web_search_module, "web_search", RecordingTool()):
        rra._run_state["web_searches"] = rra.MAX_WEB_SEARCHES_PER_REF
        output = rra.web_search_bounded.invoke({"query": "one more"})
        assert output == "web search limit reached (3 per reference)"
        assert web_calls == []


def test_json_extraction_variants():
    assert rra._extract_json('{"a": 1}') == {"a": 1}
    assert rra._extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert rra._extract_json('Here it is: {"a": {"b": 2}} hope it helps') == {"a": {"b": 2}}
    assert rra._extract_json("no json at all") is None
    assert rra._extract_json("") is None
