"""Phase 2 tests: input robustness, held-out set, encoding/limit oracles, sanitizer evaluation.

Stdlib only. Tests that need openpyxl (held-out rebuild, baseline reproduction) skip without it.
Run from the project root: python -m unittest discover -s tests -v
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from leakbench import bench, evaluate, fixtures  # noqa: E402
from leakbench import xlsxpkg as X  # noqa: E402
from leakbench.verify import UsageError, Value, check_values, load_values, redact, safe_parse, verify  # noqa: E402
from leakbench.xlsxpkg import validate_package  # noqa: E402
import spec_check  # noqa: E402
from test_leakbench import FIX, VALUES, VALUES_FILE, assert_no_values, local_tmp, path  # noqa: E402

HELD = os.path.join(ROOT, "heldout")
with open(os.path.join(HELD, "manifest.json"), encoding="utf-8") as _f:
    HELD_MANIFEST = json.load(_f)
HELD_VALUES = load_values(os.path.join(HELD, "values.json"))
HAVE_OPENPYXL = importlib.util.find_spec("openpyxl") is not None
TXT = fixtures.TXT


def cli(*args):
    r = subprocess.run([sys.executable, "-B", "-m", "leakbench", *args], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout + r.stderr


def spec(fid):
    return next(c for c in fixtures.CATALOG if c[0] == fid)[3]


class TestInputRobustness(unittest.TestCase):
    """Regressions for the five defects found by independent review, through the API and the CLI."""

    def bad_file_case(self, tmp, name, payload, secrets):
        p = os.path.join(tmp, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(payload if isinstance(payload, str) else json.dumps(payload))
        code, out = cli("verify", path("C01_clean_basic"), "--values", p)
        self.assertEqual(code, 3, name)
        self.assertNotIn("Traceback", out, name)
        for s in secrets:
            self.assertNotIn(s.casefold(), out.casefold(), f"{name}: error echoes input")
        return out

    def test_backslash_in_id(self):
        with self.assertRaises(UsageError) as cm:
            check_values([("V\\1", "LKBMARK-BACKSLASH-1")])
        self.assertNotIn("V\\1", str(cm.exception))
        # the replacement itself is literal even if a caller builds a Value directly
        out = redact({"s": "x LKBMARK-BACKSLASH-1 y"}, [Value("a\\1", "LKBMARK-BACKSLASH-1")])
        self.assertEqual(out["s"], "[REDACTED:a\\1]")  # v0.3: the whole field is replaced
        with local_tmp() as tmp:
            self.bad_file_case(tmp, "bs.json", {"values": [{"id": "V\\1\\g<0>", "value": "LKBMARK-BACKSLASH-1"}]},
                               ["LKBMARK-BACKSLASH-1", "\\g<0>"])

    def test_invalid_calendar_date_is_text(self):
        v = Value("D1", "2087-13-45")
        self.assertIsNone(v.serials)
        self.assertEqual(verify(path("C01_clean_basic"), [("D1", "2087-13-45")])["verdict"], "CLEAN")
        with local_tmp() as tmp:
            p = os.path.join(tmp, "d.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"values": [{"id": "D1", "value": "2087-13-45"}]}, f)
            code, out = cli("verify", path("C01_clean_basic"), "--values", p)
            self.assertEqual(code, 0)
            self.assertNotIn("Traceback", out)

    def test_unpaired_surrogate(self):
        with self.assertRaises(UsageError):
            check_values([("U1", "LKB\ud800MARK")])
        with self.assertRaises(UsageError):
            verify(path("C01_clean_basic"), [("U1", "LKB\ud800MARK")])
        Value("U1", "LKB\ud800MARK")  # constructing directly must not raise either
        with local_tmp() as tmp:
            self.bad_file_case(tmp, "sur.json", {"values": [{"id": "U1", "value": "LKB\ud800MARK"}]}, ["LKB"])

    def test_huge_digit_string(self):
        big = "1" * 5000
        with self.assertRaises(UsageError):
            check_values([("N1", big)])
        self.assertIsNone(Value("N1", big).number)  # direct construction: treated as text, no ValueError
        with local_tmp() as tmp:
            self.bad_file_case(tmp, "big.json", {"values": [{"id": "N1", "value": big}]}, [big[:40]])
            self.bad_file_case(tmp, "bigint.json", '{"values": [{"id": "N1", "value": ' + big + "}]}", [big[:40]])

    def test_id_must_not_reveal_value(self):
        for vid, val in [("LKBMARK-TXT-7Q4Z", "LKBMARK-TXT-7Q4Z"), ("lkbmark-txt", "LKBMARK-TXT-7Q4Z"),
                         ("042424242001", "042424242001"), ("ID-042424242001-X", "042424242001")]:
            with self.assertRaises(UsageError, msg=vid) as cm:
                check_values([(vid, val)])
            self.assertNotIn(val.casefold(), str(cm.exception).casefold())
            self.assertNotIn(vid.casefold(), str(cm.exception).casefold())
        with local_tmp() as tmp:
            self.bad_file_case(tmp, "same.json", {"values": [{"id": TXT, "value": TXT}]}, [TXT])

    def test_bounds(self):
        with self.assertRaises(UsageError):
            check_values([(f"V{i}", f"LKBMARK-BOUND-{i:05d}") for i in range(1001)])
        with self.assertRaises(UsageError):
            check_values([("L1", "LKBMARK-" + "X" * 300)])
        with self.assertRaises(UsageError):
            check_values([("B1", True)])
        with local_tmp() as tmp:
            self.bad_file_case(tmp, "huge.json", {"values": [{"id": "H1", "value": "LKBMARK-HUGE-1"}], "pad": "x" * (1 << 20)},
                               ["LKBMARK-HUGE-1"])
            self.bad_file_case(tmp, "badid.json", {"values": [{"id": "has space", "value": "LKBMARK-SPACE-1"}]},
                               ["has space", "LKBMARK-SPACE-1"])
            self.bad_file_case(tmp, "deep.json", "[" * 100000 + "]" * 100000, [])

    def test_valid_files_still_load(self):
        self.assertEqual([i for i, _ in VALUES], ["V-TXT", "V-NUM", "V-DATE", "V-RICH", "V-ESC"])
        self.assertEqual(len(HELD_VALUES), 4)


class TestHeldOut(unittest.TestCase):
    """22 workbooks written by openpyxl, not by leakbench's builder."""

    def test_verifier_matches_heldout_expectations(self):
        r = bench.run_bench(HELD)
        s = r["summary"]
        self.assertTrue(s["all_expected"], [row for row in r["rows"] if not row["leakbench"]["verdict_ok"]
                                            or row["leakbench"]["missing"] or row["leakbench"]["unexpected"]])
        self.assertEqual((s["leakbench_locations_found"], s["locations_expected"]), (21, 21))

    def test_heldout_files_pass_both_structural_checkers(self):
        for fx in HELD_MANIFEST["fixtures"]:
            p = os.path.join(HELD, fx["file"])
            self.assertEqual(validate_package(p), [], fx["id"])
            self.assertEqual(spec_check.check(p), [], fx["id"])

    def test_heldout_reports_never_contain_values(self):
        forms = set()
        for _, raw in HELD_VALUES:
            forms |= {raw.casefold(), raw.upper().casefold()}
        forms.add("71717171009")
        for fx in HELD_MANIFEST["fixtures"]:
            text = json.dumps(verify(os.path.join(HELD, fx["file"]), HELD_VALUES), ensure_ascii=False).casefold()
            for f in forms:
                self.assertNotIn(f, text, fx["id"])

    def test_heldout_values_differ_from_main_values(self):
        main = {v.casefold() for _, v in VALUES}
        self.assertFalse(main & {v.casefold() for _, v in HELD_VALUES})

    @unittest.skipUnless(HAVE_OPENPYXL, "openpyxl not installed (optional)")
    def test_heldout_rebuild_matches_committed_content(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import make_heldout
        from _repack import content_sha256
        want = {fx["id"]: fx["content_sha256"] for fx in HELD_MANIFEST["fixtures"]}
        got = {e["id"]: content_sha256(d) for e, d in make_heldout.build_all()}
        self.assertEqual(got, want)


class TestOracles(unittest.TestCase):
    """Variants built from known parts where the right answer is fixed by construction."""

    def l01_parts(self):
        return X.build_parts(spec("L01_shared_string"))

    def check(self, parts, kind, where, grep_should_miss):
        with local_tmp() as tmp:
            p = os.path.join(tmp, "v.xlsx")
            with open(p, "wb") as f:
                f.write(X.zip_bytes(parts))
            r = verify(p, VALUES)
            self.assertEqual(r["verdict"], "LEAK")
            self.assertIn((kind, where), {(f["kind"], f["where"]) for f in r["findings"]})
            self.assertEqual(validate_package(p), [])
            if grep_should_miss:
                self.assertEqual(bench.naive_grep(p, VALUES), "CLEAN")

    def test_utf16_shared_strings(self):
        parts = self.l01_parts()
        sst = parts["xl/sharedStrings.xml"].decode("utf-8").replace('encoding="UTF-8"', 'encoding="UTF-16"')
        parts["xl/sharedStrings.xml"] = sst.encode("utf-16")
        self.check(parts, "shared-string", "sheet1!A3", True)

    def test_numeric_character_references(self):
        parts = self.l01_parts()
        refs = "".join(f"&#{ord(c)};" for c in TXT)
        parts["xl/sharedStrings.xml"] = parts["xl/sharedStrings.xml"].replace(TXT.encode(), refs.encode())
        self.check(parts, "shared-string", "sheet1!A3", True)

    def test_cdata_inline_string(self):
        parts = X.build_parts(spec("L02_inline_string"))
        s1 = "xl/worksheets/sheet1.xml"
        parts[s1] = parts[s1].replace(TXT.encode(), f"<![CDATA[{TXT}]]>".encode())
        self.check(parts, "inline-string", "A3", False)

    def test_string_shared_by_visible_and_hidden_cells(self):
        sp = {"sheets": [fixtures.sheet(cells=fixtures.BASE + [("A3", ("s", TXT))]),
                         fixtures.sheet("Archive", [("A1", ("s", TXT))], state="hidden")]}
        with local_tmp() as tmp:
            p = os.path.join(tmp, "v.xlsx")
            with open(p, "wb") as f:
                f.write(X.zip_bytes(X.build_parts(sp)))
            found = [f for f in verify(p, VALUES)["findings"] if f["kind"] == "shared-string"]
        self.assertTrue(any("sheet2!A1" in f["where"] for f in found))
        self.assertTrue(any("sheet1!A3" in f["where"] and f["visibility"] == "visible" for f in found))

    def test_element_limit_boundary(self):
        doc = b"<a><b/><b/><c><d/></c></a>"
        safe_parse(doc, 5)
        with self.assertRaises(Exception):
            safe_parse(doc, 4)

    def test_member_and_total_limit_boundaries(self):
        p = path("C01_clean_basic")
        with zipfile.ZipFile(p) as z:
            sizes = [i.file_size for i in z.infolist()]
        biggest, total = max(sizes), sum(sizes)
        self.assertEqual(verify(p, VALUES, {"max_member_bytes": biggest})["verdict"], "CLEAN")
        self.assertEqual(verify(p, VALUES, {"max_member_bytes": biggest - 1})["verdict"], "INCOMPLETE")
        self.assertEqual(verify(p, VALUES, {"max_total_bytes": total})["verdict"], "CLEAN")
        self.assertEqual(verify(p, VALUES, {"max_total_bytes": total - 1})["verdict"], "INCOMPLETE")


class TestEvaluate(unittest.TestCase):
    def outputs(self, tmp, ids=None, name="out"):
        out = os.path.join(tmp, name)
        os.makedirs(out)
        with open(os.path.join(FIX, "manifest.json"), encoding="utf-8") as f:
            for fx in json.load(f)["fixtures"]:
                if fx["valid_xlsx"] and (ids is None or fx["id"] in ids):
                    shutil.copyfile(os.path.join(FIX, fx["file"]), os.path.join(out, fx["file"]))
        return out

    def test_directories_must_be_separate(self):
        with local_tmp() as tmp:
            a, b = os.path.join(tmp, "a"), os.path.join(tmp, "b")
            inner = os.path.join(a, "inner")
            os.makedirs(inner)
            os.makedirs(b)
            for f_dir, o_dir, rep in [(a, a, None), (a, inner, None), (inner, a, None), (a, b, os.path.join(b, "r")),
                                      (a, b, os.path.join(a, "r"))]:
                with self.assertRaises(UsageError):
                    evaluate.check_dirs(f_dir, o_dir, rep)
            evaluate.check_dirs(a, b, os.path.join(tmp, "r"))
            with self.assertRaises(UsageError):
                evaluate.evaluate(FIX, FIX)

    def test_identity_copy_scores_as_full_residual(self):
        with local_tmp() as tmp:
            res = evaluate.evaluate(FIX, self.outputs(tmp))
        s = res["summary"]
        self.assertEqual(s["residual"]["outputs_with_residual"], s["residual"]["inputs_with_planted_values"])
        self.assertEqual(s["controls"], {"total": 4, "ok": 4})
        self.assertEqual(s["preservation"]["items_preserved"], s["preservation"]["items_total"])
        self.assertEqual(s["delivery"]["missing_outputs"], 0)
        self.assertEqual(s["outcomes"]["refused"], 10)
        self.assertEqual(res["exit_code"], 1)
        self.assertTrue(all(r["input_sha256_ok"] for r in res["rows"]))

    def test_missing_broken_and_extra_outputs(self):
        with local_tmp() as tmp:
            out = self.outputs(tmp, ids={"C01_clean_basic", "C02_clean_decoys", "C03_clean_structures"})
            with open(os.path.join(out, "C04_clean_image_gap.xlsx"), "wb") as f:
                f.write(b"not a zip")
            with open(os.path.join(out, "stray.txt"), "w") as f:
                f.write("x")
            res = evaluate.evaluate(FIX, out)
        by = {r["id"]: r for r in res["rows"]}
        self.assertEqual(by["C04_clean_image_gap"]["outcome"], "broken")
        self.assertEqual(by["L01_shared_string"]["outcome"], "missing")
        self.assertEqual(by["M01_not_zip"]["outcome"], "refused")
        self.assertEqual(res["extra_output_files"], 1)
        self.assertEqual(res["exit_code"], 2)

    def test_over_redaction_costs_preservation(self):
        sp = json.loads(json.dumps(spec("C02_clean_decoys")))
        sp["sheets"][0]["cells"] = [(ref, ["s", "SCRUBBED"]) if ref == "A3" else (ref, c) for ref, c in sp["sheets"][0]["cells"]]
        with local_tmp() as tmp:
            out = os.path.join(tmp, "out")
            os.makedirs(out)
            with open(os.path.join(out, "C02_clean_decoys.xlsx"), "wb") as f:
                f.write(X.zip_bytes(X.build_parts(sp)))
            res = evaluate.evaluate(FIX, out)
        row = next(r for r in res["rows"] if r["id"] == "C02_clean_decoys")
        self.assertEqual(row["outcome"], "clean")
        self.assertEqual((len(row["preserved"]), row["preserve_total"]), (6, 7))
        self.assertEqual(res["summary"]["controls"]["ok"], 0)

    def test_exit_0_and_cli(self):
        with local_tmp() as tmp:
            fx_dir = os.path.join(tmp, "set")
            os.makedirs(fx_dir)
            with open(os.path.join(FIX, "manifest.json"), encoding="utf-8") as f:
                m = json.load(f)
            m["fixtures"] = [fx for fx in m["fixtures"] if fx["id"] == "C01_clean_basic"]
            with open(os.path.join(fx_dir, "manifest.json"), "w", encoding="utf-8") as f:
                json.dump(m, f)
            shutil.copyfile(os.path.join(FIX, "values.json"), os.path.join(fx_dir, "values.json"))
            shutil.copyfile(path("C01_clean_basic"), os.path.join(fx_dir, "C01_clean_basic.xlsx"))
            out = os.path.join(tmp, "out")
            os.makedirs(out)
            shutil.copyfile(path("C01_clean_basic"), os.path.join(out, "C01_clean_basic.xlsx"))
            code, text = cli("evaluate", "--fixtures", fx_dir, "--outputs", out, "--report", os.path.join(tmp, "rep"),
                             "--sanitizer-name", "copy")
            self.assertEqual(code, 0, text)
            self.assertTrue(os.path.isfile(os.path.join(tmp, "rep", "evaluation.json")))
            code, text = cli("evaluate", "--fixtures", FIX, "--outputs", self.outputs(tmp, name="copies"))
            self.assertEqual(code, 1)
            code, text = cli("evaluate", "--fixtures", FIX, "--outputs", FIX)
            self.assertEqual(code, 3)
            self.assertNotIn("Traceback", text)

    def test_committed_evaluation_reports_never_contain_values(self):
        held_forms = {v.casefold() for _, v in HELD_VALUES} | {"71717171009"}
        for d in sorted(os.listdir(os.path.join(ROOT, "results", "eval"))):
            for name in ("evaluation.json", "EVALUATION.md"):
                with open(os.path.join(ROOT, "results", "eval", d, name), encoding="utf-8") as f:
                    text = f.read()
                assert_no_values(self, text, f"{d}/{name}")
                for form in held_forms:
                    self.assertNotIn(form, text.casefold(), f"{d}/{name}")

    @unittest.skipUnless(HAVE_OPENPYXL, "openpyxl not installed (optional)")
    def test_committed_baseline_results_reproduce(self):
        for set_dir, set_name in ((FIX, "main"), (HELD, "heldout")):
            for mode in ("identity", "visible-cells", "known-values"):
                with local_tmp() as tmp:
                    out = os.path.join(tmp, mode)
                    r = subprocess.run([sys.executable, "-B", os.path.join(ROOT, "tools", "baselines.py"), mode,
                                        "--fixtures", set_dir, "--out", out], cwd=ROOT, capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, r.stderr[-500:])
                    got = evaluate.evaluate(set_dir, out)
                with open(os.path.join(ROOT, "results", "eval", f"{set_name}-{mode}", "evaluation.json"), encoding="utf-8") as f:
                    want = json.load(f)
                self.assertEqual(got["summary"], want["summary"], f"{set_name}/{mode}")
                # output bytes of deflated openpyxl files depend on the zlib build; compare everything else
                strip = lambda rows: [{k: v for k, v in r.items() if k != "output_sha256"} for r in rows]  # noqa: E731
                self.assertEqual(strip(got["rows"]), strip(want["rows"]), f"{set_name}/{mode}")


def mini_set(tmp, ids, mutate=None):
    """Copy part of the main set into tmp/set with a filtered (optionally mutated) manifest."""
    d = os.path.join(tmp, "set")
    os.makedirs(d)
    with open(os.path.join(FIX, "manifest.json"), encoding="utf-8") as f:
        m = json.load(f)
    m["fixtures"] = [fx for fx in m["fixtures"] if fx["id"] in ids]
    for fx in m["fixtures"]:
        shutil.copyfile(os.path.join(FIX, fx["file"]), os.path.join(d, fx["file"]))
    shutil.copyfile(VALUES_FILE, os.path.join(d, "values.json"))
    if mutate:
        mutate(m)
    with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(m, f)
    return d


def write_sanitized(out_dir, fid, replace):
    """Write fid rebuilt from its spec with some cell texts replaced (a synthetic sanitizer output)."""
    sp = json.loads(json.dumps(spec(fid)))
    sp["sheets"][0]["cells"] = [(ref, [c[0], replace.get(c[1], c[1])] + c[2:]) for ref, c in sp["sheets"][0]["cells"]]
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, BY_FILE[fid]), "wb") as f:
        f.write(X.zip_bytes(X.build_parts(sp)))


