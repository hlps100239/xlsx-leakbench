"""Bounded snapshot identity tests, including Windows metadata-domain simulation."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from leakbench.fileio import bounded_snapshot


class SnapshotIdentity(unittest.TestCase):
    def test_windows_separate_ctimes_and_mutations(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "fixture.bin"
            path.write_bytes(b"synthetic fixture")
            info = path.stat()
            fields = ("st_mode", "st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
            def fake(**changes):
                return SimpleNamespace(**{**{key: getattr(info, key) for key in fields}, **changes})
            p0, h0 = fake(), fake(st_ctime_ns=info.st_ctime_ns + 99)
            with patch("leakbench.fileio.os.name", "nt"), patch("leakbench.fileio.os.lstat", side_effect=[p0, p0]), patch("leakbench.fileio.os.fstat", side_effect=[h0, h0]):
                data, identity = bounded_snapshot(path, 50, nofollow=True)
            self.assertEqual(data, b"synthetic fixture")
            self.assertNotEqual(identity[0][-1], identity[1][-1])
            for pp, hh in (
                ([p0, fake(st_ctime_ns=info.st_ctime_ns + 1)], [h0, h0]),
                ([p0, p0], [h0, fake(st_ctime_ns=info.st_ctime_ns + 100)]),
                ([p0, p0], [fake(st_ino=info.st_ino + 1), h0]),
                ([p0, p0], [fake(st_mtime_ns=info.st_mtime_ns + 1), h0]),
                ([p0, fake(st_size=info.st_size + 1)], [h0, h0]),
            ):
                with self.subTest(pp=pp, hh=hh):
                    with patch("leakbench.fileio.os.name", "nt"), patch("leakbench.fileio.os.lstat", side_effect=pp), patch("leakbench.fileio.os.fstat", side_effect=hh):
                        with self.assertRaises(OSError):
                            bounded_snapshot(path, 50, nofollow=True)

    def test_snapshot_detects_same_length_rewrite_across_operations(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "fixture.bin"
            path.write_bytes(b"sample one")
            first = bounded_snapshot(path, 50, nofollow=True)[1]
            path.write_bytes(b"sample two")
            second = bounded_snapshot(path, 50, nofollow=True)[1]
            self.assertNotEqual(first[-1], second[-1])
