"""Feature 2: Reference checker pipeline (parsing, lookups, classification). Owner: Person B."""

from __future__ import annotations

import re
import sys

from features.references_schemas import CitationKey

# ---------------------------------------------------------------------------
# In-text citation regexes (Section 6 step 5)
# ---------------------------------------------------------------------------

# A name chunk: "Smith", "Smith-Lee", "Ahmad Faizal" (multi-word Malay names),
# optionally followed by "et al." with optional trailing dot.
_NAME = r"[A-Z][\w'\-]*(?:\s+[A-Z][\w'\-]*)*"
_ETAL = r"(?:\s+et\s+al\.?)?"

_YEAR = r"(?:\d{4}[a-z]?|n\.d\.?)"

# Parenthetical citation: (Smith, 2020), (Smith & Lee, 2020),
# (Smith et al., 2020a; Lee, 2019). We capture any paren group and parse
# each ";"-separated segment as "<authors>, <year>".
_PAREN_ANY_RE = re.compile(r"\(([^()]*)\)")
# Optional locator after the year: (Smith, 2020, p. 5) / (Smith, 2020, pp. 3-4) / para. 2
_LOCATOR = r"(?:\s*,\s*(?:p|pp|para|chap|ch)\.?\s*[\d\-–]+)?"
_SEGMENT_RE = re.compile(rf"^(.*?)[,\s]+({_YEAR}){_LOCATOR}$")
# Words that start a sentence or a parenthetical, not a surname: "As Lee (2019)", "(see Lee, 2019)".
_LEADING_WORDS_RE = re.compile(
    r"^(?:(?:as|in|see|also|by|and|but|while|whereas|unlike|like|following|according\s+to|"
    r"e\.g\.,?|cf\.)\s+)+",
    re.IGNORECASE,
)

# Narrative citation: Smith (2020), Smith et al. (2020), Ahmad Faizal (2019)
_NARRATIVE_RE = re.compile(rf"\b({_NAME}{_ETAL})\s*\(({_YEAR})\)")

_YEAR_RE = re.compile(r"\d{4}[a-z]?|n\.d\.?")


