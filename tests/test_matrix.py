"""Tests for Feature 1 (literature matrix). chat_json, core.db and core.events are
mocked — no network, no real database. PDFs are generated in-test with PyMuPDF."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from openpyxl import load_workbook

from features import matrix
from features.matrix import (
    DuplicatePaperError,
    ScannedPdfError,
    export_excel,
    get_matrix,
    process_paper,
)
from features.matrix_schemas import Cell, PaperExtraction

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "a"


def make_pdf(page_texts: list[str]) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    for text in page_texts:
        page = doc.new_page()
        page.insert_text((72, 72), text)
    return doc.tobytes()


def fake_extraction(quote: str | None, page: int | None) -> PaperExtraction:
    good_quote = quote or "Participants were interviewed in depth about their teaching beliefs."
    return PaperExtraction(
        title="A Study",
        authors="Smith, J.",
        year=2020,
        doi="10.1234/abc",
        paper_language="EN",
        aim=Cell(value="To explore beliefs.", page=1, quote=good_quote),
        method=Cell(value="Qualitative interviews.", page=1, quote=good_quote),
        sample=Cell(value="12 teachers.", page=1, quote=good_quote),
        findings=Cell(value="Beliefs shaped practice.", page=1, quote=good_quote),
        limitations=Cell(value="Not reported", page=None, quote=None),
    )


class FakeSupabase:
    """Minimal fake of the supabase query builder chain used by matrix.py.
    Honours .eq() filters for select and delete, like the real client."""

    def __init__(self):
        self.tables: dict[str, list[dict]] = {"papers": [], "pages": [], "matrix_cells": []}
        self._table = "papers"
        self._filters: list[tuple[str, str]] = []
        self._update_values: dict | None = None
        self._order: str | None = None

    def table(self, name: str) -> "FakeSupabase":
        self._table = name
        self._filters = []
        self._update_values = None
        self._order = None
        return self

    def insert(self, row: dict | list[dict]) -> "FakeSupabase":
        for item in row if isinstance(row, list) else [row]:
            item = dict(item)
            if self._table == "papers" and "id" not in item:
                item["id"] = "paper-1"
            self.tables[self._table].append(item)
        return self

    def update(self, values: dict) -> "FakeSupabase":
        self._update_values = values
        return self

    def delete(self) -> "FakeSupabase":
        self._update_values = "DELETE"
        return self

    def upsert(self, rows: list[dict], on_conflict: str | None = None) -> "FakeSupabase":
        keys = on_conflict.split(",") if on_conflict else None
        for new in rows:
            if keys:
                self.tables[self._table] = [
                    old
                    for old in self.tables[self._table]
                    if any(old.get(k) != new.get(k) for k in keys)
                ]
            self.tables[self._table].append(dict(new))
        return self

    def order(self, column: str, desc: bool = False) -> "FakeSupabase":
        self._order = column
        return self

    def in_(self, column: str, values) -> "FakeSupabase":
        self._filters.append((column, ("__in__", tuple(values))))
        return self

    def select(self, *_cols) -> "FakeSupabase":
        return self

    def eq(self, column: str, value) -> "FakeSupabase":
        self._filters.append((column, value))
        return self

    def _matching(self) -> list[dict]:
        return [
            row
            for row in self.tables[self._table]
            if all(
                row.get(c) in v[1]
                if isinstance(v, tuple) and v[:1] == ("__in__",)
                else row.get(c) == v
                for c, v in self._filters
            )
        ]

    def execute(self):
        result = MagicMock()
        if self._update_values == "DELETE":
            keep = [r for r in self.tables[self._table] if r not in self._matching()]
            self.tables[self._table] = keep
            result.data = []
        elif isinstance(self._update_values, dict):
            for row in self._matching():
                row.update(self._update_values)
            result.data = self._matching()
        else:
            rows = [dict(r) for r in self._matching()]
            if self._order:
                rows.sort(key=lambda r: str(r.get(self._order) or ""))
            result.data = rows
        return result


@pytest.fixture()
def db(monkeypatch):
    fake = FakeSupabase()
    monkeypatch.setattr(
        matrix, "insert_paper", lambda row: fake.table("papers").insert(row) and "paper-1"
    )
    monkeypatch.setattr(
        matrix,
        "insert_pages",
        lambda paper_id, pages: fake.table("pages").insert(
            [{"paper_id": paper_id, "page_no": no, "text": text} for no, text in pages.items()]
        ),
    )
    monkeypatch.setattr(matrix, "get_client", lambda: fake)
    monkeypatch.setattr("core.events.log_event", lambda *a, **k: None)
    return fake


@pytest.fixture()
def secrets(monkeypatch):
    monkeypatch.setattr(
        matrix.st,
        "secrets",
        {"LLM_MAX_INPUT_TOKENS": 100000},
    )


PAGES = {
    1: "Introduction. This study explores teacher beliefs in Malaysian primary schools.",
    2: "Method. Participants were interviewed in depth about their teaching beliefs.",
}


def test_process_paper_saves_correct_rows(db, secrets, monkeypatch):
    pdf = make_pdf([PAGES[1], PAGES[2]])
    extraction = fake_extraction(None, 1)
    with patch.object(matrix, "chat_json", return_value=extraction) as cj:
        paper_id = process_paper(pdf, "study.pdf", "EN")
    assert paper_id == "paper-1"
    # The LLM was called once, with the PaperExtraction schema and the output language rule.
    assert cj.call_count == 1
    assert "English" in cj.call_args.args[0][0]["content"]
    # Paper row got the extracted metadata.
    paper = db.tables["papers"][0]
    assert paper["title"] == "A Study"
    assert paper["language"] == "EN"
    # Five cell rows stored.
    cells = db.tables["matrix_cells"]
    assert {c["field"] for c in cells} == set(matrix.FIELDS)
    aim = next(c for c in cells if c["field"] == "aim")
    assert aim["verified"] is True
    # The LLM claimed page 1 but the quote is on page 2 — verify_quote corrected it.
    assert aim["page"] == 2
    assert aim["paper_id"] == paper_id


def test_unverified_quote_stores_verified_false(db, secrets, monkeypatch):
    pdf = make_pdf([PAGES[1]])
    # A quote that does not exist in the paper.
    extraction = fake_extraction("This sentence appears nowhere in the document at all.", 1)
    with patch.object(matrix, "chat_json", return_value=extraction):
        process_paper(pdf, "study.pdf", "EN")
    cells = db.tables["matrix_cells"]
    assert all(c["verified"] is False for c in cells)
    assert all(c["page"] is None or c["page"] == 1 for c in cells)
    # page stays as claimed (not corrected) because nothing verified.
    aim = next(c for c in cells if c["field"] == "aim")
    assert aim["page"] == 1


def test_scanned_pdf_raises(db, secrets):
    with pytest.raises(ScannedPdfError):
        process_paper(make_pdf(["", "", ""]), "scan.pdf", "EN")


def test_keyword_fallback_when_over_budget(db, secrets, monkeypatch):
    monkeypatch.setattr(matrix.st, "secrets", {"LLM_MAX_INPUT_TOKENS": 1})  # forces fallback
    pdf = make_pdf([PAGES[1], PAGES[2]])
    with patch.object(matrix, "chat_json", return_value=fake_extraction(None, 2)) as cj:
        process_paper(pdf, "study.pdf", "EN")
    sent_text = cj.call_args.args[0][1]["content"]
    # Over-budget: must NOT be the full text with all pages, but must contain markers.
    assert "[PAGE 1]" in sent_text  # first page always included
    assert len(sent_text) < len(matrix.with_page_markers(PAGES))  # some pages dropped


def test_re_run_replaces_cells(db, secrets, monkeypatch):
    monkeypatch.setattr(matrix, "get_pages", lambda _paper_id: {1: PAGES[1]})
    pdf = make_pdf([PAGES[1]])
    with patch.object(matrix, "chat_json", return_value=fake_extraction(None, 1)):
        paper_id = process_paper(pdf, "study.pdf", "EN")
        matrix.rerun_paper(paper_id, "BM")
    cells = db.tables["matrix_cells"]
    # Old cells were replaced (upsert on paper_id+field), not appended.
    assert len(cells) == len(matrix.FIELDS)
    assert len({(c["paper_id"], c["field"]) for c in cells}) == len(matrix.FIELDS)
    assert all(c["output_language"] == "BM" for c in cells)


def test_same_pdf_twice_is_a_duplicate(db, secrets, monkeypatch):
    pdf = make_pdf([PAGES[1]])
    with patch.object(matrix, "chat_json", return_value=fake_extraction(None, 1)) as cj:
        paper_id = process_paper(pdf, "study.pdf", "EN")
        with pytest.raises(DuplicatePaperError) as err:
            process_paper(pdf, "study.pdf", "EN")
    assert err.value.paper_id == paper_id
    assert cj.call_count == 1  # no second LLM call
    assert len(db.tables["papers"]) == 1


def test_failed_extraction_removes_the_paper(db, secrets, monkeypatch):
    pdf = make_pdf([PAGES[1], PAGES[2]])
    with patch.object(matrix, "chat_json", side_effect=RuntimeError("LLM down")):
        with pytest.raises(RuntimeError):
            process_paper(pdf, "study.pdf", "EN")
    assert db.tables["papers"] == []  # rolled back, no orphan row


def test_excel_export_neutralises_formulas():
    import io

    import pandas as pd

    data = export_excel(pd.DataFrame([{"Title": '=HYPERLINK("http://x")', "Year": 2020}]))
    ws = load_workbook(io.BytesIO(data)).active
    assert ws["A2"].value.startswith("'=")
    assert ws["B2"].value == 2020


def test_get_matrix_and_excel_export(db, secrets, monkeypatch):
    pdf = make_pdf([PAGES[1]])
    # Quote must come from page 1 so it verifies.
    extraction = fake_extraction("This study explores teacher beliefs in Malaysian primary", 1)
    with patch.object(matrix, "chat_json", return_value=extraction):
        process_paper(pdf, "study.pdf", "EN")
    df = get_matrix()
    assert list(df.columns) == [
        "Paper ID",
        "Title",
        "Year",
        "Language",
        "Aim",
        "Method",
        "Sample",
        "Findings",
        "Limitations",
    ]
    assert df.iloc[0]["Title"] == "A Study"
    assert "✅" in df.iloc[0]["Aim"]

    data = export_excel(df)
    import io

    wb = load_workbook(io.BytesIO(data))
    ws = wb.active
    headers = [c.value for c in ws[1]]
    assert "Aim" in headers and "Limitations" in headers
    assert ws.max_row == 2  # header + one paper


MALAY_PAGES = {
    1: (
        "Kajian ini bertujuan untuk meneroka persepsi guru-guru sekolah rendah terhadap "
        "penggunaan teknologi maklumat dalam pengajaran dan pembelajaran."
    ),
    2: (
        "Dapatan kajian menunjukkan bahawa kebanyakan guru mempunyai sikap positif "
        "terhadap teknologi."
    ),
}


def test_bm_prompt_asks_for_malay_values(db, secrets, monkeypatch):
    pdf = make_pdf([MALAY_PAGES[1], MALAY_PAGES[2]])
    with patch.object(matrix, "chat_json", return_value=fake_extraction(None, 1)) as cj:
        process_paper(pdf, "kajian.pdf", "BM")
    prompt = cj.call_args.args[0][0]["content"]
    assert "Bahasa Melayu" in prompt  # values must be written in BM
    # Quotes stay verbatim in the paper's original language, never translated.
    assert "ORIGINAL language" in prompt and "never" in prompt


def test_bm_quote_verification_on_malay_text(db, secrets, monkeypatch):
    from core.text_utils import verify_quote

    fixture = (  # tests/fixtures/a/malay_sample.txt
        (FIXTURE_DIR / "malay_sample.txt").read_text(encoding="utf-8")
    )
    pages = {1: fixture}
    # A verbatim Malay quote from the fixture verifies (5+ words, fuzzy >= 90).
    quote = "kekangan masa dan kemudahan infrastuktur menjadi halangan utama"
    verified, page = verify_quote(quote, pages, 1)
    assert verified is True
    assert page == 1
    # And end to end: the BM extraction flow stores verified cells.
    pdf = make_pdf([MALAY_PAGES[1], MALAY_PAGES[2]])
    extraction = fake_extraction(
        "kebanyakan guru mempunyai sikap positif terhadap penggunaan teknologi", 2
    )
    with patch.object(matrix, "chat_json", return_value=extraction):
        process_paper(pdf, "kajian.pdf", "BM")
    cells = db.tables["matrix_cells"]
    assert all(c["output_language"] == "BM" for c in cells)
    aim = next(c for c in cells if c["field"] == "aim")
    assert aim["verified"] is True
    assert aim["page"] == 2  # claimed page 1, corrected to 2


def test_rerun_paper_uses_stored_pages(db, secrets, monkeypatch):
    # rerun_paper reads pages via D's core.db.get_pages — mocked here per Rule 4.
    monkeypatch.setattr(matrix, "get_pages", lambda _paper_id: dict(PAGES))
    pdf = make_pdf([PAGES[1], PAGES[2]])
    with patch.object(matrix, "chat_json", return_value=fake_extraction(None, 1)) as cj:
        process_paper(pdf, "study.pdf", "EN")
        cj.reset_mock()
        matrix.rerun_paper("paper-1", "BM")
    prompt = cj.call_args.args[0][0]["content"]
    assert "Bahasa Melayu" in prompt
    assert all(c["output_language"] == "BM" for c in db.tables["matrix_cells"])


def test_matrix_rows_are_numbered_from_one_in_upload_order(db):
    db.tables["papers"] = [
        {"id": "p-new", "title": "Newer", "status": "active", "created_at": "2026-03-01"},
        {"id": "p-old", "title": "Older", "status": "active", "created_at": "2026-01-01"},
    ]
    df = get_matrix()
    assert df.index.name == "No."
    assert list(df.index) == [1, 2]
    assert list(df["Title"]) == ["Older", "Newer"]  # oldest upload is paper 1
    filtered = df[df["Title"] == "Newer"]
    assert list(filtered.index) == [2]  # a filter keeps each paper's number


def test_excel_export_has_no_index_column(db):
    db.tables["papers"] = [{"id": "p1", "title": "Only", "status": "active", "created_at": "1"}]
    import io

    ws = load_workbook(io.BytesIO(export_excel(get_matrix()))).active
    assert ws["A1"].value == "Paper ID"
