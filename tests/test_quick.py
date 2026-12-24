"""Synthetic end-to-end tests of the exact three-step desktop controller."""
import hashlib, json, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from leakbench.quick import scan, protect_all
from leakbench.xlsxpkg import build_parts, zip_bytes
from leakbench.verify import verify, load_values

ROOT=Path(__file__).resolve().parents[1]
class QuickTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.src=self.root/"synthetic-private.xlsx"
    def make(self):
        self.vals=[("opaque-target-01","Synthetic Person"),("opaque-target-02","fictional@example.invalid"),("opaque-target-03","ghp_"+"Z"*36)]
        rows=[("A1","name"),("A2",self.vals[0][1]),("B2",self.vals[1][1]),("C2",self.vals[2][1]),("D2","ordinary control")]
        self.src.write_bytes(zip_bytes(build_parts({"sheets":[{"name":"synthetic-private-sheet","cells":[(r,("inline",v)) for r,v in rows]}]})))
        return self.src
    def test_scan_read_only_then_one_action_masks_all_bands(self):
        self.make(); before=self.src.read_bytes(); r=scan(self.src)
        self.assertEqual({g["evidence_score"] for g in r.report["groups"]},{49,80,90})
        self.assertEqual(list(self.root.iterdir()),[self.src]);self.assertEqual(before,self.src.read_bytes())
        result=protect_all(r);self.assertTrue(result["output_created"],result)
        self.assertFalse(result["automatic_release_authorized"]);self.assertEqual(before,self.src.read_bytes())
        out=self.root/result["output_name"]
        self.assertEqual(verify(out,self.vals,strict=True)["verdict"],"CLEAN")
        self.assertEqual(verify(out,[("opaque-ordinary","ordinary control")],strict=True)["verdict"],"LEAK")
        report=json.dumps([r.report,result]);self.assertNotIn(str(self.src),report)
        for _,v in self.vals:self.assertNotIn(v,report)
    def test_source_change_requires_fresh_review(self):
        self.make();r=scan(self.src);self.src.write_bytes(b"changed")
        result=protect_all(r);self.assertEqual(result["reason"],"SOURCE_CHANGED_RESCAN");self.assertEqual(list(self.root.iterdir()),[self.src])
    def test_collision_never_overwrites(self):
        self.make();r=scan(self.src);out=self.root/"protected-existing.xlsx";out.write_bytes(b"do not overwrite")
        with patch("leakbench.quick._filename",return_value=out.name):result=protect_all(r)
        self.assertFalse(result["output_created"]);self.assertEqual(out.read_bytes(),b"do not overwrite");self.assertEqual(set(self.root.iterdir()),{self.src,out})
    def test_final_basename_checked_for_known_value(self):
        self.make();r=scan(self.src,[("opaque-filename-id","danger")])
        with patch("leakbench.quick._filename",return_value="protected-danger.xlsx"):
            result=protect_all(r)
        self.assertFalse(result["output_created"]);self.assertEqual(list(self.root.iterdir()),[self.src])
    def test_custom_existing_output_folder(self):
        self.make();r=scan(self.src);dest=self.root/"local-output";dest.mkdir()
        result=protect_all(r,output_dir=dest);self.assertTrue(result["output_created"],result)
        self.assertTrue((dest/result["output_name"]).is_file());self.assertEqual(set(self.root.iterdir()),{self.src,dest})
        denied=protect_all(r,output_dir=self.root/"missing");self.assertEqual(denied["reason"],"OUTPUT_DIRECTORY_UNAVAILABLE")
    def test_postcheck_failure_never_installs(self):
        self.make();r=scan(self.src)
        with patch("leakbench.quick.grade",return_value={"status":"BLOCK","scope_incomplete":True}):result=protect_all(r)
        self.assertEqual(result["reason"],"POSTCHECK_REFUSED");self.assertEqual(list(self.root.iterdir()),[self.src])
    def test_unknown_full_copy_refuses_no_automatic_lossy(self):
        shutil.copyfile(ROOT/"fixtures/C04_clean_image_gap.xlsx",self.src);r=scan(self.src)
        self.assertTrue(r.report["scope_incomplete"]);result=protect_all(r)
        self.assertFalse(result["output_created"]);self.assertFalse(result["lossy"]);self.assertEqual(list(self.root.iterdir()),[self.src])
    def test_visible_data_export_only_when_explicit(self):
        shutil.copyfile(ROOT/"fixtures/C04_clean_image_gap.xlsx",self.src);before=self.src.read_bytes();r=scan(self.src)
        self.assertFalse(protect_all(r)["output_created"])
        result=protect_all(r,lossy=True);self.assertTrue(result["output_created"],result);self.assertTrue(result["lossy"])
        self.assertEqual(before,self.src.read_bytes());self.assertEqual(scan(self.root/result["output_name"]).report["status"],"NO_MATCHES_IN_SCOPE")
    def test_known_value_and_cli_read_only(self):
        shutil.copyfile(ROOT/"fixtures/L08_hidden_sheet.xlsx",self.src);values=load_values(ROOT/"fixtures/values.json")
        r=scan(self.src, values);self.assertTrue(any(g["evidence_score"]==100 for g in r.report["groups"]))
        result=protect_all(r);self.assertTrue(result["output_created"],result)
        self.assertEqual(verify(self.root/result["output_name"],values,strict=True)["verdict"],"CLEAN")
        p=subprocess.run([sys.executable,"-B","-m","leakbench","quick",str(self.src),"--values",str(ROOT/"fixtures/values.json")],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(p.returncode,1);self.assertEqual(json.loads(p.stdout)["status"],"BLOCK")
        self.assertEqual(len(list(self.root.iterdir())),2)