def _norm_name(name: str) -> str:
    """Lowercase, strip punctuation and collapse whitespace for matching."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", name)).strip().lower()


def _split_authors(fragment: str) -> list[str]:
    """Split 'Smith & Lee' / 'Smith and Lee' / 'Ahmad dan Lee' into author chunks.

    Word boundaries matter: 'Holland', 'Ferdinand' and 'Candy' must stay whole."""
    parts = re.split(r"\s*(?:&|\band\b|\bdan\b)\s*", fragment)
    return [p.strip() for p in parts if p.strip()]


def _make_key(author_fragment: str, year: str, original: str) -> CitationKey:
    """Build a CitationKey, dropping 'et al.' and trailing initials."""
    author = _LEADING_WORDS_RE.sub("", author_fragment.strip())
    author = re.sub(r"\s*et\s+al\.?\s*$", "", author)
    author = re.sub(r"\s+\b[A-Z]\.$", "", author).strip()
    return CitationKey(surname=_norm_name(author), year=year.strip(), text=original)


def find_intext_apa(body_text: str) -> list[CitationKey]:
    """Find APA in-text citations: parenthetical (Smith, 2020), (Smith & Lee, 2020),
    (Smith et al., 2020a; Lee, 2019) and narrative Smith (2020) / Smith et al. (2020).
    Split on ";". Returns one CitationKey per (surname, year) pair.
    """
    keys: list[CitationKey] = []
    seen: set[tuple[str, str]] = set()

    def add(author_fragment: str, year: str, original: str) -> None:
        key = _make_key(author_fragment, year, original)
        if key.as_tuple() not in seen:
            seen.add(key.as_tuple())
            keys.append(key)

    for paren in _PAREN_ANY_RE.finditer(body_text):
        segments = [s.strip() for s in paren.group(1).split(";") if s.strip()]
        for segment in segments:
            seg_match = _SEGMENT_RE.match(segment)
            if not seg_match:
                continue
            authors_part, year = seg_match.group(1).strip(), seg_match.group(2)
            if not re.search(r"[A-Za-z]", authors_part):
                continue
            for author in _split_authors(authors_part):
                add(author, year, paren.group(0))

    for match in _NARRATIVE_RE.finditer(body_text):
        add(match.group(1), match.group(2), match.group(0))

    return keys


# Bracketed numbers at or above this are not citation numbers (e.g. a year "[2019]").
MAX_CITATION_NUMBER = 999


def find_intext_numeric(body_text: str) -> set[int]:
    """Find numeric citations [1], [1, 3], [2–5] and [2-5]; ranges are expanded.

    Numbers above MAX_CITATION_NUMBER (years like [2019]) and ranges reaching past it
    are ignored, so they are never reported as missing references."""
    found: set[int] = set()
    for group in re.findall(r"\[([\d,\s\-–]+)\]", body_text):
        for part in group.split(","):
            part = part.strip()
            if not part:
                continue
            range_match = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", part)
            if range_match:
                lo, hi = int(range_match.group(1)), int(range_match.group(2))
                if 1 <= lo <= hi <= MAX_CITATION_NUMBER:
                    found.update(range(lo, hi + 1))
            elif part.isdigit() and 1 <= int(part) <= MAX_CITATION_NUMBER:
                found.add(int(part))
    return found


# A reference-list entry's own number: "[3] …", "(3) …", "3. …" or "3) …".
_ENTRY_NUMBER_RE = re.compile(r"^\s*(?:\[(\d{1,3})\]|\((\d{1,3})\)|(\d{1,3})[.)])\s+")


def reference_numbers(entries: list[str]) -> list[int]:
    """The citation number of each reference-list entry, in order.

    An entry's own label wins ("[3] Smith…"). Unlabelled entries get their position
    (1-based): Word's automatic list numbering isn't part of the paragraph text, so
    the position is the number the reader sees."""
    numbers: list[int] = []
    for position, entry in enumerate(entries, start=1):
        match = _ENTRY_NUMBER_RE.match(entry)
        label = next((int(g) for g in match.groups() if g), None) if match else None
        numbers.append(label if label is not None else position)
    return numbers


def compare_numeric(cited: set[int], numbers: list[int]) -> tuple[list[int], list[int]]:
    """Numeric-style cross-check. Returns (cited numbers with no list entry, sorted;
    indexes of list entries never cited)."""
    available = set(numbers)
    missing = sorted(n for n in cited if n not in available)
    not_cited = [index for index, number in enumerate(numbers) if number not in cited]
    return missing, not_cited


# ---------------------------------------------------------------------------
# In-text <-> reference list comparison
# ---------------------------------------------------------------------------


def _author_tokens(ref_authors: list[str], raw: str) -> set[str]:
    """All normalised name tokens for a reference, for fuzzy Malay-name matching.

    If no parsed authors exist, fall back to the tokens of the leading words of
    the raw string (which in APA style start with the authors).
    """
    tokens: set[str] = set()
    for author in ref_authors:
        tokens.update(_norm_name(author).split())
    if not tokens and raw:
        # leading ~60 chars of the raw entry usually contain the author names
        tokens.update(_norm_name(raw[:60]).split())
    return tokens


def reference_keys(parsed_refs: list) -> list[tuple[tuple[str, str], object]]:
    """Build matchable keys from parsed references (ParsedRef objects).

    Returns a list of (key_tuple, parsed_ref) where key_tuple is
    (normalised first-author surname, year incl. suffix).
    """
    keys: list[tuple[tuple[str, str], object]] = []
    for ref in parsed_refs:
        surname = _norm_name(ref.first_author_surname or "")
        year = (ref.year or "n.d.").strip()
        keys.append(((surname, year), ref))
    return keys


def compare(
    intext_keys: list[CitationKey], ref_keys: list[tuple[tuple[str, str], object]]
) -> tuple[list[CitationKey], list[object]]:
    """Compare in-text citations with reference-list entries.

    Returns (intext_missing_from_list, list_not_cited). For Malay names, if the
    surname key doesn't match, any name token of the reference's authors counts
    as a match.
    """
    ref_tuples = {k for k, _ in ref_keys}
    ref_tokens: dict[tuple[str, str], set[str]] = {}
    for key, ref in ref_keys:
        authors = getattr(ref, "authors", []) or []
        raw = getattr(ref, "raw", "") or ""
        ref_tokens[key] = _author_tokens(authors, raw)

    missing: list[CitationKey] = []
    for cit in intext_keys:
        if cit.as_tuple() in ref_tuples:
            continue
        matched = False
        for key, _ in ref_keys:
            if cit.year == key[1] and cit.surname in ref_tokens.get(key, set()):
                matched = True
                break
        if not matched:
            missing.append(cit)

    cited_tuples: set[tuple[str, str]] = {c.as_tuple() for c in intext_keys}
    for cit in intext_keys:
        for key in ref_tuples:
            if key in cited_tuples:
                continue
            if cit.year == key[1] and cit.surname in ref_tokens.get(key, set()):
                cited_tuples.add(key)
                break

    not_cited = [ref for key, ref in ref_keys if key not in cited_tuples]
    return missing, not_cited


# ---------------------------------------------------------------------------
# Reference-section finder (Section 6 step 1)
# ---------------------------------------------------------------------------

_HEADING_RE = re.compile(
    r"^\s*(references?|reference\s+list|bibliography|rujukan|bibliografi)\s*:?\s*$",
    re.IGNORECASE,
)


def find_reference_section(paragraphs: list[str]) -> tuple[list[str], list[str]]:
    """Split paragraphs into (body_paragraphs, reference_entries).

    Uses the LAST paragraph matching (case-insensitive) References|Reference
    List|Bibliography|Rujukan|Bibliografi as the heading; everything after it
    (non-empty) is a reference entry, everything before is body text.
    """
    heading_idx = -1
    for i, para in enumerate(paragraphs):
        if _HEADING_RE.match(para.strip()):
            heading_idx = i
    if heading_idx == -1:
        return list(paragraphs), []
    body = [p for p in paragraphs[:heading_idx] if p.strip()]
    refs = [p.strip() for p in paragraphs[heading_idx + 1 :] if p.strip()]
    return body, refs


# ---------------------------------------------------------------------------
# APA format checks (Section 6 step 6) — exactly these three
# ---------------------------------------------------------------------------

_YEAR_IN_PARENS_RE = re.compile(r"\(\d{4}[a-z]?\)")
_DOI_URL_RE = re.compile(r"https?://(dx\.)?doi\.org/", re.IGNORECASE)


def format_checks_apa(reference_entries: list[str]) -> list[str]:
    """Run the 3 APA format checks on the reference list: alphabetical order by
    first author, a year in parentheses in every entry, DOIs as https://doi.org/...
    Returns a list of human-readable issue strings.
    """
    issues: list[str] = []

    # 1. Alphabetical order by first author surname (strip leading punctuation).
    cleaned = [re.sub(r"^\W+", "", entry).strip().lower() for entry in reference_entries]
    for i in range(1, len(cleaned)):
        if cleaned[i - 1] > cleaned[i]:
            prev_first = reference_entries[i - 1].strip()[:60]
            issues.append(
                "Reference list is not in alphabetical order: "
                f'"{prev_first}..." appears before "{reference_entries[i].strip()[:60]}...".'
            )
            break  # report the first out-of-order pair only

    # 2. Every entry has a year in parentheses.
    for entry in reference_entries:
        if not _YEAR_IN_PARENS_RE.search(entry):
            issues.append(
                f'Entry has no year in parentheses: "{entry.strip()[:60]}...".'
                if len(entry.strip()) > 60
                else f'Entry has no year in parentheses: "{entry.strip()}".'
            )

    # 3. DOIs written as https://doi.org/...
    for entry in reference_entries:
        if "doi" in entry.lower() and "10." in entry and not _DOI_URL_RE.search(entry):
            issues.append(f'DOI not written as https://doi.org/... in: "{entry.strip()[:60]}...".')

    return issues


# ---------------------------------------------------------------------------
# Parsing references with the LLM (Section 6 step 2)
# ---------------------------------------------------------------------------

DOI_RE = re.compile(r"10\.\d{4,9}/\S+")
_BATCH_SIZE = 10

_LOOKUP_NOT_FOUND = (
    "Not found in Crossref or OpenAlex — may be a book, thesis, local journal or "
    "grey literature. Please check manually."
)


def extract_doi(text: str) -> str | None:
    """Regex-extract the first DOI, stripping trailing punctuation."""
    match = DOI_RE.search(text)
    if not match:
        return None
    return match.group(0).rstrip(".,;:)")


def parse_references(batch: list[str]) -> list:
    """Parse reference strings with chat_json in batches of 10 into ParsedRef;
    regex-extract DOIs (10\\.\\d{4,9}/\\S+, strip trailing punctuation) and prefer
    the regex result over the LLM's."""
    from core.llm import chat_json
    from core.schemas import ParsedRef
    from features.references_schemas import ParsedRefList

    messages = [
        {
            "role": "system",
            "content": (
                "You parse academic reference list entries. For each entry extract: "
                "first_author_surname, authors (list), year (keep suffixes like '2020a'), "
                "title, venue, doi. Reply with ONLY valid JSON matching the schema. "
                "No markdown, no commentary."
            ),
        },
        {"role": "user", "content": "\n".join(f"{i + 1}. {r}" for i, r in enumerate(batch))},
    ]
    result = chat_json(messages, ParsedRefList)
    if len(result.items) != len(batch):
        # A skipped or merged entry would shift every later raw string onto the wrong
        # parse; the caller falls back to raw-only entries for this batch instead.
        raise ValueError(
            f"LLM returned {len(result.items)} parsed references for {len(batch)} entries"
        )
    parsed: list[ParsedRef] = []
    for raw, ref in zip(batch, result.items):
        ref.raw = raw
        regex_doi = extract_doi(raw)
        if regex_doi:
            ref.doi = regex_doi  # the regex result wins over the LLM's
        parsed.append(ref)
    return parsed


