-- One-shot, independently verified historical migration. No other tables modified.
create table if not exists public.atlas_history_compaction_receipt (
 id integer primary key check(id=1), completed_at timestamptz not null default now(),
 hf_revision text not null, workflow_run_id text not null, evidence jsonb not null
);
alter table public.atlas_history_compaction_receipt enable row level security;
revoke all on public.atlas_history_compaction_receipt from public,anon,authenticated;
grant select,insert on public.atlas_history_compaction_receipt to service_role;
create or replace function public.atlas_compact_history_v1(p_revision text,p_run_id text,p_restore_rows integer)
returns jsonb language plpgsql security invoker set search_path=pg_catalog,public set timezone='UTC' set extra_float_digits=3 set lock_timeout='2s' set statement_timeout='75s' as $
declare
 d constant text := '79e4c44182dde06abdcc94705bc22d6119722897ac6109f4e30e5fc0f9f091e6';
 t constant text := '3e0b417a94b98a2a749ce38cea65a59070ea24dc7c28d1de44ab0fed22d1c20a';
 r record; actual jsonb; before_bytes bigint; kept_count bigint; kept_hash text; restored_hash text;
 evidence jsonb := '{}'::jsonb;
begin
 if p_revision is null or p_revision !~ '^[a-f0-9]{40}$' or p_run_id is null or p_run_id !~ '^[0-9]{1,30}$' or p_restore_rows is distinct from 89835 then raise exception 'invalid restore acceptance';end if;
 if exists(select 1 from public.atlas_history_compaction_receipt where id=1) then raise exception 'historical compaction already completed';end if;
 if not exists(select 1 from storage.buckets where id='atlas-cold-history-v1' and public=false)
 or (select count(*) from storage.objects where bucket_id='atlas-cold-history-v1' and name in ('atlas_deep_4h_snapshots/'||d||'/full/manifest.json','atlas_tse_snapshots/'||t||'/full/manifest.json'))<>2 then raise exception 'complete private archive manifests not present';end if;
 before_bytes:=pg_database_size(current_database());
 if before_bytes>=475000000 then raise exception 'insufficient maintenance headroom';end if;
 lock table public.atlas_deep_4h_snapshots,public.atlas_tse_snapshots in access exclusive mode nowait;
 -- No schema mutation or cascade; reject any new triggers, foreign keys, publication, inheritance.
 if exists(select 1 from pg_constraint where contype='f' and (conrelid in ('public.atlas_deep_4h_snapshots'::regclass,'public.atlas_tse_snapshots'::regclass) or confrelid in ('public.atlas_deep_4h_snapshots'::regclass,'public.atlas_tse_snapshots'::regclass)))
 or exists(select 1 from pg_trigger where not tgisinternal and tgrelid in ('public.atlas_deep_4h_snapshots'::regclass,'public.atlas_tse_snapshots'::regclass))
 or exists(select 1 from pg_publication_rel where prrelid in ('public.atlas_deep_4h_snapshots'::regclass,'public.atlas_tse_snapshots'::regclass))
 or exists(select 1 from pg_inherits where inhrelid in ('public.atlas_deep_4h_snapshots'::regclass,'public.atlas_tse_snapshots'::regclass) or inhparent in ('public.atlas_deep_4h_snapshots'::regclass,'public.atlas_tse_snapshots'::regclass)) then raise exception 'table dependency changed';end if;
 for r in select * from (values ('atlas_deep_4h_snapshots',6503,6509,d,162),('atlas_tse_snapshots',83332,83332,t,5020)) v(tbl,original_count,upper_id,digest,expected_kept)
 loop
  actual:=public.atlas_archive_inventory_v1(r.tbl);
  if (actual->>'count')::bigint<>r.original_count or (actual->>'max_id')::bigint<>r.upper_id or actual->>'digest' is distinct from r.digest then raise exception 'locked source differs from verified independent backup';end if;
  execute format('create temporary table atlas_keep_history on commit drop as select * from public.%I where captured_at >= (select max(captured_at)-interval ''7 days'' from public.%I)',r.tbl,r.tbl);
  execute 'select count(*),encode(sha256(convert_to(coalesce(string_agg(encode(sha256(convert_to(to_jsonb(t)::text,''UTF8'')),''hex''),'''' order by id),''''),''UTF8'')),''hex'') from pg_temp.atlas_keep_history t' into kept_count,kept_hash;
  if kept_count<>r.expected_kept then raise exception 'retention boundary differs';end if;
  execute format('truncate table public.%I continue identity restrict',r.tbl);
  execute format('insert into public.%I overriding system value select * from pg_temp.atlas_keep_history',r.tbl);
  actual:=public.atlas_archive_inventory_v1(r.tbl);
  restored_hash:=actual->>'digest';
  if (actual->>'count')::bigint<>kept_count or restored_hash is distinct from kept_hash then raise exception 'hot retention integrity failed';end if;
  evidence:=evidence||jsonb_build_object(r.tbl,jsonb_build_object('archived_full_sha256',r.digest,'original_count',r.original_count,'hot_count',kept_count,'cold_only_count',r.original_count-kept_count,'hot_sha256',kept_hash));
  drop table pg_temp.atlas_keep_history;
 end loop;
 evidence:=evidence||jsonb_build_object('database_bytes_before',before_bytes,'independent_restored_rows',p_restore_rows,'policy','last seven days of recorded observations, fixed baseline only');
 insert into public.atlas_history_compaction_receipt(id,hf_revision,workflow_run_id,evidence) values(1,p_revision,p_run_id,evidence);
 return evidence;
end $$;
revoke all on function public.atlas_compact_history_v1(text,text,integer) from public,anon,authenticated;
grant execute on function public.atlas_compact_history_v1(text,text,integer) to service_role;
