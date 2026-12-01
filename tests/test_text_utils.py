"""Tests for core/text_utils.py (Section 4.2). No network, no DB."""

from core.text_utils import normalise, verify_quote


def test_normalise_ligatures():
    assert normalise("ﬁle ﬂow oﬃce ﬄush") == "file flow office fflush"


def test_normalise_hyphenation_across_line_breaks():
    assert normalise("meth-\nod") == "method"
    assert normalise("part-\n  iciple") == "participle"


def test_normalise_whitespace_and_lowercase():
    assert normalise("  Some   TEXT\twith\ttabs \n here  ") == "some text with tabs here"


def test_normalise_nfkc():
    # Full-width characters fold to their canonical forms via NFKC.
    assert normalise("Ｈｅｌｌｏ") == "hello"


def test_verify_quote_exact_match_on_claimed_page():
    pages = {1: "The study used a mixed methods design with interviews.", 2: "Other content."}
    verified, page = verify_quote("The study used a mixed methods design", pages, 1)
    assert verified is True
    assert page == 1


def test_verify_quote_found_on_different_page_corrected():
    pages = {
        1: "Nothing relevant here at all.",
        2: "Participants were recruited from rural schools.",
    }
    verified, page = verify_quote("Participants were recruited from rural schools", pages, 1)
    assert verified is True
    assert page == 2  # page corrected


def test_verify_quote_no_match():
    pages = {1: "The aim was to explore teacher experiences."}
    verified, page = verify_quote("Completely unrelated sentence about boats", pages, 1)
    assert verified is False
    assert page is None


def test_verify_quote_too_short_never_verified():
    pages = {1: "The method was interviews."}
    verified, page = verify_quote("interviews", pages, 1)
    assert verified is False
    assert page is None


def test_verify_quote_handles_ligatures_and_hyphenation():
    pages = {1: "The ﬁndings were signif-\nicant across all schools."}
    verified, page = verify_quote("The findings were significant across", pages, 1)
    assert verified is True
    assert page == 1


def test_verify_quote_claimed_page_not_in_pages():
    pages = {3: "Data were analysed thematically using NVivo software."}
    verified, page = verify_quote("Data were analysed thematically using NVivo", pages, 99)
    assert verified is True
    assert page == 3
