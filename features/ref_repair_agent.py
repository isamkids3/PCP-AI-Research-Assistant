"""Feature 2 agent: LangGraph tool-calling reference-repair agent. Owner: Person C.

Called by B's references.py. Tools: crossref_by_doi, crossref_search,
openalex_search, openalex_by_author_year, web_search (max 3 web searches per
reference). Recursion/step limit 10. The agent proposes; code decides (B
re-checks the score too). Every tool call + short result is logged to events
('refs_repair_step'). Never raises: failures return
RepairResult(status='not_found', evidence='repair failed: <reason>').

We build the agent loop by hand (StateGraph + ToolNode) instead of
langgraph.prebuilt.create_react_agent, which is deprecated in LangGraph 1.x
(it moved to the `langchain` package, not on our allow-list)."""

from __future__ import annotations

import contextvars
import json
import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode
from pydantic import BaseModel, ValidationError

from core.schemas import ParsedRef, RepairResult
from core.text_utils import title_score

STEP_LIMIT = 10
MAX_WEB_SEARCHES_PER_REF = 3
SCORE_VERIFIED = 90
SCORE_POSSIBLE = 75

SYSTEM_PROMPT = """You are a reference-repair agent for a PhD thesis reference list.

You are given ONE reference that could not be confidently matched. Find the real
publication it refers to.

Rules:
- Try the scholarly databases FIRST: crossref_by_doi (if the reference has a DOI),
  crossref_search (shortened title, or title + first author + year), then
  openalex_search (title), then openalex_by_author_year (author surname + year).
  Try alternative spellings of the title and author.
- Use web_search ONLY AFTER the databases fail. It is meant for books, theses,
  Malaysian/local journals and grey literature. Use AT MOST 3 web searches.
- NEVER invent metadata. Only report what a tool actually returned.
- Stop as soon as you have a confident match.

When you are done, reply with ONLY valid JSON matching exactly this schema (no
markdown, no commentary):
{"status": "verified" | "mismatch" | "possible_match" | "found_online" | "not_found",
 "matched": {"title": str, "year": int, "doi": str, "url": str, "source": str} | null,
 "evidence": str}

- If you could not find the reference anywhere, use status "not_found", matched null.
- "matched.source" must say which tool found it: "crossref", "openalex" or "web".
- "evidence" must be one or two sentences saying what you tried and what you found.
"""

MAX_TOOL_ITEMS = 3

# Per-run state. @tool functions cannot take extra args, so the state travels in a
# ContextVar: each repair_reference() call (each Streamlit session/thread) gets its own
# dict, so one user's run can no longer reset another's web-search counter. The value
# is a mutable dict so updates made inside copied contexts (tool threads) are shared.
_run_state_var: contextvars.ContextVar[dict[str, Any]] = contextvars.ContextVar(
    "ref_repair_run_state"
)


def _run_state() -> dict[str, Any]:
    try:
        return _run_state_var.get()
    except LookupError:
        state: dict[str, Any] = {"web_searches": 0, "ref_title": ""}
        _run_state_var.set(state)
        return state


def _compact(items: list[dict], to_simple) -> str:
    """Only what the agent needs (title, year, doi, url, first author) — full API
    items carry reference lists and abstracts that blow up the agent's context."""
    compact = []
    for item in items[:MAX_TOOL_ITEMS]:
        simple = to_simple(item)
        compact.append(
            {
                "title": simple.get("title"),
                "year": simple.get("year"),
                "doi": simple.get("doi"),
                "url": simple.get("url"),
                "first_author": (simple.get("authors") or [None])[0],
            }
        )
    return json.dumps(compact, ensure_ascii=False)


def _short(text: str, limit: int = 200) -> str:
    """Truncate a tool result for logging."""
    cleaned = " ".join(str(text).split())
    return cleaned[:limit]


def _log_step(tool: str, args: dict, result: str) -> None:
    """Log one tool call to events (refs_repair_step). Never raise."""
    from core import events

    try:
        events.log_event(
            "refs_repair_step",
            {
                "ref_title": _short(_run_state().get("ref_title", ""), 80),
                "tool": tool,
                "args": {k: _short(str(v), 80) for k, v in args.items()},
                "result": _short(result),
            },
        )
    except Exception:
        pass


def _flag(name: str, default: bool) -> bool:
    """core.settings.flag, defaulting safely if the settings table cannot be read."""
    from core import settings

    try:
        return settings.flag(name, default)
    except Exception:
        return default


