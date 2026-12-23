"""Build the Excel-written fixture set (excel/) and record what Microsoft Excel did with it.

Windows and desktop Excel only. This script never starts Excel. Excel is driven only by
tools/excel_probe.ps1, in a NEW invisible instance with macros force-disabled. Steps:

  ./tools/excel_probe.ps1 -Mode build -OutDir out/excel/raw      (from an open PowerShell session)
  python tools/make_excel_set.py normalize    # out/excel/raw -> excel/*.xlsx and excel/manifest.json
  python tools/make_excel_set.py checklist    # out/excel/check-list.txt, plus one benign calibration file
  ./tools/excel_probe.ps1 -Mode check -ListFile out/excel/check-list.txt `
      -OutJson out/excel/check.json -CopyDir out/excel/refresh
  python tools/make_excel_set.py report       # results/excel/excel-run.json and EXCEL-RUN.md

The committed excel/ files cannot be rebuilt without Excel, so their bytes are the source of truth.
CI benches them like the other sets.
"""
import hashlib
import io
import json
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from _repack import content_sha256, repack  # noqa: E402
from leakbench.verify import load_values, verify  # noqa: E402
from leakbench.xlsxpkg import validate_package  # noqa: E402

SET_DIR = os.path.join(ROOT, "excel")
RAW = os.path.join(ROOT, "out", "excel", "raw")
OUT = os.path.join(ROOT, "out", "excel")
RESULTS = os.path.join(ROOT, "results", "excel")
PRESERVE = [{"id": "P1", "value": "Routine check"}, {"id": "P2", "value": "Follow-up call"}]

# Written before Excel built the files and before the verifier first ran on them.
CASES = [
    {"id": "E01_pivot_cache_marker", "category": "leak",
     "description": "Working PivotTable written by Excel. The marker was typed in the source data, the pivot was built, "
                    "then the source cell was overwritten without refreshing, so the marker survives only in the saved "
                    "pivot cache (Note field, not in the pivot layout).",
     "expected": {"verdict": "LEAK", "findings": [
         {"value_id": "E-TXT", "kind": "pivot-cache-record",
          "part": "xl/pivotCache/pivotCacheRecords1.xml", "where": "record1/field2"}]}},
    {"id": "EC01_pivot_clean", "category": "control",
     "description": "The same PivotTable workbook written by Excel with the same final cell values; the marker was never typed.",
     "expected": {"verdict": "CLEAN", "findings": []}},
]

# Personal metadata Excel may write. Each edit is recorded by field name; the rest is Excel's bytes.
EDITS = [
    ("xl/workbook.xml", "x15ac:absPath (folder the file was saved in)",
     re.compile(rb"<mc:AlternateContent\b(?:(?!</mc:AlternateContent>).)*?x15ac:absPath"
                rb"(?:(?!</mc:AlternateContent>).)*</mc:AlternateContent>", re.S), b""),
    ("docProps/core.xml", "dc:creator", re.compile(rb"(<dc:creator>)[^<]+(</dc:creator>)"), rb"\1\2"),
    ("docProps/core.xml", "cp:lastModifiedBy", re.compile(rb"(<cp:lastModifiedBy>)[^<]+(</cp:lastModifiedBy>)"), rb"\1\2"),
    ("docProps/app.xml", "Company", re.compile(rb"(<Company>)[^<]+(</Company>)"), rb"\1\2"),
    ("docProps/app.xml", "Manager", re.compile(rb"(<Manager>)[^<]+(</Manager>)"), rb"\1\2"),
    (r"xl/pivotCache/pivotCacheDefinition\d+\.xml", "pivotCacheDefinition@refreshedBy",
     re.compile(rb'refreshedBy="[^"]*"'), b'refreshedBy="LeakBench fixture"'),
]


def _local_identity():
    home = os.path.expanduser("~")
    return [s for s in (os.environ.get("USERNAME"), os.environ.get("COMPUTERNAME"), home, os.path.basename(home))
            if s and len(s) >= 3]


