"""Citation graph over her library papers (Connections view). Owner: Person C.

Builds an Obsidian-style graph of how her uploaded papers relate, WITHOUT any LLM
calls: resolve each paper on OpenAlex (DOI, else title search >= 90
token_set_ratio), read referenced_works, then compute direct-citation edges,
shared-reference links and "missing key papers" (works cited by several of her
papers that she doesn't have).

All OpenAlex access goes through features/apis/openalex.py (timeouts, retries,
cache, mailto). Papers read via core.db.list_papers. The built graph and the
paper->OpenAlex resolution are cached via core.cache, keyed by the sorted paper
IDs + parameters, so the cache refreshes when papers change. Never raises to the
UI: problem papers become unresolved nodes."""

from __future__ import annotations

import hashlib

from rapidfuzz.fuzz import token_set_ratio

from core import db
from core.cache import cache_get_json, cache_set_json
from core.text_utils import normalise
from features.apis import openalex
from features.citation_graph_schemas import (
    TITLE_MATCH_THRESHOLD,
    CitationGraph,
    GraphEdge,
    GraphNode,
)

LABEL_MAX_CHARS = 38


def _work_id(work: dict) -> str | None:
    """The bare W... id of an OpenAlex work."""
    url = work.get("id")
    return url.rsplit("/", 1)[-1] if url else None


def _short_label(title: str | None, year: int | None) -> str:
    """Short 'title (year)' label for the graph node."""
    text = (title or "Untitled").strip()
    if len(text) > LABEL_MAX_CHARS:
        text = text[: LABEL_MAX_CHARS - 1].rstrip() + "…"
    return f"{text} ({year})" if year else text


def _resolve_paper(paper: dict, resolution_cache: dict) -> dict | None:
    """Resolve one library paper to an OpenAlex work dict, or None.

    DOI first (exact); otherwise title search with token_set_ratio >= 90 on
    normalised titles. Results are memoised per paper_id for the whole build."""
    paper_id = paper["id"]
    if paper_id in resolution_cache:
        return resolution_cache[paper_id]

    work: dict | None = None
    try:
        doi = paper.get("doi")
        if doi:
            work = openalex.get_work(doi)
        if work is None:
            title = (paper.get("title") or "").strip()
            if title:
                best: dict | None = None
                best_score = 0.0
                for candidate in openalex.search_works(title, per_page=5):
                    candidate_title = (candidate.get("title") or "").strip()
                    if not candidate_title:
                        continue
                    score = token_set_ratio(normalise(title), normalise(candidate_title))
                    if score > best_score:
                        best, best_score = candidate, score
                if best is not None and best_score >= TITLE_MATCH_THRESHOLD:
                    work = best
    except Exception:  # noqa: BLE001 — an OpenAlex error marks the paper unresolved
        work = None
    resolution_cache[paper_id] = work
    return work


def _resolve_all(papers: list[dict]) -> tuple[dict[str, dict], dict[str, dict]]:
    """Resolve every paper. Returns (paper_id -> work dict, paper_id -> None for
    unresolved). Uses the persistent cache so repeat builds make no calls."""
    key = "citation_graph:resolution:" + _cache_fingerprint([p["id"] for p in papers])
    cached = cache_get_json(key)
    resolution_cache: dict = {
        entry["paper_id"]: entry["work"] for entry in (cached or []) if entry.get("paper_id")
    }
    for paper in papers:
        _resolve_paper(paper, resolution_cache)
    cache_set_json(
        key,
        [
            {"paper_id": paper_id, "work": work}
            for paper_id, work in resolution_cache.items()
            if paper_id
        ],
    )
    resolved = {pid: work for pid, work in resolution_cache.items() if work}
    return resolved, {pid: None for pid in resolution_cache if not resolution_cache[pid]}


def _cache_fingerprint(paper_ids: list[str], **params) -> str:
    """Stable fingerprint of the library + parameters, for cache keys."""
    payload = ",".join(sorted(paper_ids)) + "|" + repr(sorted(params.items()))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _paper_keys(papers: list[dict]) -> list[str]:
    """Per-paper cache identity: id + DOI + title, so editing a paper refreshes the graph."""
    return [f"{p['id']}:{p.get('doi') or ''}:{p.get('title') or ''}" for p in papers]


def _graph_cache_key(papers: list[dict], **params) -> str:
    return "citation_graph:graph:" + _cache_fingerprint(_paper_keys(papers), **params)


def _reference_ids(work: dict) -> set[str]:
    """Bare W... ids from a work's referenced_works list."""
    return {ref.rsplit("/", 1)[-1] for ref in work.get("referenced_works") or [] if ref}