@tool
def crossref_by_doi(doi: str) -> str:
    """Look up a Crossref work by its DOI. Returns the raw item JSON or an error message."""
    from features.apis import crossref

    try:
        item = crossref.get_by_doi(doi)
    except Exception as exc:
        result = f"error: {type(exc).__name__}: {exc}"
        _log_step("crossref_by_doi", {"doi": doi}, result)
        return result
    if item is None:
        result = "DOI not found in Crossref"
    else:
        result = _compact([item], crossref.to_simple)
    _log_step("crossref_by_doi", {"doi": doi}, result)
    return result


@tool
def crossref_search(query: str) -> str:
    """Search Crossref bibliographically (title, or title + author + year).

    Returns up to 3 items as JSON.
    """
    from features.apis import crossref

    try:
        items = crossref.search_bibliographic(query, rows=3)
    except Exception as exc:
        result = f"error: {type(exc).__name__}: {exc}"
        _log_step("crossref_search", {"query": query}, result)
        return result
    result = _compact(items, crossref.to_simple)
    _log_step("crossref_search", {"query": query}, result)
    return result


@tool
def openalex_search(query: str) -> str:
    """Search OpenAlex works by title (or any query). Returns up to 3 works as JSON."""
    from features.apis import openalex

    try:
        works = openalex.search_works(query, per_page=3)
    except Exception as exc:
        result = f"error: {type(exc).__name__}: {exc}"
        _log_step("openalex_search", {"query": query}, result)
        return result
    result = _compact(works, openalex.to_simple)
    _log_step("openalex_search", {"query": query}, result)
    return result


@tool
def openalex_by_author_year(surname: str, year: int) -> str:
    """Search OpenAlex by first-author surname and publication year. Returns works as JSON."""
    from features.apis import openalex

    try:
        works = openalex.search_by_author_year(surname, year)
    except Exception as exc:
        result = f"error: {type(exc).__name__}: {exc}"
        _log_step("openalex_by_author_year", {"surname": surname, "year": year}, result)
        return result
    result = _compact(works, openalex.to_simple)
    _log_step("openalex_by_author_year", {"surname": surname, "year": year}, result)
    return result


@tool
def web_search_bounded(query: str) -> str:
    """Search the web for a book, thesis, report or paper not in Crossref or OpenAlex.
    Use only after the databases fail; at most 3 web searches per reference.
    Returns 'title | url | snippet' lines."""
    from features import web_search as web_search_module

    state = _run_state()
    if state["web_searches"] >= MAX_WEB_SEARCHES_PER_REF:
        result = "web search limit reached (3 per reference)"
        _log_step("web_search", {"query": query}, result)
        return result
    state["web_searches"] += 1
    try:
        output = web_search_module.web_search.invoke({"query": query})
    except Exception as exc:
        output = f"web search failed: {type(exc).__name__}: {exc}"
    _log_step("web_search", {"query": query}, output)
    return str(output)


def _build_tools() -> list:
    """The agent's tools; the web tool only when flag('web_search_refs') is on."""
    tools = [crossref_by_doi, crossref_search, openalex_search, openalex_by_author_year]
    if _flag("web_search_refs", default=True):
        tools.append(web_search_bounded)
    return tools


def _get_model() -> BaseChatModel:
    """The chat model for the agent: core.llm.get_chat_model() (Section 4.1).
    A failure here propagates to repair_reference(), which returns not_found."""
    from core import llm

    return llm.get_chat_model()


def _extract_json(text: str) -> dict | None:
    """Pull the outermost {...} JSON object out of a model reply."""
    if not text:
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", cleaned).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


class _AgentProposal(BaseModel):
    """What the agent's final message must contain (validated into RepairResult)."""

    status: str
    matched: dict | None = None
    evidence: str = ""


def _parse_final_message(message: AIMessage) -> _AgentProposal | None:
    """Validate the agent's last message into a proposal; None if unusable."""
    data = _extract_json(str(message.content))
    if data is None:
        return None
    try:
        return _AgentProposal.model_validate(data)
    except ValidationError:
        return None


def _title_score(ref_title: str | None, matched_title: str | None) -> float:
    """Title similarity (0-100) on normalised titles — the same title_score the
    pipeline uses, so the agent's proposal is judged by identical rules."""
    return title_score(ref_title, matched_title)


def _year_of(year: str | int | None) -> str | None:
    """Extract the 4-digit year from '2020a' or 2020."""
    if year is None:
        return None
    match = re.search(r"\d{4}", str(year))
    return match.group(0) if match else None


def _doi_key(doi: str | None) -> str | None:
    """Normalise a DOI for comparison (strip https://doi.org/ prefix, lowercase)."""
    if not doi:
        return None
    return doi.strip().lower().removeprefix("https://doi.org/").removesuffix(".")


