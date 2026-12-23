"""v0.3 regressions: redaction of untrusted fields, scan limits, walker blind spots, strict mode, Excel set.

Stdlib only. Every value below is invented for these tests. Packages are made by editing a copy of a
committed fixture, so each case differs from a known-good file in one place.
Run from the project root: python -m unittest discover -s tests -v
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import time
import unicodedata
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from leakbench import bench, evaluate  # noqa: E402
from leakbench.verify import STATIC_FIELDS, Value, excel_serials, redact, safe_parse, verify  # noqa: E402
from leakbench.xlsxpkg import validate_package  # noqa: E402
import spec_check  # noqa: E402
from test_leakbench import local_tmp, path  # noqa: E402

EXCEL = os.path.join(ROOT, "excel")
A = ("Q1", "LKBQ1LPHA-K7")
B = ("Q2", "LKBQ2RAVO-M2")
N = ("Q3", "031415926535")
C01, C04, EC01 = path("C01_clean_basic"), path("C04_clean_image_gap"), os.path.join(EXCEL, "EC01_pivot_clean.xlsx")


def excel_values():
    with open(os.path.join(EXCEL, "values.json"), encoding="utf-8") as f:
        return json.load(f)["values"]


def edited(src, dst, edits=None, add=None, compress=zipfile.ZIP_DEFLATED):
    """Copy the package src to dst, applying {part: str -> str} edits and adding {name: str} parts."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", compress) as zout:
        for info in zin.infolist():
            data = zin.read(info)
            if info.filename in (edits or {}):
                new = edits[info.filename](data.decode("utf-8"))
                assert new != data.decode("utf-8"), f"edit to {info.filename} changed nothing"
                data = new.encode("utf-8")
            zout.writestr(info.filename, data)
        for name, text in (add or {}).items():
            zout.writestr(name, text.encode("utf-8"))
    return dst


def sub(old, new):
    def f(text):
        assert old in text, old
        return text.replace(old, new, 1)
    return f


