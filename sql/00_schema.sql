-- PhD Research Assistant — initial schema (Section 4.4). FROZEN after Step 0.
-- Later changes go in NEW numbered files: sql/NN_<owner>_<change>.sql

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
