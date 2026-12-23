"""Stdlib-only tests. Run from the project root: python -m unittest discover -s tests -v"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import zipfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from leakbench import bench, fixtures  # noqa: E402
from leakbench.verify import (UnsafeXML, UsageError, Value, format_text, load_values,  # noqa: E402
                              redact, safe_parse, verify)
from leakbench import xlsxpkg as X  # noqa: E402
from leakbench.xlsxpkg import validate_package  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spec_check  # noqa: E402  (independent checker; imports nothing from leakbench)

FIX = os.path.join(ROOT, "fixtures")
with open(os.path.join(FIX, "manifest.json"), encoding="utf-8") as _f:
    MANIFEST = json.load(_f)
BY_ID = {fx["id"]: fx for fx in MANIFEST["fixtures"]}
VALUES_FILE = os.path.join(FIX, "values.json")
VALUES = load_values(VALUES_FILE)


def path(fid):
    return os.path.join(FIX, BY_ID[fid]["file"])


def forbidden_forms():
    """Every spelling of a planted value that must never reach a report."""
    out = set()
    for _, raw in VALUES:
        nf = unicodedata.normalize("NFKC", raw)
        out |= {raw, nf, raw.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")}
        digits = re.sub(r"\D", "", nf)
        if len(digits) >= 8:
            out |= {digits, str(int(digits))}
    return {s.casefold() for s in out}


def assert_no_values(test, text, label):
    low = text.casefold()
    for form in forbidden_forms():
        test.assertNotIn(form, low, f"{label} contains a planted value form")


def local_tmp():
    """Temporary directory inside the project folder (nothing is written outside it)."""
    return tempfile.TemporaryDirectory(dir=ROOT, prefix="_tmp_")


class TestFixtures(unittest.TestCase):
    def test_generation_is_deterministic(self):
        a, b = fixtures.build_all(), fixtures.build_all()
        self.assertEqual([d for _, d in a], [d for _, d in b])

    def test_committed_fixtures_match_regeneration(self):
        with local_tmp() as tmp:
            fixtures.generate(tmp)
            for fx in MANIFEST["fixtures"]:
                with self.subTest(fx["id"]):
                    with open(os.path.join(tmp, fx["file"]), "rb") as f1, open(path(fx["id"]), "rb") as f2:
                        same = f1.read() == f2.read()
                    if fx["zip_stored"]:
                        self.assertTrue(same, "stored fixture differs from regeneration")
                    elif not same:
                        self.skipTest("deflated fixture depends on the local zlib build")
            for name in ("manifest.json", "values.json"):
                with open(os.path.join(tmp, name), "rb") as f1, open(os.path.join(FIX, name), "rb") as f2:
                    self.assertEqual(f1.read(), f2.read(), name)

    def test_values_are_invented_markers(self):
        for v in fixtures.VALUES:
            self.assertTrue(v["value"].startswith("LKB") or v["id"] in ("V-NUM", "V-DATE"))
        self.assertGreater(int(fixtures.DATE.split("-")[0]), 2080)  # far-future date, not a birth date

    def test_valid_fixtures_pass_structural_check(self):
        for fx in MANIFEST["fixtures"]:
            if fx["valid_xlsx"]:
                with self.subTest(fx["id"]), open(path(fx["id"]), "rb") as f:
                    self.assertEqual(validate_package(f.read()), [])

    def test_invalid_fixtures_fail_structural_check(self):
        for fid in ("L22_dtd_entity_literal", "M01_not_zip", "M02_truncated_zip", "M03_missing_workbook",
                    "M04_dtd_entity_split", "M06_ole_container", "M07_xlsb", "M08_duplicate_member",
                    "M09_traversal_name"):
            with self.subTest(fid), open(path(fid), "rb") as f:
                self.assertFalse(BY_ID[fid]["valid_xlsx"])
                self.assertNotEqual(validate_package(f.read()), [])


class TestVerifierAgainstGroundTruth(unittest.TestCase):
    def test_every_fixture(self):
        for fx in MANIFEST["fixtures"]:
            with self.subTest(fx["id"]):
                s = bench.score(fx["expected"], verify(path(fx["id"]), VALUES))
                self.assertTrue(s["verdict_ok"])
                self.assertEqual(s["missing"], [])
                self.assertEqual(s["unexpected"], [])
                self.assertEqual(s["attr_mismatch"], [])

    def test_reports_never_contain_values(self):
        for fx in MANIFEST["fixtures"]:
            with self.subTest(fx["id"]):
                r = verify(path(fx["id"]), VALUES)
                assert_no_values(self, json.dumps(r, ensure_ascii=False), "JSON report")
                assert_no_values(self, format_text(r), "text report")

    def test_clean_means_full_coverage(self):
        for fx in MANIFEST["fixtures"]:
            r = verify(path(fx["id"]), VALUES)
            if r["verdict"] == "CLEAN":
                self.assertEqual(r["coverage"]["not_inspected"], [], fx["id"])
                self.assertEqual(r["problems"], [], fx["id"])

    def test_dtd_is_not_expanded(self):
        r = verify(path("M04_dtd_entity_split"), VALUES)
        self.assertEqual(r["verdict"], "INCOMPLETE")
        self.assertTrue(any("DTD" in n["reason"] for n in r["coverage"]["not_inspected"]))
        with self.assertRaises(UnsafeXML):
            safe_parse(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>', 100)
        with self.assertRaises(UnsafeXML):
            safe_parse(b'<!DOCTYPE x SYSTEM "http://example.invalid/x.dtd"><x/>', 100)

    def test_element_limit(self):
        with self.assertRaises(UnsafeXML):
            safe_parse(b"<x>" + b"<y/>" * 50 + b"</x>", 10)

    def test_zip_bomb_is_refused_by_ratio(self):
        r = verify(path("M05_zip_bomb"), VALUES)
        self.assertEqual(r["verdict"], "INCOMPLETE")
        self.assertTrue(any("ratio" in n["reason"] for n in r["coverage"]["not_inspected"]))

    def test_small_member_limit_gives_incomplete_not_clean(self):
        r = verify(path("C01_clean_basic"), VALUES, {"max_member_bytes": 100})
        self.assertEqual(r["verdict"], "INCOMPLETE")

    def test_power_query_mashup_is_not_silently_clean(self):
        spec = {"sheets": [fixtures.sheet(cells=fixtures.BASE)],
                "extra_parts": [("customXml/item1.xml",
                                 b'<DataMashup xmlns="http://schemas.microsoft.com/DataMashup">AAAA</DataMashup>',
                                 "application/xml")]}
        with local_tmp() as tmp:
            p = os.path.join(tmp, "pq.xlsx")
            with open(p, "wb") as f:
                f.write(X.zip_bytes(X.build_parts(spec)))
            self.assertEqual(verify(p, VALUES)["verdict"], "INCOMPLETE")

    def test_redact_guard(self):
        vals = [Value("V-X", "LKBMARK-ZZ-1234")]
        out = redact({"a": ["see lkbmark-zz-1234 here"], "b": 3}, vals)
        self.assertEqual(out, {"a": ["[REDACTED:V-X]"], "b": 3})  # v0.3: the whole field, not a substring


class TestMatching(unittest.TestCase):
    def test_text_is_case_insensitive(self):
        self.assertEqual(Value("t", "LKBMARK-AB-1").match("xx lkbmark-ab-1 yy"), "text")

    def test_fullwidth_text_is_normalized(self):
        self.assertEqual(Value("t", "LKBMARK-AB-1").match("ＬＫＢＭＡＲＫ－ＡＢ－１"), "text-normalized")

    def test_digit_values(self):
        v = Value("n", "042424242001")
        self.assertEqual(v.match("0424-2424-2001"), "digits")
        self.assertEqual(v.match("042424242001"), "digits")
        self.assertEqual(v.match("42424242001"), "number-leading-zero-dropped")
        self.assertEqual(v.match("4.2424242001E10"), "number-leading-zero-dropped")
        self.assertIsNone(v.match("1042424242001"))   # longer digit run is a different number
        self.assertIsNone(v.match("42424242001.5"))

    def test_date_serial_needs_date_style(self):
        v = Value("d", "2087-06-05")
        serial = str(fixtures.DATE_SERIAL)
        self.assertIsNone(v.match(serial))
        self.assertEqual(v.match(serial, date_style=True), "date-serial")
        self.assertIsNone(v.match(serial, date_style=True, date1904=True))


class TestValuesFile(unittest.TestCase):
    def _load(self, obj):
        with local_tmp() as tmp:
            p = os.path.join(tmp, "v.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(obj, f)
            return load_values(p)

    def test_rejects_short_value_without_echoing_it(self):
        with self.assertRaises(UsageError) as cm:
            self._load({"values": [{"id": "A", "value": "Qz"}]})
        self.assertNotIn("Qz", str(cm.exception))

    def test_rejects_duplicate_ids(self):
        with self.assertRaises(UsageError):
            self._load({"values": [{"id": "A", "value": "LKB-one"}, {"id": "A", "value": "LKB-two"}]})

    def test_rejects_empty_and_missing(self):
        with self.assertRaises(UsageError):
            self._load({"values": []})
        with self.assertRaises(UsageError):
            load_values(os.path.join(ROOT, "no-such-values.json"))


class TestCLI(unittest.TestCase):
    def run_cli(self, *args):
        p = subprocess.run([sys.executable, "-m", "leakbench", *args], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert_no_values(self, p.stdout + p.stderr, "CLI output")
        return p.returncode

    def test_exit_codes(self):
        cases = [("C01_clean_basic", 0), ("L01_shared_string", 1), ("M01_not_zip", 2),
                 ("M06_ole_container", 2), ("M04_dtd_entity_split", 2), ("M07_xlsb", 2)]
        for fid, code in cases:
            with self.subTest(fid):
                self.assertEqual(self.run_cli("verify", path(fid), "--values", VALUES_FILE), code)
                self.assertEqual(self.run_cli("verify", path(fid), "--values", VALUES_FILE, "--json"), code)

    def test_usage_errors_exit_3(self):
        self.assertEqual(self.run_cli("verify", os.path.join(ROOT, "missing.xlsx"), "--values", VALUES_FILE), 3)
        self.assertEqual(self.run_cli("verify", path("C01_clean_basic"), "--values", os.path.join(ROOT, "nope.json")), 3)
        self.assertEqual(self.run_cli("verify", "--bogus"), 3)
        self.assertEqual(self.run_cli(), 3)


class TestBench(unittest.TestCase):
    def test_bench_matches_ground_truth_and_baseline_misses(self):
        result = bench.run_bench(FIX)
        self.assertTrue(result["summary"]["all_expected"], result["summary"])
        assert_no_values(self, json.dumps(result, ensure_ascii=False), "bench result")
        assert_no_values(self, bench.matrix_md(result), "matrix")
        false_clean = {r["id"] for r in result["rows"]
                       if r["naive_grep"]["verdict"] == "CLEAN" and r["expected"] != "CLEAN"}
        self.assertEqual(false_clean, {
            "L03_number_leading_zero", "L04_date_serial", "L05_rich_text_split", "L06_xml_escaped",
            "L07_fullwidth_digits", "L16_pivot_record_number", "L21_embedded_binary_utf16",
            "M03_missing_workbook", "M04_dtd_entity_split", "M05_zip_bomb", "M07_xlsb",
            "M08_duplicate_member", "M09_traversal_name", "M10_unknown_binary"})


class TestIndependentStructure(unittest.TestCase):
    """Fixture validity judged by tests/spec_check.py, written from ECMA-376, not from xlsxpkg."""

    def test_valid_fixtures_pass(self):
        for fx in MANIFEST["fixtures"]:
            if fx["valid_xlsx"]:
                with self.subTest(fx["id"]):
                    self.assertEqual(spec_check.check(path(fx["id"])), [])

    def test_invalid_fixtures_fail(self):
        for fid in ("L22_dtd_entity_literal", "M01_not_zip", "M02_truncated_zip", "M03_missing_workbook",
                    "M04_dtd_entity_split", "M06_ole_container", "M07_xlsb", "M08_duplicate_member",
                    "M09_traversal_name"):
            with self.subTest(fid):
                self.assertNotEqual(spec_check.check(path(fid)), [])

    def test_zip_bomb_is_well_formed_but_refused_by_bounded_validator(self):
        self.assertEqual(spec_check.check(path("M05_zip_bomb")), [])
        self.assertTrue(any("ratio" in p for p in validate_package(path("M05_zip_bomb"))))

    def test_checker_catches_injected_defects(self):
        """Each corruption of a valid workbook must be rejected; proves the checker is not vacuous."""
        base = X.build_parts(fixtures.CATALOG[2][3])  # C03: comments, hidden parts, pivot, defined name
        wb, s1, ct = "xl/workbook.xml", "xl/worksheets/sheet1.xml", "[Content_Types].xml"
        cases = [
            ("bad sheet name", wb, b'name="Archive"', b'name="Arch/ive"'),
            ("rows out of order", s1, b'<row r="3"', b'<row r="1"'),
            ("sst content type removed", ct, b'<Override PartName="/xl/sharedStrings.xml"', b'<Override PartName="/xl/missing.xml"'),
            ("pivot record too short", fixtures.PCREC, b'<r><x v="0"/><n v="100"/></r>', b'<r><x v="0"/></r>'),
            ("pivot number outside maxValue", fixtures.PCREC, b'<n v="200"/>', b'<n v="999"/>'),
            ("styles count wrong", "xl/styles.xml", b'<cellXfs count="2">', b'<cellXfs count="3">'),
            ("comments without legacyDrawing", s1, b'<legacyDrawing r:id="rId2"/>', b""),
            ("missing rel target", "xl/_rels/workbook.xml.rels", b'Target="styles.xml"', b'Target="style.xml"'),
            ("cell style out of range", s1, b'<c r="A1" t="s">', b'<c r="A1" t="s" s="7">'),
            ("unknown pivot cacheId", "xl/pivotTables/pivotTable1.xml", b'cacheId="1"', b'cacheId="9"'),
            ("worksheet sequence", s1, b"</sheetData>", b'</sheetData><dimension ref="A1"/>'),
            ("bad cell type", s1, b'<c r="A1" t="s">', b'<c r="A1" t="q">'),
        ]
        for label, part, old, new in cases:
            with self.subTest(label):
                self.assertEqual(base[part].count(old), 1, "mutation target not found")
                parts = {**base, part: base[part].replace(old, new)}
                self.assertNotEqual(spec_check.check(io.BytesIO(X.zip_bytes(parts))), [])
        with self.subTest("case-insensitive duplicate part"):
            parts = {**base, "XL/Workbook.xml": base[wb]}
            self.assertNotEqual(spec_check.check(io.BytesIO(X.zip_bytes(parts))), [])


class TestBoundedInputs(unittest.TestCase):
    def test_verify_limits(self):
        for limits in ({"max_file_bytes": 100}, {"max_members": 3}, {"max_total_bytes": 2000},
                       {"max_member_bytes": 100}, {"max_xml_elements": 5}):
            with self.subTest(limits):
                r = verify(path("C01_clean_basic"), VALUES, limits)
                self.assertEqual(r["verdict"], "INCOMPLETE")  # a clean file that was not fully read is not CLEAN
                self.assertTrue(r["problems"] or r["coverage"]["not_inspected"])
                # a leaky file under the same limits may be LEAK (refused parts are byte-scanned), never CLEAN
                self.assertIn(verify(path("L01_shared_string"), VALUES, limits)["verdict"], ("LEAK", "INCOMPLETE"))

    def test_validator_limits(self):
        for limits, needle in (({"max_file_bytes": 100}, "max_file_bytes"), ({"max_members": 3}, "max_members"),
                               ({"max_member_bytes": 100}, "not validated"), ({"max_total_bytes": 2000}, "not validated"),
                               ({"max_xml_elements": 5}, "max_xml_elements")):
            with self.subTest(limits):
                problems = validate_package(path("C01_clean_basic"), limits)
                self.assertTrue(any(needle in p for p in problems), problems)
        with open(path("C01_clean_basic"), "rb") as f:
            self.assertTrue(validate_package(f.read(), {"max_file_bytes": 100}))

    def test_validate_cli_uses_bounds(self):
        p = subprocess.run([sys.executable, "-m", "leakbench", "validate", path("C01_clean_basic"), path("M05_zip_bomb")],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)
        self.assertIn("C01_clean_basic.xlsx: OK", p.stdout)
        self.assertIn("ratio", p.stdout)


DTD_DOC = '<?xml version="1.0" encoding="{enc}"?><!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>'
PLAIN_DOC = '<?xml version="1.0" encoding="{enc}"?><x>b</x>'
ENCODINGS = [("utf-8", "UTF-8", b""), ("utf-8", "UTF-8", b"\xef\xbb\xbf"), ("utf-16-le", "UTF-16", b"\xff\xfe"),
             ("utf-16-be", "UTF-16", b"\xfe\xff"), ("utf-16-le", "UTF-16", b""), ("utf-16-be", "UTF-16", b""),
             ("latin-1", "ISO-8859-1", b"")]


class TestEncodingAwareDTD(unittest.TestCase):
    def test_safe_parse_refuses_dtd_in_every_encoding(self):
        for codec, decl, bom in ENCODINGS:
            with self.subTest(codec=codec, bom=bool(bom)):
                with self.assertRaises(UnsafeXML) as cm:
                    safe_parse(bom + DTD_DOC.format(enc=decl).encode(codec), 100)
                self.assertIn("DTD", str(cm.exception))
                # the same document without a DTD parses, so the refusal is about the DTD, not the encoding
                self.assertEqual(safe_parse(bom + PLAIN_DOC.format(enc=decl).encode(codec), 100).text, "b")

    def _sheet_with(self, body_bytes):
        parts = X.build_parts({"sheets": [fixtures.sheet(cells=fixtures.BASE)]})
        parts[fixtures.S1] = body_bytes
        return X.zip_bytes(parts)

    def test_utf16_dtd_sheet_is_never_clean(self):
        txt = fixtures.TXT
        for codec in ("utf-16-le", "utf-16-be"):
            for entities, ref, want in (({"m": txt}, "&m;", "LEAK"), ({"a": txt[:7], "b": txt[7:]}, "&a;&b;", "INCOMPLETE")):
                decl = "".join(f'<!ENTITY {k} "{v}">' for k, v in entities.items())
                doc = (f'<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE worksheet [{decl}]>'
                       f'<worksheet xmlns="{X.NS_MAIN}"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>{ref}</t>'
                       "</is></c></row></sheetData></worksheet>").encode(codec)
                data = self._sheet_with(doc)
                with self.subTest(codec=codec, split=len(entities)), local_tmp() as tmp:
                    p = os.path.join(tmp, "u16.xlsx")
                    with open(p, "wb") as f:
                        f.write(data)
                    r = verify(p, VALUES)
                    self.assertEqual(r["verdict"], want)
                    self.assertTrue(any("DTD" in n["reason"] for n in r["coverage"]["not_inspected"]))
                    self.assertTrue(any("DTD" in x for x in validate_package(data)))
                    assert_no_values(self, json.dumps(r, ensure_ascii=False), "report")


class TestNoFalseCleanOnUninspectedParts(unittest.TestCase):
    def _verify_with(self, extra_parts):
        spec = {"sheets": [fixtures.sheet(cells=fixtures.BASE)], "extra_parts": extra_parts}
        with local_tmp() as tmp:
            p = os.path.join(tmp, "x.xlsx")
            with open(p, "wb") as f:
                f.write(X.zip_bytes(X.build_parts(spec)))
            return verify(p, VALUES)

    def test_unknown_binaries_are_never_clean(self):
        hidden = zlib.compress(fixtures.TXT.encode())  # marker present, but not as plain bytes
        nested = X.zip_bytes(X.build_parts(fixtures.CATALOG[4][3]), compress=zipfile.ZIP_DEFLATED)  # L01, deflated
        devmode = "Fixture Printer".encode("utf-16-le").ljust(64, b"\0") + bytes(156) + hidden
        cases = [
            ("vba project", "xl/vbaProject.bin", hidden, "application/vnd.ms-office.vbaProject"),
            ("printer settings", "xl/printerSettings/printerSettings1.bin", devmode,
             "application/vnd.openxmlformats-officedocument.spreadsheetml.printerSettings"),
            ("data model", "xl/model/item.data", hidden, "application/vnd.ms-excel.model"),
            ("custom data", "customXml/item1.dat", hidden, "application/octet-stream"),
            ("no extension", "xl/unknownpart", hidden, "application/octet-stream"),
            ("png name, not a png", "xl/media/image2.png", hidden, "image/png"),
            ("jpeg name, not a jpeg", "xl/media/image3.jpeg", hidden, "image/jpeg"),
            ("nested workbook", "xl/embeddings/Microsoft_Excel_Worksheet.xlsx", nested,
             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            ("xml name, binary content", "xl/blob.xml", b"\x00\x01" + hidden, "application/xml"),
        ]
        for label, name, data, ctype in cases:
            with self.subTest(label):
                r = self._verify_with([(name, data, ctype)])
                self.assertIn(r["verdict"], ("INCOMPLETE", "LEAK"))
                self.assertNotEqual(r["verdict"], "CLEAN")
                self.assertTrue(any(n["part"] == name for n in r["coverage"]["not_inspected"]))

    def test_image_gap_is_reported_explicitly(self):
        r = verify(path("C04_clean_image_gap"), VALUES)
        self.assertEqual(r["verdict"], "CLEAN")
        self.assertIs(r["coverage"]["ocr_performed"], False)
        self.assertEqual([g["part"] for g in r["coverage"]["coverage_gaps"]], ["xl/media/image1.png"])
        self.assertTrue(any("not OCR'd" in n for n in r["notes"]))
        text = format_text(r)
        self.assertIn("note: 1 image part(s) not OCR'd", text)
        self.assertIn("OCR: no", text)

    def test_svg_text_is_checked(self):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg"><text>{fixtures.TXT}</text></svg>').encode()
        r = self._verify_with([("xl/media/image1.svg", svg, "image/svg+xml")])
        self.assertEqual(r["verdict"], "LEAK")
        self.assertTrue(r["coverage"]["coverage_gaps"])


if __name__ == "__main__":
    unittest.main()
