import copy,json,unittest
from pathlib import Path
from unittest.mock import patch
from scripts.v7_release_surface import render
ROOT=Path(__file__).resolve().parents[1];SHA='c'*40
class ReleaseSurfaceTests(unittest.TestCase):
 def test_validated_evidence_and_unfinished_phases_are_separate_from_forward(self):
  overview,research=render(ROOT,SHA)
  self.assertIn('ATLAS PRO V7',overview);self.assertIn('تأیید نهایی کل مأموریت هنوز صادر نشده',overview)
  self.assertIn('9,867',research);self.assertIn('53,214',research);self.assertIn('27 / 27',research)
  self.assertIn('BACKTEST_DECISIONS_ONLY',research);self.assertNotIn('funding_rate',research)
 def alter(self,path,fn):
  original=Path.read_text
  def read(p,*a,**k):
   text=original(p,*a,**k)
   if str(p).endswith(path):
    value=json.loads(text);fn(value);return json.dumps(value)
   return text
  return patch.object(Path,'read_text',read)
 def test_altered_report_linkage_is_rejected(self):
  with self.alter('jev-canonical-replay-20261220.json',lambda x:x.update(protocol_sha256='0'*64)):
   with self.assertRaisesRegex(ValueError,'RESEARCH_HASH'):render(ROOT,SHA)
 def test_unknown_cost_or_holdout_is_never_promoted_to_approval(self):
  for field in ('full_mission_approved','funding_cash_verified','independent_unseen_holdout'):
   with self.alter('jev-canonical-replay-20261220.json',lambda x:x.update({field:True})):
    with self.assertRaisesRegex(ValueError,'RESEARCH_SCOPE'):render(ROOT,SHA)
 def test_failed_numeric_sample_cannot_be_published_as_verified(self):
  with self.alter('jev-canonical-replay-20261220.json',lambda x:x['numeric_audits'][0].update(status='MISMATCH')):
   with self.assertRaisesRegex(ValueError,'NUMERIC_AUDIT'):render(ROOT,SHA)
  with self.alter('jev-canonical-replay-20261220.json',lambda x:next(iter(x['numeric_audits'][0]['checks'].values())).update(status='MISMATCH')):
   with self.assertRaisesRegex(ValueError,'NUMERIC_AUDIT'):render(ROOT,SHA)
 def test_outcome_counts_and_scope_cannot_be_promoted_or_conflated(self):
  _,research=render(ROOT,SHA)
  self.assertIn('BACKTEST_SCENARIO',research);self.assertIn('620',research);self.assertIn('628',research)
  for field in ('funding_cash_verified','independent_unseen_holdout','full_mission_approved'):
   with self.alter('jev-outcomes-20261221.json',lambda x:x.update({field:True})):
    with self.assertRaisesRegex(ValueError,'OUTCOME_SCOPE'):render(ROOT,SHA)
  with self.alter('jev-outcomes-20261221.json',lambda x:x['summary']['statuses'].update(CLOSED_SCENARIO=999)):
   with self.assertRaisesRegex(ValueError,'OUTCOME_COUNTS'):render(ROOT,SHA)
  with self.alter('jev-outcomes-20261221.json',lambda x:x['implementation_sha256'].update({'atlas_paper_execution_v2.py':'0'*64})):
   with self.assertRaisesRegex(ValueError,'OUTCOME_IMPLEMENTATION'):render(ROOT,SHA)
 def test_invalid_commit_never_becomes_a_link(self):
  with self.assertRaises(ValueError):render(ROOT,'javascript:alert(1)')
 def test_source_hash_mismatch_fails_build_closed(self):
  with self.alter('jev-canonical-replay-20261220.json',lambda x:x['implementation_sha256'].update({'atlas_core.py':'0'*64})):
   with self.assertRaisesRegex(ValueError,'IMPLEMENTATION_HASH'):render(ROOT,SHA)
if __name__=='__main__':unittest.main()
