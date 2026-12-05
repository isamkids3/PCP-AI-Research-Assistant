"""Tests for Feature 2, Tasks B1-B3: citation regexes, compare(), section finder,
format checks, and the full pipeline (mocked LLM/APIs/agent, no network)."""

import io
import re
from unittest.mock import MagicMock, patch

import pytest

from core.schemas import ParsedRef, RepairResult
from features.references import (
    check_document,
    classify,
    compare,
    extract_doi,
    find_intext_apa,
    find_intext_numeric,
    find_reference_section,
    format_checks_apa,
    reference_keys,
    summarize_report,
)
from features.references_schemas import CitationKey


def _fake_normalise(text: str) -> str:
    """Stand-in for Person A's core.text_utils.normalise while it is a stub."""
    return re.sub(r"\s+", " ", text).strip().lower()


@pytest.fixture(autouse=True)
def _mock_normalise():
    """Person A's core.text_utils.normalise is still a stub — mock it (rule 4)."""
    with patch("core.text_utils.normalise", side_effect=_fake_normalise):
        yield


def surnames_years(keys: list[CitationKey]) -> set[tuple[str, str]]:
    return {k.as_tuple() for k in keys}


# ---------------------------------------------------------------------------
# find_intext_apa
# ---------------------------------------------------------------------------


def test_parenthetical_single():
    keys = find_intext_apa("As shown (Smith, 2020) in the study.")
    assert surnames_years(keys) == {("smith", "2020")}


def test_parenthetical_two_authors():
    keys = find_intext_apa("(Smith & Lee, 2020)")
    assert surnames_years(keys) == {("smith", "2020"), ("lee", "2020")}


def test_parenthetical_et_al():
    keys = find_intext_apa("(Smith et al., 2020a)")
    assert surnames_years(keys) == {("smith", "2020a")}


def test_parenthetical_multiple_semicolon():
    keys = find_intext_apa("(Smith et al., 2020a; Lee, 2019)")
    assert surnames_years(keys) == {("smith", "2020a"), ("lee", "2019")}


def test_narrative_single():
    keys = find_intext_apa("Smith (2020) argues that this is true.")
    assert surnames_years(keys) == {("smith", "2020")}


def test_narrative_et_al():
    keys = find_intext_apa("Smith et al. (2020) found otherwise.")
    assert surnames_years(keys) == {("smith", "2020")}


def test_narrative_malay_name():
    keys = find_intext_apa("Ahmad Faizal (2019) menunjukkan bahawa.")
    assert surnames_years(keys) == {("ahmad faizal", "2019")}


def test_parenthetical_malay_et_al():
    keys = find_intext_apa("(Nur Aisyah et al., 2021)")
    assert surnames_years(keys) == {("nur aisyah", "2021")}


def test_no_date():
    keys = find_intext_apa("(Smith, n.d.) explains the method.")
    assert surnames_years(keys) == {("smith", "n.d.")}


def test_year_suffix():
    keys = find_intext_apa("(Lee, 2019b)")
    assert surnames_years(keys) == {("lee", "2019b")}


def test_narrative_malay_et_al():
    keys = find_intext_apa("Nur Aisyah et al. (2021) reported a strong effect.")
    assert surnames_years(keys) == {("nur aisyah", "2021")}


def test_parenthetical_with_and_word():
    keys = find_intext_apa("(Smith and Lee, 2018)")
    assert surnames_years(keys) == {("smith", "2018"), ("lee", "2018")}


def test_mixed_body_text():
    text = "Prior work (Abu Bakar, 2017; Tan, 2020) and Tan (2021) plus O'Brien (2016)."
    keys = find_intext_apa(text)
    assert surnames_years(keys) == {
        ("abu bakar", "2017"),
        ("tan", "2020"),
        ("tan", "2021"),
        ("o brien", "2016"),
    }


