# PhD Research Assistant

A Streamlit web app for one real user: a PhD student finishing her thesis.
It is reliable first — every external call has a timeout, retries, caching and
a friendly error; the app never invents data and marks anything unverified.

## What the app does

All seven tabs below are implemented (each is hidden until its `flag_tab_<name>`
is set to `true` in the `settings` table).

| Tab | Feature |
|---|---|
| **Library & Matrix** | Upload PDFs; extract aim, method, sample, findings, limitations with page numbers and verified quotes; export to Excel |
| **Reference Checker** | Check a .docx chapter against Crossref/OpenAlex; an agent repairs doubtful references; APA7 in-text ↔ list cross-check |
| **Feedback** | Paste supervisor comments → chapter-grouped checklist with progress bars |
| **Discover** | Citation chasing (snowballing) via OpenAlex, screened against her inclusion criteria |
| **Ask** | Question answering over her uploaded papers with page citations and verified quotes |
| **Settings** | Output language (EN/BM), citation style, inclusion criteria, chapters, feature flags |
| **Usage** | Evidence of real use: event counts, events per day, web-search budget |

Every user action is logged to an `events` table in Supabase. AI-written text
is produced in English or Bahasa Melayu per the language setting; **quotes are
always verbatim in the source's original language** so verification works.

## Setup

Requires Python 3.11 (pinned in `.python-version`; Streamlit Cloud deploys 3.11).
If your `.venv` was created with another version, delete it and recreate it:

```bash
py -3.11 -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt   # Windows
# macOS/Linux: .venv/bin/python -m pip install -r requirements-dev.txt
cp .streamlit/secrets.example.toml .streamlit/secrets.toml
```

`requirements.txt` holds only what the app needs at runtime (Streamlit Cloud
installs it); `requirements-dev.txt` adds `pytest` and `ruff`.

Then fill in `.streamlit/secrets.toml` (never committed):

- `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_MAX_INPUT_TOKENS` — the
  ILMU API (OpenAI-compatible endpoint)
- `SUPABASE_URL`, `SUPABASE_KEY` — Project URL and the **service-role** key from
  Supabase → Project Settings → API. The key is only used on the Streamlit
  server and never reaches the browser; with RLS enabled (see below) the public
  anon key has no access at all.
- `TAVILY_API_KEY` — from app.tavily.com (free plan)
- `WEB_SEARCH_DAILY_CAP` — max Tavily calls per day across the app
- `APP_PASSWORD` — the app's password gate
- `CITATION_STYLE`, `INCLUSION_CRITERIA`, `THESIS_CHAPTERS`, `CONTACT_EMAIL`
  (also editable in-app via the Settings tab)

## Running locally

```bash
.venv/Scripts/streamlit run app.py
.venv/Scripts/pytest          # tests — offline: tests/conftest.py blocks Supabase
.venv/Scripts/ruff check .    # lint (line length 100)
```

## Database setup (Supabase)

1. Create a project at https://supabase.com (free plan is enough).
2. In the SQL Editor, paste and run **all** of `sql/00_schema.sql`. It creates
   every table: `settings`, `papers`, `pages`, `matrix_cells`, `ref_check_runs`,
   `ref_check_items`, `feedback_items`, `snowball_runs`, `snowball_candidates`,
   `qa_log`, `events`, `cache`.
3. Put `SUPABASE_URL` and `SUPABASE_KEY` (anon key) in secrets.
4. Smoke test: `insert into settings (key, value) values ('language', 'EN');`
   then `select * from settings;`.

5. Switch `SUPABASE_KEY` to the service-role key, check the app still works,
   **then** run `sql/01_d_enable_rls.sql` (in that order — see below).

Schema changes after Step 0 go in **new** numbered files
(`sql/NN_d_<change>.sql`) — `00_schema.sql` is frozen. Change files so far:

| File | What it does |
|---|---|
| `sql/01_d_enable_rls.sql` | Enables Row Level Security on all 12 tables, with no policies |
| `sql/02_d_reset_all_data.sql` | Adds `reset_all_data()`, used by Settings → Reset all data (run once) |

**Row Level Security:** without RLS, anyone holding the anon key (which
Supabase treats as public) could read and change every table through the REST
API. `01_d_enable_rls.sql` turns RLS on with no policies, so the anon key gets
nothing, while the server-side service-role key (which bypasses RLS) keeps
working. Run it only after the app uses the service-role key, or the app loses
access to its data.

## Deploying to Streamlit Community Cloud

1. Push `main` to GitHub.
2. On https://share.streamlit.io, deploy the repo: branch `main`, main file
   `app.py`, Python 3.11.
3. In the app's Settings → Secrets, paste the full secrets TOML.
4. Deploys are automatic on every push to `main`.

## Team ownership and git workflow (SPEC Section 3b, summarised)

