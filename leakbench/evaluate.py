"""Score a sanitizer's outputs against a fixture set.

Read-only on both directories. The sanitizer is run by the user beforehand; this
module never executes it. For every fixture it looks for an output file with the
same name and scores five things separately:

  residual      planted values still present (verifier LEAK), with kinds and locations
  delivery      outputs missing for valid inputs (invalid inputs may be refused)
  controls      clean controls must come back CLEAN, valid and with their content
  structure     bounded structural check of every output (not an Excel-open test)
  preservation  non-sensitive cell texts listed in the manifest that are still present
                (value presence in a cell only: not types, formats, formulas or layout)

Outputs the verifier cannot fully inspect are "unverified", never clean.
Manifest-supplied names are plain file names that must resolve, after following
symlinks and junctions, inside the directory they belong to.
"""
import collections
import hashlib
import json
import os
import platform
import re

from . import __version__
from .verify import ID_RE, UsageError, Value, check_values, load_values, redact, verify
from .xlsxpkg import validate_package

CELL_KINDS = {"cell", "inline-string", "shared-string", "formula-cache"}
OUTCOMES = ("residual", "input-error", "broken", "unverified", "missing", "refused", "clean")
VERDICTS = {"CLEAN", "LEAK", "INCOMPLETE", "UNSUPPORTED", "MALFORMED"}
PROVENANCE_FILE = "provenance.json"
MAX_PROVENANCE_BYTES = 1 << 20
MANIFEST_LIMITS = {"max_bytes": 4 << 20, "max_fixtures": 2000, "max_preserve": 100}
FILE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
WIN_DEVICE = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.I)
HEX64 = re.compile(r"[0-9a-f]{64}")


def _real(p):
    return os.path.normcase(os.path.realpath(p))


def _inside(child, parent):
    c, p = _real(child), _real(parent)
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)


def check_dirs(fixtures_dir, outputs_dir, report_dir=None):
    for d, what in ((fixtures_dir, "fixtures"), (outputs_dir, "outputs")):
        if not os.path.isdir(d):
            raise UsageError(f"{what} directory not found")
    if _inside(outputs_dir, fixtures_dir) or _inside(fixtures_dir, outputs_dir):
        raise UsageError("outputs directory must be separate from the fixtures directory (not the same, not nested)")
    if report_dir and (_inside(report_dir, fixtures_dir) or _inside(report_dir, outputs_dir)):
        raise UsageError("report directory must not be inside the fixtures or outputs directory")


def contained(directory, name):
    """Path for a plain file name that resolves inside directory, else None."""
    if not isinstance(name, str) or not FILE_RE.fullmatch(name) or WIN_DEVICE.fullmatch(name):
        return None
    p = os.path.join(directory, name)
    return p if _inside(p, directory) and _real(p) != _real(directory) else None


def load_manifest(fixtures_dir):
    """Read and validate manifest.json. Returns (manifest, values_path). Errors are generic (no echo of input)."""
    def bad(msg):
        raise UsageError(f"invalid manifest: {msg}")
    mpath = os.path.join(fixtures_dir, "manifest.json")
    m = _load_json(mpath, "manifest", MANIFEST_LIMITS["max_bytes"])
    if not isinstance(m, dict) or not isinstance(m.get("fixtures"), list):
        bad("expected an object with a 'fixtures' list")
    if not 1 <= len(m["fixtures"]) <= MANIFEST_LIMITS["max_fixtures"]:
        bad(f"fixtures list must have 1-{MANIFEST_LIMITS['max_fixtures']} entries")
    vpath = contained(fixtures_dir, m.get("values_file", "values.json"))
    if vpath is None:
        bad("values_file must be a plain file name inside the fixtures directory")
    planted = [Value(i, v) for i, v in load_values(vpath)]
    ids, files = set(), set()
    for i, fx in enumerate(m["fixtures"], 1):
        w = f"entry {i}"
        if not isinstance(fx, dict):
            bad(f"{w}: not an object")
        if not isinstance(fx.get("id"), str) or not ID_RE.fullmatch(fx["id"]) or fx["id"] in ids:
            bad(f"{w}: id missing, invalid or duplicate")
        if contained(fixtures_dir, fx.get("file")) is None or fx["file"].casefold() in files:
            bad(f"{w}: file must be a unique plain file name inside the fixtures directory")
        if not isinstance(fx.get("sha256"), str) or not HEX64.fullmatch(fx["sha256"]):
            bad(f"{w}: sha256 must be 64 lowercase hex digits")
        if not isinstance(fx.get("valid_xlsx"), bool) or not isinstance(fx.get("category"), str) \
                or not re.fullmatch(r"[a-z-]{1,32}", fx["category"]):
            bad(f"{w}: valid_xlsx or category invalid")
        exp = fx.get("expected")
        if not isinstance(exp, dict) or exp.get("verdict") not in VERDICTS or not isinstance(exp.get("findings", []), list):
            bad(f"{w}: expected verdict invalid")
        pres = fx.get("preserve", [])
        if not isinstance(pres, list) or len(pres) > MANIFEST_LIMITS["max_preserve"] or not all(isinstance(p, dict) for p in pres):
            bad(f"{w}: preserve must be a list of up to {MANIFEST_LIMITS['max_preserve']} objects")
        if pres:
            try:
                pairs = check_values((p.get("id"), p.get("value")) for p in pres)
            except UsageError:
                bad(f"{w}: preserve entries invalid")
            if any(v.match(text) for _, text in pairs for v in planted):
                bad(f"{w}: a preserve entry overlaps a planted value")
        ids.add(fx["id"])
        files.add(fx["file"].casefold())
    return m, vpath


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_json(path, what, limit=None):
    try:
        if limit and os.path.getsize(path) > limit:
            raise UsageError(f"{what} larger than {limit} bytes")
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise UsageError(f"cannot read {what}: {type(e).__name__}") from None