def test_plain_year_in_parens_is_not_citation():
    keys = find_intext_apa("The sample size was (N = 240) in 2019.")
    assert keys == []


def test_original_text_preserved():
    keys = find_intext_apa("(Smith, 2020)")
    assert keys[0].text == "(Smith, 2020)"


def test_duplicates_deduplicated():
    keys = find_intext_apa("(Smith, 2020) and later again (Smith, 2020).")
    assert len(keys) == 1


# ---------------------------------------------------------------------------
# find_intext_numeric
# ---------------------------------------------------------------------------


def test_numeric_single():
    assert find_intext_numeric("as shown in [1].") == {1}


def test_numeric_list():
    assert find_intext_numeric("[1, 3]") == {1, 3}


def test_numeric_range_en_dash():
    assert find_intext_numeric("[2–5]") == {2, 3, 4, 5}


def test_numeric_range_hyphen():
    assert find_intext_numeric("[2-5]") == {2, 3, 4, 5}


def test_numeric_mixed():
    assert find_intext_numeric("see [1] and [4, 6] and [8–10].") == {1, 4, 6, 8, 9, 10}


# ---------------------------------------------------------------------------
# compare()
# ---------------------------------------------------------------------------


def _ref(surname: str, year: str, authors: list[str] | None = None) -> ParsedRef:
    return ParsedRef(
        raw=f"{surname} ({year}) something",
        first_author_surname=surname,
        authors=authors or [surname],
        year=year,
        title="A Study",
    )


def test_compare_both_directions():
    intext = [
        CitationKey(surname="smith", year="2020", text="(Smith, 2020)"),
        CitationKey(surname="wong", year="2021", text="(Wong, 2021)"),
    ]
    refs = [_ref("Smith", "2020"), _ref("Lee", "1999")]
    missing, not_cited = compare(intext, reference_keys(refs))
    assert [c.as_tuple() for c in missing] == [("wong", "2021")]
    assert [r.first_author_surname for r in not_cited] == ["Lee"]


def test_compare_malay_name_token_match():
    # In-text uses "Faizal" but the list has "Ahmad Faizal bin Rosli"
    intext = [CitationKey(surname="faizal", year="2019", text="Faizal (2019)")]
    refs = [_ref("Ahmad Faizal", "2019", authors=["Ahmad Faizal bin Rosli"])]
    missing, not_cited = compare(intext, reference_keys(refs))
    assert missing == []
    assert not_cited == []


def test_compare_empty():
    missing, not_cited = compare([], [])
    assert missing == [] and not_cited == []


# ---------------------------------------------------------------------------
# find_reference_section()
# ---------------------------------------------------------------------------


def test_section_finder_basic():
    paras = [
        "Introduction text.",
        "More body.",
        "References",
        "Smith, A. (2020). Title.",
        "Lee, B. (1999). Other.",
    ]
    body, refs = find_reference_section(paras)
    assert body == ["Introduction text.", "More body."]
    assert refs == ["Smith, A. (2020). Title.", "Lee, B. (1999). Other."]


def test_section_finder_mention_in_body_before_real_heading():
    paras = [
        "This chapter references prior studies. It also cites a bibliography of methods.",
        "More body text.",
        "Rujukan",
        "Ahmad Faizal (2019). Tajuk kajian.",
    ]
    body, refs = find_reference_section(paras)
    assert body == [paras[0], paras[1]]
    assert refs == ["Ahmad Faizal (2019). Tajuk kajian."]


def test_section_finder_last_heading_wins():
    paras = ["Body.", "Bibliography", "Old entry (1990).", "References", "New entry (2020)."]
    body, refs = find_reference_section(paras)
    # The LAST heading (References) starts the section; the old Bibliography
    # block stays in the body per Section 6 step 1.
    assert body == ["Body.", "Bibliography", "Old entry (1990)."]
    assert refs == ["New entry (2020)."]


