"""CLI: python -m leakbench {generate,verify,bench,validate,evaluate}."""
import argparse
import json
import sys

from . import __version__, bench, evaluate, fixtures
from .verify import DEFAULT_LIMITS, EXIT_USAGE, UsageError, format_text, load_values, verify
from .xlsxpkg import validate_package


VERIFY_EPILOG = """exit codes:
  0  CLEAN       no listed value in the inspected content, and nothing was left uninspected
  1  LEAK        a listed value was found (takes priority over every other outcome)
  2  INCOMPLETE  no value found, but part of the file was not inspected, or a limit stopped the scan;
     also UNSUPPORTED (encrypted, XLSB, legacy XLS) and MALFORMED (not a usable package)
  3  usage error (bad arguments, unreadable values file); no verdict

Reports name value ids and locations, never the values."""
EVALUATE_EPILOG = """exit codes:
  0  every requirement met
  1  some output still contains a planted value (takes priority)
  2  no residual value, but another requirement failed (missing, broken or unverified outputs,
     controls, preservation, inputs)
  3  usage error; no result"""


def positive_int(text):
    try:
        n = int(text)
    except ValueError:
        n = 0
    if n < 1:
        raise argparse.ArgumentTypeError("must be a whole number of at least 1")
    return n


class Parser(argparse.ArgumentParser):
    def error(self, message):  # argparse would exit 2, which means INCOMPLETE here
        self.print_usage(sys.stderr)
        print(f"error: {message}", file=sys.stderr)
        sys.exit(EXIT_USAGE)


def main(argv=None):
    sys.stdout.reconfigure(errors="replace")
    p = Parser(prog="python -m leakbench", description="Synthetic XLSX leak fixtures and a known-value residue verifier.")
    p.add_argument("--version", action="version", version=f"xlsx-leakbench {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True, parser_class=Parser)
    g = sub.add_parser("generate", help="write deterministic fixtures, values.json and manifest.json")
    g.add_argument("--out", default="fixtures")
    v = sub.add_parser("verify", help="check one workbook for known values (exit 0 clean, 1 leak, 2 incomplete, 3 usage)",
                       epilog=VERIFY_EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    v.add_argument("file")
    v.add_argument("--values", required=True, help='JSON: {"values": [{"id": "...", "value": "..."}]}')
    v.add_argument("--json", action="store_true", help="print the full JSON report")
    v.add_argument("--strict", action="store_true",
                   help="also report INCOMPLETE when images were present (pixels are never OCR'd)")
    v.add_argument("--max-member-mb", type=positive_int, help="override the per-member decompressed size limit")
    v.add_argument("--max-findings", type=positive_int,
                   help=f"stop after this many findings (default {DEFAULT_LIMITS['max_findings']}); the verdict stays LEAK")
    b = sub.add_parser("bench", help="score the verifier and a naive baseline against the manifest")
    b.add_argument("--fixtures", default="fixtures")
    b.add_argument("--out", default="results")
    c = sub.add_parser("validate", help="structural OPC/SpreadsheetML checks (not an Excel-open test); exit 1 if any fails")
    c.add_argument("files", nargs="+")
    e = sub.add_parser("evaluate", help="score a sanitizer's outputs against a fixture set "
                                        "(exit 1 residual leak; else 2 if any other requirement fails; 0 all met; 3 usage)",
                       epilog=EVALUATE_EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    e.add_argument("--fixtures", default="fixtures", help="fixture set with manifest.json (read only)")
    e.add_argument("--outputs", required=True, help="directory of sanitized files named like the inputs (read only)")
    e.add_argument("--report", help="directory for evaluation.json and EVALUATION.md")
    e.add_argument("--sanitizer-name")
    e.add_argument("--sanitizer-version")
    e.add_argument("--sanitizer-command", help="recorded as given; never executed")
    e.add_argument("--strict", action="store_true", help="count outputs with images as unverified (see verify --strict)")
    e.add_argument("--json", action="store_true", help="print the full JSON result")
    a = p.parse_args(argv)
    try:
        if a.cmd == "generate":
            m = fixtures.generate(a.out)
            print(f"wrote {len(m['fixtures'])} fixtures, values.json and manifest.json to {a.out}")
            return 0
        if a.cmd == "verify":
            limits = {}
            if a.max_member_mb:
                limits["max_member_bytes"] = a.max_member_mb * 2 ** 20
            if a.max_findings:
                limits["max_findings"] = a.max_findings
            report = verify(a.file, load_values(a.values), limits, strict=a.strict)
            print(json.dumps(report, indent=2) if a.json else format_text(report))
            return report["exit_code"]
        if a.cmd == "bench":
            result = bench.run_bench(a.fixtures, a.out)
            print(bench.summary_text(result))
            print(f"wrote {a.out}/bench-results.json and {a.out}/MATRIX.md")
            return 0 if result["summary"]["all_expected"] else 1
        if a.cmd == "evaluate":
            meta = {"name": a.sanitizer_name, "version": a.sanitizer_version, "command": a.sanitizer_command}
            result = evaluate.evaluate(a.fixtures, a.outputs, meta, a.report, strict=a.strict)
            print(json.dumps(result, indent=2, ensure_ascii=False) if a.json else evaluate.summary_text(result))
            if a.report and not a.json:
                print(f"wrote {a.report}/evaluation.json and {a.report}/EVALUATION.md")
            return result["exit_code"]
        failed = 0
        for path in a.files:
            problems = validate_package(path)
            failed += bool(problems)
            print(f"{path}: {'OK' if not problems else 'FAIL'}")
            for prob in problems:
                print(f"  - {prob}")
        return 1 if failed else 0
    except (UsageError, OSError) as e:
        print(f"error: {e if isinstance(e, UsageError) else type(e).__name__}", file=sys.stderr)
        return EXIT_USAGE
    except Exception as e:  # no traceback (it could quote input); no verdict means "incomplete", never clean
        print(f"error: internal error ({type(e).__name__}); no verdict was produced", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
