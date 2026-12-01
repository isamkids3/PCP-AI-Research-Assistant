# PhD Research Assistant — Build Spec for ILMUcode

> **How to use this file:** Put it in the root of the repo as `SPEC.md`. Four people (A, B, C, D) build in parallel — see **Section 3b** for who owns which files.
>
> **Step 1 (Person A only, ~20 min):** tell ILMUcode: *"Read SPEC.md fully. You are Person A. Do Step 0 (the skeleton) from Section 3b exactly, run `pytest` and `ruff check`, and report back."* Push to `main`.
>
> **Step 2 (everyone, in parallel):** each person pulls `main`, creates their branch, and tells their own ILMUcode session:
> *"Read SPEC.md fully. You are Person \<X\>. Implement your next task from Section 3b. Only create or edit files that Section 3b assigns to Person \<X\>. If you need any change to a file you don't own, STOP and tell me instead of editing it. Run `pytest` and `ruff check` before reporting back."*

---

## FILL IN BEFORE STARTING (team does this, not the AI)

```
LLM_BASE_URL        = https://api.ilmu.ai/v1      # OpenAI-compatible endpoint (docs.ilmu.ai)
LLM_API_KEY         = <sk-... key — put in .streamlit/secrets.toml, never in code>
LLM_MODEL           = <e.g. ilmu-glm-5.3 or ilmu-v3.1 — use whichever your hackathon credits/plan cover>
LLM_MAX_INPUT_TOKENS= <context window of the chosen model: 200000 for ilmu-v3.1, 1000000 for ilmu-glm-5.3>
CITATION_STYLE      = <APA7 | NUMERIC>     # what mum's university requires
INCLUSION_CRITERIA  = <mum's own words: topic, methods, years, population, language>
THESIS_CHAPTERS     = <e.g. "1 Introduction; 2 Literature Review; 3 Methodology; ...">
CONTACT_EMAIL       = <team email, used for Crossref/OpenAlex "polite pool">
TAVILY_API_KEY      = <tvly-... key from app.tavily.com — free plan, no card needed>
WEB_SEARCH_DAILY_CAP= 100        # max Tavily calls per day across the whole app
APP_PASSWORD        = <simple password for the app>
```

---

## 1. Context

You are building a web app for **one real user: a PhD student** (the mother of a team member). It must be **reliable** above all else: it will be judged on (a) whether it runs and does what it claims, and (b) whether she actually uses it on her real files. Prefer simple, boring, working code over clever code. **Never invent data. When unsure, show "unverified" or "not found" instead of guessing.**

The app has six features:
1. **Literature matrix** — extract aim, method, sample, findings, limitations from her PDFs, each with page number and a verified quote.
2. **Reference checker** — check a thesis chapter (.docx) against Crossref and OpenAlex.
3. **Supervisor feedback tracker** — turn pasted comments into a chapter-sorted checklist.
4. **Bilingual (English / Bahasa Melayu)** — a language setting for all AI-generated output.
5. **Citation chasing (snowballing)** — discover related papers via OpenAlex, screened against her inclusion criteria.
6. **Ask my library** — question answering over her uploaded papers with page citations.

---

## 2. Hard constraints

- **Language:** Python 3.11.
- **App:** Streamlit, single app, deployed on Streamlit Community Cloud.
- **Database:** Supabase (Postgres) via the `supabase` Python client. Secrets come from `st.secrets`.
- **Allowed libraries:** `streamlit`, `supabase`, `openai` (OpenAI-compatible client), `langgraph`, `langchain-core`, `langchain-openai`, `tavily-python`, `httpx`, `pydantic` (v2), `pymupdf`, `python-docx`, `rapidfuzz`, `rank_bm25`, `pandas`, `openpyxl`, `pytest`. Pin exact installed versions in `requirements.txt`.
- **Agent framework: LangGraph.** Use it for the two agentic parts only: the reference-repair agent (Feature 2) and the snowballing graph (Feature 5). The matrix, feedback tracker and Ask features stay as plain pipelines through `core/llm.py`. LangGraph's API changed in its 1.0 release, so **read the docs for the exact version you install** and do not copy older tutorial code.
- **Do NOT use:** LangChain chains, LangChain vector stores or document loaders, LlamaIndex, any vector database, any embedding model, Docker, background workers, or any library not listed above without asking first.
- **No secrets in code or git.** Add `.streamlit/secrets.toml` to `.gitignore`. Provide `.streamlit/secrets.example.toml`.
- **Every external call (LLM, Crossref, OpenAlex) must:** have a timeout (LLM 120 s, HTTP 20 s), retry up to 2 times with backoff, be cached in the database, and never crash the app — show a friendly `st.error` instead.
- **Every slow action** shows `st.spinner` or `st.progress`.
- **Every user action** is logged to the `events` table (this is our evidence of real use).
- Code must be readable: type hints, short functions, docstrings on public functions.

---

## 3. Project structure

Owner of each file in brackets. **FROZEN** = created complete in Step 0, then never edited except through the change process in Section 3b.