def test_section_finder_case_insensitive():
    paras = ["Body.", "REFERENCE LIST", "Smith, A. (2020). T."]
    body, refs = find_reference_section(paras)
    assert body == ["Body."] and refs == ["Smith, A. (2020). T."]


def test_section_finder_no_heading():
    paras = ["Only body text here.", "No heading at all."]
    body, refs = find_reference_section(paras)
    assert body == paras and refs == []


# ---------------------------------------------------------------------------
# format_checks_apa()
# ---------------------------------------------------------------------------


def test_format_check_alphabetical_order():
    entries = [
        "Zahra, M. (1999). Other study.",
        "Smith, A. (2020). A study.",
    ]
    issues = format_checks_apa(entries)
    assert any("alphabetical order" in i for i in issues)


def test_format_check_alphabetical_ok():
    entries = [
        "Ahmad, F. (2019). Kajian.",
        "Lee, B. (1999). Other study.",
        "Smith, A. (2020). A study.",
    ]
    assert not any("alphabetical" in i for i in format_checks_apa(entries))


def test_format_check_missing_year():
    entries = ["Smith, A. No year here. A study."]
    issues = format_checks_apa(entries)
    assert any("no year in parentheses" in i for i in issues)


def test_format_check_doi_not_url():
    entries = ["Smith, A. (2020). A study. Journal of Things. doi: 10.1234/abcd.5678"]
    issues = format_checks_apa(entries)
    assert any("https://doi.org" in i for i in issues)


def test_format_check_doi_as_url_ok():
    entries = ["Smith, A. (2020). A study. https://doi.org/10.1234/abcd"]
    assert not any("doi.org" in i for i in format_checks_apa(entries))


def test_format_check_clean_list():
    entries = [
        "Smith, A. (2020). A study. Journal of Things. https://doi.org/10.1234/abcd",
        "Tan, C. (2021). Another study. Journal of Stuff. https://doi.org/10.5678/efgh",
    ]
    assert format_checks_apa(entries) == []


# ---------------------------------------------------------------------------
# B3: DOI extraction, classification, full pipeline
# ---------------------------------------------------------------------------


def test_extract_doi_basic():
    assert extract_doi("Smith, A. (2020). T. doi: 10.1234/abcd.5678.") == "10.1234/abcd.5678"


def test_extract_doi_none():
    assert extract_doi("No DOI in this entry.") is None


def _mock_llm(parsed_rows: list[dict]):
    """Patch core.llm.chat_json to return a ParsedRefList built from dicts."""
    from features.references_schemas import ParsedRefList

    def fake_chat_json(messages, schema, temperature=0.0):
        assert schema is ParsedRefList
        return ParsedRefList(items=[ParsedRef(**row) for row in parsed_rows])

    return patch("core.llm.chat_json", side_effect=fake_chat_json)


def _simple_candidate(title, year, doi):
    return {
        "_simple": {"title": title, "year": year, "doi": doi, "authors": ["A. Author"]},
        "URL": "https://x",
    }


# classify() thresholds -----------------------------------------------------


def test_classify_verified():
    ref = _ref("Smith", "2020")
    ref.title = "A Study of Things"
    verdict = classify(ref, _simple_candidate("A Study of Things", 2020, "10.1/x"))
    assert verdict["status"] == "verified"


def test_classify_mismatch_year():
    ref = _ref("Smith", "2019")
    ref.title = "A Study of Things"
    verdict = classify(ref, _simple_candidate("A Study of Things", 2018, "10.1/x"))
    assert verdict["status"] == "mismatch"
    assert "Year is 2019 in your list but 2018" in verdict["issue"]


def test_classify_possible_match():
    ref = _ref("Smith", "2020")
    ref.title = "A Study of Tropical Mangrove Ecosystems"
    verdict = classify(
        ref, _simple_candidate("A Study of Coastal Mangrove Systems", 2019, "10.2/y")
    )
    assert verdict["status"] == "possible_match"


