# PhD Research Assistant

Streamlit app for a PhD student: literature matrix, reference checker,
supervisor feedback tracker, bilingual (EN/BM) output, citation snowballing,
and "Ask my library" question answering. See `SPEC.md` for the full build spec.

## Stack

Python 3.11 · Streamlit · Supabase (Postgres) · ILMU (OpenAI-compatible) LLM ·
LangGraph (reference-repair agent + snowballing) · Tavily web search.

## Local setup

```bash
py -3.11 -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Windows
cp .streamlit/secrets.example.toml .streamlit/secrets.toml
# then fill in the real values in .streamlit/secrets.toml
.venv/Scripts/pytest
.venv/Scripts/ruff check .
.venv/Scripts/streamlit run app.py
```

## Supabase setup (Person D)

1. Create a project at https://supabase.com (free plan is enough).
2. In the SQL Editor, paste and run **all** of `sql/00_schema.sql`.
   This creates every table: `settings`, `papers`, `pages`, `matrix_cells`,
   `ref_check_runs`, `ref_check_items`, `feedback_items`, `snowball_runs`,
   `snowball_candidates`, `qa_log`, `events`, `cache`.
3. Get the connection values: Project Settings → API:
   - **Project URL** → `SUPABASE_URL` in `.streamlit/secrets.toml`
   - **anon public key** → `SUPABASE_KEY`
4. Add both keys to `.streamlit/secrets.toml` (local) and to the Streamlit
   Cloud app secrets (deployed). Never commit them.
5. Smoke test in the SQL Editor:
   ```sql
   insert into settings (key, value) values ('language', 'EN') on conflict do nothing;
   select * from settings;
   ```

Later schema changes go in new numbered files `sql/NN_d_<change>.sql` —
never edit `00_schema.sql`.

## Deploy (Streamlit Community Cloud)

1. Push `main` to GitHub, then on https://share.streamlit.io deploy the repo
   with branch `main`, main file `app.py`, Python 3.11.
2. In the app's Settings → Secrets, paste the full secrets TOML
   (LLM keys, `SUPABASE_URL`, `SUPABASE_KEY`, `TAVILY_API_KEY`, `APP_PASSWORD`).
3. Every deploy from `main` is automatic after that.

## Design choices

- **Tavily SDK wrapped ourselves** (`features/web_search.py`) instead of using
  the ready-made LangChain Tavily tool, so caching, the daily call cap
  (`WEB_SEARCH_DAILY_CAP`) and event logging are under our control.
- DB/cache/event/settings helpers fail soft: a Supabase outage degrades
  features (cache misses, defaults) instead of crashing the app.
