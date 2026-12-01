-- Enable Row Level Security on every table, with NO policies (owner: Person D).
--
-- Effect: the public anon key can no longer read or write anything through the
-- Supabase REST API. The app talks to Supabase only from the Streamlit server, so
-- it uses the service-role key (which bypasses RLS) and that key never reaches a
-- browser.
--
-- ORDER MATTERS: first put the service-role key in SUPABASE_KEY (secrets.toml and
-- the Streamlit Cloud secrets), confirm the app still works, THEN run this file.
-- Running it while the app still uses the anon key cuts the app off from its data.

alter table settings            enable row level security;
alter table papers              enable row level security;
alter table pages               enable row level security;
alter table matrix_cells        enable row level security;
alter table ref_check_runs      enable row level security;
alter table ref_check_items     enable row level security;
alter table feedback_items      enable row level security;
alter table snowball_runs       enable row level security;
alter table snowball_candidates enable row level security;
alter table qa_log              enable row level security;
alter table events              enable row level security;
alter table cache               enable row level security;
