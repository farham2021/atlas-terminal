import copy,datetime as dt,unittest
import test_v61 as fixtures
N=fixtures.N
from atlas.v61.analytics import walk_forward
class LearningValidation(unittest.TestCase):
    def test_offsets_and_permutations_preserve_result_and_manifest(self):
        rows=fixtures.Oos().samples();expected=walk_forward(rows)
        changed=copy.deepcopy(rows)
        for r in changed:
            for key in ('decision_at','label_end'):
                t=dt.datetime.fromisoformat(r[key]);r[key]=t.astimezone(dt.timezone(dt.timedelta(hours=14))).isoformat()
        self.assertEqual(expected,walk_forward(list(reversed(changed))))
    def test_missing_ids_and_invalid_windows_rejected(self):
        rows=fixtures.Oos().samples();rows[0]['id']=None
        with self.assertRaises(ValueError):walk_forward(rows)
        for config in ({'test':0},{'train':True},{'purge':-1},{'candidates':[]},{'candidates':[float('nan')]}):
            with self.assertRaises(ValueError):walk_forward([],**config)
    def test_future_labels_rejected_at_live_collection_clock(self):
        with self.assertRaises(ValueError):walk_forward(fixtures.Oos().samples(),as_of=N)
    def test_input_change_is_versioned_but_production_remains_locked(self):
        a=fixtures.Oos().samples();b=copy.deepcopy(a);b[0]['net_r']+=.001
        x,y=walk_forward(a),walk_forward(b)
        self.assertNotEqual(x['input_sha256'],y['input_sha256'])
        self.assertNotEqual(x['parameter_version'],y['parameter_version'])
        self.assertFalse(y['production_approved']);self.assertFalse(y['production_parameters_changed'])
if __name__=='__main__':unittest.main()
