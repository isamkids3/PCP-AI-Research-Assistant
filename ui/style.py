"""App-wide CSS for what .streamlit/config.toml can't express. Owner: Person D.

apply_style() injects one small <style> block. Selectors use stable hooks only:
data-testid attributes, plain elements, :focus-visible, and our own `rr-` classes
(used by ui/components.py). Never Streamlit's generated `st-emotion-cache-*` classes,
which change between versions. Colours match the palette in .streamlit/config.toml.
"""

from __future__ import annotations

import streamlit as st

CSS = """
:root {
  --rr-ink: #1F1D1A; --rr-muted: #5C574E; --rr-teal: #0F5E5B; --rr-rule: #DDD5C5;
  --rr-vellum: #F1ECE1;
  --rr-green: #1E6B3E; --rr-green-bg: #E6F1E8; --rr-amber: #7A4F00; --rr-amber-bg: #FBF0D9;
  --rr-red: #9A3832; --rr-red-bg: #F8E6E3; --rr-grey: #55514A; --rr-grey-bg: #ECE8E0;
}
/* Reading width and rhythm */
[data-testid="stMainBlockContainer"] { max-width: 72rem; }
[data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li {
  line-height: 1.65;
}
h1, h2, h3 { letter-spacing: -0.01em; }
[data-testid="stCaptionContainer"] { color: var(--rr-muted); }
/* Visible keyboard focus everywhere: a solid teal ring, never removed */
:focus-visible { outline: 2px solid var(--rr-teal) !important; outline-offset: 2px; }
/* Tables: steady numbers, soft row rules, a light zebra stripe */
[data-testid="stTable"] table, [data-testid="stMarkdownContainer"] table {
  font-variant-numeric: tabular-nums; border-collapse: collapse;
}
[data-testid="stTable"] tbody tr:nth-child(even),
[data-testid="stMarkdownContainer"] tbody tr:nth-child(even) { background: var(--rr-vellum); }
[data-testid="stTable"] td, [data-testid="stMarkdownContainer"] td {
  border-bottom: 1px solid var(--rr-rule);
}
[data-testid="stMetricValue"] { font-variant-numeric: tabular-nums; }
/* Components (ui/components.py) */
.rr-page-header { margin: 0 0 1.5rem; padding-bottom: 0.75rem;
  border-bottom: 1px solid var(--rr-rule); }
.rr-page-header h2 { margin: 0; padding: 0; }
.rr-page-header p { margin: 0.35rem 0 0; color: var(--rr-muted); }
.rr-badge { display: inline-flex; align-items: center; gap: 0.3em; padding: 0.1em 0.55em;
  border-radius: 0.375rem; font-size: 0.85em; font-weight: 600; line-height: 1.5;
  white-space: nowrap; vertical-align: baseline; border: 1px solid transparent; }
.rr-badge--green { color: var(--rr-green); background: var(--rr-green-bg); border-color: #BFD9C6; }
.rr-badge--amber { color: var(--rr-amber); background: var(--rr-amber-bg); border-color: #EBD3A3; }
.rr-badge--red { color: var(--rr-red); background: var(--rr-red-bg); border-color: #E8C3BE; }
.rr-badge--grey { color: var(--rr-grey); background: var(--rr-grey-bg); border-color: #D6D0C4; }
.rr-empty { padding: 2rem 1.5rem; text-align: center; color: var(--rr-muted);
  border: 1px dashed var(--rr-rule); border-radius: 0.375rem; margin: 0.5rem 0 1rem; }
.rr-empty strong { display: block; color: var(--rr-ink); margin-bottom: 0.25rem; }
.rr-note { padding: 0.5rem 0.85rem; margin: 0.25rem 0 0.75rem; color: var(--rr-muted);
  border-left: 3px solid var(--rr-teal); background: var(--rr-vellum);
  border-radius: 0 0.375rem 0.375rem 0; font-size: 0.925em; }
/* Password page (ui/login.py): st-key-* classes come from st.container(key=...) */
.st-key-rr-login { position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%);
  width: min(26rem, calc(100vw - 2rem)); }
@media (max-height: 560px) { .st-key-rr-login { position: static; transform: none;
  margin: 1rem auto; } }
.st-key-rr-login-card { padding: 2rem; background: #FFFDF8;
  box-shadow: 0 1px 2px rgba(31, 29, 26, 0.04), 0 8px 24px rgba(31, 29, 26, 0.06); }
.st-key-rr-login [data-testid="stCaptionContainer"] { text-align: center; line-height: 1;
  padding-bottom: 0.125rem; } /* matches the gap above the eyebrow: equal top/bottom space */
.rr-login-head { margin-bottom: 1.25rem; padding-bottom: 1rem;
  border-bottom: 1px solid var(--rr-rule); }
.rr-login-eyebrow { margin: 0; color: var(--rr-teal); font-size: 0.75rem; font-weight: 600;
  letter-spacing: 0.12em; text-transform: uppercase; line-height: 1; }
.rr-login-head h1.rr-login-title { margin: 0.5rem 0 0.4rem; padding: 0; font-size: 2rem; }
.rr-login-sub { margin: 0; color: var(--rr-muted); line-height: 1.5; }
"""


def apply_style() -> None:
    """Inject the app-wide CSS. Call once per run, right after st.set_page_config()."""
    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)
