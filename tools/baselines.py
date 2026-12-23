"""Reference baseline sanitizers for exercising `python -m leakbench evaluate`.

These are NOT third-party tools and NOT recommended sanitizers. They exist so the
evaluation workflow has real, reproducible outputs to score. All modes replace a
known value with the token SCRUBBED; the two openpyxl modes use the same matching
and differ only in where they look:

  identity       stdlib: copy each valid input unchanged (scorer sanity check)
  visible-cells  openpyxl: cell values on visible sheets, outside hidden rows/columns
  known-values   openpyxl: every cell value (incl. hidden sheets/rows/columns and formula text),
                 comments, defined names, sheet titles, core document properties,
                 data-validation prompts/errors, headers/footers and number formats

Matching (deliberately simple): case-insensitive substring of the raw value in text;
for 8+ digit values, numbers equal to the digits; for YYYY-MM-DD values, equal dates.
Nothing else: no Unicode normalization, no separators, no pivot caches, no tables,
no XML-level work. openpyxl itself drops some parts on save (cached formula results,
unreferenced shared strings, embedded objects); that is part of what is measured.

Only inputs marked valid_xlsx in the manifest are offered; others get no output.

    python tools/baselines.py known-values --fixtures fixtures --out out/baselines/known-values
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import platform
import re
import shutil
import sys
import warnings

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _repack import repack  # noqa: E402

TOKEN = "SCRUBBED"
MODES = ("identity", "visible-cells", "known-values")
PROPS = ("title", "subject", "creator", "keywords", "description", "lastModifiedBy", "category",
         "contentStatus", "identifier", "language", "version")
HF = ("oddHeader", "oddFooter", "evenHeader", "evenFooter", "firstHeader", "firstFooter")


class Matcher:
    def __init__(self, values):
        self.text = [re.compile(re.escape(v), re.I) for v in values]
        self.numbers = set()
        self.dates = set()
        for v in values:
            digits = re.sub(r"\D", "", v)
            if len(digits) >= 8 and re.fullmatch(r"[\d\s\-./()]+", v):
                self.numbers.add(int(digits))
            m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", v)
            if m:
                self.dates.add(datetime.date(*map(int, m.groups())))

    def text_(self, s):
        for rx in self.text:
            s = rx.sub(TOKEN, s)
        return s

    def value(self, x):
        """Return (new_value, changed)."""
        if isinstance(x, str):
            new = self.text_(x)
            return new, new != x
        if isinstance(x, bool):
            return x, False
        if isinstance(x, (int, float)) and x == int(x) and int(x) in self.numbers:
            return TOKEN, True
        if isinstance(x, datetime.datetime) and x.date() in self.dates or \
                type(x) is datetime.date and x in self.dates:
            return TOKEN, True
        return x, False


def _hidden_cols(ws):
    out = set()
    for dim in ws.column_dimensions.values():
        if dim.hidden and dim.min and dim.max:
            out.update(range(dim.min, dim.max + 1))
    return out


def _scrub_cells(ws, m, visible_only):
    hidden_cols = _hidden_cols(ws) if visible_only else set()
    n = 0
    for row in ws.iter_rows():
        for c in row:
            if c.value is None or type(c).__name__ == "MergedCell":
                continue
            if visible_only and (ws.row_dimensions[c.row].hidden or c.column in hidden_cols):
                continue
            new, changed = m.value(c.value)
            if changed:
                c.value, n = new, n + 1
    return n


def _scrub_broad(wb, m):
    from openpyxl.comments import Comment
    n = 0
    for ws in wb.worksheets:
        n += _scrub_cells(ws, m, visible_only=False)
        for row in ws.iter_rows():
            for c in row:
                if c.comment is not None:
                    new = m.text_(c.comment.text)
                    if new != c.comment.text:
                        c.comment, n = Comment(new, c.comment.author), n + 1
                if isinstance(c.number_format, str):
                    new = m.text_(c.number_format)
                    if new != c.number_format:
                        c.number_format, n = new, n + 1
        for dv in ws.data_validations.dataValidation:
            for attr in ("prompt", "promptTitle", "error", "errorTitle"):
                old = getattr(dv, attr)
                if old and m.text_(old) != old:
                    setattr(dv, attr, m.text_(old))
                    n += 1
        for hf in HF:
            part = getattr(ws, hf)
            for side in ("left", "center", "right"):
                sec = getattr(part, side)
                if sec.text and m.text_(sec.text) != sec.text:
                    sec.text, n = m.text_(sec.text), n + 1
        for dn in list(ws.defined_names.values()):
            if dn.attr_text and m.text_(dn.attr_text) != dn.attr_text:
                dn.attr_text, n = m.text_(dn.attr_text), n + 1
    for dn in wb.defined_names.values():
        if dn.attr_text and m.text_(dn.attr_text) != dn.attr_text:
            dn.attr_text, n = m.text_(dn.attr_text), n + 1
    titles = set()
    for i, ws in enumerate(wb.worksheets, 1):
        new = m.text_(ws.title)
        if new != ws.title:
            new = new if new not in wb.sheetnames and new not in titles else f"{TOKEN}{i}"
            ws.title, n = new[:31], n + 1
        titles.add(ws.title)
    for k in PROPS:
        old = getattr(wb.properties, k, None)
        if isinstance(old, str) and m.text_(old) != old:
            setattr(wb.properties, k, m.text_(old))
            n += 1
    return n


def run_openpyxl(mode, src, m):
    from openpyxl import load_workbook
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        wb = load_workbook(src, keep_links=False)
        if mode == "visible-cells":
            changed = sum(_scrub_cells(ws, m, True) for ws in wb.worksheets if ws.sheet_state == "visible")
        else:
            changed = _scrub_broad(wb, m)
        buf = io.BytesIO()
        wb.save(buf)
    return repack(buf.getvalue()), changed, sorted({x.category.__name__ for x in w})


def _sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Reference baseline sanitizers (not third-party tools).")
    ap.add_argument("mode", choices=MODES)
    ap.add_argument("--fixtures", default="fixtures")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if os.path.realpath(a.out).startswith(os.path.realpath(a.fixtures)):
        ap.error("--out must not be inside --fixtures")
    if os.path.exists(a.out) and os.listdir(a.out):
        ap.error("--out must be a new or empty directory")
    with open(os.path.join(a.fixtures, "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    vpath = os.path.join(a.fixtures, manifest["values_file"])
    with open(vpath, encoding="utf-8") as f:
        m = Matcher([v["value"] for v in json.load(f)["values"]])
    openpyxl_version = None
    if mode_needs_openpyxl := a.mode != "identity":
        import openpyxl
        openpyxl_version = openpyxl.__version__
    os.makedirs(a.out, exist_ok=True)
    prov = {"baseline": a.mode, "kind": "reference baseline written for XLSX-LeakBench (not a third-party tool)",
            "script": "tools/baselines.py", "script_sha256": _sha256(os.path.abspath(__file__)),
            "openpyxl": openpyxl_version, "python": platform.python_version(),
            "fixture_set": manifest.get("set", "main"), "values_sha256": _sha256(vpath),
            "written": [], "not_offered": [], "failed": {}, "warnings": {}, "edits": {}}
    for fx in manifest["fixtures"]:
        src, dst = os.path.join(a.fixtures, fx["file"]), os.path.join(a.out, fx["file"])
        if not fx["valid_xlsx"]:
            prov["not_offered"].append(fx["id"])
            continue
        if not mode_needs_openpyxl:
            shutil.copyfile(src, dst)
            prov["written"].append(fx["id"])
            continue
        try:
            data, edits, warns = run_openpyxl(a.mode, src, m)
        except Exception as e:  # record the class only; a baseline that fails simply produces no output
            prov["failed"][fx["id"]] = type(e).__name__
            continue
        with open(dst, "wb") as f:
            f.write(data)
        prov["written"].append(fx["id"])
        prov["edits"][fx["id"]] = edits
        if warns:
            prov["warnings"][fx["id"]] = warns
    with open(os.path.join(a.out, "provenance.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(prov, f, indent=2)
        f.write("\n")
    print(f"{a.mode}: wrote {len(prov['written'])}, not offered {len(prov['not_offered'])}, failed {len(prov['failed'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
