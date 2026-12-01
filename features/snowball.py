"""Feature 5: Citation chasing (snowballing) via a LangGraph StateGraph. Owner: Person C.

State: run_id, queue, seen, pending, results, max_depth, max_candidates, log
(plus internal helper keys `current` and `decisions`).
Nodes: pick_seed -> fetch_neighbours -> screen -> decide_follow -> conditional back
to pick_seed or END. Recursion limit 100; the real limits (max_depth, max_candidates)
are enforced in code. Graph updates stream to the on_update callback; the Discover
tab renders the graph's Mermaid diagram.

Dependencies on other people's files (all may still be stubs during the build):
core.llm.chat_json (A), core.db (D), core.events (D), core.settings (D).
They are called defensively: a stub or failure degrades the run (screening
becomes 'uncertain'), it never crashes it."""

from __future__ import annotations

import sys
import uuid
from typing import Any, Callable

from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from features.apis import openalex
from features.snowball_schemas import Candidate, Screen

DEFAULT_MAX_DEPTH = 1
MAX_DEPTH_LIMIT = 2
DEFAULT_MAX_CANDIDATES = 30
MAX_CANDIDATES_LIMIT = 50
RECURSION_LIMIT = 100


class SnowballState(TypedDict, total=False):
    """The snowball graph state (Section 9)."""

    run_id: str
    queue: list[dict]  # [{paper: dict, depth: int}]
    seen: set[str]
    pending: list[Candidate]
    results: list[Candidate]
    max_depth: int
    max_candidates: int
    log: list[str]
    # internal helpers
    current: dict  # the seed popped by pick_seed
    decisions: list[dict]  # screening decisions for this batch
    screened_rows: list[dict]  # DB rows (with decision/reason) for ALL batches so far
    library: set[str]  # DOIs/OpenAlex ids already in the library (read once per run)


def _get_setting(key: str, default: str) -> str:
    """core.settings.get_setting (Person D's), defaulting safely if still a stub."""
    from core import settings

    try:
        value = settings.get_setting(key, default)
        return value if value is not None else default
    except Exception:
        return default


def _log_event(event_type: str, detail: dict) -> None:
    """core.events.log_event (Person D's). Never raise."""
    from core import events

    try:
        events.log_event(event_type, detail)
    except Exception:
        pass


def _library_keys() -> set[str]:
    """DOIs + OpenAlex ids of papers already in the library (skipped candidates)."""
    from core import db

    try:
        papers = db.list_papers()
    except Exception:
        return set()
    keys: set[str] = set()
    for paper in papers:
        for field in ("doi", "openalex_id"):
            value = paper.get(field)
            if value:
                keys.add(str(value).strip().lower().removeprefix("https://doi.org/"))
    return keys


def _db_insert(table: str, rows: list[dict]) -> None:
    """Insert rows via core.db.get_client in one request. Never raise."""
    from core import db

    if not rows:
        return
    try:
        db.get_client().table(table).insert(rows).execute()
    except Exception as exc:  # noqa: BLE001 — persistence is best effort
        print(f"[snowball] insert into {table} failed: {exc}", file=sys.stderr)


def _chat_json(messages: list[dict], schema: type) -> Any:
    """core.llm.chat_json (Person A's); may raise LLMError or be a stub."""
    from core import llm

    return llm.chat_json(messages, schema)


def _work_id(work: dict) -> str | None:
    """The W... id of an OpenAlex work dict."""
    work_id = work.get("id")
    return work_id.rsplit("/", 1)[-1] if work_id else None


def _work_doi(work: dict) -> str | None:
    """The bare DOI of an OpenAlex work dict."""
    doi = work.get("doi")
    return doi.removeprefix("https://doi.org/") if doi else None


def _work_oa_url(work: dict) -> str | None:
    """The open-access url, if any."""
    oa = work.get("open_access") or {}
    return oa.get("oa_url") or None