```
app.py                         [D] FROZEN — password gate, sidebar, calls each tab's render()
pyproject.toml                 [A] FROZEN — ruff + pytest config
requirements.txt               [A] FROZEN — ALL libraries pinned in Step 0
.gitignore  .gitattributes     [A] FROZEN
.streamlit/secrets.example.toml [A] FROZEN — every secret key listed in Step 0
README.md                      [D]
SPEC.md                        [nobody edits during the build day]

core/                          shared building blocks
  llm.py                       [A]  the ONLY place that talks to the LLM
  text_utils.py                [A]  normalise, verify_quote
  pdf.py                       [A]  PDF → pages, scanned detection
  schemas.py                   [A]  FROZEN — ONLY models shared by 2+ people (see Section 3b)
  db.py                        [D]  Supabase client + helpers
  cache.py                     [D]  cache_get / cache_set
  events.py                    [D]  log_event
  settings.py                  [D]  get_setting / set_setting / flag

features/
  matrix.py  matrix_schemas.py           [A]  Feature 1 + Feature 4
  references.py  references_schemas.py   [B]  Feature 2 (pipeline, regexes, classification)
  apis/crossref.py                       [B]  Crossref client
  apis/openalex.py                       [C]  OpenAlex client
  ref_repair_agent.py                    [C]  Feature 2 agent (LangGraph tool-calling agent)
  snowball.py  snowball_schemas.py       [C]  Feature 5 (LangGraph StateGraph)
  web_search.py                          [C]  Tavily wrapper + LangChain tool (Section 10b)
  feedback.py  feedback_schemas.py       [D]  Feature 3
  ask.py  ask_schemas.py                 [D]  Feature 6

ui/
  tab_library.py                [A]
  tab_references.py             [B]
  tab_discover.py               [C]
  tab_feedback.py  tab_ask.py  tab_settings.py  tab_usage.py   [D]

sql/
  00_schema.sql                 [A] FROZEN — every table from Section 4.4
  NN_<owner>_<change>.sql       [owner] any later change = a NEW file, never edit an old one

scripts/spike_tools.py          [C]

tests/
  test_core_llm.py  test_text_utils.py  test_pdf.py  test_matrix.py   [A]
  test_references.py  test_crossref.py                                  [B]
  test_openalex.py  test_ref_repair.py  test_snowball.py  test_web_search.py  [C]
  test_db.py  test_feedback.py  test_ask.py                             [D]
  fixtures/a/  fixtures/b/  fixtures/c/  fixtures/d/                    [each owner their own folder]
```

---

## 3b. Team ownership and version control (no merge conflicts)

**Why there will be no merge conflicts:** git only conflicts when two branches change the same lines of the same file. Here, every file has exactly one owner, every shared file is written completely in Step 0 and then frozen, and every cross-person dependency is a function signature that already exists (as a stub) before anyone starts. If everyone follows the three rules below, two branches never touch the same file.

### The three rules
1. **Only edit files you own** (Section 3 brackets). This applies to your ILMUcode session too — tell it so every time.
2. **Never edit a FROZEN file.** If you truly need a change (e.g. a new library), post it in the team chat; **Person A** makes it in one tiny PR to `main`, merges it within 10 minutes, and everyone runs `git merge origin/main` on their branch.
3. **Never change a function signature someone else calls** (the contracts below). Add a new function instead.

### Roles
| Person | Owns | Order of work |
|---|---|---|
| **A — Core + Matrix** | `core/llm.py`, `core/text_utils.py`, `core/pdf.py`, `core/schemas.py`, Feature 1, Feature 4, all FROZEN config files | Step 0 → Milestone 1 → help B with Milestone 2 |
| **B — References** | Feature 2 pipeline, `apis/crossref.py` | citation regexes + tests (no dependencies, start immediately) → Milestone 2 |
| **C — Agents** | `apis/openalex.py`, `web_search.py`, `ref_repair_agent.py`, Feature 5, the tool-calling spike | spike → `openalex.py` + `web_search.py` → `ref_repair_agent.py` → Milestone 4 |
| **D — App, data, deploy** | `app.py`, `core/db.py`, `core/cache.py`, `core/events.py`, `core/settings.py`, Features 3 & 6, Settings + Usage tabs, Supabase, Streamlit Cloud, merging to `main` | Supabase + deploy → core data files → Milestone 3 → Milestone 5 |