def test_classify_not_found_never_says_fake():
    ref = _ref("Smith", "2020")
    ref.title = "Something Obscure"
    verdict = classify(
        ref, _simple_candidate("Completely Unrelated Topic About Rocks", 2001, "10.3/z")
    )
    assert verdict["status"] == "not_found"
    assert "fake" not in verdict["issue"].lower()
    assert "doesn't exist" not in verdict["issue"].lower()
    assert "Please check manually" in verdict["issue"]


def test_classify_none_candidate():
    ref = _ref("Smith", "2020")
    verdict = classify(ref, None)
    assert verdict["status"] == "not_found"


# Repair-agent re-check ------------------------------------------------------


def test_repair_low_score_overridden():
    from features.references import _apply_repair_result

    ref = _ref("Smith", "2020")
    ref.title = "A Study of Things"
    verdict = {"status": "not_found", "issue": "x", "matched": None, "score": 40.0}
    repair = RepairResult(
        status="verified",
        matched={
            "title": "Totally Different Title About Rocks",
            "year": 2020,
            "doi": None,
            "url": "u",
            "source": "crossref",
        },
        evidence="e",
    )
    result = _apply_repair_result(ref, verdict, repair)
    assert result["status"] == "not_found"  # code verdict kept


def test_repair_web_only_never_verified():
    from features.references import _apply_repair_result

    ref = _ref("Smith", "2020")
    ref.title = "A Study of Things"
    verdict = {"status": "not_found", "issue": "x", "matched": None, "score": 40.0}
    repair = RepairResult(
        status="verified",
        matched={
            "title": "A Study of Things",
            "year": 2020,
            "doi": None,
            "url": "http://web",
            "source": "web",
        },
        evidence="e",
    )
    result = _apply_repair_result(ref, verdict, repair)
    assert result["status"] == "found_online"
    assert result["status"] != "verified"


# Full pipeline ---------------------------------------------------------------


def _make_docx(paragraphs: list[str]) -> bytes:
    import docx as docx_lib

    document = docx_lib.Document()
    for text in paragraphs:
        document.add_paragraph(text)
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


@pytest.fixture()
def _pipeline_mocks():
    """Mock chat_json, crossref lookups, the repair agent, db and events."""
    parsed = [
        ParsedRef(
            raw="Smith, A. (2019). A Study of Things. Journal of Things.",
            first_author_surname="Smith",
            authors=["Smith"],
            year="2019",
            title="A Study of Things",
            doi="10.1234/wrong",  # LLM says wrong DOI; regex must win
        ),
        ParsedRef(
            raw="Lee, B. (1999). Uncited Work. Journal of Stuff.",
            first_author_surname="Lee",
            authors=["Lee"],
            year="1999",
            title="Uncited Work",
        ),
    ]
    with (
        _mock_llm([p.model_dump() for p in parsed]),
        patch("core.settings.get_setting", return_value="APA7"),
        patch("features.apis.crossref.get_by_doi", return_value=None),
        patch(
            "features.apis.crossref.search_bibliographic",
            side_effect=[
                # Smith: Crossref returns the right title but wrong year (planted error 1)
                [
                    {
                        "_simple": {
                            "title": "A Study of Things",
                            "year": 2018,
                            "doi": "10.1234/right",
                            "authors": ["A. Smith"],
                        },
                        "URL": "u",
                    }
                ],
                # Lee: nothing good anywhere
                [],
            ],
        ),
        patch("features.apis.openalex.search_works", side_effect=NotImplementedError("owner: C")),
        patch(
            "features.ref_repair_agent.repair_reference",
            side_effect=NotImplementedError("owner: C"),
        ),
        patch("core.events.log_event") as log_patch,
    ):
        yield log_patch