def _screen_one(candidate: Candidate, criteria: str, language: str) -> Screen:
    """Screen one candidate against the inclusion criteria via chat_json.

    No abstract -> uncertain / 'No abstract available'. A chat_json failure or
    stub also degrades to uncertain rather than crashing the run."""
    if not candidate.abstract:
        return Screen(
            decision="uncertain",
            reason="No abstract available",
            criteria_met=[],
            criteria_failed=[],
        )
    language_name = "Bahasa Melayu" if language == "BM" else "English"
    system = (
        "You are screening papers for a PhD literature review. Judge ONLY from the "
        "title, abstract and year given. If the abstract is too vague to tell, say "
        "'uncertain'. The reason must be one sentence in "
        f"{language_name} and must mention which inclusion criterion it relates to. "
        "Never invent information not present in the abstract."
    )
    user = (
        f"Inclusion criteria: {criteria}\n\n"
        f"Title: {candidate.title}\n"
        f"Year: {candidate.year}\n"
        f"Abstract: {candidate.abstract}\n"
    )
    try:
        return _chat_json(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            Screen,
        )
    except Exception:
        return Screen(
            decision="uncertain",
            reason="Screening could not be completed for this paper",
            criteria_met=[],
            criteria_failed=[],
        )


def pick_seed(state: SnowballState) -> dict:
    """Pop the next item from the queue."""
    queue = list(state["queue"])
    if not queue:
        return {}
    item = queue.pop(0)
    title = item["paper"].get("title", "?")
    return {
        "queue": queue,
        "pending": [],
        "current": item,
        "log": state["log"] + [f"Fetching neighbours of “{title}”"],
    }


def fetch_neighbours(state: SnowballState) -> dict:
    """Backward + forward OpenAlex lookup for the current seed; fill pending."""
    item = state.get("current") or {}
    seed = item.get("paper", {})
    depth = item.get("depth", 0)
    seen = set(state["seen"])
    library = state.get("library")
    if library is None:
        library = _library_keys()
    results = list(state["results"])

    identifier = seed.get("openalex_id") or seed.get("doi")
    seed_title = seed.get("title")
    candidates: list[Candidate] = []

    def add_works(works: list[dict], direction: str) -> None:
        for work in works:
            work_id = _work_id(work)
            if not work_id or work_id in seen:
                continue
            doi = _work_doi(work)
            if (doi and doi.lower() in library) or (work_id.lower() in library):
                continue
            if len(results) + len(candidates) >= state["max_candidates"]:
                return
            seen.add(work_id)
            candidates.append(
                Candidate(
                    openalex_id=work_id,
                    doi=doi,
                    title=work.get("title"),
                    year=work.get("publication_year"),
                    abstract=openalex.rebuild_abstract(work.get("abstract_inverted_index")),
                    oa_url=_work_oa_url(work),
                    direction=direction,
                    seed_title=seed_title,
                    depth=depth + 1,
                )
            )

    if identifier:
        add_works(openalex.get_referenced_works(identifier), "references")
        add_works(openalex.get_citing_works(identifier, limit=25), "cited_by")

    log = state["log"] + [f"Found {len(candidates)} new papers around “{seed_title or identifier}”"]
    return {"seen": seen, "pending": candidates, "log": log}


def screen(state: SnowballState) -> dict:
    """Screen every pending candidate against the inclusion criteria."""
    criteria = _get_setting("inclusion_criteria", "")
    language = _get_setting("language", "EN")
    screened: list[Candidate] = []
    decisions: list[dict] = []
    for candidate in state["pending"]:
        screen_result = _screen_one(candidate, criteria, language)
        decisions.append(
            {
                "decision": screen_result.decision,
                "reason": screen_result.reason,
                "criteria_met": screen_result.criteria_met,
                "criteria_failed": screen_result.criteria_failed,
            }
        )
        screened.append(candidate)
    return {"pending": screened, "decisions": decisions}


def decide_follow(state: SnowballState) -> dict:
    """Save screened candidates, follow includes (within max_depth), log a line."""
    queue = list(state["queue"])
    results = list(state["results"])
    decisions = state.get("decisions", [])
    max_depth = state["max_depth"]
    log = list(state["log"])

    rows = []
    counts = {"include": 0, "exclude": 0, "uncertain": 0}
    for candidate, decision in zip(state["pending"], decisions):
        results.append(candidate)
        decision_text = decision["decision"]
        counts[decision_text] = counts.get(decision_text, 0) + 1
        rows.append(
            {
                "run_id": state["run_id"],
                "openalex_id": candidate.openalex_id,
                "doi": candidate.doi,
                "title": candidate.title,
                "year": candidate.year,
                "abstract": candidate.abstract,
                "oa_url": candidate.oa_url,
                "direction": candidate.direction,
                "seed_title": candidate.seed_title,
                "depth": candidate.depth,
                "decision": decision_text,
                "reason": decision["reason"],
            }
        )
        if decision_text == "include" and candidate.depth < max_depth:
            queue.append({"paper": candidate.model_dump(), "depth": candidate.depth})

    _db_insert("snowball_candidates", rows)
    log.append(
        f"Screened {len(rows)} papers ({counts['include']} include, "
        f"{counts['exclude']} exclude, {counts['uncertain']} uncertain)"
    )
    return {
        "queue": queue,
        "results": results,
        "log": log,
        "pending": [],
        "decisions": [],
        # Accumulate: overwriting kept only the last seed's decisions, so earlier
        # candidates came back without decision/reason (and no Accept button).
        "screened_rows": list(state.get("screened_rows") or []) + rows,
    }