def _contains_identity(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        text = b"".join(z.read(n) for n in z.namelist()).decode("utf-8", "replace").casefold()
    return any(s.casefold() in text for s in _local_identity())


def normalize(raw_name, data):
    changed = []
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            body = src.read(info)
            for part, field, rx, repl in EDITS:
                if re.fullmatch(part, info.filename):
                    new = rx.sub(repl, body)
                    if new != body and field not in changed:
                        changed.append(field)
                    body = new
            dst.writestr(info, body)
    return repack(out.getvalue()), changed


def cmd_normalize():
    with open(os.path.join(RAW, "build.json"), encoding="utf-8-sig") as f:
        build = json.load(f)
    os.makedirs(SET_DIR, exist_ok=True)
    fixtures, all_changed = [], {}
    for case in CASES:
        name = case["id"] + ".xlsx"
        with open(os.path.join(RAW, name), "rb") as f:
            data, changed = normalize(name, f.read())
        if _contains_identity(data):
            sys.exit(f"{name}: local user or computer name still present after normalization; not written")
        with open(os.path.join(SET_DIR, name), "wb") as f:
            f.write(data)
        all_changed[case["id"]] = changed
        fixtures.append(dict(case, file=name, valid_xlsx=True, zip_stored=False, preserve=PRESERVE,
                             sha256=hashlib.sha256(data).hexdigest(), content_sha256=content_sha256(data)))
        print(f"{name}: normalized fields: {', '.join(changed) or 'none'}")
    manifest = {
        "schema": "xlsx-leakbench-manifest/1", "set": "excel", "generator": "tools/excel_probe.ps1 + tools/make_excel_set.py",
        "writer": {"name": "Microsoft Excel", "version": build["excel_version"], "build": build["excel_build"],
                   "file_version": build["excel_file_version"]},
        "values_file": "values.json",
        "normalization": "Excel wrote every byte except: personal metadata listed per fixture under "
                         "'normalized_fields' (cleared or replaced), ZIP member timestamps and docProps/core.xml "
                         "dcterms:modified (tools/_repack.py). The normalized files were reopened in Excel "
                         "(results/excel/).",
        "expectations": "Expected findings were written before Excel built the files and before the verifier first ran. "
                        "That run (results/excel-first-run/) expected E01's marker as a shared item of the pivot cache "
                        "definition (field2/item1). Excel 16.0 build 20625 instead stores the strings of a field that is "
                        "not in the pivot layout inline in pivotCacheRecords1.xml, which the raw bytes confirm is the "
                        "only copy. The expectation was corrected to record1/field2; the verifier was not changed.",
        "validation": "Opened in desktop Excel read-only, with macros disabled; see results/excel/EXCEL-RUN.md.",
        "fixtures": [dict(fx, normalized_fields=all_changed[fx["id"]]) for fx in fixtures],
    }
    with open(os.path.join(SET_DIR, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
        f.write("\n")


def _excel_safe(manifest_dir):
    """Valid fixtures that contain only XML and image parts (no opaque binaries) are offered to Excel."""
    with open(os.path.join(manifest_dir, "manifest.json"), encoding="utf-8") as f:
        m = json.load(f)
    out = []
    for fx in m["fixtures"]:
        if not fx["valid_xlsx"]:
            continue
        path = os.path.join(manifest_dir, fx["file"])
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
        opaque = [n for n in names if not n.endswith((".xml", ".rels", ".vml", ".png"))]
        if not opaque:
            out.append(os.path.relpath(path, ROOT).replace("\\", "/"))
    return out


def calibration_file():
    """A benign defect Excel must notice (shared-string index out of range), to show the repair check is not vacuous."""
    with zipfile.ZipFile(os.path.join(ROOT, "fixtures", "C01_clean_basic.xlsx")) as z:
        parts = {i: z.read(i) for i in z.infolist()}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for info, body in parts.items():
            if info.filename == "xl/worksheets/sheet1.xml":
                body = re.sub(rb'(t="s"><v>)\d+(</v>)', rb"\g<1>999\g<2>", body, count=1)
            dst.writestr(info, body)
    path = os.path.join(OUT, "calibration", "X01_bad_shared_string_index.xlsx")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(out.getvalue())
    assert any("index" in p or "range" in p for p in validate_package(path)), "calibration defect not detected by validator"
    return os.path.relpath(path, ROOT).replace("\\", "/")


def cmd_checklist():
    files = _excel_safe(SET_DIR) + _excel_safe(os.path.join(ROOT, "fixtures")) + _excel_safe(os.path.join(ROOT, "heldout"))
    files.append(calibration_file())   # last, so a stuck repair dialog cannot stop the real checks
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "check-list.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(files) + "\n")
    print(f"{len(files)} files listed (calibration last)")


# Document Inspector module names as a zh-TW Excel reports them, with the English UI names
GLOSS = {"自訂 XML 資料(&X)": "Custom XML Data", "頁首及頁尾(&H)": "Headers and Footers",
         "隱藏的列與欄(&A)": "Hidden Rows and Columns", "隱藏的工作表(&W)": "Hidden Worksheets",
         "隱藏的內容(&V)": "Invisible Content"}


def _findings(path, values):
    r = verify(path, values)
    with zipfile.ZipFile(path) as z:  # ground truth for these ASCII markers: exact bytes in any decompressed part
        raw = sorted(n for n in z.namelist() if any(v.encode() in z.read(n) for _, v in values))
    return {"verdict": r["verdict"], "findings": [{k: x[k] for k in ("value_id", "kind", "part", "where")} for x in r["findings"]],
            "not_inspected": [x["part"] for x in r["coverage"]["not_inspected"]], "parts_with_marker_bytes": raw}


def cmd_report():
    with open(os.path.join(OUT, "check.json"), encoding="utf-8-sig") as f:
        run = json.load(f)
    values = load_values(os.path.join(SET_DIR, "values.json"))
    group = lambda p: p.split("/")[0] if not p.startswith("out/") else "calibration"  # noqa: E731
    rows = [dict({k: v for k, v in r.items() if k != "path"}, set=group(r["path"])) for r in run.pop("files")]
    refresh = []
    rdir = os.path.join(OUT, "refresh")
    for name in sorted(os.listdir(rdir)) if os.path.isdir(rdir) else []:
        refresh.append(dict(_findings(os.path.join(rdir, name), values), copy=name))
    real = [r for r in rows if r["set"] != "calibration"]
    result = {
        "tool": "xlsx-leakbench excel run",
        "excel": run,
        "summary": {"files_offered": len(real), "opened": sum(r["opened"] for r in real),
                    "caption_says_repaired": sum(bool(r.get("caption_says_repaired")) for r in real),
                    "errors": sum("error" in r for r in real),
                    "personal_strings_found": sum(bool(r.get("personal_strings_found")) for r in rows if r["set"] == "excel")},
        "files": rows,
        "after_refresh_copies": refresh,
        "notes": [
            "Files were opened read-only in a new Excel instance with macros force-disabled and closed without saving.",
            "Fixtures with opaque binary parts (L21, M10) and every valid_xlsx=false fixture were not offered to Excel.",
            "The calibration file is a benign copy of C01 with one shared-string index out of range.",
            "after_refresh_copies were saved by Excel with SaveCopyAs after an in-memory refresh; they stay in out/ "
            "and are not committed (Excel added printer-settings parts to them).",
            "Workbook.DocumentInspectors exposed 5 modules in this Excel build; the PivotTable/cached-data module of "
            "the Document Inspector dialog was not among them, so it was not run.",
        ],
    }
    os.makedirs(RESULTS, exist_ok=True)
    with open(os.path.join(RESULTS, "excel-run.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with open(os.path.join(RESULTS, "EXCEL-RUN.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(markdown(result))
    s = result["summary"]
    print(f"opened {s['opened']}/{s['files_offered']}, repaired {s['caption_says_repaired']}, errors {s['errors']}")


def markdown(r):
    x, s = r["excel"], r["summary"]
    lines = [
        "# Desktop Excel run", "",
        f"Microsoft Excel {x['excel_version']} build {x['excel_build']} (EXCEL.EXE {x['excel_file_version']}), "
        f"{x['operating_system']}. A new, invisible instance: `AutomationSecurity={x['automation_security']}` "
        f"(macros force-disabled), alerts and events off. {x['preexisting_excel_processes']} Excel processes were "
        "already running and were not touched.", "",
        f"**Normal open, read-only:** {s['opened']}/{s['files_offered']} files opened; "
        f"{s['caption_says_repaired']} showed `[Repaired]`; {s['errors']} raised an error.", "",
        "| Set | File | Opened | Repaired | Error | Pivots | ms |", "|---|---|---|---|---|---|---|",
    ]
    for f in r["files"]:
        lines.append(f"| {f['set']} | {f['file']} | {f['opened']} | {f.get('caption_says_repaired', '')} | "
                     f"{f.get('error', '')} | {f.get('pivot_tables', '')} | {f['ms']} |")
    lines += ["", "## PivotTable workbooks", ""]
    for f in r["files"]:
        if "total_before_refresh" not in f:
            continue
        lines += [f"### {f['file']}", "",
                  f"- Total Units before / after refresh: {f['total_before_refresh']} / {f['total_after_refresh']}",
                  f"- Marker among the Note field's items: before refresh {f['marker_in_pivot_items_before_refresh']}, "
                  f"after refresh {f['marker_in_pivot_items_after_refresh']}, after refresh with "
                  f"MissingItemsLimit=None {f['marker_in_pivot_items_after_refresh_missing_none']}",
                  "- Document Inspector (Inspect only; status 0 = nothing found, 1 = issue found, 2 = error; "
                  "a structural warning, not value detection):", ""]
        lines += [f"  - {GLOSS.get(d['name'], d['name'])}: status {d['status']}" + (f": {' '.join(d['results'].split())}" if d["status"] else "")
                  for d in f.get("document_inspector", [])]
        lines.append("")
    lines += ["## Copies saved by Excel after refresh, checked by the LeakBench verifier", "",
              "| Copy | Verdict | Findings | Not inspected | Parts with marker bytes |", "|---|---|---|---|---|"]
    for c in r["after_refresh_copies"]:
        lines.append(f"| {c['copy']} | {c['verdict']} | " +
                     ("; ".join(f"{d['kind']} {d['part']} {d['where']}" for d in c["findings"]) or "none") +
                     f" | {', '.join(c['not_inspected']) or 'none'} | {', '.join(c['parts_with_marker_bytes']) or 'none'} |")
    lines += ["", "## Notes", ""] + [f"- {n}" for n in r["notes"]] + [""]
    return "\n".join(lines)


if __name__ == "__main__":
    cmds = {"normalize": cmd_normalize, "checklist": cmd_checklist, "report": cmd_report}
    if len(sys.argv) != 2 or sys.argv[1] not in cmds:
        sys.exit(f"usage: python tools/make_excel_set.py {{{','.join(cmds)}}}")
    cmds[sys.argv[1]]()
