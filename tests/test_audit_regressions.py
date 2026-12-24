"""Independent synthetic adversarial regressions; no real identities or secrets."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from leakbench.discovery import discover
from leakbench.fileio import bounded_digest
from leakbench.opaque import inspect_opaque, local_auto_detector
from leakbench.quick import scan, protect_all
from leakbench.risk import grade
from leakbench.verify import verify
from leakbench.xlsxpkg import build_parts, zip_bytes, validate_package

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "ghp_" + "Z" * 36
EMAIL = "fictional@example.invalid"


class IndependentPrivacyAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.source = self.base / "ordinary.xlsx"

    def worksheet_extension(self, fragment):
        parts = build_parts({"sheets": [{"name": "Sheet1", "cells": [("A1", ("inline", "ordinary data"))]}]})
        key = "xl/worksheets/sheet1.xml"
        extension = '<extLst><ext uri="{42D2B30A-7C55-4DD4-B88C-A728CC8CE072}">' + fragment + "</ext></extLst>"
        parts[key] = parts[key].replace(b"</worksheet>", extension.encode() + b"</worksheet>")
        self.source.write_bytes(zip_bytes(parts))

    def assert_refused(self, fragment, marker):
        self.worksheet_extension(fragment)
        original = self.source.read_bytes()
        self.assertEqual(validate_package(self.source), [])
        d = discover(self.source)
        v = verify(self.source, [("target", marker)], strict=True)
        self.assertEqual(d["verdict"], "LEAK")
        self.assertEqual(v["verdict"], "LEAK")
        self.assertNotIn(marker, json.dumps(v))
        r = grade(self.source)
        self.assertIn(r["status"], {"BLOCK", "REVIEW_REQUIRED"})
        self.assertTrue(r["observed_blocker"])
        result = protect_all(scan(self.source))
        self.assertFalse(result["output_created"])
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(list(self.base.iterdir()), [self.source])
        self.assertNotIn(marker, json.dumps([r, result]))

    def test_extension_structural_attribute_names_are_not_implicitly_trusted(self):
        for attr in ("uid", "count", "documentId", "sheetId"):
            with self.subTest(attr=attr):
                self.assert_refused(f'<probe:metadata xmlns:probe="urn:synthetic" probe:{attr}="{EMAIL}"/>', EMAIL)

    def test_structural_skip_is_not_applied_to_foreign_pivot_index(self):
        self.assert_refused(f'<probe:x xmlns:probe="urn:synthetic" v="{EMAIL}"/>', EMAIL)

    def test_xml_element_attribute_namespace_and_unused_prefix(self):
        for fragment in (
            f'<probe:{TOKEN} xmlns:probe="urn:synthetic"/>',
            f'<probe:meta xmlns:probe="urn:synthetic" probe:{TOKEN}="ordinary"/>',
            f'<probe:meta xmlns:probe="urn:{TOKEN}"/>',
            f'<probe:meta xmlns:probe="urn:synthetic" xmlns:{TOKEN}="urn:ordinary"/>',
        ):
            with self.subTest(fragment=fragment[:12]):
                self.assert_refused(fragment, TOKEN)
                o = inspect_opaque(self.source, [("target", TOKEN)], detector=local_auto_detector)
                self.assertEqual(o["status"], "MATCHES_FOUND")
                self.assertNotIn(TOKEN, json.dumps(o))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO regression requires POSIX")
    def test_no_public_reader_hangs_on_fifo(self):
        os.mkfifo(self.source)
        values = ROOT / "fixtures" / "values.json"
        for module, args in (
            ("leakbench", ["discover", str(self.source)]),
            ("leakbench", ["verify", str(self.source), "--values", str(values)]),
            ("leakbench", ["sanitize", str(self.source), "--out", str(self.base/"out.xlsx")]),
            ("leakbench", ["validate", str(self.source)]),
            ("leakbench.guard", [str(self.source)]),
            ("leakbench", ["risk", str(self.source)]),
            ("leakbench", ["quick", str(self.source), "--mask-all"]),
            ("leakbench", ["verify", str(ROOT/"fixtures/C01_clean_basic.xlsx"), "--values", str(self.source)]),
        ):
            with self.subTest(module=module, command=args[0]):
                p = subprocess.run([sys.executable, "-B", "-m", module, *args], cwd=ROOT,
                                   capture_output=True, timeout=5)
                self.assertNotEqual(p.returncode, 0)
        self.assertEqual(list(self.base.iterdir()), [self.source])

    def test_bounded_hash_refuses_growth_without_full_read(self):
        # Streaming limit is checked even if the initial metadata was small.
        self.source.write_bytes(b"abc")
        before = self.source.stat()
        with self.source.open("rb") as f:
            with self.source.open("ab") as out:
                out.write(b"defg")
            with self.assertRaises(OSError):
                bounded_digest(f, 4, before)