def test_pipeline_reports_three_planted_errors(_pipeline_mocks):
    docx_bytes = _make_docx(
        [
            "Chapter 1. We build on the work of Smith (2019) heavily here.",
            "Also cited as (Wong, 2021) in the methods.",  # planted error 2: missing from list
            "References",
            "Smith, A. (2019). A Study of Things. Journal of Things. https://doi.org/10.1234/right",
            "Lee, B. (1999). Uncited Work. Journal of Stuff.",  # planted error 3: uncited
        ]
    )
    report = check_document(docx_bytes)
    summary = summarize_report(report)

    # Error 1: wrong year (2019 in list vs 2018 in Crossref) -> mismatch
    assert summary["mismatch"] == 1
    # Error 2: (Wong, 2021) missing from the list
    assert any("Wong" in row["raw"] for row in report["intext_missing_from_list"])
    # Error 3: Lee (1999) never cited
    assert any("Lee" in row["raw"] for row in report["list_not_cited"])


def test_pipeline_regex_doi_beats_llm_doi(_pipeline_mocks):
    from features.references import parse_all_references

    # parse the entry directly and confirm the regex DOI won
    refs = parse_all_references(["Smith, A. (2019). A Study of Things. doi: 10.1234/right."])
    assert refs[0].doi == "10.1234/right"


def test_run_check_persists_and_logs(_pipeline_mocks):
    from features.references import run_check

    table_rows = []

    class FakeTable:
        def insert(self, row):
            table_rows.append(row)
            return self

        def execute(self):
            return None

    with patch("core.db.get_client", return_value=MagicMock(table=lambda name: FakeTable())):
        run_id = run_check(
            _make_docx(
                [
                    "Body citing Smith (2019).",
                    "References",
                    "Smith, A. (2019). A Study of Things. J.",
                ]
            ),
            "chapter3.docx",
            "APA7",
        )
    assert run_id
    assert table_rows  # run row + item rows were inserted


# ---------------------------------------------------------------------------
# Audit regressions
# ---------------------------------------------------------------------------


def test_split_authors_respects_word_boundaries():
    from features.references import _split_authors

    assert _split_authors("Holland") == ["Holland"]
    assert _split_authors("Ferdinand & Lee") == ["Ferdinand", "Lee"]
    assert _split_authors("Candy and Lee") == ["Candy", "Lee"]
    assert _split_authors("Ahmad dan Lee") == ["Ahmad", "Lee"]


def test_intext_with_page_locator_and_leading_words():
    text = "As shown (Smith, 2020, p. 5) and (Tan, 2018, pp. 3-4). As Lee (2019) said."
    assert surnames_years(find_intext_apa(text)) == {
        ("smith", "2020"),
        ("tan", "2018"),
        ("lee", "2019"),
    }


def test_generic_title_is_not_verified():
    ref = _ref("Smith", "2020")
    ref.title = "Introduction"
    verdict = classify(
        ref, _simple_candidate("Introduction to research methods in education", 2020, None)
    )
    assert verdict["status"] == "not_found"


def test_openalex_candidate_is_scored_and_labelled():
    from features.apis import openalex

    work = {
        "id": "https://openalex.org/W9",
        "title": "A Study",
        "publication_year": 2020,
        "doi": "https://doi.org/10.5/oa",
    }
    candidate = {**work, "_simple": openalex.to_simple(work), "_source": "openalex"}
    verdict = classify(_ref("Smith", "2020"), candidate)
    assert verdict["status"] == "verified"
    assert verdict["matched"]["source"] == "openalex"
    assert verdict["matched"]["doi"] == "10.5/oa"


def test_repair_possible_match_band_does_not_crash():
    from core.schemas import RepairResult
    from features.references import _apply_repair_result

    ref = _ref("Smith", "2020")
    ref.title = "Teacher beliefs about inclusive education practice"
    repair = RepairResult(
        status="possible_match",
        matched={"title": "Teacher attitudes about inclusive schooling practice", "year": 2020},
    )
    verdict = _apply_repair_result(ref, {"status": "not_found"}, repair)
    assert verdict["status"] == "possible_match"
    assert "(2020)" in verdict["issue"]