with open(os.path.join(FIX, "manifest.json"), encoding="utf-8") as _f:
    BY_FILE = {fx["id"]: fx["file"] for fx in json.load(_f)["fixtures"]}


class TestEvaluateHardening(unittest.TestCase):
    """Release blockers from review: manifest containment and bounds, exit-code semantics."""

    def expect_bad_manifest(self, mutate, secret=None):
        with local_tmp() as tmp:
            d = mini_set(tmp, {"C01_clean_basic"}, mutate)
            out = os.path.join(tmp, "out")
            os.makedirs(out)
            with self.assertRaises(UsageError) as cm:
                evaluate.evaluate(d, out)
            if secret:
                self.assertNotIn(secret, str(cm.exception))
            code, text = cli("evaluate", "--fixtures", d, "--outputs", out)
            self.assertEqual(code, 3)
            self.assertNotIn("Traceback", text)

    def test_manifest_file_names_must_stay_inside(self):
        for bad in ["../escape.xlsx", "..\\escape.xlsx", "C:\\abs.xlsx", "/abs.xlsx", "sub/x.xlsx", "NUL.xlsx",
                    "nul", ".hidden", "", None, 7]:
            def mutate(m, bad=bad):
                m["fixtures"][0]["file"] = bad
            self.expect_bad_manifest(mutate, bad if isinstance(bad, str) and bad else None)

        def bad_values(m):
            m["values_file"] = "../values.json"
        self.expect_bad_manifest(bad_values, "../values.json")

    def test_manifest_bounds_and_fields(self):
        def oversized(m):
            m["pad"] = "x" * (5 << 20)

        def too_many(m):
            m["fixtures"] = [dict(m["fixtures"][0], id=f"F{i}", file=f"F{i}.xlsx") for i in range(2001)]

        def bad_sha(m):
            m["fixtures"][0]["sha256"] = "XYZ"

        def duplicate(m):
            m["fixtures"].append(dict(m["fixtures"][0], id="C01_copy"))

        def overlap(m):
            m["fixtures"][0]["preserve"] = [{"id": "P1", "value": TXT}]

        def bad_verdict(m):
            m["fixtures"][0]["expected"]["verdict"] = "MAYBE"

        def not_list(m):
            m["fixtures"] = {"a": 1}
        for mutate in (oversized, too_many, bad_sha, duplicate, overlap, bad_verdict, not_list):
            self.expect_bad_manifest(mutate, TXT)

    def link_out(self, target_file, link):
        """A file symlink to target_file, or (Windows without symlink rights) a junction to its directory."""
        try:
            os.symlink(target_file, link)
            return
        except (OSError, NotImplementedError, AttributeError):
            pass
        try:
            import _winapi
            _winapi.CreateJunction(os.path.dirname(target_file), link)
        except (ImportError, OSError, AttributeError):
            self.skipTest("neither symlinks nor junctions can be created here")

    def test_symlinked_input_escaping_the_set_is_rejected(self):
        with local_tmp() as tmp:
            d = mini_set(tmp, {"C01_clean_basic"})
            outside = os.path.join(tmp, "outside.xlsx")
            shutil.copyfile(path("C01_clean_basic"), outside)
            os.replace(os.path.join(d, "C01_clean_basic.xlsx"), os.path.join(tmp, "moved.xlsx"))
            self.link_out(outside, os.path.join(d, "C01_clean_basic.xlsx"))
            out = os.path.join(tmp, "out")
            os.makedirs(out)
            with self.assertRaises(UsageError):
                evaluate.evaluate(d, out)

    def test_symlinked_output_escaping_outputs_is_not_read(self):
        with local_tmp() as tmp:
            d = mini_set(tmp, {"C01_clean_basic"})
            out = os.path.join(tmp, "out")
            os.makedirs(out)
            outside = os.path.join(tmp, "elsewhere", "C01_clean_basic.xlsx")
            os.makedirs(os.path.dirname(outside))
            shutil.copyfile(path("C01_clean_basic"), outside)
            self.link_out(outside, os.path.join(out, "C01_clean_basic.xlsx"))
            res = evaluate.evaluate(d, out)
        row = res["rows"][0]
        self.assertEqual(row["outcome"], "broken")
        self.assertIsNone(row["output_sha256"])
        self.assertEqual(res["exit_code"], 2)

    def run_case(self, ids, outputs, tamper=None):
        with local_tmp() as tmp:
            d = mini_set(tmp, ids)
            if tamper:
                with open(os.path.join(d, BY_FILE[tamper]), "ab") as f:
                    f.write(b"tampered")
            out = os.path.join(tmp, "out")
            os.makedirs(out)
            for fid, how in outputs.items():
                if how == "copy":
                    shutil.copyfile(path(fid), os.path.join(out, BY_FILE[fid]))
                else:
                    write_sanitized(out, fid, how)
            return evaluate.evaluate(d, out)

    def test_exit_0_only_when_every_requirement_holds(self):
        res = self.run_case({"C01_clean_basic", "L01_shared_string"},
                            {"C01_clean_basic": "copy", "L01_shared_string": {TXT: "SCRUBBED"}})
        self.assertEqual(res["exit_code"], 0, res["requirements"])
        self.assertTrue(all(res["requirements"].values()))

    def test_tampered_input_is_an_error(self):
        res = self.run_case({"C01_clean_basic"}, {"C01_clean_basic": "copy"}, tamper="C01_clean_basic")
        self.assertEqual(res["rows"][0]["outcome"], "input-error")
        self.assertFalse(res["requirements"]["inputs_intact"])
        self.assertEqual(res["exit_code"], 2)

    def test_failed_control_is_an_error(self):
        res = self.run_case({"C01_clean_basic"}, {"C01_clean_basic": {"Widget-North": "SCRUBBED"}})
        self.assertEqual(res["rows"][0]["outcome"], "clean")
        self.assertFalse(res["requirements"]["clean_controls_pass"])
        self.assertEqual(res["exit_code"], 2)

    def test_lost_preserved_content_is_an_error(self):
        res = self.run_case({"L01_shared_string"}, {"L01_shared_string": {TXT: "SCRUBBED", "Widget-North": "SCRUBBED-2"}})
        self.assertEqual(res["rows"][0]["outcome"], "clean")
        self.assertFalse(res["requirements"]["listed_content_preserved"])
        self.assertEqual(res["exit_code"], 2)

    def test_residual_keeps_priority(self):
        res = self.run_case({"C01_clean_basic", "L01_shared_string"},
                            {"C01_clean_basic": "copy", "L01_shared_string": "copy"}, tamper="C01_clean_basic")
        self.assertEqual(res["exit_code"], 1)
        self.assertFalse(res["requirements"]["inputs_intact"])


if __name__ == "__main__":
    unittest.main()