def _should_continue(state: SnowballState) -> str:
    """Loop while there is a seed to process and the candidate budget remains."""
    if state["queue"] and len(state["results"]) < state["max_candidates"]:
        return "pick_seed"
    return END


def build_graph() -> Any:
    """Compile the snowball StateGraph (exposed for the Mermaid diagram)."""
    graph = StateGraph(SnowballState)
    graph.add_node("pick_seed", pick_seed)
    graph.add_node("fetch_neighbours", fetch_neighbours)
    graph.add_node("screen", screen)
    graph.add_node("decide_follow", decide_follow)
    graph.add_edge(START, "pick_seed")
    graph.add_edge("pick_seed", "fetch_neighbours")
    graph.add_edge("fetch_neighbours", "screen")
    graph.add_edge("screen", "decide_follow")
    graph.add_conditional_edges("decide_follow", _should_continue, ["pick_seed", END])
    return graph.compile()


def get_mermaid_diagram() -> str:
    """The graph's Mermaid diagram, for the Discover tab demo."""
    return build_graph().get_graph().draw_mermaid()


def run_snowball(
    seeds: list[dict],
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    on_update: Callable[[dict], None] | None = None,
) -> dict:
    """Run the snowball graph. seeds: [{title, doi or openalex_id}].

    max_depth is clamped to 1..2 and max_candidates to 1..50 — the real limits,
    enforced in code. on_update, if given, receives every graph update (for the
    live progress log). Returns {'run_id': ..., 'results': [...], 'log': [...]}.
    """
    max_depth = max(1, min(int(max_depth), MAX_DEPTH_LIMIT))
    max_candidates = max(1, min(int(max_candidates), MAX_CANDIDATES_LIMIT))

    run_id = str(uuid.uuid4())
    _db_insert(
        "snowball_runs",
        [{"id": run_id, "params": {"max_depth": max_depth, "max_candidates": max_candidates}}],
    )

    initial: SnowballState = {
        "run_id": run_id,
        "queue": [{"paper": seed, "depth": 0} for seed in seeds],
        "seen": set(),
        "pending": [],
        "results": [],
        "max_depth": max_depth,
        "max_candidates": max_candidates,
        "log": [f"Starting snowball run with {len(seeds)} seed paper(s)"],
        "screened_rows": [],
        "library": _library_keys(),  # once per run, not once per seed
    }

    final: dict = dict(initial)
    graph = build_graph()
    for update in graph.stream(initial, config={"recursion_limit": RECURSION_LIMIT}):
        for node_values in update.values():
            if isinstance(node_values, dict):
                final.update(node_values)
        if on_update is not None:
            try:
                on_update(update)
            except Exception:
                pass

    # Results are the screened candidate rows (they carry decision + reason).
    results = [
        c.model_dump() if isinstance(c, Candidate) else dict(c) for c in final.get("results", [])
    ]
    decisions_by_id: dict[str, dict] = {}
    for row in final.get("screened_rows", []) or []:
        if row.get("openalex_id"):
            decisions_by_id[row["openalex_id"]] = row
    counts = {"include": 0, "exclude": 0, "uncertain": 0}
    for result in results:
        row = decisions_by_id.get(result.get("openalex_id") or "")
        if row:
            result["decision"] = row["decision"]
            result["reason"] = row["reason"]
            counts[row["decision"]] = counts.get(row["decision"], 0) + 1
    # One usage event per run (not per batch), with the run's totals.
    _log_event("snowball_run", {"run_id": run_id, **counts, "total": len(results)})
    return {
        "run_id": run_id,
        "results": results,
        "log": final.get("log", []),
    }