### Step 0 — the skeleton (Person A, ~20 minutes, before anyone else codes)
Person A's ILMUcode creates **every file in Section 3**, so nobody ever needs to create a shared file later:
- All FROZEN files complete: `requirements.txt` with **every** library from Section 2 pinned; `pyproject.toml` (ruff: line-length 100, double quotes; pytest: `testpaths = ["tests"]`); `.gitignore` (include `.streamlit/secrets.toml`, `__pycache__/`, `.venv/`); `.gitattributes` with `* text=auto eol=lf` (stops Windows/Mac line-ending conflicts); `secrets.example.toml` with every key from the FILL IN block; `sql/00_schema.sql` with every table from Section 4.4.
- `core/schemas.py` complete with the shared models listed below.
- Every other `.py` file created with the **exact contract signatures below**, bodies `raise NotImplementedError("owner: X")`.
- Every `ui/tab_*.py` has `def render() -> None: st.info("Coming soon")`.
- `app.py` complete: imports every tab's `render()`, wraps each in `try/except`, never changes again. A tab is shown only if `flag("tab_<name>", default=False)` is true, so unfinished tabs stay hidden. Owners switch their tab on by setting `flag_tab_<name>` to `true` in the `settings` table (Supabase table editor, or the Settings tab once D ships it) — a data change, not a code change, so no conflicts.
- One placeholder test per test file (`def test_placeholder(): assert True`) so `pytest` passes.

**While A builds Step 0**, the others do work that needs no repo: **B** collects her real chapter and writes 15+ in-text citation test strings; **C** gets the ILMU and Tavily keys and runs the tool-calling spike in a scratch folder; **D** creates the Supabase project, runs `00_schema.sql` as soon as it's pushed, and connects Streamlit Cloud to `main`.

### Contracts (signatures fixed in Step 0 — implement them, never change them)
```python
# core/llm.py                                   [A]
def chat(messages: list[dict], temperature: float = 0.0) -> str
def chat_json(messages: list[dict], schema: type[BaseModel], temperature: float = 0.0) -> BaseModel
def get_chat_model() -> "ChatOpenAI"
def estimate_tokens(text: str) -> int

# core/text_utils.py                            [A]
def normalise(text: str) -> str
def verify_quote(quote: str, pages: dict[int, str], claimed_page: int) -> tuple[bool, int | None]

# core/pdf.py                                   [A]
def extract_pages(pdf_bytes: bytes) -> dict[int, str]
def is_probably_scanned(pages: dict[int, str]) -> bool
def with_page_markers(pages: dict[int, str]) -> str

# core/db.py                                    [D]
def get_client() -> "supabase.Client"
def list_papers(status: str | None = None) -> list[dict]
def get_pages(paper_id: str) -> dict[int, str]
def insert_paper(row: dict) -> str               # returns id
# core/cache.py                                 [D]
def cache_get(key: str) -> str | None
def cache_set(key: str, value: str) -> None
# core/events.py                                [D]
def log_event(event_type: str, detail: dict) -> None   # event_type prefixed by feature: "matrix_", "refs_", ...
# core/settings.py                              [D]
def get_setting(key: str, default: str | None = None) -> str | None
def set_setting(key: str, value: str) -> None
def flag(name: str, default: bool = False) -> bool   # reads settings key "flag_<name>" ('true'/'false')

# features/apis/crossref.py                     [B]
def get_by_doi(doi: str) -> dict | None
def search_bibliographic(query: str, rows: int = 3) -> list[dict]

# features/apis/openalex.py                     [C]
def get_work(doi_or_id: str) -> dict | None
def search_works(query: str, per_page: int = 3) -> list[dict]
def search_by_author_year(surname: str, year: int) -> list[dict]
def get_referenced_works(openalex_id: str) -> list[dict]
def get_citing_works(openalex_id: str, limit: int = 25) -> list[dict]
def rebuild_abstract(inverted_index: dict | None) -> str | None

# features/web_search.py                        [C]
def tavily_search(query: str, max_results: int = 5) -> list[WebResult]
web_search  # LangChain @tool

# features/ref_repair_agent.py                  [C]   called by B's references.py
def repair_reference(ref: ParsedRef) -> RepairResult
```
**Shared models in `core/schemas.py`** (because two people use them): `ParsedRef`, `RepairResult`, `WebResult`. Every other model lives in its owner's `*_schemas.py`.

**Working against unfinished contracts:** if you call a function whose owner hasn't finished it yet, mock it in your tests (`unittest.mock.patch`) and keep going. Never "quickly implement" someone else's stub.

