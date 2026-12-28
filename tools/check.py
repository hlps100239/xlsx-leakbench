"""Local CI: every check .github/workflows/ci.yml runs, in one command.

    python tools/check.py [--require-openpyxl]

Exit 0 when every check passes, 1 otherwise. Stdlib only. openpyxl-based tests
skip (and say so) unless --require-openpyxl is given. Writes only to a
project-local _tmp_* directory that is removed afterwards.
"""
import argparse
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import tomllib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from leakbench import __version__, bench  # noqa: E402
from leakbench.verify import Value, load_values  # noqa: E402

SETS = {"main": ("fixtures", "results"), "heldout": ("heldout", os.path.join("results", "heldout")),
        "excel": ("excel", os.path.join("results", "excel"))}
SCAN_SKIP_DIRS = {".git", ".snapshots", ".work", "out", "__pycache__", "external-evidence"}
SCAN_EXT = (".md", ".json", ".yml", ".toml", ".txt")


def check_tests(require_openpyxl, require_privacy=False):
    # Verbose mode identifies optional platform-specific cases rather than
    # treating an absent local OCR sandbox as a missing spreadsheet dependency.
    p = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
                       cwd=ROOT, capture_output=True, text=True)
    lines = p.stderr.strip().splitlines()
    tail = lines[-3:]
    if p.returncode:
        first_trace = next((i for i, line in enumerate(lines) if line.startswith("===")), 0)
        return False, "\n".join(lines[first_trace:] or ["unittest exited without diagnostics"])
    skipped = [line for line in lines if " ... skipped " in line]
    allowed_platform_skips = ("test_ocr_and_png_metadata (test_opaque.", "test_ocr_sandbox_socket_denial (test_opaque.")
    if require_openpyxl or require_privacy:
        if not hasattr(os, "mkfifo"):
            allowed_platform_skips += ("test_no_public_reader_hangs_on_fifo (test_audit_regressions.",)
        allowed_platform_skips += (
            "test_unsafe_vault_paths (test_token_vault.",
            "test_real_writer_export_pdf_checked_or_refused (test_multiformat_adversarial.",
            "test_user_cli_prompt_and_restore_with_hidden_password (test_multiformat_adversarial.",
        )
        def allowed(line):
            if any(line.startswith(prefix) for prefix in allowed_platform_skips):
                return True
            if "symlink creation not permitted on this platform" in line:
                return True
            if not require_privacy and any(phrase in line for phrase in (
                "optional cryptography", "optional encrypted-vault", "optional independent Office",
                "optional independent PDF", "optional integrated workflow", "optional PDF")):
                return True
            return False
        unexpected = [line for line in skipped if not allowed(line)]
        if unexpected:
            return False, "required tests were skipped: " + "; ".join(unexpected)
    detail = " / ".join(t for t in tail if t)
    if skipped:
        detail += "; explicitly skipped: " + "; ".join(skipped)
    return True, detail


def check_bench(name, tmp):
    set_dir, committed = SETS[name]
    got = bench.run_bench(os.path.join(ROOT, set_dir), os.path.join(tmp, name))
    with open(os.path.join(ROOT, committed, "bench-results.json"), encoding="utf-8") as f:
        want = json.load(f)
    s = got["summary"]
    if not s["all_expected"]:
        return False, "not every fixture met its expectation"
    # python/platform differ between machines; everything else must reproduce exactly
    if (got["summary"], got["rows"]) != (want["summary"], want["rows"]):
        return False, f"result differs from committed {committed}/bench-results.json"
    return True, "all expected; matches committed results"


def check_no_planted_values():
    values = []
    for set_dir, _ in SETS.values():
        values += [Value(i, v) for i, v in load_values(os.path.join(ROOT, set_dir, "values.json"))]
    bad = []
    for dirpath, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SCAN_SKIP_DIRS and not d.startswith("_tmp_")]
        for name in files:
            if name.endswith(SCAN_EXT) and name != "values.json":
                path = os.path.join(dirpath, name)
                with open(path, encoding="utf-8", errors="replace") as f:
                    text = f.read()
                # the verifier's own definition (SPEC §4); the C02 decoys are longer numbers, not the value
                if any(v.match(text) for v in values):
                    bad.append(os.path.relpath(path, ROOT))
    return not bad, (f"{len(bad)} file(s) contain a planted value: " + ", ".join(bad)) if bad else \
        "no planted value in docs, manifests, results or config (values.json and external-evidence excluded)"


def check_packaging():
    with open(os.path.join(ROOT, "pyproject.toml"), "rb") as f:
        proj = tomllib.load(f)["project"]
    problems = []
    if proj.get("dependencies"):
        problems.append("runtime dependencies declared")
    with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as f:
        if f"## {__version__}" not in f.read():
            problems.append(f"CHANGELOG.md has no '## {__version__}' section")
    return not problems, "; ".join(problems) or f"pyproject.toml parses; version {__version__}; no runtime dependencies"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--require-openpyxl", action="store_true", help="fail if openpyxl-based tests would skip")
    ap.add_argument("--require-privacy", action="store_true", help="require PDF and encrypted-vault dependencies and integration tests")
    a = ap.parse_args(argv)
    if a.require_privacy:
        missing = [name for name in ("cryptography","pypdf","pdfminer","docx","pptx","reportlab","PIL","openpyxl") if importlib.util.find_spec(name) is None]
        if missing:
            print("FAIL  required optional multi-format test dependencies missing:", ", ".join(missing))
            return 1
    if a.require_openpyxl and importlib.util.find_spec("openpyxl") is None:
        print("FAIL  openpyxl: not installed but --require-openpyxl was given")
        return 1
    if a.require_openpyxl:
        import openpyxl
        if not openpyxl.LXML:
            print("FAIL  openpyxl: lxml XML writer required for byte-exact held-out rebuild; install tools/ci-dev-requirements.txt")
            return 1
    failed = 0
    with tempfile.TemporaryDirectory(dir=ROOT, prefix="_tmp_check_") as tmp:
        checks = [("unit tests", lambda: check_tests(a.require_openpyxl, a.require_privacy)),
                  ("bench main", lambda: check_bench("main", tmp)),
                  ("bench heldout", lambda: check_bench("heldout", tmp)),
                  ("bench excel", lambda: check_bench("excel", tmp)),
                  ("value scan", check_no_planted_values),
                  ("packaging", check_packaging)]
        for name, fn in checks:
            try:
                ok, detail = fn()
            except Exception as e:  # report and continue; a crash is a failure, never a pass
                ok, detail = False, f"crashed: {type(e).__name__}"
            failed += not ok
            print(f"{'ok  ' if ok else 'FAIL'}  {name}: {detail}")
    print("all checks passed" if not failed else f"{failed} check(s) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