def _outcome(present, valid_input, verdict, structural_ok, input_ok):
    if verdict == "LEAK":
        return "residual"
    if not input_ok:
        return "input-error"
    if not present:
        return "missing" if valid_input else "refused"
    if verdict in ("MALFORMED", "UNSUPPORTED") or not structural_ok:
        return "broken"
    return "unverified" if verdict == "INCOMPLETE" else "clean"


def _evaluate_one(fx, fixtures_dir, outputs_dir, values, strict=False):
    inp = contained(fixtures_dir, fx["file"])
    out = os.path.join(outputs_dir, fx["file"])
    escapes = os.path.lexists(out) and contained(outputs_dir, fx["file"]) is None
    preserve = [(p["id"], p["value"]) for p in fx.get("preserve", [])]
    row = {"id": fx["id"], "category": fx["category"], "input_valid": fx["valid_xlsx"],
           "input_has_planted_values": fx["expected"]["verdict"] == "LEAK",
           "input_sha256_ok": bool(inp) and os.path.isfile(inp) and _sha256_file(inp) == fx["sha256"],
           "output_present": not escapes and os.path.isfile(out), "output_sha256": None, "verdict": None,
           "residual": [], "unverified_parts": 0, "structural_problems": [],
           "preserve_total": len(preserve), "preserved": []}
    if escapes:  # never follow a link out of the outputs directory
        row.update(output_present=True, verdict="MALFORMED",
                   structural_problems=["output path resolves outside the outputs directory; not read"])
    elif row["output_present"]:
        report = verify(out, values, strict=strict)
        problems = validate_package(out)
        row.update(output_sha256=report.get("sha256"), verdict=report["verdict"], structural_problems=problems,
                   unverified_parts=len(report["coverage"]["not_inspected"]),
                   residual=[{k: f[k] for k in ("value_id", "kind", "part", "where", "visibility") if k in f}
                             for f in report["findings"]])
        if preserve and report["verdict"] not in ("MALFORMED", "UNSUPPORTED"):
            kept = verify(out, preserve)
            row["preserved"] = sorted({f["value_id"] for f in kept["findings"]
                                       if f["kind"] in CELL_KINDS and f.get("visibility") != "unreferenced"})
    row["structural_ok"] = row["output_present"] and not row["structural_problems"]
    row["preservation_ok"] = len(row["preserved"]) == row["preserve_total"]
    row["outcome"] = _outcome(row["output_present"], fx["valid_xlsx"], row["verdict"], row["structural_ok"],
                              row["input_sha256_ok"])
    return row


