"""Library summary: an AI-written overview of every paper in the matrix (Feature 1 extension).

Written from the matrix cells (aim, method, sample, findings, limitations), not the
full PDFs, so it is small, fast and grounded in already-extracted data. Papers are
cited by their matrix number ("[3]" = row 3). The LLM proposes; code checks every
citation and drops numbers that don't exist. Never raises: a failure returns None.
Caching comes from core.llm.chat_json (same library + language = no new LLM call).
"""

from __future__ import annotations

import re
from typing import NamedTuple

import pandas as pd
from pydantic import BaseModel, ConfigDict

from core.llm import chat_json, estimate_tokens
from features.matrix import FIELDS

NOT_REPORTED = "not reported"
FIELD_CHAR_LIMIT = 300  # per field, only when the whole library is over budget
BUDGET_SHARE = 0.7  # same share of LLM_MAX_INPUT_TOKENS as Feature 1
DEFAULT_MAX_INPUT_TOKENS = 100_000


class Theme(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heading: str  # a few words
    text: str  # 1-3 sentences, cites papers like [2]
    papers: list[int] = []  # matrix numbers of the papers in this theme


class LibrarySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overview: str  # 2-4 sentences, cites papers like [1]
    themes: list[Theme] = []
    gaps: list[str] = []  # recurring limitations / gaps, each citing papers


class PaperEntry(NamedTuple):
    """One numbered paper as the summary sees it (hashable, so callers can cache on it)."""

    number: int
    title: str
    year: int | None
    fields: tuple[tuple[str, str], ...]  # (field, value) pairs, "Not reported" left out


def entries_from_matrix(
    df: pd.DataFrame, cells_by_paper: dict[str, dict[str, dict]]
) -> tuple[PaperEntry, ...]:
    """Numbered entries in table order, from get_matrix_with_cells() output (no query)."""
    entries = []
    for number, row in df.iterrows():
        cells = cells_by_paper.get(row["Paper ID"], {})
        fields = tuple(
            (field, value)
            for field in FIELDS
            if (value := ((cells.get(field) or {}).get("value") or "").strip())
            and value.lower() != NOT_REPORTED
        )
        year = row.get("Year")
        entries.append(
            PaperEntry(
                number=int(number),
                title=str(row.get("Title") or "Untitled"),
                year=int(year) if pd.notna(year) else None,
                fields=fields,
            )
        )
    return tuple(entries)


def _max_input_tokens() -> int:
    try:
        import streamlit as st

        return int(st.secrets["LLM_MAX_INPUT_TOKENS"])
    except Exception:  # noqa: BLE001 — missing/invalid secret: use a safe default
        return DEFAULT_MAX_INPUT_TOKENS


def _entry_lines(entries: tuple[PaperEntry, ...], char_limit: int | None) -> str:
    lines = []
    for entry in entries:
        parts = [
            f"{field.capitalize()}: {value[:char_limit] if char_limit else value}"
            for field, value in entry.fields
        ]
        body = "; ".join(parts) if parts else "No matrix fields reported"
        lines.append(f"[{entry.number}] {entry.title} ({entry.year or 'n.d.'}) — {body}")
    return "\n".join(lines)


def build_messages(entries: tuple[PaperEntry, ...], language: str) -> list[dict]:
    """The chat messages for the summary; shortened per field if over the token budget."""
    text = _entry_lines(entries, None)
    if estimate_tokens(text) > _max_input_tokens() * BUDGET_SHARE:
        text = _entry_lines(entries, FIELD_CHAR_LIMIT)
    system = (
        "You write a short overview of a PhD student's literature library. Use ONLY the "
        "numbered entries given; never invent findings, numbers or papers. Cite papers by "
        "their number in square brackets, like [2] or [1, 4]. Give: an overview of 2-4 "
        "sentences; 2-5 themes (heading, 1-3 sentences, and the numbers of the papers in "
        "that theme); and the recurring gaps or limitations. Write in "
        f"{language}. Keep paper titles exactly as given."
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Library ({len(entries)} papers):\n{text}"},
    ]


_CITATION_RE = re.compile(r"\s*\[(\d+(?:\s*,\s*\d+)*)\]")


def _clean_citations(text: str, valid: set[int]) -> str:
    """Keep only citations of papers that exist; drop brackets left empty."""

    def keep(match: re.Match[str]) -> str:
        numbers = [n for n in (int(x) for x in match.group(1).split(",")) if n in valid]
        if not numbers:
            return ""
        leading = match.group(0)[: len(match.group(0)) - len(match.group(0).lstrip())]
        return f"{leading}[{', '.join(str(n) for n in numbers)}]"

    return _CITATION_RE.sub(keep, text).strip()


def summarise_library(entries: tuple[PaperEntry, ...], language: str) -> LibrarySummary | None:
    """Summarise the library, or None if it is empty or the LLM call fails."""
    if not entries:
        return None
    try:
        result = chat_json(build_messages(entries, language), LibrarySummary)
    except Exception:  # noqa: BLE001 — the matrix must still render without a summary
        return None
    valid = {entry.number for entry in entries}
    return LibrarySummary(
        overview=_clean_citations(result.overview, valid),
        themes=[
            Theme(
                heading=theme.heading.strip(),
                text=_clean_citations(theme.text, valid),
                papers=sorted({n for n in theme.papers if n in valid}),
            )
            for theme in result.themes
        ],
        gaps=[_clean_citations(gap, valid) for gap in result.gaps if gap.strip()],
    )