def parse_all_references(entries: list[str]) -> list:
    """Parse the whole reference list in batches of 10."""
    from core.schemas import ParsedRef

    parsed: list = []
    for start in range(0, len(entries), _BATCH_SIZE):
        batch = entries[start : start + _BATCH_SIZE]
        try:
            parsed.extend(parse_references(batch))
        except Exception:
            # Never let one bad batch break the run: keep raw-only entries.
            for raw in batch:
                parsed.append(ParsedRef(raw=raw, doi=extract_doi(raw)))
    return parsed


# ---------------------------------------------------------------------------
# Lookup + classification (Section 6 steps 3-4)
# ---------------------------------------------------------------------------


_SOURCE_LABEL = {"crossref": "Crossref", "openalex": "OpenAlex"}


def _simple_of(candidate: dict) -> dict:
    """The flattened {title, year, doi, authors} view of a Crossref or OpenAlex item."""
    simple = candidate.get("_simple")
    if simple is None:
        from features.apis.crossref import to_simple

        simple = to_simple(candidate)
    return simple


def _best_candidate(ref, candidates: list[dict]) -> tuple[object | None, float]:
    """Pick the candidate whose title best matches the reference's (title_score)."""
    from core.text_utils import title_score

    best, best_score = None, -1.0
    for cand in candidates:
        score = title_score(ref.title, _simple_of(cand).get("title"))
        if score > best_score:
            best, best_score = cand, score
    return best, best_score


