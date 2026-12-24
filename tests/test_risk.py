"""Synthetic evidence grading regressions. No real personal data."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from leakbench.risk import grade, format_text
from leakbench.gui import run_action
from leakbench.xlsxpkg import build_parts, zip_bytes

ROOT=Path(__file__).resolve().parents[1]

class RiskTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"input.xlsx"

    def make(self, cells, sheet="Sheet1"):
        self.path.write_bytes(zip_bytes(build_parts({"sheets":[{"name":sheet,"cells":[(r,("inline",v)) for r,v in cells]}]})))
        return self.path

    def auto(self,r,kind):
        return next(x for x in r["groups"] if x["source"]=="automatic" and kind in x["categories"])

    def test_strong_and_weak_separate(self):
        k="ghp_"+"Z"*36
        self.make([("A1","name"),("A2","Synthetic Person"),("B2",k),("C2","fictional@example.invalid")])
        before=hashlib.sha256(self.path.read_bytes()).digest()
        r=grade(self.path)
        self.assertEqual(r["status"],"BLOCK")
        self.assertFalse(r["automatic_release_authorized"])
        self.assertTrue(r["groups"],str(r.get("coverage")))
        self.assertEqual(self.auto(r,"github_token")["evidence_score"],90)
        self.assertEqual(self.auto(r,"person_name_column_candidate")["evidence_score"],49)
        self.assertTrue(self.auto(r,"person_name_column_candidate")["ambiguous_context"])
        self.assertEqual(self.auto(r,"email")["evidence_score"],80)
        self.assertEqual(self.auto(r,"github_token")["potential_impact"],"CRITICAL")
        self.assertEqual(before,hashlib.sha256(self.path.read_bytes()).digest())
        for val in (k,"Synthetic Person","fictional@example.invalid",str(self.path)):
            self.assertNotIn(val,json.dumps(r));self.assertNotIn(val,format_text(r))

    def test_no_duplicate_inflation_and_corroboration(self):
        v="fictional@example.invalid"
        self.make([("A1","account"),("A2",v),("A3",v),("B3",v)])
        r=grade(self.path); row=self.auto(r,"email")
        self.assertEqual(row["count"],1)
        self.assertEqual(row["evidence_score"],85)
        self.assertFalse(row["ambiguous_context"])
        self.assertIn("account_column_candidate",row["categories"])

    def test_known_match_and_gap_retained(self):
        p=ROOT/"fixtures"/"L08_hidden_sheet.xlsx"
        from leakbench.verify import load_values
        vals=load_values(ROOT/"fixtures"/"values.json")
        actual=grade(p,vals)
        self.assertTrue(any(x["evidence_score"]==100 for x in actual["groups"]))
        with patch("leakbench.risk.inspect_opaque",side_effect=RuntimeError("secret exception")):
            r=grade(p,vals)
        self.assertEqual(r["exit_code"],2)
        self.assertTrue(r["scope_incomplete"])
        self.assertTrue(any(x["evidence_score"]==100 for x in r["groups"]))
        self.assertNotIn("secret exception",json.dumps(r))

    def test_unreadable_encrypted_malformed_and_image(self):
        for data in (b"not a spreadsheet",b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"+b"arbitrary"*30):
            self.path.write_bytes(data)
            r=grade(self.path)
            self.assertEqual(r["status"],"BLOCK");self.assertEqual(r["exit_code"],2)
            self.assertFalse(r["automatic_release_authorized"])
        r=grade(ROOT/"fixtures"/"C04_clean_image_gap.xlsx")
        self.assertEqual(r["status"],"BLOCK")
        self.assertTrue(r["scope_incomplete"])
        self.assertTrue(any(g["evidence_score"] is None for g in r["groups"]))

    def test_clean_scoped_only(self):
        r=grade(self.make([("A1","ordinary data")]))
        self.assertEqual(r["status"],"NO_MATCHES_IN_SCOPE")
        self.assertEqual(r["exit_code"],0);self.assertFalse(r["automatic_release_authorized"])
        self.assertEqual(r["groups"],[])

    def test_optional_ner_advisory_and_missing(self):
        self.make([("A1","ordinary data")])
        with patch("leakbench.ner_review.review_workbook",return_value={"verdict":"REVIEW_REQUIRED","package_or_scope_gaps":False,"limit_reached":False,"candidate_occurrences":{"person_name_candidate":2}}):
            r=grade(self.path,ner=True)
        self.assertEqual(r["status"],"REVIEW_REQUIRED",str(r.get("coverage")))
        self.assertEqual(r["groups"][0]["evidence_score"],40)
        with patch("leakbench.ner_review.review_workbook",return_value={"verdict":"REVIEW_INCOMPLETE"}):
            r=grade(self.path,ner=True)
        self.assertEqual(r["exit_code"],2);self.assertFalse(r["coverage"]["ner"])

    def test_mutable_input_blocks(self):
        self.make([("A1","ordinary data")])
        from leakbench.opaque import inspect_opaque
        def changed(*a,**kw):
            result=inspect_opaque(*a,**kw)
            self.make([("A1","other ordinary data")])
            return result
        with patch("leakbench.risk.inspect_opaque",side_effect=changed):
            r=grade(self.path)
        self.assertFalse(r["coverage"]["stable_input"])
        self.assertEqual(r["status"],"BLOCK")

    def test_cli_and_gui_never_echo_source(self):
        val="fictional@example.invalid"
        self.make([("A1",val)],sheet="syntheticprivate")
        cmd=[sys.executable,"-B","-m","leakbench","risk",str(self.path),"--json","--locations"]
        p=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True)
        r=json.loads(p.stdout)
        self.assertEqual(p.returncode,1,str(r.get("coverage")))
        for marker in (val,"syntheticprivate",str(self.path)):
            self.assertNotIn(marker,p.stdout+p.stderr)
        g=run_action("risk",self.path)
        self.assertEqual(g,r)
        self.assertEqual(self.auto(r,"email")["coordinate_samples"],[{"sheet_ordinal":1,"row":1,"column":1}])

    def test_out_of_range_coordinate_blocks(self):
        self.make([("A1","fictional@example.invalid")])
        from zipfile import ZipFile
        from io import BytesIO
        raw=BytesIO()
        with ZipFile(self.path) as inp, ZipFile(raw,"w") as out:
            for name in inp.namelist():
                data=inp.read(name)
                if name=="xl/worksheets/sheet1.xml":
                    data=data.replace(b'r="A1"',b'r="XFE1"')
                out.writestr(name,data)
        self.path.write_bytes(raw.getvalue())
        result=grade(self.path, locations=True)
        self.assertEqual(result["status"],"BLOCK")
        self.assertFalse(result["coverage"]["structure"])
        self.assertTrue(all(not g.get("coordinate_samples") for g in result["groups"]))

    def test_repeat_stable_input_identity(self):
        import os
        from leakbench.risk import _identity
        keys = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
        mismatches = []
        for _ in range(120):
            self.make([("A1", "ordinary data")])
            a = os.stat(self.path)
            with self.path.open("rb") as stream:
                b = os.fstat(stream.fileno())
                stream.read()
                c = os.fstat(stream.fileno())
                d = os.stat(self.path)
            diff = {label: [key for key in keys if getattr(x, key) != getattr(y, key)]
                    for label, x, y in (("path-handle", a, b), ("handle-before-after", b, c), ("path-before-after", a, d))}
            try:
                first = _identity(self.path)
                second = _identity(self.path)
                if first != second:
                    mismatches.append(("identity-before-after", diff))
            except OSError:
                mismatches.append(("identity-refused", diff))
        self.assertEqual(len(mismatches), 0, str(mismatches[:10]))

    def test_windows_ctime_domains_and_mutations(self):
        import os
        from types import SimpleNamespace
        from leakbench.risk import _identity
        self.make([("A1", "ordinary data")])
        actual = os.stat(self.path)
        keys = ("st_mode", "st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
        def fake(**changes):
            attrs = {key: getattr(actual, key) for key in keys}
            attrs.update(changes)
            return SimpleNamespace(**attrs)
        path_stat = fake()
        handle_stat = fake(st_ctime_ns=actual.st_ctime_ns + 100)
        with patch("leakbench.risk.os.name", "nt"), patch("leakbench.risk.os.stat", return_value=path_stat), patch("leakbench.risk.os.fstat", return_value=handle_stat):
            before = _identity(self.path)
            self.assertEqual(before, _identity(self.path))
        # Either domain changing during the read still fails closed;
        # never waive a cross-method file identity mismatch.
        for path_stats, handle_stats in (
            ([path_stat, fake(st_ctime_ns=actual.st_ctime_ns+1)], [handle_stat, handle_stat]),
            ([path_stat, path_stat], [handle_stat, fake(st_ctime_ns=actual.st_ctime_ns+101)]),
            ([path_stat, path_stat], [fake(st_ino=actual.st_ino+1), handle_stat]),
        ):
            with patch("leakbench.risk.os.name", "nt"), patch("leakbench.risk.os.stat", side_effect=path_stats), patch("leakbench.risk.os.fstat", side_effect=handle_stats):
                with self.assertRaises(OSError): _identity(self.path)
        with patch("leakbench.risk.os.name", "posix"), patch("leakbench.risk.os.stat", return_value=path_stat), patch("leakbench.risk.os.fstat", return_value=handle_stat):
            with self.assertRaises(OSError): _identity(self.path)
        with patch("leakbench.risk.os.name", "nt"), patch("leakbench.risk.os.stat", return_value=path_stat), patch("leakbench.risk.os.fstat", return_value=fake(st_ctime_ns=actual.st_ctime_ns+101)):
            self.assertNotEqual(before, _identity(self.path))

    def test_known_filename_only_blocks_share_not_content_verify(self):
        from leakbench.guard import guard
        from leakbench.verify import verify
        from leakbench.quick import scan, protect_all
        val="Private-Project-Secret-Delta"
        self.make([("A1","ordinary data")]);renamed=self.path.with_name(val+".xlsx");self.path.rename(renamed)
        pairs=[("opaque-filename-marker",val)]
        report=grade(renamed,pairs);self.assertEqual(report["status"],"BLOCK")
        self.assertTrue(any(g["evidence_score"]==100 and "supplied_value_filename_match" in g["categories"] for g in report["groups"]))
        self.assertNotIn(val,json.dumps(report));self.assertTrue(guard(renamed,pairs)["release_blocked"])
        self.assertEqual(verify(renamed,pairs,strict=True)["verdict"],"CLEAN")
        out=protect_all(scan(renamed,pairs));self.assertTrue(out["output_created"],out);self.assertNotIn(val,out["output_name"])

    def test_invalid_object_blocked(self):
        self.assertEqual(grade(None)["status"],"BLOCK")
