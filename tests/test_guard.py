import json,pathlib,tempfile,unittest
from leakbench.guard import guard
from leakbench.verify import load_values
ROOT=pathlib.Path(__file__).resolve().parents[1]
class GuardTests(unittest.TestCase):
    def test_known_hidden_value_blocks(self):
        vals=load_values(ROOT/'fixtures'/'values.json')
        p=ROOT/'fixtures'/'L08_hidden_sheet.xlsx'; before=p.read_bytes(); r=guard(p,vals)
        self.assertEqual(r['status'],'MATCHES_FOUND'); self.assertTrue(r['release_blocked']); self.assertGreater(r['known_match_locations'],0)
        self.assertNotIn(str(ROOT),json.dumps(r));self.assertEqual(before,p.read_bytes())
    def test_opaque_image_cannot_pass(self):
        p=ROOT/'fixtures'/'C04_clean_image_gap.xlsx';r=guard(p)
        self.assertTrue(r['release_blocked']);self.assertTrue(r['scope_incomplete'])
    def test_clean_scope_not_full_certificate(self):
        r=guard(ROOT/'fixtures'/'C01_clean_basic.xlsx')
        self.assertEqual(r['status'],'NO_MATCHES_IN_SCOPE');self.assertFalse(r['release_blocked']);self.assertIn('not a universal',r['note'])
    def test_error_no_raw_echo(self):
        r=guard('SYNTHETIC_PRIVATE_PATH_DO_NOT_ECHO')
        self.assertTrue(r['release_blocked']);self.assertNotIn('SYNTHETIC_PRIVATE',json.dumps(r))
if __name__=='__main__':unittest.main()