def lookup_reference(ref) -> tuple[object | None, float]:
    """Look a reference up: DOI → Crossref; otherwise Crossref bibliographic
    search; still poor → OpenAlex search_works.
    Returns (best_candidate, score). OpenAlex candidates carry `_simple` (their
    flattened view) and `_source="openalex"` so classify() reads them correctly."""
    from features.apis import crossref, openalex

    candidates: list[dict] = []
    if ref.doi:
        by_doi = crossref.get_by_doi(ref.doi)
        if by_doi:
            candidates = [by_doi]
    if not candidates:
        query = " ".join(
            str(part) for part in [ref.title, (ref.authors or [None])[0], ref.year] if part
        )
        candidates = crossref.search_bibliographic(query, rows=3) if query else []
    best, score = _best_candidate(ref, candidates)
    if (best is None or score < 75) and ref.title:
        try:
            oa_candidates = [
                {**work, "_simple": openalex.to_simple(work), "_source": "openalex"}
                for work in openalex.search_works(ref.title)
            ]
            oa_best, oa_score = _best_candidate(ref, oa_candidates)
            if oa_score > score:
                best, score = oa_best, oa_score
        except Exception:  # noqa: BLE001 — OpenAlex is only a fallback
            pass
    return best, score


def classify(ref, candidate: dict | None) -> dict:
    """Score candidate vs ref with title_score (normalised titles) and apply the
    thresholds: >=90 verified/mismatch (compare year+DOI), 75-89 possible_match,
    <75 not_found (never say a reference is fake).

    Returns a dict: {status, issue, matched, score}."""
    from core.text_utils import title_score

    if candidate is None:
        return {"status": "not_found", "issue": _LOOKUP_NOT_FOUND, "matched": None, "score": None}

    simple = _simple_of(candidate)
    source = candidate.get("_source", "crossref")
    source_label = _SOURCE_LABEL.get(source, source)
    cand_title = simple.get("title") or ""
    score = title_score(ref.title, cand_title)
    matched = {
        "title": cand_title or None,
        "year": simple.get("year"),
        "doi": simple.get("doi"),
        "url": candidate.get("URL") or simple.get("url"),
        "source": source,
    }

    if score >= 90:
        issues: list[str] = []
        ref_year = str(ref.year or "").strip()
        cand_year = str(simple.get("year") or "")
        if ref_year and cand_year and ref_year != cand_year:
            issues.append(f"Year is {ref_year} in your list but {cand_year} in {source_label}")
        ref_doi = (ref.doi or "").lower().rstrip(".")
        cand_doi = (simple.get("doi") or "").lower()
        if ref_doi and cand_doi and ref_doi != cand_doi:
            issues.append(f"DOI is {ref_doi} in your list but {cand_doi} in {source_label}")
        if issues:
            return {
                "status": "mismatch",
                "issue": "; ".join(issues) + ".",
                "matched": matched,
                "score": score,
            }
        return {"status": "verified", "issue": None, "matched": matched, "score": score}
    if score >= 75:
        return {
            "status": "possible_match",
            "issue": f'Please check: closest match is "{cand_title}" ({simple.get("year")}).',
            "matched": matched,
            "score": score,
        }
    return {"status": "not_found", "issue": _LOOKUP_NOT_FOUND, "matched": None, "score": score}


