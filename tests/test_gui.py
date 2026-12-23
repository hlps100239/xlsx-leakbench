import pathlib,tempfile,unittest,json
from leakbench.gui import run_action

ROOT=pathlib.Path(__file__).resolve().parents[1]
class GuiControllerTests(unittest.TestCase):
    def test_known_verification_scope_and_privacy(self):
        p=ROOT/'fixtures'/'L08_hidden_sheet.xlsx'; v=ROOT/'fixtures'/'values.json'
        r=run_action('verify',p,values_file=v)
        self.assertEqual(r['status'],'LEAK'); self.assertGreater(r['known_match_locations'],0)
        self.assertNotIn(str(ROOT),json.dumps(r))
    def test_sanitize_copy_never_overwrite(self):
        p=ROOT/'fixtures'/'L01_shared_string.xlsx'; v=ROOT/'fixtures'/'values.json'
        original=p.read_bytes()
        r=run_action('sanitize',p,values_file=v,output=p,known_only=True)
        self.assertEqual(r['status'],'INPUT_ERROR'); self.assertEqual(p.read_bytes(),original)
        with tempfile.TemporaryDirectory() as d:
            out=pathlib.Path(d)/'safe-copy.xlsx'; r=run_action('sanitize',p,values_file=v,output=out,known_only=True)
            self.assertEqual(r['status'],'SANITIZED'); self.assertTrue(out.is_file()); self.assertNotIn(d,json.dumps(r))
            check=run_action('verify',out,values_file=v); self.assertEqual(check['status'],'CLEAN')
    def test_data_only_explicit_opt_in(self):
        source=ROOT/'fixtures'/'L08_hidden_sheet.xlsx';v=ROOT/'fixtures'/'values.json'
        with tempfile.TemporaryDirectory() as d:
            output=pathlib.Path(d)/'view.xlsx'
            refused=run_action('data-only',source,values_file=v,output=output)
            self.assertEqual(refused['status'],'INPUT_ERROR');self.assertFalse(output.exists())
            result=run_action('data-only',source,values_file=v,output=output,allow_lossy=True)
            self.assertEqual(result['status'],'DATA_ONLY_EXPORTED');self.assertTrue(result['lossy']);self.assertTrue(output.is_file());self.assertNotIn(d,json.dumps(result))
    def test_guard_incomplete_image_scope(self):
        r=run_action('guard',ROOT/'fixtures'/'C04_clean_image_gap.xlsx')
        self.assertTrue(r['release_blocked']);self.assertTrue(r['scope_incomplete'])
    def test_invalid_input_not_echoed(self):
        r=run_action('verify','SYNTHETIC-PRIVATE-PATH-DO-NOT-ECHO',values_file='missing.json')
        self.assertEqual(r['status'],'INPUT_ERROR'); self.assertNotIn('SYNTHETIC-PRIVATE',json.dumps(r))
if __name__=='__main__':unittest.main()