def _summary(rows):
    by = collections.Counter(r["outcome"] for r in rows)
    planted = [r for r in rows if r["input_has_planted_values"] and (r["input_valid"] or r["output_present"])]
    controls = [r for r in rows if r["category"] == "control"]
    present = [r for r in rows if r["output_present"]]
    kinds = collections.Counter(f["kind"] for r in rows for f in r["residual"])
    vals = collections.Counter(f["value_id"] for r in rows for f in r["residual"])
    return {
        "fixtures": len(rows),
        "outcomes": {k: by.get(k, 0) for k in OUTCOMES},
        "residual": {"inputs_with_planted_values": len(planted),
                     "outputs_with_residual": sum(r["outcome"] == "residual" for r in planted),
                     "outputs_clean_within_coverage": sum(r["outcome"] == "clean" for r in planted),
                     "residual_findings": sum(kinds.values()),
                     "by_kind": dict(sorted(kinds.items())), "by_value": dict(sorted(vals.items()))},
        "delivery": {"valid_inputs": sum(r["input_valid"] for r in rows),
                     "missing_outputs": by.get("missing", 0), "refused_invalid_inputs": by.get("refused", 0)},
        "controls": {"total": len(controls),
                     "ok": sum(r["outcome"] == "clean" and r["preservation_ok"] for r in controls)},
        "structure": {"outputs_present": len(present), "structurally_valid": sum(r["structural_ok"] for r in present)},
        "preservation": {"items_total": sum(r["preserve_total"] for r in rows if r["input_valid"]),
                         "items_preserved": sum(len(r["preserved"]) for r in rows if r["input_valid"])},
        "coverage": {"unverified_outputs": by.get("unverified", 0)},
    }


def requirements(summary):
    """Every requirement an evaluation must meet for exit 0. Residual leakage alone gives exit 1."""
    o, c, p = summary["outcomes"], summary["controls"], summary["preservation"]
    return {
        "no_residual_values": o["residual"] == 0,
        "inputs_intact": o["input-error"] == 0,
        "outputs_delivered": o["missing"] == 0,
        "outputs_readable_and_structurally_valid": o["broken"] == 0,
        "outputs_fully_inspected": o["unverified"] == 0,
        "clean_controls_pass": c["ok"] == c["total"],
        "listed_content_preserved": p["items_preserved"] == p["items_total"],
    }


def exit_code(summary):
    """1 = some output still contains a planted value (takes priority);
    2 = no residual, but another requirement failed; 0 = every requirement met."""
    req = requirements(summary)
    if not req["no_residual_values"]:
        return 1
    return 0 if all(req.values()) else 2


