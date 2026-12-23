"""Run a safe 30-second demo against public synthetic workbooks."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CASES = (
    ("Hidden worksheet", "fixtures/L08_hidden_sheet.xlsx", "fixtures/values.json"),
    ("Excel-authored pivot cache", "excel/E01_pivot_cache_marker.xlsx", "excel/values.json"),
)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(*args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "leakbench", *map(str, args)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=30,
    )

def main():
    print("XLSX-LeakBench | synthetic demonstration only")
    try:
        with tempfile.TemporaryDirectory(prefix="leakbench-demo-") as tmp:
            for index, (title, filename, values_file) in enumerate(CASES):
                source, values = ROOT / filename, ROOT / values_file
                output = Path(tmp) / f"clean-{index}.xlsx"
                before_hash = digest(source)
                first = run("verify", source, "--values", values, "--strict")
                clean = run("sanitize", source, "--out", output, "--values", values, "--known-only")
                if first.returncode != 1 or clean.returncode != 0 or not output.is_file():
                    raise RuntimeError("unexpected preflight or cleaning result")
                report = json.loads(clean.stdout)
                final = run("verify", output, "--values", values, "--strict")
                if report.get("verdict") != "SANITIZED" or final.returncode != 0:
                    raise RuntimeError("unexpected post-cleaning result")
                if "verdict: LEAK" not in first.stdout or "verdict: CLEAN" not in final.stdout:
                    raise RuntimeError("unexpected labels")
                if digest(source) != before_hash:
                    raise RuntimeError("input unexpectedly modified")
                print(f"{title}: LEAK -> SANITIZED -> CLEAN (strict known-value scope)")
        print("PASS | original fixture bytes unchanged; temporary copies removed.")
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        print("FAIL | demo did not complete; no safety conclusion is implied.", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
