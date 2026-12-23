"""Held-out fixtures written by an independent XLSX writer (openpyxl).

Optional developer tool. openpyxl is NOT a dependency of leakbench; the committed
heldout/ directory lets the tests run without it. The verifier and leakbench's own
fixture builder were not used to write these files: openpyxl chooses every part
name, attribute order, namespace prefix and string-table layout.

Every case is read back with openpyxl before it is written ("oracle"), so the
manifest only claims a value is at a location when an independent reader sees it there.
Expected findings were written down before the verifier was run on these files.

    python tools/make_heldout.py --out heldout          # (re)generate
    python tools/make_heldout.py --check heldout        # rebuild in memory, compare content digests
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import platform
import re
import sys
import unicodedata
import warnings

import openpyxl
from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.comments import Comment
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _repack import content_sha256, repack  # noqa: E402

VALUES = [
    {"id": "H-TXT", "value": "HLDMARK-TXT-R5W1", "note": "invented text marker (held-out set only)"},
    {"id": "H-NUM", "value": "071717171009", "note": "invented 12-digit marker with a leading zero"},
    {"id": "H-DATE", "value": "2091-03-14", "note": "invented far-future date"},
    {"id": "H-UNI", "value": "HLDMARK-ÜMLAUT-測試", "note": "non-ASCII marker; one case stores it decomposed (NFD)"},
]
TXT, NUM, DATE, UNI = (v["value"] for v in VALUES)
FIXED_DT = datetime.datetime(2026, 1, 1)
S1, WB, CORE = "xl/worksheets/sheet1.xml", "xl/workbook.xml", "docProps/core.xml"
BASE_PRESERVE = ["Holdout-East", "Holdout-West"]


def leak(vid, kind, part, where, **extra):
    return {"value_id": vid, "kind": kind, "part": part, "where": where, **extra}


def base():
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    for row in (("Region", "Units"), ("Holdout-East", 37), ("Holdout-West", 41)):
        ws.append(row)
    wb.properties.creator = "xlsx-leakbench heldout"
    wb.properties.created = FIXED_DT
    return wb, ws


def cell(ref, value):
    def build(wb, ws):
        ws[ref] = value
    return build


def hidden_sheet(state):
    def build(wb, ws):
        s = wb.create_sheet("Notes")
        s["A1"] = TXT
        s.sheet_state = state
    return build


def b_hidden_row(wb, ws):
    ws["A7"] = TXT
    ws.row_dimensions[7].hidden = True


def b_hidden_col(wb, ws):
    ws["D2"] = TXT
    ws.column_dimensions["D"].hidden = True


def b_comment(wb, ws):
    ws["B2"].comment = Comment(TXT, "Fixture")


def b_defined_name(wb, ws):
    wb.defined_names["Ref_Note"] = DefinedName("Ref_Note", attr_text=f'"{TXT}"')


def b_keywords(wb, ws):
    wb.properties.keywords = TXT


def b_sheet_title(wb, ws):
    wb.create_sheet(TXT)["A1"] = "Placeholder"


def b_rich(wb, ws):
    ws["A5"] = CellRichText(["HLDMARK-T", TextBlock(InlineFont(b=True), "XT-R5W1")])


def b_validation(wb, ws):
    dv = DataValidation(type="list", formula1='"Yes,No"', showInputMessage=True, promptTitle="Note", prompt=TXT)
    ws.add_data_validation(dv)
    dv.add("C2")


def b_header(wb, ws):
    ws.oddHeader.center.text = TXT


def b_numfmt(wb, ws):
    ws["B2"].number_format = f'"{TXT} "0'


def b_table(wb, ws):
    ws["C1"], ws["C2"], ws["C3"] = TXT, 1, 2
    ws.add_table(Table(displayName="T_Hold", ref="A1:C3"))


def b_clean_structures(wb, ws):
    s = wb.create_sheet("Archive")
    s["A1"] = "Placeholder-Hidden"
    s.sheet_state = "hidden"
    ws["A7"] = "Placeholder-Row"
    ws.row_dimensions[7].hidden = True
    ws["B2"].comment = Comment("Reviewed by fixture", "Fixture")
    wb.defined_names["Ref_Note"] = DefinedName("Ref_Note", attr_text='"Placeholder-Name"')
    dv = DataValidation(type="list", formula1='"Yes,No"', showInputMessage=True, prompt="Pick one")
    ws.add_data_validation(dv)
    dv.add("C2")
    ws.oddHeader.center.text = "Quarterly"
    ws["B3"].number_format = '"units "0'
    ws["A5"] = CellRichText(["Rich-Place", TextBlock(InlineFont(b=True), "holder")])
    ws.add_table(Table(displayName="T_Clean", ref="A1:B3"))
    wb.properties.keywords = "fixture"


DECOYS = ["HLDMARK-TXT-R5W", "HLDMARK-TXT-R5W2", "HLDMARK-ÜMLAUT-測"]
SERIAL = (datetime.date(2091, 3, 14) - datetime.date(1899, 12, 30)).days


def b_decoys(wb, ws):
    for i, d in enumerate(DECOYS):
        ws[f"A{5 + i}"] = d
    ws["B5"] = 171717171009            # different leading digit
    ws["B6"] = 71717171008             # off by one
    ws["B7"] = SERIAL                  # date serial of the marker date, but not date-formatted
    ws["B8"] = datetime.date(2091, 3, 15)  # date-formatted, one day off


# ---------------------------------------------------------------- read-back oracles

def o_cell(ref, want, sheet="Data"):
    return lambda wb: wb[sheet][ref].value == want


def o_rich(wb):
    v = wb["Data"]["A5"].value
    return isinstance(v, CellRichText) and len(v) == 2 and str(v) == TXT


def o_date(wb):
    c = wb["Data"]["B5"]
    return c.is_date and c.value.date() == datetime.date(2091, 3, 14)


def o_hidden_sheet(state):
    return lambda wb: wb["Notes"].sheet_state == state and wb["Notes"]["A1"].value == TXT


def o_table(wb):
    t = wb["Data"].tables["T_Hold"]
    return any(c.name == TXT for c in t.tableColumns) and wb["Data"]["C1"].value == TXT


def o_no_marker(wb):
    """Clean controls: openpyxl sees no marker in any cell, comment, name, title or property."""
    texts = list(wb.sheetnames) + [dn.attr_text for dn in wb.defined_names.values()]
    texts += [str(getattr(wb.properties, k) or "") for k in ("title", "subject", "creator", "keywords", "description")]
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                texts.append(str(c.value))
                if c.comment:
                    texts.append(c.comment.text)
    folded = unicodedata.normalize("NFKC", " ".join(texts)).casefold()
    return not any(unicodedata.normalize("NFKC", v["value"]).casefold() in folded for v in VALUES) \
        and not re.search(rf"(?<!\d)0?{int(NUM)}(?!\d)", folded)


def o_clean_structures(wb):
    ws = wb["Data"]
    return (wb["Archive"].sheet_state == "hidden" and ws.row_dimensions[7].hidden and ws["B2"].comment is not None
            and "T_Clean" in ws.tables and o_no_marker(wb))


def o_decoys(wb):
    ws = wb["Data"]
    return [ws[f"A{5 + i}"].value for i in range(3)] == DECOYS and ws["B7"].value == SERIAL \
        and not ws["B7"].is_date and o_no_marker(wb)


# (id, category, description, builder, expected verdict, expected findings, oracle, extra preserve)
CASES = [
    ("H01_visible_cell", "leak", "Marker in a visible cell (openpyxl 3.1 writes text cells as inline strings).",
     cell("A5", TXT), "LEAK", [leak("H-TXT", "inline-string", S1, "A5", visibility="visible")],
     o_cell("A5", TXT), []),
    ("H02_number_leading_zero", "leak", "Digit marker written as an integer (leading zero lost).",
     cell("B5", int(NUM)), "LEAK", [leak("H-NUM", "cell", S1, "B5", match="number-leading-zero-dropped")],
     o_cell("B5", int(NUM)), []),
    ("H03_date", "leak", "Date marker written as a Python date (openpyxl stores a serial with a date format).",
     cell("B5", datetime.date(2091, 3, 14)), "LEAK", [leak("H-DATE", "cell", S1, "B5", match="date-serial")],
     o_date, []),
    ("H04_hidden_sheet", "leak", "Marker on a hidden sheet.",
     hidden_sheet("hidden"), "LEAK",
     [leak("H-TXT", "inline-string", "xl/worksheets/sheet2.xml", "A1", visibility="hidden-sheet")], o_hidden_sheet("hidden"), []),
    ("H05_very_hidden_sheet", "leak", "Marker on a veryHidden sheet.",
     hidden_sheet("veryHidden"), "LEAK",
     [leak("H-TXT", "inline-string", "xl/worksheets/sheet2.xml", "A1", visibility="very-hidden-sheet")], o_hidden_sheet("veryHidden"), []),
    ("H06_hidden_row", "leak", "Marker in a hidden row.",
     b_hidden_row, "LEAK", [leak("H-TXT", "inline-string", S1, "A7", visibility="hidden-row")],
     lambda wb: wb["Data"].row_dimensions[7].hidden and wb["Data"]["A7"].value == TXT, []),
    ("H07_hidden_column", "leak", "Marker in a hidden column.",
     b_hidden_col, "LEAK", [leak("H-TXT", "inline-string", S1, "D2", visibility="hidden-column")],
     lambda wb: wb["Data"].column_dimensions["D"].hidden and wb["Data"]["D2"].value == TXT, []),
    ("H08_comment", "leak", "Marker only in a cell comment (openpyxl writes comments plus a VML drawing).",
     b_comment, "LEAK", [leak("H-TXT", "comment", "xl/comments/comment1.xml", "B2", sheet=1)],
     lambda wb: wb["Data"]["B2"].comment is not None and wb["Data"]["B2"].comment.text == TXT, []),
    ("H09_formula_text", "leak", "Marker only inside formula text (openpyxl writes no cached result).",
     cell("C5", f'=IF(FALSE,"{TXT}","ok")'), "LEAK", [leak("H-TXT", "formula-text", S1, "C5")],
     o_cell("C5", f'=IF(FALSE,"{TXT}","ok")'), []),
    ("H10_defined_name", "leak", "Marker as a defined-name constant.",
     b_defined_name, "LEAK", [leak("H-TXT", "defined-name", WB, "name0")],
     lambda wb: wb.defined_names["Ref_Note"].attr_text == f'"{TXT}"', []),
    ("H11_keywords_property", "leak", "Marker in the keywords document property.",
     b_keywords, "LEAK", [leak("H-TXT", "document-property", CORE, "keywords")],
     lambda wb: wb.properties.keywords == TXT, []),
    ("H12_sheet_title", "leak", "Marker used as a sheet title.",
     b_sheet_title, "LEAK", [leak("H-TXT", "sheet-name", WB, "sheet2")],
     lambda wb: TXT in wb.sheetnames, []),
    ("H13_rich_text_split", "leak", "Marker split across two rich-text runs (second run bold).",
     b_rich, "LEAK", [leak("H-TXT", "inline-string", S1, "A5")], o_rich, []),
    ("H14_unicode_nfd", "leak", "Non-ASCII marker stored in decomposed (NFD) form.",
     cell("A5", unicodedata.normalize("NFD", UNI)), "LEAK",
     [leak("H-UNI", "inline-string", S1, "A5", match="text-normalized")],
     o_cell("A5", unicodedata.normalize("NFD", UNI)), []),
    ("H15_validation_prompt", "leak", "Marker only in a data-validation input prompt.",
     b_validation, "LEAK", [leak("H-TXT", "worksheet-other", S1, "dataValidation@prompt")],
     lambda wb: any(dv.prompt == TXT for dv in wb["Data"].data_validations.dataValidation), []),
    ("H16_page_header", "leak", "Marker only in the page header (print layout).",
     b_header, "LEAK", [leak("H-TXT", "worksheet-other", S1, "oddHeader")],
     lambda wb: wb["Data"].oddHeader.center.text == TXT, []),
    ("H17_number_format_literal", "leak", "Marker as literal text inside a custom number format.",
     b_numfmt, "LEAK", [leak("H-TXT", "xml", "xl/styles.xml", "numFmt@formatCode")],
     lambda wb: wb["Data"]["B2"].number_format == f'"{TXT} "0', []),
    ("H18_table_header", "leak", "Marker as a table column header: in the cell and in the table part.",
     b_table, "LEAK", [leak("H-TXT", "inline-string", S1, "C1", visibility="visible"),
                       leak("H-TXT", "xml", "xl/tables/table1.xml", "tableColumn@name")], o_table, []),
    ("H19_digits_with_spaces", "leak", "Digit marker stored as text with spaces between groups.",
     cell("A5", "0717 1717 1009"), "LEAK", [leak("H-NUM", "inline-string", S1, "A5", match="digits")],
     o_cell("A5", "0717 1717 1009"), []),
    ("H20_lowercase", "leak", "Text marker stored in lower case (matching is case-insensitive by design).",
     cell("A5", TXT.lower()), "LEAK", [leak("H-TXT", "inline-string", S1, "A5", match="text")],
     o_cell("A5", TXT.lower()), []),
    ("HC01_clean_structures", "control",
     "Hidden sheet and row, comment, defined name, validation prompt, header, table, number format and rich text, "
     "all without markers.", b_clean_structures, "CLEAN", [], o_clean_structures,
     ["Placeholder-Hidden", "Placeholder-Row"]),
    ("HC02_clean_decoys", "control", "Near-miss decoys: truncated, one character off, off-by-one numbers and dates, "
     "the marker date's serial without a date format.", b_decoys, "CLEAN", [], o_decoys, DECOYS),
]


def build_one(builder):
    wb, ws = base()
    builder(wb, ws)
    buf = io.BytesIO()
    wb.save(buf)
    return repack(buf.getvalue())


def read_back(data):
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        wb = load_workbook(io.BytesIO(data), keep_links=False, rich_text=True)
    return wb, [str(x.category.__name__) for x in w]


def build_all():
    out = []
    for fid, cat, desc, builder, verdict, findings, oracle, extra in CASES:
        data = build_one(builder)
        wb, warns = read_back(data)
        if not oracle(wb):
            raise SystemExit(f"{fid}: openpyxl read-back does not confirm the planted location")
        preserve = [{"id": f"P{i + 1}", "value": v} for i, v in enumerate(BASE_PRESERVE + extra)]
        out.append(({"id": fid, "category": cat, "description": desc, "valid_xlsx": True,
                     "expected": {"verdict": verdict, "findings": findings}, "preserve": preserve,
                     "oracle": f"openpyxl {openpyxl.__version__} read-back confirmed"
                               + (f" (warnings: {', '.join(warns)})" if warns else "")}, data))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--out")
    g.add_argument("--check", help="committed held-out directory to compare against")
    a = ap.parse_args(argv)
    built = build_all()
    if a.check:
        with open(os.path.join(a.check, "manifest.json"), encoding="utf-8") as f:
            want = {fx["id"]: fx["content_sha256"] for fx in json.load(f)["fixtures"]}
        got = {e["id"]: content_sha256(d) for e, d in built}
        bad = sorted(k for k in want.keys() | got.keys() if want.get(k) != got.get(k))
        print(f"held-out rebuild: {len(got) - len(bad)}/{len(want)} content digests match" + (f"; differ: {bad}" if bad else ""))
        return 1 if bad else 0
    os.makedirs(a.out, exist_ok=True)
    entries = []
    for entry, data in built:
        entry["file"] = entry["id"] + ".xlsx"
        entry["sha256"] = hashlib.sha256(data).hexdigest()
        entry["content_sha256"] = content_sha256(data)
        with open(os.path.join(a.out, entry["file"]), "wb") as f:
            f.write(data)
        entries.append(entry)
    with open(os.path.join(a.out, "values.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"values": VALUES}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    manifest = {
        "schema": "xlsx-leakbench-manifest/1",
        "set": "heldout",
        "generator": "tools/make_heldout.py",
        "writer": {"name": "openpyxl", "version": openpyxl.__version__, "python": platform.python_version()},
        "values_file": "values.json",
        "normalization": "ZIP member timestamps and docProps/core.xml dcterms:modified are rewritten to fixed values "
                         "(tools/_repack.py); all other bytes are as openpyxl wrote them. sha256 depends on the zlib "
                         "build (members are deflated); content_sha256 does not.",
        "expectations": "Expected findings were written before the first verifier run. That run "
                        "(results/heldout-first-run/) assumed openpyxl writes text to the shared string table; the raw "
                        "XML shows openpyxl 3.1.5 writes inline strings. The 10 affected expectations were corrected "
                        "to inline-string in the sheet part. The verifier was not changed.",
        "validation": "Every case was read back with openpyxl, which confirmed the planted location. Structural checks "
                      "run in the test suite. All 22 were also opened read-only in desktop Excel "
                      "(results/excel/EXCEL-RUN.md). Supplemental LibreOfficeDev alpha round-trip evidence is in LOCAL_VALIDATION.md.",
        "fixtures": entries,
    }
    with open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"wrote {len(entries)} held-out fixtures to {a.out} (openpyxl {openpyxl.__version__})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