def _code_decides(ref: ParsedRef, proposal: _AgentProposal | None) -> RepairResult:
    """The agent proposes; code decides.

    Recompute token_set_ratio between her title and the matched title and apply
    the thresholds: >= 90 (and year+DOI equal) -> verified; >= 75 -> possible_match;
    else not_found. A web-sourced match can only be found_online (>= 90) or
    not_found — never verified.
    """
    evidence = (proposal.evidence if proposal else "") or "agent gave no final answer"
    matched = proposal.matched if proposal else None
    if not matched or not matched.get("title"):
        return RepairResult(
            status="not_found",
            matched=None,
            evidence=f"Not found by the repair agent. {evidence}",
        )

    score = _title_score(ref.title, matched.get("title"))
    source = str(matched.get("source", "")).lower()
    from_web = "web" in source

    if from_web:
        if score >= SCORE_VERIFIED:
            return RepairResult(
                status="found_online",
                matched=matched,
                evidence=(
                    f"Found online (not in Crossref/OpenAlex) — please confirm the "
                    f"details at this link. Title similarity {score:.0f}%. {evidence}"
                ),
            )
        return RepairResult(
            status="not_found",
            matched=None,
            evidence=f"Web result rejected: title similarity only {score:.0f}%. {evidence}",
        )

    if score < SCORE_POSSIBLE:
        return RepairResult(
            status="not_found",
            matched=None,
            evidence=f"Best match rejected: title similarity only {score:.0f}%. {evidence}",
        )
    if score < SCORE_VERIFIED:
        return RepairResult(
            status="possible_match",
            matched=matched,
            evidence=f"Please check: closest match is “{matched.get('title')}”. "
            f"Title similarity {score:.0f}%. {evidence}",
        )

    # Score >= 90: compare year and DOI, like the pipeline's own classification.
    issues = []
    her_year = _year_of(ref.year)
    matched_year = _year_of(matched.get("year"))
    if her_year and matched_year and her_year != matched_year:
        issues.append(f"Year is {her_year} in your list but {matched_year} in the database")
    her_doi = _doi_key(ref.doi)
    matched_doi = _doi_key(matched.get("doi"))
    if her_doi and matched_doi and her_doi != matched_doi:
        issues.append("The DOI in your list is different from the database DOI")
    if issues:
        return RepairResult(
            status="mismatch",
            matched=matched,
            evidence="; ".join(issues) + f". Title similarity {score:.0f}%. {evidence}",
        )
    return RepairResult(
        status="verified",
        matched=matched,
        evidence=f"Verified: title similarity {score:.0f}%. {evidence}",
    )


def _build_agent(model: BaseChatModel, tools: list) -> StateGraph:
    """The LangGraph tool-calling agent: model node + ToolNode loop."""
    bound_model = model.bind_tools(tools) if hasattr(model, "bind_tools") else model
    tool_node = ToolNode(tools)

    def call_model(state: MessagesState) -> dict:
        return {"messages": [bound_model.invoke(state["messages"])]}

    def should_continue(state: MessagesState) -> str:
        return "tools" if state["messages"][-1].tool_calls else END

    graph = StateGraph(MessagesState)
    graph.add_node("agent", call_model)
    graph.add_node("tools", tool_node)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", should_continue, ["tools", END])
    graph.add_edge("tools", "agent")
    return graph.compile()


def repair_reference(ref: ParsedRef) -> RepairResult:
    """Run the repair agent for one reference that came back possible_match or
    not_found. Databases first; web_search only after they fail. Stop at a
    confident match or the step limit; never invent metadata. Never raises."""
    _run_state_var.set({"web_searches": 0, "ref_title": ref.title or ref.raw})
    try:
        model = _get_model()
        tools = _build_tools()
        agent = _build_agent(model, tools)

        user_prompt = (
            "Repair this reference from a thesis reference list:\n"
            f"raw: {ref.raw}\n"
            f"first author surname: {ref.first_author_surname}\n"
            f"authors: {', '.join(ref.authors)}\n"
            f"year: {ref.year}\n"
            f"title: {ref.title}\n"
            f"venue: {ref.venue}\n"
            f"doi: {ref.doi}\n"
        )
        messages = [
            ("system", SYSTEM_PROMPT),
            ("user", user_prompt),
        ]
        result = agent.invoke(
            {"messages": messages},
            config={"recursion_limit": STEP_LIMIT},
        )
        final = result["messages"][-1]
        proposal = _parse_final_message(final) if isinstance(final, AIMessage) else None
        return _code_decides(ref, proposal)
    except Exception as exc:
        return RepairResult(
            status="not_found",
            matched=None,
            evidence=f"repair failed: {type(exc).__name__}: {exc}",
        )
