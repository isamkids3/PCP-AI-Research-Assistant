"""Tests for ui/style.py and ui/components.py [D]. No browser needed: Streamlit runs
in bare mode, so rendering calls only have to not raise."""

from __future__ import annotations

import pytest

from ui import components, style
from ui.components import STATUSES, status_badge, status_text

# Every status named in SPEC.md, with the icon, label and colour family it must show.
EXPECTED = {
    "verified": ("✅", "Verified", "green"),
    "unverified": ("⚠️", "Unverified", "amber"),
    "possible_match": ("⚠️", "Possible match", "amber"),
    "mismatch": ("❌", "Mismatch", "red"),
    "not_found": ("❌", "Not found", "red"),
    "issue": ("❌", "Issue", "red"),
    "found_online": ("🌐", "Found online", "grey"),
    "web": ("🌐", "Web source — not verified", "grey"),
}


def test_every_spec_status_is_covered():
    spec_statuses = {"verified", "mismatch", "possible_match", "found_online", "not_found", "issue"}
    assert spec_statuses <= set(STATUSES)
    assert set(EXPECTED) == set(STATUSES)


@pytest.mark.parametrize("status", sorted(EXPECTED))
def test_status_badge_label_icon_and_tone(status):
    icon, label, tone = EXPECTED[status]
    html = status_badge(status)
    assert label in html  # never colour alone: the text label is always there
    assert icon in html
    assert f"rr-badge--{tone}" in html
    assert status_text(status) == f"{icon} {label}"


def test_booleans_map_to_verified_and_unverified():
    assert status_text(True) == "✅ Verified"
    assert status_text(False) == "⚠️ Unverified"


def test_status_lookup_is_forgiving():
    assert status_text("Not Found") == "❌ Not found"
    assert status_text(" possible match ") == "⚠️ Possible match"


def test_unknown_status_is_never_shown_as_verified():
    html = status_badge("weird_state")
    assert "Weird state" in html and "rr-badge--amber" in html and "✅" not in html
    assert status_text(None) == "⚠️ Unknown"


def test_components_escape_html():
    assert "<script>" not in status_badge("<script>alert(1)</script>")


def test_css_avoids_generated_class_names_and_stays_small():
    assert "emotion-cache" not in style.CSS
    assert ":focus-visible" in style.CSS
    assert len(style.CSS.strip().splitlines()) <= 80


def test_apply_style_and_components_do_not_raise():
    style.apply_style()
    components.page_header("Ask my library", "Answers from your papers.")
    components.page_header("No subtitle")
    components.empty_state("Nothing yet.", "Upload a PDF first.")
    components.empty_state("Nothing yet.")
    components.info_note("Web search sends your query (not your files) to Tavily.")