Four people build in parallel without merge conflicts by following three
rules:

1. **Only edit files you own** (bracketed owners in SPEC Section 3).
2. **Never edit a FROZEN file** (`app.py`, `requirements.txt`, `pyproject.toml`,
   `.gitignore`, `secrets.example.toml`, `sql/00_schema.sql`, `core/schemas.py`).
   Needed changes go through Person A in a tiny PR to `main`.
3. **Never change a function signature someone else calls** — the contracts in
   SPEC Section 3b. Add a new function instead.

Git workflow per person: branch `feat/<letter>-<feature>` from `main`; commit
small and often (`git add <only your files>`); every ~2 hours
`git fetch origin && git merge origin/main`; run `ruff format` on **your files
only**, then `ruff check . && pytest` before pushing. Open a PR into `main`;
Person D squash-merges once tests pass. `main` is protected — no direct
pushes except Person A's frozen-file fixes. Unfinished tabs stay hidden via
`flag_tab_<name>` = `false` in the `settings` table (a data change, not a code
change). Working against an unfinished teammate contract? Mock it in tests
(`unittest.mock.patch`) and keep going — never implement someone else's stub.

## Design choices

- **LangGraph only for the two agentic parts.** The reference-repair agent and
  the snowballing graph genuinely benefit from tool-calling loops and a state
  graph. Everything else (matrix extraction, feedback extraction, Ask) is a
  plain single-call pipeline through `core/llm.py` — fewer moving parts, fewer
  failure modes, easier to test.
- **Our own Tavily wrapper** (`features/web_search.py`) instead of the
  ready-made LangChain tool, so we control caching (repeat queries cost
  nothing), the daily call cap (`WEB_SEARCH_DAILY_CAP`, enforced from the
  `events` table) and logging — the query is logged, never the results. Only
  short queries go to Tavily: never thesis text, unpublished findings or
  uploaded PDF content. The UI always shows: "Web search sends your query
  (not your files) to Tavily."
- **"The agent proposes; code decides."** In reference repair, the agent's
  suggested match is re-checked in plain code: the fuzzy title score
  (`rapidfuzz.token_set_ratio ≥ 90`) and the same thresholds as the pipeline
  decide the final status. If the code check disagrees with the agent, the
  code's verdict wins. Web results can never produce `verified` — at best
  `found_online`. This keeps an over-eager LLM from fabricating a clean bill
  of health.
- **Fail soft everywhere.** Cache misses return `None`, event logging prints
  to stderr, settings fall back to defaults — a Supabase outage degrades
  features instead of crashing the app. Every tab is wrapped in try/except.
- **BM25, not embeddings.** Ask-my-library uses `rank_bm25` keyword retrieval
  per the allowed-library list; the known limitation (keyword search works
  best when the question uses the papers' language) is shown in the UI.

## Starting over for a new user

Settings → **Reset all data** wipes the app back to a clean slate: every paper (with its
pages and matrix), reference check, feedback item, Discover run, Ask question, usage event
and cached API/LLM reply, and it resets language, citation style, inclusion criteria and
chapters to their defaults. **Feature flags are kept** (so the tabs stay visible), and the
app password and API keys live in secrets, so they are untouched.

- It asks twice: a summary of what will be deleted (with counts), then you must type `RESET`.
- It runs as one database transaction (`reset_all_data()`), so it either fully succeeds or
  deletes nothing.
- One-time setup: run `sql/02_d_reset_all_data.sql` in the Supabase SQL editor. Until then
  the button explains that the reset isn't set up yet.
- There is no undo. Export anything you need first (the matrix and reference reports have
  Excel downloads).

## Troubleshooting

- **`DBError: SUPABASE_URL / SUPABASE_KEY missing from secrets.toml`** — copy
  `.streamlit/secrets.example.toml` to `.streamlit/secrets.toml` and fill in
  the two Supabase values (they are in the example file now). Every
  DB-backed feature needs them.
- **`DBError: No database in tests`** — `tests/conftest.py` replaces every
  `get_client` with a stub so no test can reach Supabase. A test that needs
  data must patch `get_client` (or the helper it calls) with a fake in its own
  fixture — see `tests/test_db.py` and `tests/test_matrix.py` for the pattern.
- **App lost all data after running `01_d_enable_rls.sql`** — `SUPABASE_KEY`
  is still the anon key. Replace it with the service-role key.
- **Editor shows "unrecognized import streamlit"** — point your IDE's Python
  interpreter at `.venv/Scripts/python.exe` (VS Code: `Ctrl+Shift+P` →
  *Python: Select Interpreter*). The code itself is fine; the IDE is just
  looking at a different Python.
- **Settings/flags not appearing** — flags live in the Supabase `settings`
  table, not in code: add rows like `flag_tab_ask` = `true` there (or use the
  Settings tab once visible).
