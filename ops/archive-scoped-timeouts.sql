-- Scoped timeout for archival RPCs; no global settings or privilege change.
alter function public.atlas_archive_page_v1(text,bigint,bigint,integer) set statement_timeout='25s';
alter function public.atlas_compact_history_v1(text,text,integer) set statement_timeout='75s';
notify pgrst, 'reload schema';