### Git workflow
```bash
# once, after Step 0 is on main
git checkout -b feat/<your-letter>-<feature>      # e.g. feat/b-references

# commit small and often
git add <only your files>                          # never `git add .`
git commit -m "refs: add APA in-text regex"

# every ~2 hours, and before opening a PR
git fetch origin
git merge origin/main                              # merge, don't rebase — no force-pushing needed
ruff format . --check && ruff check . && pytest
git push -u origin feat/<your-letter>-<feature>
```
- Open a PR into `main`. **Person D merges** (squash merge) once tests pass. Streamlit Cloud deploys from `main` automatically.
- **Protect `main`** in GitHub settings: no direct pushes (except Person A's Step 0 and frozen-file fixes).
- Run `ruff format` on **your files only** before every commit, so formatting never shows up as a change in someone else's file.
- If a conflict ever appears, it means a rule was broken: run `git diff --name-only origin/main...HEAD` to see which file you touched that isn't yours, and revert that file (`git checkout origin/main -- <file>`).

---

## 4. Shared core (Milestone 0)

### 4.1 `core/llm.py`

The ILMU API is **OpenAI-compatible** at `https://api.ilmu.ai/v1` (Bearer `sk-` key). Use the `openai` client with `base_url` set. Also expose a LangChain chat model for the LangGraph agents:

```python
def get_chat_model() -> "ChatOpenAI":
    """langchain_openai.ChatOpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY, model=LLM_MODEL, temperature=0, timeout=120, max_retries=2)"""
```

```python
def chat(messages: list[dict], temperature: float = 0.0) -> str: ...
def chat_json(
    messages: list[dict], schema: type[BaseModel], temperature: float = 0.0
) -> BaseModel: ...
def estimate_tokens(text: str) -> int: ...  # len(text) // 3 is fine (conservative)
```

`chat_json` rules:
- Append to the system prompt: the JSON schema (from `schema.model_json_schema()`) and "Reply with ONLY valid JSON matching this schema. No markdown, no commentary."
- Do **not** rely on a JSON mode or tool-calling feature existing.
- Extract JSON robustly: strip markdown fences, take the outermost `{...}`.
- Validate with Pydantic. On failure, retry up to 2 times, sending the validation error back to the model. After that, raise `LLMError`.
- Cache by `sha256(model + messages + schema name)`.
- Read `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` from `st.secrets`.

### 4.2 `core/text_utils.py`

```python
def normalise(text: str) -> str:
    """NFKC unicode normalisation, fix ligatures, join words hyphenated across line
    breaks ('meth-\\nod' -> 'method'), collapse whitespace, lowercase."""


def verify_quote(quote: str, pages: dict[int, str], claimed_page: int) -> tuple[bool, int | None]:
    """Return (verified, actual_page).
    1. Check claimed_page first: rapidfuzz.fuzz.partial_ratio(normalise(quote), normalise(page)) >= 90.
    2. If not found there, check all other pages; if found, return (True, that_page) — the page is corrected.
    3. Otherwise return (False, None).
    Quotes shorter than 5 words are never verified (too easy to match by chance)."""
```

### 4.3 `core/pdf.py`

```python
def extract_pages(pdf_bytes: bytes) -> dict[int, str]:   # 1-indexed page numbers, PyMuPDF page.get_text("text")
def is_probably_scanned(pages: dict[int, str]) -> bool:  # True if > 50% of pages have < 50 characters
def with_page_markers(pages: dict[int, str]) -> str:     # "[PAGE 1]\n...\n[PAGE 2]\n..."
```

If a PDF is scanned, show: "This PDF looks scanned (no text layer), so it can't be read yet." and skip it. Do not attempt OCR.

### 4.4 Database — `sql/00_schema.sql` (FROZEN after Step 0; later changes go in new numbered files)

```sql
create table settings (key text primary key, value text);
-- keys: language ('EN'|'BM'), citation_style, inclusion_criteria, chapters

create table papers (
  id uuid primary key default gen_random_uuid(),
  title text, authors text, year int, doi text, openalex_id text,
  language text,                         -- 'EN' | 'BM' | 'OTHER'
  source text not null,                  -- 'uploaded' | 'suggested'
  status text not null default 'active', -- 'active' | 'suggested' | 'accepted' | 'rejected'
  suggestion_reason text,
  filename text,
  created_at timestamptz default now()
);

create table pages (
  paper_id uuid references papers(id) on delete cascade,
  page_no int, text text,
  primary key (paper_id, page_no)
);

create table matrix_cells (
  paper_id uuid references papers(id) on delete cascade,
  field text,                            -- 'aim'|'method'|'sample'|'findings'|'limitations'
  value text, page int, quote text, verified boolean,
  output_language text,
  primary key (paper_id, field)
);

create table ref_check_runs (id uuid primary key default gen_random_uuid(), filename text, created_at timestamptz default now());
create table ref_check_items (
  id uuid primary key default gen_random_uuid(),
  run_id uuid references ref_check_runs(id) on delete cascade,
  kind text,                -- 'reference' | 'intext_missing_from_list' | 'list_not_cited' | 'format'
  raw text, parsed jsonb,
  status text,              -- 'verified' | 'mismatch' | 'possible_match' | 'found_online' | 'not_found' | 'issue'
  issue text, matched jsonb, score real
);

create table feedback_items (
  id uuid primary key default gen_random_uuid(),
  chapter text, comment text, action text,
  verified boolean, done boolean default false,
  created_at timestamptz default now(), done_at timestamptz
);

create table snowball_runs (id uuid primary key default gen_random_uuid(), params jsonb, created_at timestamptz default now());
create table snowball_candidates (
  id uuid primary key default gen_random_uuid(),
  run_id uuid references snowball_runs(id) on delete cascade,
  openalex_id text, doi text, title text, year int, abstract text, oa_url text,
  direction text,           -- 'references' | 'cited_by'
  seed_title text, depth int,
  decision text,            -- 'include' | 'exclude' | 'uncertain'
  reason text
);

create table qa_log (id uuid primary key default gen_random_uuid(), question text, answer text, citations jsonb, created_at timestamptz default now());
create table events (id uuid primary key default gen_random_uuid(), event_type text, detail jsonb, created_at timestamptz default now());
create table cache (key text primary key, value text, created_at timestamptz default now());
```

### 4.5 `app.py`

- Password gate using `st.secrets["APP_PASSWORD"]` (store auth state in `st.session_state`).
- Tabs: **Library & Matrix · Reference Checker · Feedback · Discover · Ask · Settings · Usage**.
- Global language setting (EN/BM) read from `settings` and shown in the sidebar.
- Every tab's logic wrapped in `try/except` → `st.error("Something went wrong: …")`. One broken tab must never break the others.

**Tool-calling spike (do this first in Milestone 0, max 45 minutes):** write `scripts/spike_tools.py` that binds one dummy tool (`get_weather(city: str) -> str`) to `get_chat_model()` with `.bind_tools(...)`, asks "What's the weather in Kuala Lumpur?", and prints whether the response contains a tool call with correct arguments. Then run a tiny LangGraph agent with that tool end to end. Report the result.
- If tool calling works → continue with LangGraph as specified.
- If it fails → report the exact error. Fallback: the model replies with JSON `{"tool": ..., "args": ...}`, validated by Pydantic, and our own code runs the tool inside the same LangGraph graph (LangGraph does not require native tool calling for custom nodes).

**Milestone 0 is done when:** the app deploys, the password works, all 7 tabs render when their `flag_tab_<name>` is set to `true` (placeholders are fine), `llm.chat("Say hello")` returns text from ILMU, the tool-calling spike result is reported, the DB connects, `log_event` writes a row, and the tests for `normalise` and `verify_quote` pass.

---

## 5. Feature 1 — Literature matrix (Milestone 1) — HIGHEST PRIORITY

**User flow:** Upload one or more PDFs → progress bar per paper → table with one row per paper and columns Title, Year, Aim, Method, Sample, Findings, Limitations → each cell shows value + "p. N" + ✅ (verified) or ⚠️ (unverified) → expand a row to see the exact quotes → download as Excel.

**Steps per paper:**
1. `extract_pages`. If scanned → warn and skip.
2. Save the paper and pages to the DB.
3. If `estimate_tokens(full text) <= LLM_MAX_INPUT_TOKENS * 0.7` → send the whole paper with page markers.
   Otherwise → **fallback:** for each field, score pages by keyword hits (e.g. limitations: "limitation", "limitasi", "future research"; method: "method", "kaedah", "participants", "design"), send the first page plus the top-scoring pages within budget.
4. Call `chat_json` with schema:

```python
class Cell(BaseModel):
    value: str  # short summary, max ~40 words, in OUTPUT language; "Not reported" if absent
    page: int | None
    quote: str | None  # VERBATIM from the paper, in the paper's ORIGINAL language, 8–40 words


class PaperExtraction(BaseModel):
    title: str
    authors: str
    year: int | None
    doi: str | None
    paper_language: Literal["EN", "BM", "OTHER"]
    aim: Cell
    method: Cell
    sample: Cell
    findings: Cell
    limitations: Cell
```

5. System prompt must say: use only the paper's text; if a field is not reported, value = "Not reported", page and quote = null; quotes must be copied exactly, never translated or paraphrased; write `value` in {English | Bahasa Melayu} per the setting.
6. Run `verify_quote` on every cell. Store `verified` and the corrected page.
7. Log event `matrix_extracted` with paper id, number of verified cells, and seconds taken.

**Table features:** sort by any column, filter by year, Excel export via openpyxl (include page and verified columns). Re-running a paper replaces its cells.

**Done when:** 5 of her real PDFs (including 1 Malay paper if available) produce a full table, at least 80% of cells verified, and the export opens in Excel.

---

## 6. Feature 2 — Reference checker (Milestone 2) — HIGHEST PRIORITY

**User flow:** Upload a .docx chapter → progress bar → summary counts (verified / mismatch / possible match / not found / citation issues) → tables per category → download as Excel.

**Steps:**
1. Read paragraphs with `python-docx`. Find the reference list: the last heading or paragraph matching (case-insensitive) `References|Reference List|Bibliography|Rujukan|Bibliografi`. Everything after it = reference entries (one per non-empty paragraph). Everything before = body text.
2. **Parse references** with `chat_json`, in batches of 10:
   ```python
   class ParsedRef(BaseModel):
       raw: str
       first_author_surname: str | None
       authors: list[str]
       year: str | None  # keep suffixes like "2020a"
       title: str | None
       venue: str | None
       doi: str | None
   ```
   Also extract DOIs with a regex (`10\.\d{4,9}/\S+`, strip trailing punctuation) and prefer the regex result over the LLM's.
3. **Look up each reference** (`features/apis/crossref.py` [B] and `features/apis/openalex.py` [C], include `mailto=CONTACT_EMAIL` on every request, cache everything):
   - Has DOI → Crossref `GET https://api.crossref.org/works/{doi}`. If 404, record "DOI not found" and continue with a title search.
   - Title search → Crossref `GET https://api.crossref.org/works?query.bibliographic={title + first author + year}&rows=3`.
   - Still no good match → OpenAlex `GET https://api.openalex.org/works?search={title}&per-page=3`.
   - Pick the candidate with the best `rapidfuzz.fuzz.token_set_ratio` on normalised titles.
4. **Classify:**
   - score ≥ 90 → compare year and DOI: all equal → `verified`; any different → `mismatch` with issue text, e.g. "Year is 2019 in your list but 2018 in Crossref", plus the correct value.
   - 75–89 → `possible_match` ("Please check: closest match is …").
   - < 75 → `not_found`. **Wording must be:** "Not found in Crossref or OpenAlex — may be a book, thesis, local journal or grey literature. Please check manually." **Never** say the reference is fake or doesn't exist.
   - **Reference-repair agent (LangGraph tool-calling agent, `features/ref_repair_agent.py`):** for every `possible_match` and `not_found` reference, B's `references.py` calls `repair_reference(ref)`; Person C builds the agent behind it. The agent's tools are thin wrappers over `apis/crossref.py` and `apis/openalex.py`, all cached:
     `crossref_by_doi(doi)`, `crossref_search(query)`, `openalex_search(query)`, `openalex_by_author_year(surname, year)`, and `web_search(query)` (Section 10b).
     System prompt: try the scholarly databases first (DOI, shortened title, author + year, alternative spelling). Use `web_search` **only after** the databases fail — it is meant for books, theses, Malaysian/local journals and grey literature. Use at most **3 web searches per reference**. Stop as soon as there's a confident match or after the step limit; never invent metadata. Set the **recursion/step limit to 10**.
     Final output validated by Pydantic: `{status: 'verified'|'mismatch'|'possible_match'|'found_online'|'not_found', matched: {title, year, doi, url, source} | None, evidence: str}`.
     **The agent proposes; code decides:** recompute `token_set_ratio` between her title and the agent's `matched.title` and apply the same thresholds above. If the code check disagrees, keep the code's verdict.
     **Web results can never produce `verified`.** If the only match came from `web_search` and the title score is ≥ 90, the status is `found_online` with the URL shown: "Found online (not in Crossref/OpenAlex) — please confirm the details at this link." Below 90 → `not_found`.
     Save every tool call and its result to `events` (`ref_repair_step`) so the trace can be shown in the demo.
5. **In-text ↔ reference list** (plain code, no LLM):
   - **APA7:** regex for parenthetical `(Smith, 2020)`, `(Smith & Lee, 2020)`, `(Smith et al., 2020a; Lee, 2019)` and narrative `Smith (2020)`, `Smith et al. (2020)`. Split on `;`. Key = (normalised first-author surname, year incl. suffix). Handle "n.d.". Handle Malay names reasonably: if the surname isn't matched, also try matching any author name token.
   - **NUMERIC:** find `[1]`, `[1, 3]`, `[2–5]`; expand ranges; compare against list numbering.
   - Report `intext_missing_from_list` and `list_not_cited`.
6. **Format checks (APA7 only, keep to these three):** reference list in alphabetical order by first author; every entry has a year in parentheses; DOIs written as `https://doi.org/...`. Report as `format` issues.
7. Log event `references_checked` with counts.

**Done when:** her real chapter runs end to end, a test chapter with 3 deliberately planted errors (wrong year, missing reference, uncited reference) reports all 3, and tests for the citation regexes and classification thresholds pass using fixture JSON (no network calls in tests).

---

## 7. Feature 3 — Supervisor feedback tracker (Milestone 3)

**User flow:** Paste text (an email or copied comments) → "Extract" → items appear grouped by chapter, each with a checkbox → ticking a box saves immediately → filter: open / done / all → progress bar per chapter.

**Steps:**
- `chat_json` with the chapter list from settings:
  ```python
  class FeedbackItem(BaseModel):
      chapter: str  # one of the chapter names, or "General"
      comment: str  # VERBATIM excerpt of the supervisor's words
      action: str  # short to-do in the output language


  class FeedbackList(BaseModel):
      items: list[FeedbackItem]
  ```
- Verify each `comment` against the pasted text with `verify_quote` (treat the pasted text as page 1). Unverified → ⚠️.
- Allow manual add, edit and delete of items.
- Log events `feedback_extracted` and `feedback_done`.

**Done when:** a real feedback email turns into a sensible checklist, and ticks persist after a page reload.

---

## 8. Feature 4 — Bilingual EN / BM (part of Milestones 1, 3, 6)

- One setting: **output language** (EN or BM), in the sidebar and the Settings tab.
- All AI-written text (`value`, `action`, answers, screening reasons) is written in the output language.
- **Quotes are always verbatim in the source's original language**, never translated — otherwise quote verification breaks.
- Matrix shows a "Language" column (from `paper_language`).
- All UI labels may stay in English (do not build a full UI translation).

**Done when:** the same Malay paper produces a matrix row in EN and in BM, with quotes in Malay in both cases, and verified.

---

## 9. Feature 5 — Citation chasing / snowballing (Milestone 4)

**User flow:** Discover tab → choose seed papers (uploaded papers with a DOI) → set max depth (default 1, max 2) and max candidates (default 30, max 50) → "Run" → live progress log ("Checking 12 papers that cite X…") → results list: title, year, DOI link, open-access link if any, direction, decision, reason → for `include` and `uncertain`: buttons **Add to library as suggestion** / **Reject**.

**Implementation: a LangGraph `StateGraph` (explicit workflow graph) in `features/snowball.py`.**

State (TypedDict): `run_id, queue: list[{paper, depth}], seen: set[str], pending: list[candidate], results: list[candidate], max_depth, max_candidates, log: list[str]`.

Nodes:
1. `pick_seed` — pop the next item from `queue`.
2. `fetch_neighbours` — OpenAlex `GET /works/doi:{doi}` (or by OpenAlex ID) → `referenced_works` (backward; batch fetch with `/works?filter=openalex_id:W1|W2|...`, up to 50 per call) and `/works?filter=cites:{openalex_id}&sort=cited_by_count:desc&per-page=25` (forward). Drop anything in `seen`. Add to `pending` until `max_candidates` would be exceeded.
3. `screen` — for each pending candidate: rebuild the abstract from `abstract_inverted_index` (place each word at its positions, join with spaces). No abstract → `uncertain`, "No abstract available". Otherwise call `chat_json` with the `Screen` schema against INCLUSION_CRITERIA.
4. `decide_follow` — candidates with `include` and `depth + 1 < max_depth` are appended to `queue`. Save all screened candidates to the DB, add to `seen`, append a human-readable line to `log`.

Edges: `START → pick_seed → fetch_neighbours → screen → decide_follow → (conditional)`: if `queue` is non-empty and `len(results) < max_candidates` → `pick_seed`, else → `END`.
Set the graph's recursion limit high enough for the loop (e.g. 100) — the real limits are `max_depth` and `max_candidates`, enforced in code.
Stream the graph's updates to the UI so the progress log updates live. Also render the graph diagram in the Discover tab (LangGraph can export a Mermaid diagram) — useful for the demo.
Screening schema:
```python
class Screen(BaseModel):
    decision: Literal["include", "exclude", "uncertain"]
    reason: str  # one sentence, output language, must mention which criterion
    criteria_met: list[str]
    criteria_failed: list[str]
```
Prompt rules: judge **only** from title + abstract + year; if the abstract is too vague, say `uncertain`.

- Accepted suggestions go into `papers` with `source='suggested'`, `status='accepted'`, plus `suggestion_reason`. They show in the Library tab under "Suggested — no PDF yet" (no matrix extraction until she uploads the PDF).
- Respect OpenAlex politely: `mailto` param; if `OPENALEX_API_KEY` exists in secrets, send it as the `api_key` query param; sleep 0.2 s between calls; cache everything.
- Log event `snowball_run` with counts per decision.

**Done when:** a run from 3 real seed papers completes under 3 minutes with max 30 candidates, every candidate has a decision and a reason, and accept/reject persists.

---

## 10. Feature 6 — Ask my library (Milestone 5)

**User flow:** Ask tab → text box → answer with inline citations like **[Smith 2020, p. 7]** → under the answer, expandable source snippets, each marked ✅ verified or ⚠️ → previous questions listed below.

**Steps:**
- Chunks = each page of each `active` uploaded paper; split pages longer than 2,500 characters into ~1,500-character pieces with 200-character overlap. Keep `paper_id` and `page_no` on every chunk.
- Build a `rank_bm25.BM25Okapi` index over normalised, whitespace-tokenised chunks (cache it in `st.cache_resource`; rebuild when papers change).
- Retrieve the top 8 chunks. Send them labelled `[S1] (Title, Year, p. N) text…`.
- `chat_json` schema:
  ```python
  class Claim(BaseModel):
      text: str
      source_id: str
      quote: str  # quote verbatim from that source


  class Answer(BaseModel):
      answer: str  # output language, cites like [S1]
      claims: list[Claim]
      insufficient: bool  # true if the sources don't answer the question
  ```
- Rules: answer **only** from the given sources. If `insufficient`, say "Your library doesn't seem to cover this." and show nothing invented.
- Verify each claim's quote against its source page. Replace `[S1]` with `[Author Year, p. N]` in the display.
- Known limitation, shown as a small note in the UI: keyword search works best when the question uses the same language as the papers.
- Log event `question_asked`.

**Done when:** 3 real questions get cited answers with verified quotes, and an off-topic question returns "doesn't seem to cover this".

---

## 10b. Web search via Tavily (Milestone 2 for the tool, Milestone 5 for Ask)

**Provider:** Tavily Search API (search engine built for AI agents). Free plan: 1,000 credits/month; a `basic` search costs 1 credit, `advanced` costs 2. Use `basic` only.

**`features/web_search.py`:**
```python
def tavily_search(query: str, max_results: int = 5) -> list[WebResult]:
    """Call tavily.TavilyClient(api_key=st.secrets["TAVILY_API_KEY"]).search(
         query=query, search_depth="basic", max_results=max_results, include_answer=False,
         include_raw_content=False).
    Return a list of WebResult(title, url, content) parsed from response["results"].
    - Cache by sha256(query) in the `cache` table (repeat queries cost nothing).
    - Before calling, check today's count of `web_search` events; if >= WEB_SEARCH_DAILY_CAP,
      raise WebSearchBudgetExceeded (the agent then reports 'web search limit reached').
    - Log event `web_search` with the query (NOT the results).
    - Timeout 20 s, 2 retries, never crash the app."""


@tool
def web_search(query: str) -> str:
    """LangChain tool for the agents. Search the web for a book, thesis, report or paper that is
    not in Crossref or OpenAlex. Returns up to 5 results as 'title | url | snippet' lines."""
```
We wrap the SDK ourselves (instead of the ready-made LangChain Tavily tool) so we control caching, the daily budget and logging. Document this choice in the README.

**Privacy rule (hard):** only short queries go to Tavily — a reference's title/authors/year, or her typed question. **Never send her thesis text, unpublished findings or uploaded PDF content.** Show a one-line notice next to any web-search control: "Web search sends your query (not your files) to Tavily."

**Where web search is used:**
1. **Reference-repair agent** (Feature 2) — as described there. Controlled by `flag("web_search_refs", default=True)`.
2. **Ask my library — "Also search the web" checkbox** (Feature 6, default off). When ticked:
   - Run the library answer exactly as before, **unchanged**.
   - Separately, run `tavily_search(question)` and ask the LLM (`chat_json`) to summarise only those results, each claim citing a URL.
   - Display in **two clearly separate sections**: "From your library (verified quotes)" and "From the web (not verified — check sources before citing)". **Never mix web content into the library answer.**
   - Controlled by `flag("web_search_ask", default=False)`.

**Done when:** a deliberately obscure but real Malaysian reference (e.g. a local thesis) that Crossref/OpenAlex miss comes back `found_online` with a working URL; a made-up reference stays `not_found`; repeating the same query does not create a second Tavily call (cache hit); and the daily cap stops calls when reached.

---

## 11. Settings and Usage tabs (part of Milestone 0 / 5)

- **Settings:** output language, citation style (APA7 / NUMERIC), inclusion criteria (text area), chapter list. Saved to `settings`.
- **Usage:** counts per event type, events per day (simple `st.bar_chart`), the last 50 events, and **web searches used today / this month vs the cap**. This is our evidence that she used the app.

---

## 12. Tests (write them as you go; `pytest` must pass before each milestone is called done)

- `normalise`: ligatures, hyphenation, whitespace.
- `verify_quote`: exact match, match on a different page (page gets corrected), no match, a quote under 5 words.
- APA in-text regex: at least 10 cases (single, two authors, et al., multiple with `;`, narrative, year suffix, n.d., Malay names).
- Numeric citations: `[1]`, `[1, 3]`, `[2–5]`.
- Reference classification thresholds, using fixture Crossref/OpenAlex JSON.
- Abstract rebuild from `abstract_inverted_index`.
- Snowball graph: run with mocked OpenAlex + mocked screening; assert it stops at `max_candidates` and never exceeds `max_depth`.
- Reference-repair agent: with a mocked chat model that returns a wrong match, assert the code-side threshold check overrides it.
- Web search: with a mocked Tavily client — cache hit makes no second call; daily cap raises `WebSearchBudgetExceeded`; a web-only match is classified `found_online`, never `verified`.
- `chat_json` JSON extraction: fenced JSON, JSON with surrounding text, invalid then valid retry (mock the client).
- **No real network calls in tests.**

---

## 13. Milestones and order (stop and report after each)

| Milestone | Contents | Owner | Priority |
|---|---|---|---|
| Step 0 | Skeleton: every file, frozen config, contracts as stubs (Section 3b) | A | Must, first |
| 0 | Core implementations, DB, password, deploy, tool-calling spike | A (llm, text, pdf), D (db, cache, events, settings, deploy), C (spike) | Must |
| 1 | Literature matrix + EN/BM output | A | Must |
| 2 | Reference checker pipeline | B | Must |
| 2b | `openalex.py`, `web_search.py`, `repair_reference()` agent | C | Must (web search: Should) |
| 3 | Feedback tracker | D | Should |
| 4 | Snowballing | C | Should |
| 5 | Ask my library (+ optional web section) + Settings + Usage tabs | D | Could |

Milestones with different owners run **at the same time**. If time is short, cut from the bottom of this table. Never leave a half-working tab visible: keep its `flag_tab_<name>` set to `false`.

## 14. When you finish each milestone, report

1. What was built, and which files changed — and confirm **every changed file is owned by you** in Section 3. List any change you needed in someone else's file instead of making it.
2. Test results.
3. Exact manual steps to try it.
4. Known limitations or anything you were unsure about. **Do not hide problems.**