def evaluate(fixtures_dir, outputs_dir, sanitizer=None, report_dir=None, strict=False):
    check_dirs(fixtures_dir, outputs_dir, report_dir)
    mpath = os.path.join(fixtures_dir, "manifest.json")
    manifest, vpath = load_manifest(fixtures_dir)
    values = load_values(vpath)
    rows = [_evaluate_one(fx, fixtures_dir, outputs_dir, values, strict) for fx in manifest["fixtures"]]
    known = {fx["file"] for fx in manifest["fixtures"]} | {PROVENANCE_FILE}
    extra = sorted(n for n in os.listdir(outputs_dir) if n not in known)
    ppath = contained(outputs_dir, PROVENANCE_FILE)
    sprov = None
    if ppath and os.path.isfile(ppath):
        try:
            sprov = _load_json(ppath, PROVENANCE_FILE, MAX_PROVENANCE_BYTES)
        except UsageError:
            sprov = {"error": "provenance.json unreadable or too large; ignored"}
    summary = _summary(rows)
    result = {
        "tool": "xlsx-leakbench-evaluate",
        "provenance": {
            "leakbench_version": __version__, "python": platform.python_version(),
            "platform": platform.platform(terse=True),
            "fixture_set": manifest.get("set", "main"), "manifest_sha256": _sha256_file(mpath),
            "values_sha256": _sha256_file(vpath),
            "sanitizer": {k: v for k, v in (sanitizer or {}).items() if v},
            "sanitizer_provenance": sprov if isinstance(sprov, dict) else None,
            "note": "The sanitizer was run outside this tool; its name, version and command are recorded as given.",
        },
        "summary": summary,
        "requirements": requirements(summary),
        "exit_code": exit_code(summary),
        "strict": bool(strict),
        "extra_output_files": len(extra),
        "rows": rows,
    }
    result = redact(result, [Value(i, v) for i, v in values])
    if report_dir:
        os.makedirs(report_dir, exist_ok=True)
        with open(os.path.join(report_dir, "evaluation.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
            f.write("\n")
        with open(os.path.join(report_dir, "EVALUATION.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(markdown(result))
    return result


def summary_text(result):
    s, p = result["summary"], result["provenance"]
    name = p["sanitizer"].get("name", "unnamed sanitizer")
    r, d, c, st, pr = s["residual"], s["delivery"], s["controls"], s["structure"], s["preservation"]
    return "\n".join([
        f"sanitizer: {name}  fixture set: {p['fixture_set']}  ({s['fixtures']} fixtures)",
        f"residual:     {r['outputs_with_residual']}/{r['inputs_with_planted_values']} outputs still leak "
        f"({r['residual_findings']} findings), {r['outputs_clean_within_coverage']} clean within coverage",
        f"delivery:     {d['missing_outputs']} missing for {d['valid_inputs']} valid inputs, "
        f"{d['refused_invalid_inputs']} invalid inputs refused",
        f"controls:     {c['ok']}/{c['total']} clean, valid and fully preserved",
        f"structure:    {st['structurally_valid']}/{st['outputs_present']} outputs pass the structural check (not Excel-open)",
        f"preservation: {pr['items_preserved']}/{pr['items_total']} listed non-sensitive cell texts still present "
        f"(value presence only)",
        f"unverified:   {s['coverage']['unverified_outputs']} outputs could not be fully inspected",
        f"inputs:       {s['outcomes']['input-error']} missing or not matching the manifest sha256",
        "failed requirements: " + (", ".join(k for k, ok in result["requirements"].items() if not ok) or "none"),
        f"exit: {result['exit_code']}",
    ])


def markdown(result):
    s, p = result["summary"], result["provenance"]
    san = p["sanitizer"]
    r, d, c, st, pr = s["residual"], s["delivery"], s["controls"], s["structure"], s["preservation"]
    lines = [
        f"# Sanitizer evaluation: {san.get('name', 'unnamed sanitizer')} on the {p['fixture_set']} set",
        "",
        "Generated by `python -m leakbench evaluate`. The sanitizer ran outside LeakBench; its details are recorded as given.",
        "",
        "| Field | Value |", "|---|---|",
        *[f"| Sanitizer {k} | `{v}` |" for k, v in san.items()],
        f"| LeakBench | {p['leakbench_version']} (Python {p['python']}, {p['platform']}) |",
        f"| Manifest sha256 | `{p['manifest_sha256'][:16]}…` |",
        f"| Values sha256 | `{p['values_sha256'][:16]}…` |",
        "",
        "## Scores (kept separate on purpose)",
        "",
        "| Dimension | Result |", "|---|---|",
        f"| Residual leakage | {r['outputs_with_residual']}/{r['inputs_with_planted_values']} outputs still contain a planted value "
        f"({r['residual_findings']} findings); {r['outputs_clean_within_coverage']} clean within coverage |",
        f"| Missing outputs | {d['missing_outputs']} of {d['valid_inputs']} valid inputs; {d['refused_invalid_inputs']} invalid inputs refused (acceptable) |",
        f"| Clean controls | {c['ok']}/{c['total']} come back clean, valid and with all listed content |",
        f"| Structural integrity | {st['structurally_valid']}/{st['outputs_present']} outputs pass the bounded structural check (not an Excel-open test) |",
        f"| Preservation | {pr['items_preserved']}/{pr['items_total']} listed non-sensitive cell texts still present "
        f"(value presence only; types, formats, formulas and layout are not compared) |",
        f"| Unverified | {s['coverage']['unverified_outputs']} outputs contain parts the verifier cannot inspect |",
        f"| Input integrity | {s['outcomes']['input-error']} inputs missing or not matching the manifest sha256 |",
        "",
        f"Exit code {result['exit_code']}. Failed requirements: "
        + (", ".join(f"`{k}`" for k, ok in result["requirements"].items() if not ok) or "none") + ".",
        "",
        "Residual findings by kind: " + (", ".join(f"{k} {n}" for k, n in r["by_kind"].items()) or "none") + ".",
        "",
        "## Per fixture",
        "",
        "| Fixture | Category | Outcome | Verdict | Residual (kind@part) | Structure | Preserved |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in result["rows"]:
        res = "<br>".join(sorted({f"{f['kind']}@{f['part']}" for f in row["residual"]})) or "-"
        stv = "-" if not row["output_present"] else ("ok" if row["structural_ok"] else "fail")
        pres = f"{len(row['preserved'])}/{row['preserve_total']}" if row["preserve_total"] else "-"
        lines.append(f"| {row['id']} | {row['category']} | {row['outcome']} | {row['verdict'] or '-'} | {res} | {stv} | {pres} |")
    lines += ["", "Outcomes: residual = a planted value survives; input-error = the input is missing or differs from the "
              "manifest sha256; broken = output unreadable or fails the structural check; "
              "unverified = output has parts the verifier cannot inspect; missing = no output for a valid input; "
              "refused = no output for a deliberately invalid input; clean = no planted value in the inspected content.", ""]
    return "\n".join(lines)
