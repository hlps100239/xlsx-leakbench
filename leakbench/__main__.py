"""CLI: python -m leakbench {generate,verify,bench,validate,evaluate}."""
import argparse
import json
import sys

from . import __version__, bench, evaluate, fixtures
from .discovery import discover, parse_columns
from .sanitize import sanitize_copy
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
        print("error: invalid arguments; use --help", file=sys.stderr)
        sys.exit(EXIT_USAGE)


def main(argv=None):
    sys.stdout.reconfigure(errors="replace")
    p = Parser(prog="python -m leakbench", description="Local XLSX privacy discovery, safe sanitization and known-value residual verification.")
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
                   help="also report INCOMPLETE for images (not OCR'd) or untyped known date-serial ambiguity")
    v.add_argument("--max-member-mb", type=positive_int, help="override the per-member decompressed size limit")
    v.add_argument("--max-findings", type=positive_int,
                   help=f"stop after this many findings (default {DEFAULT_LIMITS['max_findings']}); the verdict stays LEAK")
    d = sub.add_parser("discover", help="scan for sensitive-data candidates locally; counts only (0 no candidates, 1 candidates, 2 incomplete)")
    d.add_argument("file")
    d.add_argument("--sensitive-column", action="append", help="explicit sheet-index:column, e.g. 1:B; all populated cells")
    d.add_argument("--no-inferred-columns", action="store_true", help="disable inferred first-row header context")
    r = sub.add_parser("risk", help="grade local evidence and coverage; read-only, no release approval")
    r.add_argument("file")
    r.add_argument("--values")
    r.add_argument("--ocr", action="store_true")
    r.add_argument("--ner", action="store_true", help="optional local English NER advisory review")
    r.add_argument("--sensitive-column", action="append")
    r.add_argument("--no-inferred-columns", action="store_true")
    r.add_argument("--json", action="store_true")
    r.add_argument("--locations", action="store_true", help="partial numeric cell coordinate samples only")
    q = sub.add_parser("quick", help="review or explicitly mask all detections into a verified local copy")
    q.add_argument("file")
    q.add_argument("--values", help="optional private values JSON")
    q.add_argument("--output-dir", help="existing local folder for the verified copy; default beside source")
    action = q.add_mutually_exclusive_group()
    action.add_argument("--mask-all", action="store_true", help="explicitly mask ALL detected candidates, including weak and ambiguous")
    action.add_argument("--visible-data-only", action="store_true", help="explicit lossy export: discard layout, formulas, hidden data and objects")
    docs = sub.add_parser("documents", help="review .xlsx/.docx/.pptx/.pdf and explicitly create a checked local copy")
    docs.add_argument("file")
    docs.add_argument("--values", help="private known-values JSON (never include actual values in CLI arguments)")
    docs.add_argument("--output-dir", help="existing local non-synced output folder")
    action = docs.add_mutually_exclusive_group()
    action.add_argument("--mask-all", action="store_true")
    action.add_argument("--tokenize", action="store_true")
    docs.add_argument("--allow-lossy", action="store_true", help="explicit consent to Excel visible-data-only or PDF text-only reconstruction")
    docs.add_argument("--vault", help="new private .lbvault file for tokenization; passphrase requested securely")
    docs.add_argument("--allow-printer-removal", action="store_true", help="explicitly discard optional opaque PowerPoint printer presets")
    t = sub.add_parser("sanitize", help="create and independently verify a safe sanitized copy; refuse when coverage is incomplete")
    t.add_argument("file")
    t.add_argument("--out", required=True, help="new .xlsx file; never overwrites an existing file")
    t.add_argument("--values", help="optional private JSON values list for exact/normalized verification")
    t.add_argument("--known-only", action="store_true", help="do not automatically redact detected candidates; requires --values")
    t.add_argument("--sensitive-column", action="append", help="explicit sheet-index:column, e.g. 1:B; all populated cells")
    t.add_argument("--no-inferred-columns", action="store_true", help="disable inferred first-row header context")
    t.add_argument("--allow-ambiguous-columns", action="store_true", help="opt in to generic name/account/address header candidates")
    t.add_argument("--clear-stale-constant-cache", action="store_true", help="opt in to removal of stale caches only for statically literal, nonsensitive formulas")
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
        if a.cmd == "discover":
            try:
                columns = parse_columns(a.sensitive_column)
            except ValueError:
                raise UsageError("invalid sensitive-column selection") from None
            r = discover(a.file, columns=columns, inferred_columns=not a.no_inferred_columns)
            print(json.dumps(r, indent=2, ensure_ascii=False))
            return r["exit_code"]
        if a.cmd == "risk":
            from .risk import grade, format_text as format_risk
            try:
                columns = parse_columns(a.sensitive_column)
                values = load_values(a.values) if a.values else None
            except Exception:
                raise UsageError("invalid risk configuration") from None
            report = grade(a.file, values, ocr=a.ocr, columns=columns, inferred_columns=not a.no_inferred_columns, ner=a.ner, locations=a.locations)
            print(json.dumps(report, indent=2) if a.json else format_risk(report))
            return report["exit_code"]
        if a.cmd == "quick":
            from .quick import scan, protect_all
            preview = scan(a.file, load_values(a.values) if a.values else None)
            report = (protect_all(preview, lossy=a.visible_data_only, output_dir=a.output_dir)
                      if a.mask_all or a.visible_data_only else preview.report)
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return report["exit_code"]
        if a.cmd == "documents":
            from .document_workflow import scan, protect
            from .prompt_tokens import _password
            preview = scan(a.file, load_values(a.values) if a.values else None)
            if a.vault and not a.tokenize:
                raise UsageError("vault flag requires tokenization")
            if a.allow_printer_removal and preview.format != "pptx":
                raise UsageError("printer removal only applies to PowerPoint")
            if a.allow_lossy and preview.format not in {"xlsx","pdf"}:
                raise UsageError("lossy mode not available for this format")
            if a.tokenize:
                if not a.vault:
                    raise UsageError("a new private encrypted vault path is required")
                # Never pass a passphrase through process arguments, environment, or logs.
                try:
                    password = _password(confirm=True)
                except Exception:
                    raise UsageError("interactive matching vault passphrase required") from None
                report = protect(preview, action="tokenize", lossy=a.allow_lossy,
                                 output_dir=a.output_dir,vault_path=a.vault,password=password,
                                 remove_printer_settings=a.allow_printer_removal)
            elif a.mask_all:
                report = protect(preview, action="mask", lossy=a.allow_lossy, output_dir=a.output_dir,
                                 remove_printer_settings=a.allow_printer_removal)
            else:
                if a.vault or a.allow_lossy or a.allow_printer_removal:
                    raise UsageError("action flags require an explicit mask or tokenize action")
                report = preview.report
            print(json.dumps(report,indent=2,ensure_ascii=False))
            return report["exit_code"]
        if a.cmd == "sanitize":
            try:
                columns = parse_columns(a.sensitive_column)
            except ValueError:
                raise UsageError("invalid sensitive-column selection") from None
            r = sanitize_copy(a.file, a.out, load_values(a.values) if a.values else None, auto=not a.known_only,
                              columns=columns, inferred_columns=not a.no_inferred_columns,
                              allow_ambiguous=a.allow_ambiguous_columns, clear_stale_constant_cache=a.clear_stale_constant_cache)
            print(json.dumps(r, indent=2, ensure_ascii=False))
            return r["exit_code"]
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
