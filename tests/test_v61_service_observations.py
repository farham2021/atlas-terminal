import copy,datetime as dt,unittest
from atlas.v61.service_observations import advance,safe_advance,summarize,seal,CHANNEL_SLA,verify,restore
N=dt.datetime(2026,12,21,2,tzinfo=dt.timezone.utc)
def snapshot(now=N):return {'generated_at':now.isoformat(),'collection_started_at':(now-dt.timedelta(seconds=90)).isoformat(),'health':{k:{'status':'VERIFIED','at':now.isoformat()} for k in CHANNEL_SLA}}
class ServiceObservations(unittest.TestCase):
 def test_first_real_sample_never_backfills_past_days_or_approves_mission(self):
  x=advance(None,snapshot(),N);m=summarize(x)
  self.assertEqual(x['started_at'],N.isoformat());self.assertEqual(m['retained_cycles'],1);self.assertEqual(len(x['days']),1);self.assertFalse(x['full_mission_approved']);self.assertFalse(x['execution_authorized'])
 def test_snapshot_clock_is_rechecked_without_trusting_green_label(self):
  s=snapshot();s['health']['market']['at']=(N-dt.timedelta(seconds=4501)).isoformat();s['health']['radar']['at']=(N+dt.timedelta(seconds=1)).isoformat();s['health']['news'].pop('at');del s['health']['broad']
  x=advance(None,s,N);states=x['latest']['channels'];self.assertEqual(states['market']['status'],'STALE');self.assertEqual(states['radar']['status'],'TIME_UNVERIFIED');self.assertEqual(states['news']['status'],'TIME_UNVERIFIED');self.assertEqual(states['broad']['status'],'UNAVAILABLE')
 def test_exact_repetition_is_idempotent_and_never_improves_rate(self):
  x=advance(None,snapshot(),N);self.assertEqual(advance(x,snapshot(),N),x)
  s=snapshot();s['health']['market']['status']='UNAVAILABLE'
  with self.assertRaisesRegex(ValueError,'SAME_CLOCK_CONFLICT'):advance(x,s,N)
 def test_reordered_clock_rejected(self):
  x=advance(None,snapshot(),N);old=N-dt.timedelta(seconds=1)
  with self.assertRaisesRegex(ValueError,'ROLLBACK'):advance(x,snapshot(old),old)
 def test_history_corruption_is_quarantined_without_reset_or_core_permission(self):
  x=advance(None,snapshot(),N);x['days'][0]['cycles']=999
  result=safe_advance(x,snapshot(),N);self.assertEqual(result['status'],'HISTORY_REJECTED');self.assertFalse(result['history_reset']);self.assertFalse(result['execution_authorized']);self.assertEqual(safe_advance(result,snapshot(),N+dt.timedelta(hours=1)),result)
 def test_gap_is_unknown_observation_not_downtime(self):
  x=advance(None,snapshot(),N);later=N+dt.timedelta(hours=4);x=advance(x,snapshot(later),later);m=summarize(x)
  self.assertEqual(m['retained_cycles'],2);self.assertEqual(m['channels']['market']['fresh_sample_fraction'],1);self.assertEqual(m['gap_events'],1);self.assertEqual(m['max_gap_seconds'],14400);self.assertNotIn('uptime',m);self.assertIn('not',m['basis'])
 def test_daily_counts_and_sample_denominators_include_unavailable_cycles(self):
  x=advance(None,snapshot(),N);later=N+dt.timedelta(minutes=15);s=snapshot(later);s['health']['market']['status']='UNAVAILABLE';x=advance(x,s,later);m=summarize(x)
  self.assertEqual(m['channels']['market']['fresh_sample_fraction'],.5);self.assertEqual(m['channels']['market']['UNAVAILABLE'],1)
 def test_retention_is_bounded_to_183_utc_days_without_fabricated_samples(self):
  x=None
  for i in range(190):
   t=N+dt.timedelta(days=i);x=advance(x,snapshot(t),t)
  self.assertEqual(len(x['days']),183);self.assertEqual(summarize(x)['retained_cycles'],183);self.assertEqual(x['started_at'],N.isoformat());self.assertEqual(x['days'][0]['day_utc'],(N+dt.timedelta(days=7)).date().isoformat())
 def test_resealed_invalid_count_still_rejected(self):
  x=advance(None,snapshot(),N);x.pop('sha256');x['days'][0]['channels']['market']['FRESH']=2;x=seal(x)
  with self.assertRaisesRegex(ValueError,'STATE_COUNTS'):verify(x)
 def test_no_snapshot_or_previous_journal_mutation(self):
  s=snapshot();s['forward']={'records':[{'private':'fixture'}]};before=copy.deepcopy(s);x=advance(None,s,N);old=copy.deepcopy(x);later=N+dt.timedelta(minutes=15);advance(x,snapshot(later),later)
  self.assertEqual(s,before);self.assertEqual(x,old);self.assertNotIn('private',str(x))
 def test_future_or_missing_publication_clock_rejected(self):
  with self.assertRaisesRegex(ValueError,'PUBLICATION_CLOCK'):advance(None,snapshot(N+dt.timedelta(seconds=1)),N)
  with self.assertRaisesRegex(ValueError,'PUBLICATION_CLOCK'):advance(None,{},N)
 def test_old_collector_snapshot_can_restore_verified_sidecar_without_reset(self):
  x=advance(None,snapshot(),N);later=N+dt.timedelta(minutes=15);restored=restore(None,x,later);y=advance(restored,snapshot(later),later)
  self.assertEqual(y['started_at'],x['started_at']);self.assertEqual(y['summary']['retained_cycles'],2);self.assertEqual(y['parent_state_sha256'],x['sha256'])
 def test_valid_newer_snapshot_wins_over_stale_sidecar(self):
  x=advance(None,snapshot(),N);later=N+dt.timedelta(minutes=15);y=advance(x,snapshot(later),later)
  self.assertEqual(restore(y,x,later),y);self.assertEqual(restore(x,y,later),y)
 def test_restore_never_ignores_invalid_conflicting_or_future_state(self):
  x=advance(None,snapshot(),N);bad=copy.deepcopy(x);bad['started_at']='invalid'
  self.assertEqual(restore(x,bad,N)['status'],'HISTORY_REJECTED')
  body={k:v for k,v in x.items() if k!='sha256'};other=seal({**body,'parent_state_sha256':'0'*64})
  self.assertEqual(restore(x,other,N)['reason'],'SERVICE_RESTORE_CONFLICT')
  self.assertEqual(restore(None,x,N-dt.timedelta(seconds=1))['reason'],'SERVICE_RESTORE_FUTURE')
 def test_restore_same_instant_different_offset_cannot_hide_conflict(self):
  x=advance(None,snapshot(),N);body={k:v for k,v in x.items() if k!='sha256'}
  body['last_observed_at']=N.astimezone(dt.timezone(dt.timedelta(hours=3,minutes=30))).isoformat();other=seal(body)
  self.assertEqual(restore(x,other,N)['reason'],'SERVICE_RESTORE_CONFLICT')
if __name__=='__main__':unittest.main()