def _apply_repair_result(ref, verdict: dict, repair) -> dict:
    """Re-check the repair agent's proposal with the same thresholds.

    The agent proposes; code decides. A web-only match can only become
    'found_online' (score >= 90), never 'verified'. On any disagreement or
    failure, keep our own verdict."""
    from core.text_utils import title_score

    if getattr(repair, "status", None) == "not_found" or not getattr(repair, "matched", None):
        return verdict  # agent found nothing better — keep ours
    matched = repair.matched or {}
    agent_title = matched.get("title") or ""
    year = matched.get("year")
    score = title_score(ref.title, agent_title)
    source = (matched.get("source") or "").lower()
    is_web_only = source in {"web", "web_search", "tavily"}

    if is_web_only:
        if score >= 90:
            return {
                "status": "found_online",
                "issue": (
                    "Found online (not in Crossref/OpenAlex) — please confirm the "
                    f"details at this link: {matched.get('url', '')}"
                ),
                "matched": matched,
                "score": score,
            }
        return verdict  # below 90: web match is not good enough
    if score >= 90:
        if verdict["status"] == "mismatch":
            return verdict  # our mismatch detail (year/DOI diff) is more precise
        return {
            "status": "verified",
            "issue": None,
            "matched": matched,
            "score": score,
        }
    if score >= 75 and verdict["status"] == "not_found":
        return {
            "status": "possible_match",
            "issue": f'Please check: closest match is "{agent_title}" ({year}).',
            "matched": matched,
            "score": score,
        }
    return verdict


# ---------------------------------------------------------------------------
# Full pipeline (Section 6 steps 1-7)
# ---------------------------------------------------------------------------