def cli(*args):
    r = subprocess.run([sys.executable, "-B", "-m", "leakbench", *args], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout + r.stderr


def values_file(tmp, *pairs):
    p = os.path.join(tmp, "v.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"values": [{"id": i, "value": v} for i, v in pairs]}, f)
    return p


class TestRedaction(unittest.TestCase):
    """Reported v0.2 regressions: a value equal to a fixed token, and normalized forms in file names."""

    def test_value_equal_to_static_token_keeps_schema(self):
        r = verify(C01, [("Q4", "CLEAN")])
        self.assertEqual((r["verdict"], r["exit_code"], r["findings"]), ("CLEAN", 0, []))
        self.assertTrue(r["notes"][-1].startswith("CLEAN means"))
        self.assertIn("cell", r["coverage"]["checked_kinds"])
        self.assertEqual(r["file"], "[REDACTED:Q4]")   # C01_clean_basic.xlsx is a data field
        with local_tmp() as tmp:
            code, out = cli("verify", C01, "--values", values_file(tmp, ("Q4", "CLEAN")), "--json")
        self.assertEqual((code, json.loads(out)["verdict"]), (0, "CLEAN"))

    def test_static_fields_never_change(self):
        rep = {"verdict": "LEAK", "kind": "cell", "match": "text", "notes": ["LEAK priority"],
               "file": "leak.xlsx", "problems": ["x"]}
        out = redact(rep, [("Q5", "LEAK")])
        self.assertEqual({k: out[k] for k in ("verdict", "kind", "match", "notes")},
                         {k: rep[k] for k in ("verdict", "kind", "match", "notes")})
        self.assertEqual(out["file"], "[REDACTED:Q5]")
        self.assertTrue({"verdict", "exit_code", "kind", "outcome", "limits_hit"} <= STATIC_FIELDS)

    def test_fullwidth_file_name_is_redacted_whole(self):
        wide = unicodedata.normalize("NFKC", A[1]) and "".join(
            chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in A[1])
        self.assertNotEqual(wide, A[1])
        with local_tmp() as tmp:
            p = os.path.join(tmp, f"copy-{wide}.xlsx")
            shutil.copyfile(C01, p)
            r = verify(p, [A])
        self.assertEqual(r["file"], "[REDACTED:Q1]")
        self.assertEqual(r["verdict"], "CLEAN")

    def test_decomposed_unicode_is_redacted(self):
        value = "Café-LKBQ3FC"
        out = redact({"where": "Café-LKBQ3FC tab", "part": "xl/x.xml"}, [("Q6", value)])
        self.assertEqual(out, {"where": "[REDACTED:Q6]", "part": "xl/x.xml"})
        out = redact({"where": value}, [("Q6", unicodedata.normalize("NFD", value))])
        self.assertEqual(out["where"], "[REDACTED:Q6]")

    def test_cross_value_and_numeric_forms(self):
        out = redact({"where": f"{A[1].lower()} and {B[1]}", "p": ["sheet 31415926535 x", "lkbv3&amp;"]},
                     [A, B, N])
        self.assertEqual(out["where"], "[REDACTED:Q1,Q2]")
        self.assertEqual(out["p"][0], "[REDACTED:Q3]")   # leading zero dropped, inside longer text
        self.assertEqual(out["p"][1], "lkbv3&amp;")
        esc = ("Q7", "LKB3&<E>")
        self.assertEqual(redact({"w": "a LKB3&amp;&lt;E&gt; b"}, [esc])["w"], "[REDACTED:Q7]")

    def test_opaque_subtrees_check_keys_and_numbers(self):
        rep = {"provenance": {"sanitizer": {"name": f"tool {A[1]}"},
                              "sanitizer_provenance": {A[1]: 1, "run": 31415926535, "kind": B[1]}}}
        out = redact(rep, [A, B, N])
        sp = out["provenance"]["sanitizer_provenance"]
        self.assertEqual(out["provenance"]["sanitizer"]["name"], "[REDACTED:Q1]")
        self.assertEqual(sp, {"[REDACTED:Q1]": 1, "run": "[REDACTED:Q3]", "kind": "[REDACTED:Q2]"})

    def test_evaluate_redacts_sanitizer_metadata(self):
        vals = excel_values()[0]
        with local_tmp() as tmp:
            outs = os.path.join(tmp, "outs")
            os.makedirs(outs)
            for f in ("E01_pivot_cache_marker.xlsx", "EC01_pivot_clean.xlsx"):
                shutil.copyfile(os.path.join(EXCEL, f), os.path.join(outs, f))
            res = evaluate.evaluate(EXCEL, outs, {"name": f"x-{vals['value'].lower()}", "version": "1"})
        self.assertEqual(res["provenance"]["sanitizer"], {"name": f"[REDACTED:{vals['id']}]", "version": "1"})
        self.assertEqual(res["exit_code"], 1)   # the unsanitized copy still leaks
        self.assertNotIn(vals["value"].casefold(), json.dumps(res, ensure_ascii=False).casefold())


class TestLimits(unittest.TestCase):
    def flood(self, tmp, n, compress=zipfile.ZIP_STORED):
        cells = "".join(f'<c r="A{i}" t="inlineStr"><is><t>{A[1]} {i}</t></is></c>' for i in range(3, n + 3))
        rows = sub("</row></sheetData>", f"</row><row r=\"3\">{cells}</row></sheetData>")
        return edited(C01, os.path.join(tmp, "flood.xlsx"), {"xl/worksheets/sheet1.xml": rows}, compress=compress)

    def test_findings_cap_keeps_leak_and_says_so(self):
        with local_tmp() as tmp:
            r = verify(self.flood(tmp, 50), [A], {"max_findings": 5})
        self.assertEqual((r["verdict"], len(r["findings"]), r["findings_truncated"]), ("LEAK", 5, True))
        self.assertEqual(r["coverage"]["limits_hit"], ["max_findings"])
        self.assertFalse(r["coverage"]["complete"])

    def test_exactly_cap_findings_is_not_truncated(self):
        with local_tmp() as tmp:
            r = verify(self.flood(tmp, 5), [A], {"max_findings": 5})
        self.assertEqual((len(r["findings"]), r["findings_truncated"], r["coverage"]["complete"]), (5, False, True))

    def test_large_flood_is_bounded(self):
        with local_tmp() as tmp:
            p = self.flood(tmp, 100_000)
            t0 = time.monotonic()
            r = verify(p, [A])
            took = time.monotonic() - t0
        self.assertEqual((r["verdict"], len(r["findings"]), r["findings_truncated"]), ("LEAK", 1000, True))
        self.assertLess(took, 60, "v0.2's list dedup was quadratic here")

    def test_work_budget_gives_incomplete_not_clean(self):
        r = verify(C01, [A], {"max_scan_work": 3})
        self.assertEqual((r["verdict"], r["coverage"]["limits_hit"]), ("INCOMPLETE", ["max_scan_work"]))
        self.assertTrue(any("max_scan_work" in p for p in r["problems"]))
        with local_tmp() as tmp:   # a finding made before the budget ran out still wins
            p = edited(C01, os.path.join(tmp, "w.xlsx"), {"xl/workbook.xml": sub('name="Sheet1"', f'name="{A[1]}"')})
            r = verify(p, [A], {"max_scan_work": 40})
        self.assertEqual(r["verdict"], "LEAK")

    def test_case_colliding_names_are_malformed(self):
        with local_tmp() as tmp:
            with zipfile.ZipFile(C01) as z:
                wb = z.read("xl/workbook.xml").decode()
            p = edited(C01, os.path.join(tmp, "case.xlsx"), add={"XL/Workbook.xml": wb.replace("Sheet1", A[1])})
            r = verify(p, [A])
            probs = validate_package(p)
        # like exact duplicates (M08): ambiguous, so not scanned and never CLEAN
        self.assertEqual((r["verdict"], r["findings"]), ("MALFORMED", []))
        self.assertIn("ASCII case", " ".join(r["problems"]))
        self.assertTrue(any("ASCII case" in x for x in probs))

    def test_crc_mismatch_is_incomplete(self):
        with local_tmp() as tmp:
            p = edited(C01, os.path.join(tmp, "crc.xlsx"), compress=zipfile.ZIP_STORED)
            with open(p, "rb") as f:
                data = bytearray(f.read())
            i = data.find(b"<calcPr")
            data[i + 1:i + 2] = b"C"   # same length, stored member, CRC now wrong
            with open(p, "wb") as f:
                f.write(data)
            r = verify(p, [A])
        self.assertEqual(r["verdict"], "INCOMPLETE")
        self.assertIn("BadZipFile", json.dumps(r["coverage"]["not_inspected"]))


class TestSerialDates(unittest.TestCase):
    def test_excel_1900_and_1904_systems(self):
        d = datetime.date
        self.assertEqual(excel_serials(d(1900, 1, 1)), (1, None))
        self.assertEqual(excel_serials(d(1900, 2, 28)), (59, None))
        self.assertEqual(excel_serials(d(1900, 3, 1)), (61, None))   # 60 is the fictitious 1900-02-29
        self.assertEqual(excel_serials(d(1899, 12, 31)), (None, None))
        self.assertEqual(excel_serials(d(1904, 1, 1)), (1462, 0))
        self.assertEqual(excel_serials(d(2024, 1, 1)), (45292, 43830))

    def test_value_serials(self):
        self.assertIsNone(Value("D", "1899-12-31").serials)
        self.assertEqual(Value("D", "1900-02-28").match("59", date_style=True), "date-serial")
        self.assertEqual(Value("D", "1900-03-01").match("61.5", date_style=True), "date-serial")
        self.assertIsNone(Value("D", "1903-12-31").match("-1", date_style=True, date1904=True))
        self.assertIsNone(Value("D", "1900-02-28").match("59", date_style=False))


class TestWalkerBlindSpots(unittest.TestCase):
    """Each place v0.2 skipped: a positive with the value, and a negative with ordinary text."""

    def run_case(self, src, edits=None, add=None, value=A):
        with local_tmp() as tmp:
            p = edited(src, os.path.join(tmp, "case.xlsx"), edits, add)
            r = verify(p, [value])
            self.assertEqual(spec_check.check(p), [], "edited package must stay well-formed")
        return r

    def finding(self, r):
        self.assertEqual(r["verdict"], "LEAK")
        self.assertEqual(len(r["findings"]), 1, f"exactly one finding, no duplicate: {r['findings']}")
        return r["findings"][0]

    def defined_name(self, comment):
        dn = f'<definedNames><definedName name="Region" comment="{comment}">Sheet1!$A$1</definedName></definedNames>'
        return self.run_case(C01, {"xl/workbook.xml": sub("</sheets>", "</sheets>" + dn)})

    def test_defined_name_comment(self):
        f = self.finding(self.defined_name(A[1]))
        self.assertEqual((f["kind"], f["where"]), ("defined-name", "name0@comment"))
        self.assertEqual(self.defined_name("Routine regional total")["verdict"], "CLEAN")

    def caption(self, text):
        return self.run_case(EC01, {"xl/pivotCache/pivotCacheDefinition1.xml":
                                    sub('<cacheField name="Region"', f'<cacheField name="Region" caption="{text}"')})

    def test_pivot_cache_field_caption(self):
        f = self.finding(self.caption(A[1]))
        self.assertEqual((f["kind"], f["where"]), ("pivot-cache-field-name", "field0@caption"))
        self.assertEqual(self.caption("Sales region")["verdict"], "CLEAN")

    def phonetic(self, text):
        cell = f'<c r="C1" t="inlineStr"><is><t>Name</t><rPh sb="0" eb="4"><t>{text}</t></rPh></is></c>'
        return self.run_case(C01, {"xl/worksheets/sheet1.xml": sub("</row>", cell + "</row>")})

    def test_inline_string_phonetic(self):
        f = self.finding(self.phonetic(A[1]))
        self.assertEqual((f["kind"], f["where"]), ("inline-string-phonetic", "C1"))
        self.assertEqual(self.phonetic("ナマエ")["verdict"], "CLEAN")

    def comment(self, text):
        return self.run_case(C01, {"xl/workbook.xml": sub("?>", f"?><!-- {text} -->")})

    def test_xml_comment(self):
        f = self.finding(self.comment(A[1]))
        self.assertEqual((f["kind"], f["part"]), ("xml-comment", "xl/workbook.xml"))
        self.assertEqual(self.comment("generated for a test")["verdict"], "CLEAN")

    def test_processing_instruction(self):
        r = self.run_case(C01, {"xl/workbook.xml": sub("?>", f"?><?lkb-note {A[1]}?>")})
        self.assertEqual(self.finding(r)["kind"], "xml-processing-instruction")

    def custom_props(self, name):
        xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" '
               'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
               f'<property fmtid="{{D5CDD505-2E9C-101B-9397-08002B2CF9AE}}" pid="2" name="{name}">'
               '<vt:lpwstr>Routine</vt:lpwstr></property></Properties>')
        ct = sub("</Types>", '<Override PartName="/docProps/custom.xml" ContentType='
                 '"application/vnd.openxmlformats-officedocument.custom-properties+xml"/></Types>')
        rel = sub("</Relationships>", '<Relationship Id="rIdC" Type="http://schemas.openxmlformats.org/'
                  'officeDocument/2006/relationships/custom-properties" Target="docProps/custom.xml"/></Relationships>')
        return self.run_case(C01, {"[Content_Types].xml": ct, "_rels/.rels": rel}, {"docProps/custom.xml": xml})

    def test_custom_property_name(self):
        f = self.finding(self.custom_props(A[1]))
        self.assertEqual((f["kind"], f["where"]), ("document-property", "property@name"))
        self.assertEqual(self.custom_props("Department")["verdict"], "CLEAN")

    def test_run_font_name_in_shared_strings(self):
        def rich(text):   # turn the first plain item into one run whose font name is the value
            i = text.index("<si><t>")
            j = text.index("</si>", i)
            run = text[i + 4:j]
            return text[:i] + f'<si><r><rPr><rFont val="{A[1]}"/></rPr>{run}</r>' + text[j:]
        r = self.run_case(C01, {"xl/sharedStrings.xml": rich})
        self.assertEqual(self.finding(r)["where"], "rFont@val")

    def test_structural_numbers_do_not_match(self):
        # a digit value equal to a count attribute, a GUID-style uid and a pivot index is not a finding
        r = self.run_case(C01, {"xl/workbook.xml": sub('<sheet name="Sheet1" sheetId="1"', '<sheet name="Sheet1" sheetId="31415926"')},
                          value=("Q8", "31415926"))
        self.assertEqual(r["verdict"], "CLEAN")

    def test_text_value_in_shared_item_reported_once(self):
        with zipfile.ZipFile(os.path.join(EXCEL, "E01_pivot_cache_marker.xlsx")) as z:
            names = z.namelist()
        self.assertIn("xl/pivotCache/pivotCacheRecords1.xml", names)
        r = verify(os.path.join(EXCEL, "E01_pivot_cache_marker.xlsx"), [(d["id"], d["value"]) for d in excel_values()])
        self.assertEqual([(f["kind"], f["where"]) for f in r["findings"]], [("pivot-cache-record", "record1/field2")])

    def test_safe_parse_extras_keep_dtd_refusal(self):
        extras = []
        root = safe_parse(b'<?xml version="1.0"?><!--a--><r><?p q?></r>', 10, extras)
        self.assertEqual((root.tag, extras), ("r", [("comment", "a"), ("pi", "p q")]))
        from leakbench.verify import UnsafeXML
        with self.assertRaises(UnsafeXML):
            safe_parse(b'<!DOCTYPE r [<!ENTITY e "x">]><!--a--><r>&e;</r>', 10, [])
        with self.assertRaises(UnsafeXML):   # comments count toward the element bound
            safe_parse(b"<r>" + b"<!--c-->" * 20 + b"</r>", 10, [])


class TestStrict(unittest.TestCase):
    def test_strict_turns_image_gap_into_incomplete(self):
        self.assertEqual(verify(C04, [A])["verdict"], "CLEAN")
        r = verify(C04, [A], strict=True)
        self.assertEqual((r["verdict"], r["strict"], r["coverage"]["complete"]), ("INCOMPLETE", True, False))
        with local_tmp() as tmp:
            code, _ = cli("verify", C04, "--values", values_file(tmp, A), "--strict")
        self.assertEqual(code, 2)

    def test_cli_rejects_bad_limits(self):
        with local_tmp() as tmp:
            code, out = cli("verify", C01, "--values", values_file(tmp, A), "--max-findings", "0")
        self.assertEqual(code, 3)
        self.assertNotIn("Traceback", out)


class TestExcelSet(unittest.TestCase):
    """The two workbooks written by desktop Excel (normalized as recorded in excel/manifest.json)."""

    def test_bench_and_spec_check(self):
        with local_tmp() as tmp:
            res = bench.run_bench(EXCEL, tmp)
        self.assertTrue(res["summary"]["all_expected"])
        for f in ("E01_pivot_cache_marker.xlsx", "EC01_pivot_clean.xlsx"):
            self.assertEqual(spec_check.check(os.path.join(EXCEL, f)), [], f)

    def test_markup_compatibility_ignorable(self):
        def pkg(tmp, root_attrs):
            wb = sub("<sheets>", '<x15ac:absPath xmlns:x15ac="urn:lkb-test-ext" url="z"/><sheets>')
            wb2 = lambda t: wb(t).replace("<workbook ", f"<workbook {root_attrs} ", 1)  # noqa: E731
            return edited(C01, os.path.join(tmp, "mce.xlsx"), {"xl/workbook.xml": wb2})
        mc = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
        with local_tmp() as tmp:
            self.assertEqual(spec_check.check(pkg(tmp, f'{mc} xmlns:x15ac="urn:lkb-test-ext" mc:Ignorable="x15ac"')), [])
        with local_tmp() as tmp:
            self.assertNotEqual(spec_check.check(pkg(tmp, mc)), [])

    def test_committed_excel_run_facts(self):
        with open(os.path.join(ROOT, "results", "excel", "excel-run.json"), encoding="utf-8") as f:
            run = json.load(f)
        s = run["summary"]
        self.assertEqual((s["files_offered"], s["opened"], s["errors"], s["personal_strings_found"]), (48, 48, 0, 0))
        cal = [f for f in run["files"] if f["set"] == "calibration"]
        self.assertEqual([c["opened"] for c in cal], [False])
        self.assertEqual(run["excel"]["automation_security"], 3)
        e01 = next(f for f in run["files"] if f["file"] == "E01_pivot_cache_marker.xlsx")
        self.assertEqual((e01["marker_in_pivot_items_before_refresh"], e01["marker_in_pivot_items_after_refresh"]),
                         (True, False))
        self.assertTrue(all(c["parts_with_marker_bytes"] == [] for c in run["after_refresh_copies"]))


if __name__ == "__main__":
    unittest.main()
