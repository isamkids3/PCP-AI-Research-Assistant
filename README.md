# PhD Research Assistant

A Streamlit web app for one real user: a PhD student finishing her thesis.
It is reliable first — every external call has a timeout, retries, caching and
a friendly error; the app never invents data and marks anything unverified.
Built for the **ILMUcode: Jom Bina! hackathon 2026**.

**Jump to:** [At a glance](#at-a-glance) · [Tech stack](#tech-stack) ·
[Architecture](#architecture) · [Design choices](#design-choices) ·
[Quality & testing](#quality--testing) · [Known limitations](#known-limitations) ·
[Technical docs](#technical-docs) ·
[User guide](#user-guide) · [Setup](#setup)

## At a glance

| | |
|---|---|
| **Problem** | A PhD thesis means juggling dozens of papers, a long reference list, supervisor feedback and an ever-growing reading list, and general chatbots happily invent quotes and references. |
| **User** | One real PhD student, writing in English and Bahasa Melayu, using it on her own papers and chapters. |
| **Solution** | Seven focused tools in one app: literature matrix, reference checker, feedback tracker, citation chasing, Q&A over her own papers, settings and usage evidence. |
| **Core promise** | Never invent data: every extracted claim carries a quote **checked word for word against the source**, references are checked against Crossref and OpenAlex, and anything uncertain is marked ⚠️ instead of guessed. |
| **Bilingual** | All AI-written text in English or Bahasa Melayu; quotes always stay in the source's original language. |
| **Quality** | 318 automated tests that run fully offline, lint-clean, WCAG AA colour contrast. |

## Tech stack

| Layer | Technology | Used for |
|---|---|---|
| Language | Python 3.11 | Everything server-side |
| App & UI | Streamlit 1.67 | The whole web app: tabs, forms, dialogs, `st.iframe`, theming (`.streamlit/config.toml`) plus a small stylesheet (`ui/style.py`) |
| LLM | ILMU API (`ilmu-glm-5.3`, OpenAI-compatible) via `openai` 3.61 | Matrix extraction, reference parsing, feedback extraction, Ask answers, screening, library summary — all through `core/llm.py` |
| Agents | LangGraph 1.2 + `langchain-core` / `langchain-openai` 1.8 | The reference-repair tool-calling agent and the snowballing `StateGraph` |
| Database | Supabase (PostgreSQL) via `supabase` 2.34 | 12 tables, Row Level Security, an atomic `reset_all_data()` function |
| Scholarly data | Crossref API, OpenAlex API via `httpx` 0.28 | Reference lookup, citation chasing, the citation graph |
| Web search | Tavily via `tavily-python` 0.8 | Last-resort lookup for books, theses and local journals; optional web answers in Ask |
| Documents | PyMuPDF 1.28, `python-docx` 1.2 | Reading PDF pages; reading thesis chapters |
| Matching & retrieval | `rapidfuzz` 3.14, `rank_bm25` 0.2 | Quote verification and title matching; keyword retrieval for Ask |
| Validation | `pydantic` 2.14 | Every LLM response is validated against a schema |
| Data & export | `pandas` 3.1, `openpyxl` 3.1 | Tables and Excel downloads |
| Graph view | vis-network 9.1.2 (in the browser) | The interactive Connections graph, as a self-contained page |
| Quality | `pytest` 9.2, `ruff` 0.17 | Tests and lint/format |
| Hosting | Streamlit Community Cloud | Deploys from `main` |

## Architecture

```mermaid
flowchart LR
    U[User's browser] --> APP["app.py<br/>password page + tabs"]
    APP --> UI["ui/<br/>one module per tab"]
    UI --> F["features/<br/>matrix, references, feedback,<br/>snowball, ask, citation graph"]
    F --> C["core/<br/>llm, db, cache, events,<br/>settings, pdf, text_utils"]
    F --> AG["LangGraph agents<br/>ref repair + snowball"]
    AG --> C
    C --> LLM[(ILMU LLM API)]
    C --> DB[(Supabase Postgres)]
    F --> API[(Crossref / OpenAlex)]
    F --> WEB[(Tavily web search)]
```

Three layers, each with one job:

- **`ui/`** draws the tabs and never talks to external services directly.
- **`features/`** holds each feature's pipeline and its Pydantic schemas.
- **`core/`** is the only code that talks to the LLM (`core/llm.py`) and the database
  (`core/db.py`, `cache.py`, `events.py`, `settings.py`), so timeouts, retries, caching and
  error handling live in one place.

| Path | Contents |
|---|---|
| `app.py` | Entry point: page setup, password page, sidebar, tab routing behind feature flags |
| `ui/` | One module per tab, plus `login.py` (password page), `components.py` (shared header, status badges, empty states), `style.py` (CSS), `assets/connections_graph.html` (graph page) |
| `features/` | Feature pipelines: `matrix.py`, `library_summary.py`, `references.py`, `ref_repair_agent.py`, `feedback.py`, `snowball.py`, `ask.py`, `citation_graph.py`, `web_search.py`, `data_reset.py`, and `apis/` (Crossref, OpenAlex clients) |
| `core/` | Shared building blocks: LLM client, database helpers, cache, event log, settings, PDF reading, text normalisation and quote verification |
| `sql/` | `00_schema.sql` (all tables) plus numbered change files |
| `tests/` | 20 test files; `conftest.py` keeps every test offline |
| `SPEC.md` | The full build specification |

## Design choices

- **Never invent data — verify instead.** Every matrix cell, Ask claim and feedback item
  comes with a verbatim quote, checked against the source text with
  `rapidfuzz.partial_ratio ≥ 90` on normalised text (`core/text_utils.verify_quote`). If the
  quote is found on another page, the page number is corrected; quotes under five words are
  never verified. Unverified items are shown with ⚠️, not hidden.
- **"The agent proposes; code decides."** In reference repair, the agent's suggested match
  is re-checked in plain code with the same title-similarity thresholds as the pipeline
  (`title_score`: `token_set_ratio` capped by `token_sort_ratio`, so a generic title like
  "Introduction" can't match a longer one). If the code disagrees with the agent, the code
  wins. Web results can never produce `verified` — at best `found_online`.
- **LangGraph only for the two agentic parts.** The reference-repair agent and the
  snowballing graph genuinely benefit from tool-calling loops and a state graph. Everything
  else (matrix, feedback, Ask, library summary) is a plain single-call pipeline through
  `core/llm.py` — fewer moving parts, fewer failure modes, easier to test.
- **JSON without relying on "JSON mode".** `chat_json` adds the Pydantic schema to the
  prompt, extracts the JSON robustly, validates it, and retries with the validation error
  sent back to the model — so it works with any OpenAI-compatible model.
- **Cache everything external.** LLM replies and Crossref/OpenAlex/Tavily responses are
  cached in the `cache` table (30-day expiry), so repeat work is instant and costs nothing;
  the library summary, Ask index and citation graph are also cached in-process and rebuilt
  only when the library changes.
- **Fail soft everywhere.** Cache misses return `None`, event logging never raises,
  settings fall back to defaults, and every tab is wrapped in try/except — a Supabase or API
  outage degrades one feature instead of crashing the app.
- **Our own Tavily wrapper** (`features/web_search.py`) instead of the ready-made LangChain
  tool, so we control caching, the daily call cap (`WEB_SEARCH_DAILY_CAP`, enforced from the
  `events` table and failing closed) and logging — the query is logged, never the results.
  Only short queries go to Tavily: never thesis text, unpublished findings or PDF content.
- **BM25, not embeddings.** Ask uses `rank_bm25` keyword retrieval (no vector database, per
  the allowed-library list); its known limitation — questions work best in the papers'
  language — is shown in the UI.
- **Bilingual by design.** One output-language setting drives every AI-written text (EN/BM);
  quotes are never translated, because translation would break verification.
- **Citation graph without an LLM.** Connections are computed from OpenAlex reference lists
  (direct citations, shared references, papers several of hers cite that she lacks). The graph
  is built once per library and rendered in the browser with vis-network, so its filters and
  highlighting respond instantly without reloading the page.
- **Security for a single-user app.** A password page with constant-time comparison and a
  lockout after five tries; the Supabase service-role key stays on the server, with RLS on and
  no public policies, so the public anon key can do nothing; data injected into the graph page
  is escaped; "Reset all data" is one database transaction behind two confirmations.
- **Accessible, calm UI.** A "reading room" theme with WCAG AA contrast, a visible keyboard
  focus ring, and status marks that always pair an icon with a text label — never colour
  alone.
- **Built in parallel by four people without merge conflicts.** Every file has one owner,
  shared files were written once and frozen, and cross-owner calls go through fixed function
  contracts (see [Team ownership and git workflow](#team-ownership-and-git-workflow-spec-section-3b-summarised)).

## Quality & testing

- **318 tests in 20 files, all offline.** `tests/conftest.py` replaces every database client
  with a stub, and the LLM, Crossref, OpenAlex and Tavily are mocked, so `pytest` never
  touches the network. Streamlit's `AppTest` drives real pages headlessly (the password page,
  the reset dialog).
- **What's covered:** quote verification, citation regexes (incl. Malay names), APA and
  numeric in-text cross-checks, reference classification thresholds, the repair agent overriding a wrong match, snowball limits,
  JSON extraction and retries, caching, the citation graph, the reset flow, and more.
- **Every external call** has a timeout (LLM 60 s, HTTP 20 s), up to two retries with
  backoff, and a friendly error instead of a crash.
- **Lint and format:** `ruff check .` and `ruff format --check .` (line length 100) are clean.

```bash
.venv/Scripts/pytest            # 318 tests, offline
.venv/Scripts/ruff check .      # lint
```

## Known limitations

We'd rather state these plainly than have them discovered. Each is a deliberate trade-off
for a one-user hackathon build or a known gap, not a hidden failure.

**Reading documents**
- **No OCR.** Scanned PDFs (images of pages) are detected and skipped with a message.
- **One paper per PDF.** Books, journal issues or merged files don't fit the matrix's
  one-row-per-paper model.
- **Very long papers** are trimmed: if a paper exceeds 70% of the model's input budget, only
  the first page plus the pages that best match each matrix field are sent.
- **Duplicate detection** compares the filename and the first page only.
- **Chapters must be `.docx`.** Only body paragraphs are read: references inside tables,
  footnotes or text boxes are not seen, and the reference list needs a heading on its own
  line (*References*, *Reference List*, *Bibliography*, *Rujukan* or *Bibliografi*).

**Accuracy**
- **Only quotes are verified.** Summaries, actions, answers, screening reasons and the
  library overview are AI-written; they are grounded in the source but not checked word for
  word. Quote verification is fuzzy (`partial_ratio ≥ 90`), so a very close paraphrase can
  pass, and quotes under five words are never marked verified.
- **The in-text ↔ reference-list check follows the Citation style setting.** APA 7 matches
  author–year citations; NUMERIC matches square-bracket numbers (`[1]`, `[1, 3]`, `[2–5]`)
  against the list's own labels (`[3]`, `(3)`, `3.`) or, without labels, its order.
  Superscript or round-bracket in-text numbers aren't recognised, and bracketed numbers of
  1000 or more (e.g. a year `[2019]`) are ignored. The three format checks run for APA 7 only.
- **Citation parsing is regex-based.** Unusual forms (corporate authors, "see also…",
  same-author-same-year without a/b suffixes) can be missed or misread.
- **"Not found" is common for books, theses and local journals,** which Crossref and OpenAlex
  cover poorly. The repair agent's web search helps, but web matches are never marked
  verified.
- **Ask uses keyword search (BM25), not embeddings.** Questions in a different language from
  the papers, or using different terms, can miss relevant passages.
- **Discover and the Connections graph depend on OpenAlex.** Papers without a DOI can't be
  Discover seeds, papers without an abstract are screened as *uncertain*, and papers OpenAlex
  doesn't know appear as unconnected.
- **Cached results can be up to 30 days old** (Crossref/OpenAlex/Tavily lookups and LLM
  replies).

**Product scope**
- **One shared password, no user accounts.** Everyone with the password sees the same data
  and settings; it is designed for a single user.
- **The interface is English-only;** only AI-written content switches to Bahasa Melayu.
- **Long jobs block the page.** A long reference list or a 50-candidate Discover run is
  processed one item at a time and can take several minutes; there are no background jobs.
- **Reset all data cannot be undone,** and needs `sql/02_d_reset_all_data.sql` run once
  first.
- **The citation graph needs internet access in the browser** (vis-network and fonts load
  from public CDNs). Its canvas isn't screen-reader accessible; a text list view is provided
  instead.

**External services**
- **It depends on the ILMU API, Supabase, Crossref, OpenAlex and Tavily.** Outages degrade
  the affected feature instead of crashing the app, but that feature is unavailable until
  the service returns.
- **Web search is capped** (`WEB_SEARCH_DAILY_CAP`, Tavily free plan); after the cap it pauses
  until the next day.
- **Tests mock every external service.** There is no automated end-to-end test against the
  live APIs.

## Technical docs

| Document | What's in it |
|---|---|
| [`SPEC.md`](SPEC.md) | The full build specification: constraints, project structure, function contracts, and every feature's steps and acceptance criteria |
| [`sql/00_schema.sql`](sql/00_schema.sql) | Every table |
| [`sql/01_d_enable_rls.sql`](sql/01_d_enable_rls.sql) | Row Level Security on all tables |
| [`sql/02_d_reset_all_data.sql`](sql/02_d_reset_all_data.sql) | The atomic `reset_all_data()` function |
| [`.streamlit/secrets.example.toml`](.streamlit/secrets.example.toml) | Every configuration key the app reads |
| [`.streamlit/config.toml`](.streamlit/config.toml) | The theme (palette, fonts, contrast notes) |
| [`core/llm.py`](core/llm.py) | The only LLM client: caching, retries, JSON validation |
| [`core/text_utils.py`](core/text_utils.py) | Normalisation, quote verification, title scoring |
| [`features/references.py`](features/references.py) · [`features/ref_repair_agent.py`](features/ref_repair_agent.py) | Reference-checking pipeline and the repair agent |
| [`features/snowball.py`](features/snowball.py) | The snowballing `StateGraph` |
| [`features/citation_graph.py`](features/citation_graph.py) · [`ui/assets/connections_graph.html`](ui/assets/connections_graph.html) | Citation graph data and its browser view |
| [User guide](#user-guide) | How to use every feature, below |
| [Troubleshooting](#troubleshooting) | Common setup problems |

## What the app does

*New to the app? Read the [User guide](#user-guide) below.*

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

## User guide

*How to get the most out of every part of the app.*

---

### Contents

1. [What the app does](#1-what-the-app-does)
2. [Getting started (first 15 minutes)](#2-getting-started-first-15-minutes)
3. [Reading the status marks](#3-reading-the-status-marks)
4. [Library & Matrix](#4-library--matrix)
5. [Reference Checker](#5-reference-checker)
6. [Feedback tracker](#6-feedback-tracker)
7. [Discover (citation chasing)](#7-discover-citation-chasing)
8. [Ask my library](#8-ask-my-library)
9. [Settings](#9-settings)
10. [Usage](#10-usage)
11. [Suggested weekly workflow](#11-suggested-weekly-workflow)
12. [Privacy and what leaves the app](#12-privacy-and-what-leaves-the-app)
13. [Limits worth knowing](#13-limits-worth-knowing)
14. [Troubleshooting](#14-troubleshooting)
15. [For whoever runs the app (admin notes)](#15-for-whoever-runs-the-app-admin-notes)

---

### 1. What the app does

The app is a research companion for a PhD thesis. It has six jobs:

| Tab | What it does for you |
|---|---|
| **Library & Matrix** | Reads your PDFs and builds a literature matrix (aim, method, sample, findings, limitations), each with a page number and a quote checked against the paper. Adds an AI overview of your whole library and a map of how your papers cite each other. |
| **Reference Checker** | Checks a thesis chapter (.docx): every reference against Crossref and OpenAlex, plus in-text citations against the reference list. |
| **Feedback** | Turns a supervisor's email or comments into a checklist grouped by chapter. |
| **Discover** | Finds related papers by following citations backwards and forwards (snowballing), and screens them against your inclusion criteria. |
| **Ask** | Answers questions using only your uploaded papers, with page citations and checked quotes. |
| **Settings / Usage** | Your preferences, and a record of how the app has been used. |

**The golden rule of the app:** it never invents data. When it isn't sure, it says
*unverified*, *possible match* or *not found* instead of guessing. Treat those marks as
"please look at this", not as errors.

---

### 2. Getting started (first 15 minutes)

1. **Open the app** and type the app password, then press **Enter** (or the Enter key).
   After 5 wrong tries the page locks for 30 seconds.
2. **Set your output language** in the sidebar: **EN** (English) or **BM** (Bahasa Melayu).
   Every summary, action and answer the AI writes will use it. Quotes always stay in the
   paper's original language, because that's how they're checked.
3. **Go to Settings and fill in two things.** They make the biggest difference to the results:
   - **Thesis chapters**, separated by semicolons. For example:
     `1 Introduction; 2 Literature Review; 3 Methodology; 4 Findings; 5 Discussion; 6 Conclusion`
   - **Inclusion criteria**: what makes a paper relevant to *your* thesis. Be specific (see
     §9 for a good example).
4. **Upload 3–5 of your key PDFs** in **Library & Matrix** and click **Extract matrix**.
5. **Ask one question** in **Ask** about something you know those papers cover. It's the
   quickest way to see how the app works.

When you're done, click **Exit** at the bottom of the sidebar.

---

### 3. Reading the status marks

The same marks are used everywhere. Each one always has an icon and a word, so you never
have to rely on colour alone.

| Mark | Meaning | What to do |
|---|---|---|
| ✅ **Verified** | The quote was found word for word in the source (or the reference matched exactly). | Safe to rely on. You can still glance at the page number. |
| ⚠️ **Unverified** | The AI gave a quote that couldn't be found in the text. | Open the paper and check before citing. |
| ⚠️ **Possible match** | A reference is close to a real publication, but not exact. | Compare the title, year and authors with the suggested match. |
| ❌ **Mismatch** | The reference exists, but your year or DOI differs from the database. | Fix your reference using the "Correct value" shown. |
| ❌ **Not found** | Not in Crossref or OpenAlex. | Often a book, thesis, local journal or report. Check it by hand. It does **not** mean the reference is fake. |
| ❌ **Issue** | A citation problem (missing from the list, never cited, formatting). | Fix it in your chapter. |
| 🌐 **Found online** | Found only through a web search. | Open the link and confirm the details. Web results are never marked verified. |

---

### 4. Library & Matrix

#### Uploading papers
- **Upload one or more PDFs**, then click **Extract matrix**. A progress bar shows each paper.
- **Use PDFs with real text.** If you can select text in the PDF, it works. Scanned PDFs
  (photos of pages) are skipped with a message, because the app doesn't do OCR.
- **One paper per PDF.** Don't upload a whole book or merged files.
- **Uploading the same PDF twice** is detected: you'll be told it's already in your library.
  To extract it again, use **Re-run** (below).

#### The matrix table
- **One row per paper**, numbered **No. 1, 2, 3…** in the order you uploaded them. The numbers
  never change, so "[3]" anywhere in the app always means paper No. 3.
- **Columns:** Title, Year, Language, then **Aim, Method, Sample, Findings, Limitations**.
  Each cell shows a short summary, the page (p. N) and ✅ or ⚠️.
- **"Not reported"** means the paper doesn't say. The app doesn't fill gaps.
- **Filter by year** with the dropdown. Papers keep their numbers when filtered.
- **Download Excel** saves the matrix as a spreadsheet you can sort or add to your thesis
  appendix.

#### Quotes
Under the table, each paper has a **Quotes — [No.] Title** section showing the exact sentence
behind each cell, with its page and status.

- **Re-run in other language (BM/EN)** re-extracts the paper with summaries in the other
  language. The quotes stay in the paper's original language.

#### Library summary (top of the page)
An AI overview of your whole library, built from the matrix:
- a short **overview** of the library;
- **themes**, each listing the papers that belong to it;
- **gaps and recurring limitations**.

Papers are cited by matrix number, like [2, 5]. Citations to papers that don't exist are
removed automatically. It updates by itself when you add papers. It's written by AI, so
check the papers before quoting the summary.

#### Connections between your papers (if switched on)
An interactive map of how your papers relate:
- **Teal dots** are your papers. Bigger dots are cited by more of your other papers.
- **Hollow grey rings** are papers several of yours cite that **you don't have yet**. These
  are often the key works in your area.
- **Dashed rings** are your papers that couldn't be found in OpenAlex.
- **Solid arrows** are direct citations; **dashed lines** mean two papers share references.

**How to use it:**
- **Hover or tap** a paper to light up its connections; **click** it for details and links.
- **Drag** to move, and **scroll or pinch** to zoom.
- The **Graph settings** panel (top-right) lets you:
  - **find a paper** by title (press Enter to zoom to it);
  - set how many shared references count as a link, and how many of your papers must cite a
    missing paper;
  - hide missing papers or shared-reference links;
  - colour your papers by year or by language;
  - **Fit to view**, or **Freeze** the layout.
- **Papers cited by several of yours that you don't have:** a list with DOI and "Read online"
  links. **Add to library as suggestion** puts one on your reading list (see below).
- **Connections as a list** gives the same information as text.

#### Suggested — no PDF yet
Papers you accepted from **Discover** or the graph appear here. Once you get the PDF, upload
it to add it to the matrix.

**Tips to get the most out of it**
- Upload the papers you rely on most first; the matrix and summary get better as the library
  grows.
- Use ⚠️ cells as a reading list: they're where the AI was least certain.
- The graph shines with 10+ papers that have DOIs. Its "missing" papers are often the
  classic works your field expects you to cite.

---

### 5. Reference Checker

#### How to use it
1. **Upload a chapter as a .docx** (Word) file.
2. Make sure the reference list has a heading on its own line: **References**,
   **Reference List**, **Bibliography**, **Rujukan** or **Bibliografi**. Everything after the
   last such heading is treated as the reference list.
3. Click **Run check** and wait. It looks up every reference, so long lists take a few minutes.

#### What you get
- **Summary counts:** verified, mismatch, possible match, found online, not found, and
  citation and format issues.
- **A section for each status**, showing the problem and the **Correct value** from the
  database, ready to copy into your list.
- **In-text vs reference list:**
  - citations in your text with no matching entry in the list;
  - entries in the list never cited in the text.

  It follows your **Citation style** setting: **APA7** matches author–year citations like
  (Smith, 2020); **NUMERIC** matches numbers in square brackets like [1], [1, 3] or [2–5]
  against the list's numbers ([3], (3), 3. — or the list order if entries aren't labelled).
- **Format checks (APA 7 only):**
  - alphabetical order;
  - a year in parentheses in every entry;
  - DOIs written as `https://doi.org/...`.
- **Download Excel**, with all results in one sheet.

#### How references are checked
- **The order:** by DOI first, then by title search in Crossref, then in OpenAlex.
- **Repair step:** doubtful references go through an extra search step. It tries spelling
  variants and author and year searches. If web search for references is switched on, it may
  also look on the web, which helps with books, theses and local journals.
- **Final verdict:** the app's own code checks the title match, so a confident-sounding AI
  can't mark a wrong match as verified.

**Tips**
- **Include DOIs** in your list wherever possible; matching by DOI is the most reliable.
- **For "Possible match",** compare the suggested title carefully. Small wording differences
  in titles are common.
- **"Not found"** is normal for books, Malaysian theses and grey literature.
- **Check one chapter at a time** for faster, clearer results.
- **Set Citation style** in Settings to match your chapter (APA7 or NUMERIC) before running
  the check; the format checks only run for **APA7**.

---

### 6. Feedback tracker

#### How to use it
1. **Paste** your supervisor's email or comments into the box. Copy the whole thing;
   greetings and small talk are ignored.
2. Click **Extract**. Each comment becomes a checklist item:
   - **Chapter**, chosen from your Settings chapter list, or **General** if none fits;
   - **Comment**: the supervisor's exact words;
   - **Action**: a short to-do in your output language.
3. **✅ Verified** means the comment was found word for word in what you pasted. **⚠️** means
   the AI reworded it, so check the original.
4. **Tick** items as you finish them. Ticks are saved immediately.

#### Managing the checklist
- **Filter:** open / done / all.
- **Progress bars** per chapter show how much is done.
- **✎** edits an item and **🗑** deletes it.
- **Add item manually**, for feedback given in a meeting.

**Tips**
- Fill in **Thesis chapters** in Settings first. Otherwise everything lands under "General".
- Paste each email as it arrives, so the list stays your single to-do list for revisions.
- Before a supervisor meeting, filter to **open** and use it as your agenda.

---

### 7. Discover (citation chasing)

#### How to use it
1. **Pick seed papers**, which are papers in your library that have a DOI. Start with 2–3 of
   your most central papers.
2. **Max depth:**
   - **1** looks at papers your seeds cite, and papers that cite your seeds;
   - **2** also follows the papers marked *include* one step further.
3. **Max candidates:** how many papers to screen, up to 50. More takes longer.
4. Click **Run** and watch the live progress log.

#### Results
Each candidate shows:
- title, year, DOI, an open-access link if there is one, and the **direction**: *references*
  (older work your seed cites) or *cited_by* (newer work citing your seed);
- a **decision** (**include / exclude / uncertain**) with a one-sentence **reason** naming the
  criterion it relates to.

For *include* and *uncertain* papers:
- **Accept** adds the paper to your library as a suggestion;
- **Reject** records your decision, so it's skipped in future runs.

**Tips to get the most out of it**
- **Your inclusion criteria drive everything.** Vague criteria give mostly *uncertain*;
  specific ones give clear decisions.
- **No abstract means *uncertain*.** The AI only judges from title, abstract and year.
- **Run again with newly accepted papers as seeds** to explore outward over time.
- **Use *cited_by* results** to find the most recent work in your area.

---

### 8. Ask my library

#### How to use it
1. **Type a question**, e.g. *"What sample sizes do studies on teacher beliefs use?"*
2. Click **Ask**. The answer:
   - uses **only your uploaded papers**;
   - cites them inline like **[Title 2020, p. 7]**;
   - lists the **sources** underneath, each with the exact quote and ✅ or ⚠️.
3. If your papers don't cover the question, you'll see *"Your library doesn't seem to cover
   this."* The app won't make something up.
4. **Previous questions** are listed underneath to revisit.

#### Also search the web (if switched on)
Tick **Also search the web** to get a **separate** section headed *"From the web (not
verified — check sources before citing)"*:
- it is never mixed into the library answer;
- only your typed question is sent to the web-search service, never your files;
- there's a daily limit, shown in **Usage**.

**Tips for better answers**
- **Use the same language as your papers.** The search matches keywords, so an English
  question finds English papers best. Ask in BM for Malay papers.
- **Use the words your papers use** ("self-efficacy", not "confidence").
- **Ask focused questions.** "What limitations do qualitative studies report?" works better
  than "Tell me everything".
- **Check every ⚠️ quote** before using it in your thesis.

---

### 9. Settings

| Setting | What it does | Tip |
|---|---|---|
| **Output language** | Language of all AI-written text (EN / BM). Also in the sidebar. | Quotes never change language. |
| **Citation style** | APA7 or NUMERIC: how the Reference Checker matches in-text citations to the list. | Set it to match your chapter. Format checks run for APA7 only. |
| **Inclusion criteria** | What Discover screens candidates against. | Be specific (example below). |
| **Thesis chapters** | Chapter list used to group feedback, separated by semicolons. | Match your real chapter titles. |
| **Feature flags** | Turn tabs and web search on or off for everyone. | Usually set once by the admin. |
| **Reset all data** | Wipes everything for a clean slate (see below). | Export first! |

#### Writing good inclusion criteria
A general template:

> Peer-reviewed journal articles, conference papers, theses or book chapters; published 2015
> or later; in English or Bahasa Melayu; reports original empirical research or a systematic
> review; abstract available; directly relevant to the research topic.

The same template made specific, which works much better:

> Studies of **primary-school teachers' beliefs about technology integration**; **Malaysia or
> other Southeast Asian countries**; **qualitative or mixed methods**; published **2015 or
> later**; in English or Bahasa Melayu; peer-reviewed articles or PhD theses.

Name your **topic, population, setting, methods, years and languages**.

#### Reset all data (clean slate for a new user)
At the bottom of Settings.

**It deletes:**
- every paper, check, feedback item, Discover run, question and usage event;
- your language, style, criteria and chapters, which go back to their defaults.

**It keeps:**
- the feature flags;
- the password.

It asks **twice**: first it shows what will be deleted (with counts), then you must type
**RESET** to unlock **Delete everything permanently**.

**There is no undo.** Download your matrix and reference reports to Excel first.

---

### 10. Usage

A record that the app is being used:
- counts per type of action;
- a bar chart of activity per day;
- **web searches used today and this month** against the daily limit;
- the last 50 actions.

When the daily web-search limit is reached, web searches pause until the next day. Everything
else keeps working.

---

### 11. Suggested weekly workflow

| When | Do this |
|---|---|
| **New papers found** | Upload the PDFs → check the ⚠️ cells → glance at the Library summary. |
| **Weekly** | Run **Discover** from your newest key papers → accept the good ones → find their PDFs. |
| **While writing** | Use **Ask** to find what your papers say about a point, with page numbers. |
| **After supervisor feedback** | Paste the email into **Feedback** → work through the open items. |
| **Before submitting a chapter** | Run the **Reference Checker** → fix mismatches and issues → re-run. |
| **Monthly** | Look at the **Connections** graph's "papers you don't have": are you missing a key work? |
| **Regularly** | **Download Excel** of the matrix as a backup. |

---

### 12. Privacy and what leaves the app

- **Your PDFs and chapters** are stored in the app's own database and sent to the AI service
  (ILMU) only to build the matrix and answers.
- **Crossref and OpenAlex** (scholarly databases) receive reference titles, authors, years
  and DOIs, never your text.
- **Web search (Tavily)** receives only short queries: a reference's title, author and year,
  or your typed question. **Never your thesis text, findings or PDF content.**
- **The app is protected by one shared password.** Don't share it outside your team.

---

### 13. Limits worth knowing

- **No OCR:** scanned PDFs can't be read. Convert them with an OCR tool first if needed.
- **AI-written parts:** summaries, actions, answers, screening reasons and the library
  overview are written by AI. **Verified quotes** are the only parts checked against the
  source word for word.
- **Not found ≠ fake:** the Reference Checker never says a reference doesn't exist.
- **Ask uses keyword search:** questions in a different language from your papers, or using
  different terms, may miss relevant passages.
- **Discover and the graph** depend on OpenAlex having the paper and its abstract. Local
  journals and theses are often missing.
- **The interface is in English;** only the AI-written content switches to BM.

---

### 14. Troubleshooting

| Problem | What to try |
|---|---|
| "This PDF looks scanned" | Use a text-based PDF, or run OCR on it first. |
| "Already in your library" | It's a duplicate. Use **Re-run** under Quotes to extract it again. |
| Everything in Feedback is under "General" | Fill in **Thesis chapters** in Settings. |
| Discover says *uncertain* for most papers | Make your **inclusion criteria** more specific, and check that papers have abstracts. |
| Ask says "doesn't seem to cover this" | Rephrase using your papers' terms and language, or upload more papers. |
| Reference Checker finds no references | Put a heading such as **References** on its own line above the list. |
| "Web search limit reached" | The daily cap is used up; try again tomorrow. |
| "Too many attempts" on the password page | Wait 30 seconds and try again. |
| A tab is missing | Ask the admin to switch its feature flag on in Settings. |
| "Something went wrong" | Note what you did and the message, refresh the page, and tell the admin. |

---

### 15. For whoever runs the app (admin notes)

- **Feature flags:**
  - most are switched in **Settings → Feature flags** (`tab_library`, `tab_references`,
    `tab_feedback`, `tab_discover`, `tab_ask`, `tab_settings`, `tab_usage`,
    `web_search_refs`, `web_search_ask`);
  - the **Connections graph** uses the `flag_citation_graph` row in the Supabase `settings`
    table: set it to `true`.
- **Web search:** each web search uses one credit of the Tavily plan. The daily cap is
  `WEB_SEARCH_DAILY_CAP` in the app's secrets.
- **One-time database setup for Reset all data:** run `sql/02_d_reset_all_data.sql` in the
  Supabase SQL editor. Running it only creates the function and deletes nothing.
- **New user handover:** use **Reset all data**, then have the new user fill in Thesis
  chapters and Inclusion criteria before anything else.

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
- `CONTACT_EMAIL` — sent to Crossref/OpenAlex for their "polite pool"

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
3. Put `SUPABASE_URL` and `SUPABASE_KEY` in secrets (the anon key is fine for this first
   check; step 5 switches to the service-role key).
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

## External AI tools
- **Claude Code & Antigravity** were used for debugging and refactoring the code and fixing 
  issues that ILMUcode missed. ILMUcode was used for the core development of the project.