def build_citation_graph(
    min_shared: int = 2, min_cited_by: int = 2, max_missing: int = 15
) -> CitationGraph:
    """Build the citation graph for her library. No LLM calls. Never raises.

    min_shared: shared refs needed for a dashed shared-reference link.
    min_cited_by: of her papers needed for a missing paper to count as 'key'.
    max_missing: how many missing key papers to keep (top by count).

    A built graph is cached (keyed by the library's ids/DOIs/titles + parameters):
    a cache hit makes no OpenAlex calls and logs no event."""
    try:
        papers = _library_papers()
    except Exception:
        papers = []

    params = {"min_shared": min_shared, "min_cited_by": min_cited_by, "max_missing": max_missing}
    cache_key = _graph_cache_key(papers, **params)
    cached = cache_get_json(cache_key)
    if cached:
        try:
            return CitationGraph.model_validate(cached)
        except Exception:  # noqa: BLE001 — stale/damaged entry: rebuild below
            pass

    graph = _build_fresh(papers, min_shared, min_cited_by, max_missing)
    try:
        cache_set_json(cache_key, graph.model_dump())
    except Exception:  # noqa: BLE001 — caching is best effort
        pass

    from core.events import log_event

    try:
        log_event("graph_built", dict(graph.stats))  # only when actually built
    except Exception:  # noqa: BLE001
        pass
    return graph


def _build_fresh(
    papers: list[dict], min_shared: int, min_cited_by: int, max_missing: int
) -> CitationGraph:
    """Build the graph from OpenAlex data (the uncached path of build_citation_graph)."""
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []
    unresolved_count = 0

    # Resolve every paper to OpenAlex (DOI first, else title match >= 90).
    # _resolve_all drives resolution once and persists it in the cache.
    resolved, _unresolved = _resolve_all(papers)

    # --- Library nodes -------------------------------------------------------
    work_by_paper: dict[str, dict] = {}
    openalex_id_by_paper: dict[str, str] = {}
    for paper in papers:
        paper_id = paper["id"]
        work = resolved.get(paper_id)
        if work is None:
            unresolved_count += 1
            nodes.append(
                GraphNode(
                    id=paper_id,
                    label=_short_label(paper.get("title"), paper.get("year"))
                    + " — Not found in OpenAlex",
                    title=paper.get("title") or "Not found in OpenAlex",
                    year=paper.get("year"),
                    kind="unresolved",
                    language=paper.get("language"),
                    cited_by_count_in_library=0,
                    doi=paper.get("doi"),
                    oa_url=None,
                )
            )
            continue
        work_id = _work_id(work)
        if not work_id:
            continue
        work_by_paper[paper_id] = work
        openalex_id_by_paper[paper_id] = work_id
        nodes.append(
            GraphNode(
                id=paper_id,
                label=_short_label(paper.get("title"), paper.get("year")),
                title=paper.get("title") or (work.get("title") or ""),
                year=paper.get("year") or work.get("publication_year"),
                kind="library",
                language=paper.get("language"),
                cited_by_count_in_library=0,
                doi=paper.get("doi"),
                oa_url=(work.get("open_access") or {}).get("oa_url"),
            )
        )

    # --- Direct citation edges: X -> Y when Y's ID is in X's referenced_works --
    library_ids = set(openalex_id_by_paper.values())
    paper_by_openalex_id = {wid: pid for pid, wid in openalex_id_by_paper.items()}
    direct_citations = 0
    for paper_id, work in work_by_paper.items():
        for ref_id in _reference_ids(work):
            if ref_id in library_ids:
                edges.append(
                    GraphEdge(
                        source=paper_id, target=paper_by_openalex_id[ref_id], kind="cites", weight=1
                    )
                )
                direct_citations += 1

    # --- Shared-reference links: undirected, weight = number of shared refs ---
    ref_sets = {pid: _reference_ids(work) for pid, work in work_by_paper.items()}
    shared_links = 0
    paper_ids_sorted = sorted(work_by_paper)
    for i, pid_a in enumerate(paper_ids_sorted):
        for pid_b in paper_ids_sorted[i + 1 :]:
            shared = ref_sets[pid_a] & ref_sets[pid_b]
            if len(shared) >= min_shared:
                edges.append(
                    GraphEdge(source=pid_a, target=pid_b, kind="shared_refs", weight=len(shared))
                )
                shared_links += 1

    # --- Missing key papers: cited by >= min_cited_by papers, not in library ---
    counts: dict[str, int] = {}
    citing_papers: dict[str, list[str]] = {}
    for paper_id, refs in ref_sets.items():
        for ref_id in refs:
            if ref_id in library_ids:
                continue
            counts[ref_id] = counts.get(ref_id, 0) + 1
            citing_papers.setdefault(ref_id, []).append(paper_id)
    missing_ids = [
        wid for wid, count in counts.items() if count >= min_cited_by and wid not in library_ids
    ]
    missing_ids.sort(key=lambda wid: -counts[wid])
    missing_ids = missing_ids[:max_missing]

    for wid in missing_ids:
        try:
            work = openalex.get_work(wid)
        except Exception:
            work = None
        if work is None:
            work = {"id": f"https://openalex.org/{wid}"}
        title = work.get("title") or "Untitled work"
        year = work.get("publication_year")
        nodes.append(
            GraphNode(
                id=wid,
                label=_short_label(title, year),
                title=title,
                year=year,
                kind="missing",
                language=None,
                cited_by_count_in_library=counts[wid],
                doi=openalex.to_simple(work)["doi"],
                oa_url=(work.get("open_access") or {}).get("oa_url"),
            )
        )
        for paper_id in citing_papers[wid]:
            edges.append(GraphEdge(source=paper_id, target=wid, kind="cites_missing", weight=1))

    # --- Node sizes: how many of her papers cite each library node ------------
    cited_in_library = {node.id: 0 for node in nodes}
    for edge in edges:
        if edge.kind in ("cites", "cites_missing") and edge.target in cited_in_library:
            cited_in_library[edge.target] += 1
    for node in nodes:
        node.cited_by_count_in_library = cited_in_library[node.id]

    return CitationGraph(
        nodes=nodes,
        edges=edges,
        stats={
            "papers": len(papers),
            "direct_citations": direct_citations,
            "shared_links": shared_links,
            "unresolved": unresolved_count,
        },
    )