def test_parse_references_count_mismatch_falls_back_to_raw():
    from features.references import parse_all_references
    from features.references_schemas import ParsedRefList

    entries = ["Smith (2020). One. https://doi.org/10.1234/abc", "Lee (2019). Two."]
    only_one = ParsedRefList(items=[ParsedRef(raw="x", title="One")])
    with patch("core.llm.chat_json", return_value=only_one):
        parsed = parse_all_references(entries)
    assert [p.raw for p in parsed] == entries
    assert all(p.title is None for p in parsed)  # raw-only, never misaligned
    assert parsed[0].doi == "10.1234/abc"


# ---------------------------------------------------------------------------
# NUMERIC style: [n] citations cross-checked against the numbered list
# ---------------------------------------------------------------------------


def test_numeric_ignores_years_and_absurd_ranges():
    from features.references import find_intext_numeric

    assert find_intext_numeric("as in [2019] and [1-5000], see [4]") == {4}
    assert find_intext_numeric("[0] and [1000]") == set()


def test_reference_numbers_use_labels_or_position():
    from features.references import reference_numbers

    labelled = ["[1] Smith, A.", "(2) Lee, B.", "3. Tan, C.", "4) Ali, D."]
    assert reference_numbers(labelled) == [1, 2, 3, 4]
    # Word's automatic numbering isn't in the text: position is the number.
    assert reference_numbers(["Smith, A.", "Lee, B."]) == [1, 2]
    # A year-looking start is not a label.
    assert reference_numbers(["2019. Annual report."]) == [1]


def test_compare_numeric_finds_both_directions():
    from features.references import compare_numeric

    missing, uncited = compare_numeric({1, 3, 7}, [1, 2, 3])
    assert missing == [7]
    assert uncited == [1]  # index of entry number 2


def test_pipeline_numeric_style_cross_checks_bracket_numbers():
    docx_bytes = _make_docx(
        [
            "Earlier work [1] and later studies [3, 5] agree; see also [2019].",
            "References",
            "[1] Smith, A. (2019). A Study of Things.",
            "[2] Lee, B. (1999). Uncited Work.",
            "[3] Tan, C. (2021). Cited Work.",
        ]
    )
    with (
        patch(
            "features.references.parse_all_references",
            side_effect=lambda entries: [ParsedRef(raw=e) for e in entries],
        ),
        patch("features.references.lookup_reference", return_value=(None, 0.0)),
        patch("features.ref_repair_agent.repair_reference", side_effect=RuntimeError("off")),
    ):
        report = check_document(docx_bytes, citation_style="NUMERIC")

    missing = [row["raw"] for row in report["intext_missing_from_list"]]
    uncited = [row["raw"] for row in report["list_not_cited"]]
    assert missing == ["[5]"]  # cited but not in the list; [2019] is not a citation
    assert uncited == ["[2] Lee, B. (1999). Uncited Work."]
    assert "Reference [2] is never cited" in report["list_not_cited"][0]["issue"]
    assert report["format"] == []  # APA format checks don't apply to NUMERIC


def test_pipeline_apa_style_unchanged_for_numeric_text():
    """APA mode must not start reading [n] numbers as citations."""
    docx_bytes = _make_docx(["As shown [1].", "References", "Smith, A. (2019). Thing."])
    with (
        patch(
            "features.references.parse_all_references",
            side_effect=lambda entries: [
                ParsedRef(raw=e, first_author_surname="Smith", year="2019") for e in entries
            ],
        ),
        patch("features.references.lookup_reference", return_value=(None, 0.0)),
        patch("features.ref_repair_agent.repair_reference", side_effect=RuntimeError("off")),
    ):
        report = check_document(docx_bytes, citation_style="APA7")
    assert report["intext_missing_from_list"] == []