def check_document(docx_bytes: bytes, citation_style: str | None = None) -> dict:
    """Full pipeline: read .docx, find the reference list heading
    (References|Reference List|Bibliography|Rujukan|Bibliografi), parse, look up,
    classify, run the repair agent on weak results, in-text vs list cross-check
    (APA author–year, or [n] numbers when the style is NUMERIC),
    format checks. Returns a report dict (no DB writes — see run_check).
    `citation_style` overrides the citation_style setting when given."""
    import io

    import docx as docx_lib

    from core.settings import get_setting
    from features.ref_repair_agent import repair_reference

    document = docx_lib.Document(io.BytesIO(docx_bytes))
    paragraphs = [p.text for p in document.paragraphs]
    body_paragraphs, entries = find_reference_section(paragraphs)
    body_text = "\n".join(body_paragraphs)

    citation_style = (citation_style or get_setting("citation_style", "APA7") or "APA7").upper()

    report: dict = {
        "references": [],
        "intext_missing_from_list": [],
        "list_not_cited": [],
        "format": [],
    }

    parsed_refs = parse_all_references(entries)

    # Step 3-5: look up, classify, repair.
    for ref in parsed_refs:
        candidate, _score = lookup_reference(ref)
        verdict = classify(ref, candidate)
        if verdict["status"] in ("possible_match", "not_found"):
            try:
                repair = repair_reference(ref)
                verdict = _apply_repair_result(ref, verdict, repair)
            except Exception as exc:  # noqa: BLE001 — keep our own result, but say why
                print(f"[references] repair failed for {ref.raw[:60]!r}: {exc}", file=sys.stderr)
        report["references"].append(
            {
                "raw": ref.raw,
                "status": verdict["status"],
                "issue": verdict.get("issue"),
                "matched": verdict.get("matched"),
                "score": verdict.get("score"),
            }
        )

    # Step 5: in-text <-> list, in the chapter's citation style.
    if citation_style == "NUMERIC":
        numbers = reference_numbers(entries)
        missing_numbers, uncited_indexes = compare_numeric(find_intext_numeric(body_text), numbers)
        report["intext_missing_from_list"] = [
            {
                "raw": f"[{number}]",
                "status": "issue",
                "issue": f"In-text citation [{number}] has no entry in the reference list.",
            }
            for number in missing_numbers
        ]
        report["list_not_cited"] = [
            {
                "raw": entries[index],
                "status": "issue",
                "issue": f"Reference [{numbers[index]}] is never cited in the body text.",
            }
            for index in uncited_indexes
        ]
    else:  # APA author–year
        intext_keys = find_intext_apa(body_text)
        missing, not_cited = compare(intext_keys, reference_keys(parsed_refs))
        report["intext_missing_from_list"] = [
            {
                "raw": cit.text,
                "status": "issue",
                "issue": f'In-text citation "{cit.text}" has no entry in the reference list.',
            }
            for cit in missing
        ]
        report["list_not_cited"] = [
            {
                "raw": ref.raw,
                "status": "issue",
                "issue": "This reference is never cited in the body text.",
            }
            for ref in not_cited
        ]

    # Step 6: format checks (APA7 only).
    if citation_style == "APA7":
        report["format"] = [
            {"raw": issue, "status": "issue", "issue": issue}
            for issue in format_checks_apa(entries)
        ]
    return report


# Report section -> ref_check_items.kind (the schema uses the singular 'reference').
_ITEM_KIND = {"references": "reference"}


def run_check(docx_bytes: bytes, filename: str, citation_style: str) -> str:
    """Run check_document and persist the run: rows into ref_check_runs and
    ref_check_items (via core.db.get_client), then log 'refs_checked' with
    counts. Returns run_id."""
    return run_check_with_report(docx_bytes, filename, citation_style)[0]


def run_check_with_report(
    docx_bytes: bytes, filename: str, citation_style: str | None = None
) -> tuple[str, dict]:
    """Like run_check, but also returns the report so the UI shows exactly what
    was saved without running the whole pipeline a second time."""
    import uuid

    from core.db import get_client
    from core.events import log_event

    report = check_document(docx_bytes, citation_style)
    run_id = str(uuid.uuid4())
    client = get_client()

    client.table("ref_check_runs").insert({"id": run_id, "filename": filename}).execute()
    items = []
    for kind, rows in report.items():
        for row in rows:
            items.append(
                {
                    "run_id": run_id,
                    "kind": _ITEM_KIND.get(kind, kind),
                    "raw": row.get("raw", ""),
                    "status": row.get("status", "issue"),
                    "issue": row.get("issue"),
                    "matched": row.get("matched"),
                    "score": row.get("score"),
                }
            )
    if items:
        client.table("ref_check_items").insert(items).execute()

    counts: dict[str, int] = {}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    log_event("refs_checked", counts)
    return run_id, report


def summarize_report(report: dict) -> dict:
    """Summary counts for the UI: verified / mismatch / possible_match /
    found_online / not_found / citation issues."""
    counts = {"verified": 0, "mismatch": 0, "possible_match": 0, "found_online": 0, "not_found": 0}
    for row in report["references"]:
        status = row["status"]
        counts[status] = counts.get(status, 0) + 1
    counts["citation_issues"] = len(report["intext_missing_from_list"]) + len(
        report["list_not_cited"]
    )
    counts["format_issues"] = len(report["format"])
    return counts
