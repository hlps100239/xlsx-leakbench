import json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from leakbench import ner_review as n

class Model:
    def pipe(self, fields, **kw):
        for text in fields:
            yield SimpleNamespace(ents=[SimpleNamespace(label_="PERSON")] if "synthetic" in text else [])

class ReviewTests(unittest.TestCase):
    def test_optional_model_missing_fail_closed(self):
        with patch.object(n, "_load_model", side_effect=ImportError("private path")):
            r=n.review_text(["synthetic secret"])
        self.assertEqual(r["verdict"],"REVIEW_INCOMPLETE")
        self.assertTrue(r["release_blocked"])
        self.assertNotIn("private path",json.dumps(r))
    def test_aggregate_only(self):
        with patch.object(n,"_load_model",return_value=Model()):
            r=n.review_text(["synthetic private token"])
        self.assertEqual(r["candidate_occurrences"]["person_name_candidate"],1)
        self.assertNotIn("synthetic private token",json.dumps(r))
        self.assertFalse(r["automatic_clearance"])
    def test_budget_includes_skipped_empty_values(self):
        with patch.object(n,"_load_model",return_value=Model()),patch.object(n,"MAX_UNITS",3):
            r=n.review_text(iter(["","","",""]))
        self.assertTrue(r["limit_reached"])
        self.assertEqual(r["verdict"],"REVIEW_INCOMPLETE")
    def test_long_nonenglish_field_refused(self):
        with patch.object(n,"_load_model",return_value=Model()):
            r=n.review_text(["測"*9000])
        self.assertTrue(r["limit_reached"])
    def test_non_string_refused(self):
        with patch.object(n,"_load_model",return_value=Model()):
            r=n.review_text([True])
        self.assertEqual(r["verdict"],"REVIEW_INCOMPLETE")
    def test_invalid_zip_no_path_echo(self):
        with tempfile.TemporaryDirectory() as d,patch.object(n,"_load_model",return_value=Model()):
            f=Path(d)/"synthetic private.zip";f.write_bytes(b"invalid")
            r=n.review_workbook(f)
        self.assertEqual(r["verdict"],"REVIEW_INCOMPLETE")
        self.assertNotIn(str(f),json.dumps(r))
    def test_workbook_selected_fields(self):
        from leakbench.xlsxpkg import build_parts, zip_bytes
        with tempfile.TemporaryDirectory() as d,patch.object(n,"_load_model",return_value=Model()):
            f=Path(d)/"synthetic.xlsx";f.write_bytes(zip_bytes(build_parts({"sheets":[{"name":"Sheet1","cells":[("A1",("inline","synthetic name"))]}]})))
            original=f.read_bytes()
            r=n.review_workbook(f)
            self.assertEqual(f.read_bytes(),original)
        self.assertEqual(r["candidate_occurrences"]["person_name_candidate"],1)
        self.assertFalse(r["automatic_clearance"])
        self.assertNotIn("synthetic name",json.dumps(r))

    def test_cli_review_never_signals_clearance(self):
        import io
        from contextlib import redirect_stdout
        r={"verdict":"REVIEW_REQUIRED","release_blocked":True}
        with patch.object(n,"review_workbook",return_value=r),redirect_stdout(io.StringIO()) as output:
            self.assertEqual(n.main(["synthetic-private-path.xlsx"]),2)
        self.assertEqual(json.loads(output.getvalue()),r)
        self.assertNotIn("synthetic-private-path",output.getvalue())

if __name__=="__main__":unittest.main()
