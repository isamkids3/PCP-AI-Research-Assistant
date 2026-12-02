-- reset_all_data(): wipe the app back to a clean slate for a new user (owner: Person D).
--
-- Deletes every research record (papers, pages, matrix, reference checks, feedback,
-- Discover runs, Ask history), the usage history (events) and the API/LLM cache, and
-- resets the personal settings (language, citation style, inclusion criteria, chapters)
-- by deleting them so the app falls back to its defaults. Feature flags (flag_*) are
-- kept, otherwise every tab would disappear.
--
-- A function call is one transaction: it either fully succeeds or changes nothing.
-- Only the server-side service-role key may call it (see the grants below).
--
-- ONE-TIME SETUP: run this whole file in the Supabase SQL editor. The app's
-- Settings -> "Reset all data" button calls it through supabase.rpc("reset_all_data").

create or replace function public.reset_all_data()
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
  truncate table
    pages, matrix_cells, papers,
    ref_check_items, ref_check_runs,
    feedback_items,
    snowball_candidates, snowball_runs,
    qa_log, events, cache;
  delete from settings where key not like 'flag\_%' escape '\';
end;
$$;

revoke execute on function public.reset_all_data() from public, anon, authenticated;
grant execute on function public.reset_all_data() to service_role;