def _library_papers() -> list[dict]:
    """Active uploaded + accepted papers (the Library tab's notion of 'her papers')."""
    papers = db.list_papers()
    return [
        p for p in papers if p.get("status") != "rejected" and (p.get("title") or p.get("filename"))
    ]


def accept_missing_paper(work_id: str, cited_by: int | None = None) -> str:
    """Accept a missing key paper as a suggestion. Reuses the same save path as
    Discover (papers row with source='suggested', status='accepted') so the row
    shows up in the Library tab's 'Suggested — no PDF yet' section.

    `cited_by` is how many of her papers cite it, when the caller already knows (the
    graph does); otherwise it is counted from OpenAlex. The DOI is stored bare
    ("10.x/y"), like every other papers row, so duplicate checks match.

    Returns the new paper id (or the existing id if it was already in the library).
    Raises db.DBError on a database failure — the UI turns that into st.error."""
    work = openalex.get_work(work_id)
    simple = openalex.to_simple(work or {})
    candidate = {
        "title": simple["title"],
        "year": simple["year"],
        "doi": simple["doi"],
        "openalex_id": work_id,
    }

    # Same dedup + insert path as ui/tab_discover._save_decision: never insert a
    # paper that already exists (by DOI or OpenAlex ID).
    existing = _already_in_library(candidate)
    if existing is not None:
        return str(existing["id"])

    count = cited_by if cited_by is not None else _citing_count_for(work_id)
    paper_id = db.insert_paper(
        {
            "title": candidate["title"],
            "authors": None,
            "year": candidate["year"],
            "doi": candidate["doi"],
            "openalex_id": work_id,
            "language": "OTHER",
            "source": "suggested",
            "status": "accepted",
            "suggestion_reason": f"Cited by {count} of your papers",
            "filename": None,
        }
    )
    from core.events import log_event

    try:
        log_event(
            "graph_missing_accepted",
            {"openalex_id": work_id, "paper_id": paper_id, "cited_by": count},
        )
    except Exception:
        pass
    return paper_id


def _already_in_library(candidate: dict) -> dict | None:
    """Existing papers row matching the candidate's DOI or OpenAlex id, if any."""
    doi = (candidate.get("doi") or "").lower()
    openalex_id = (candidate.get("openalex_id") or "").lower()
    for paper in db.list_papers():
        if doi and (paper.get("doi") or "").lower() == doi:
            return paper
        if openalex_id and (paper.get("openalex_id") or "").lower() == openalex_id:
            return paper
    return None


def _citing_count_for(work_id: str) -> int:
    """How many of her papers reference this work (for the suggestion reason)."""
    try:
        papers = _library_papers()
    except Exception:
        return 0
    count = 0
    for paper in papers:
        doi = paper.get("doi") or paper.get("openalex_id")
        if not doi:
            continue
        work = openalex.get_work(doi)
        if work and work_id in _reference_ids(work):
            count += 1
    return count
