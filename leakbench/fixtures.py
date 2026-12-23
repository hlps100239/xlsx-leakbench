"""Deterministic synthetic fixture catalog with ground truth (manifest.json).

Every planted value is an invented marker (see VALUES); no real identifiers.
"""
import datetime
import hashlib
import json
import os
import struct
import zipfile
import zlib

from . import __version__
from . import xlsxpkg as X
from .verify import Value

VALUES = [
    {"id": "V-TXT", "value": "LKBMARK-TXT-7Q4Z", "note": "plain text marker"},
    {"id": "V-NUM", "value": "042424242001", "note": "12-digit marker with a leading zero (invented, not an ID format)"},
    {"id": "V-DATE", "value": "2087-06-05", "note": "far-future invented date"},
    {"id": "V-RICH", "value": "LKBMARK-RICH-K2P8", "note": "planted split across rich-text runs"},
    {"id": "V-ESC", "value": "LKB&MARK<ESC>9", "note": "needs XML escaping when stored"},
]
TXT, NUM, DATE, RICH, ESC = (v["value"] for v in VALUES)
DATE_SERIAL = (datetime.date(2087, 6, 5) - datetime.date(1899, 12, 30)).days
NUM_AS_NUMBER = str(int(NUM))  # leading zero lost, as when a spreadsheet stores it as a number

SST, S1, S2, WB = "xl/sharedStrings.xml", "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml", "xl/workbook.xml"
PCDEF, PCREC = "xl/pivotCache/pivotCacheDefinition1.xml", "xl/pivotCache/pivotCacheRecords1.xml"
BASE = [("A1", ("s", "Item")), ("B1", ("s", "Amount")), ("A2", ("s", "Widget-North")), ("B2", ("n", "120"))]


def sheet(name="Sheet1", cells=(), **kw):
    return {"name": name, "cells": list(cells), **kw}


def leak(value_id, kind, part, where, **extra):
    return {"value_id": value_id, "kind": kind, "part": part, "where": where, **extra}


def png_1x1():
    """1x1 grey PNG using a stored deflate block, so bytes never depend on the zlib version."""
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    idat = b"\x78\x01\x01\x02\x00\xfd\xff\x00\x00" + struct.pack(">I", zlib.adler32(b"\x00\x00"))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", idat) + chunk(b"IEND", b""))


def pivot_sheet(fields, records):
    labels = fields[0]["items"]
    cells = [("A3", ("s", "Row Labels"))] + [(f"A{4 + i}", ("s", s)) for i, s in enumerate(labels)]
    cells.append((f"A{4 + len(labels)}", ("s", "Grand Total")))
    spec = {"sheets": [sheet("Pivot", cells, pivot=True)],
            "pivot": {"source_sheet": "Data", "fields": fields, "records": records}}
    return spec


def ole_part(payload):
    return ("xl/embeddings/oleObject1.bin", payload, X.CT_OLE)


DEPTS = {"name": "Dept", "items": ["Dept-A", "Dept-B"]}

# (id, category, description, workbook spec or callable -> bytes, expected verdict, expected findings, valid_xlsx)
CATALOG = [
    ("C01_clean_basic", "control", "Plain workbook, no markers.",
     {"sheets": [sheet(cells=BASE)]}, "CLEAN", [], True),
    ("C02_clean_decoys", "control", "Near-miss decoys: truncated, embedded, off-by-one, wrong style.",
     {"sheets": [sheet(cells=BASE + [
         ("A3", ("s", "LKBMARK-TXT-7Q4")), ("A4", ("n", "142424242001")), ("A5", ("n", "42424242000")),
         ("A6", ("s", "0424242420011")), ("A7", ("date", str(DATE_SERIAL + 1))), ("A8", ("n", str(DATE_SERIAL))),
         ("A9", ("s", "LKBMARK-RICH-K2P")), ("A10", ("inline", "LKB&MARK<ESC>")), ("A11", ("s", "2087-06-06"))])]},
     "CLEAN", [], True),
    ("C03_clean_structures", "control",
     "Hidden sheet/row/column, comment, formula, defined name and pivot cache, all without markers.",
     {"sheets": [sheet(cells=BASE + [("A3", ("s", "Placeholder-Row")), ("C2", ("s", "Placeholder-Col")),
                                    ("A4", ("f", 'UPPER("ok")', "OK"))],
                       hidden_rows={3}, hidden_cols={3}, comments=[("A1", "Reviewed by fixture")]),
                 sheet("Archive", [("A1", ("s", "Placeholder-Hidden"))], state="hidden"),
                 *pivot_sheet([DEPTS, {"name": "Code", "numbers": True}], [[0, 100], [1, 200]])["sheets"]],
      "pivot": pivot_sheet([DEPTS, {"name": "Code", "numbers": True}], [[0, 100], [1, 200]])["pivot"],
      "defined_names": [("Ref_Note", '"Placeholder-Name"')], "core": {"title": "Clean structures"}},
     "CLEAN", [], True),
    ("C04_clean_image_gap", "control", "Clean workbook with an image part: clean within coverage, image listed as a gap.",
     {"sheets": [sheet(cells=BASE)], "extra_parts": [("xl/media/image1.png", png_1x1(), "image/png")]},
     "CLEAN", [], True),

    ("L01_shared_string", "leak", "Marker in a visible cell via the shared string table.",
     {"sheets": [sheet(cells=BASE + [("A3", ("s", TXT))])]}, "LEAK",
     [leak("V-TXT", "shared-string", SST, "sheet1!A3", visibility="visible")], True),
    ("L02_inline_string", "leak", "Marker as an inline string cell.",
     {"sheets": [sheet(cells=BASE + [("A3", ("inline", TXT))])]}, "LEAK",
     [leak("V-TXT", "inline-string", S1, "A3", visibility="visible")], True),
    ("L03_number_leading_zero", "leak", "Digit marker stored as a number (leading zero dropped).",
     {"sheets": [sheet(cells=BASE + [("B3", ("n", NUM_AS_NUMBER))])]}, "LEAK",
     [leak("V-NUM", "cell", S1, "B3", match="number-leading-zero-dropped")], True),
    ("L04_date_serial", "leak", "Date marker stored as a date-formatted serial number.",
     {"sheets": [sheet(cells=BASE + [("B3", ("date", str(DATE_SERIAL)))])]}, "LEAK",
     [leak("V-DATE", "cell", S1, "B3", match="date-serial")], True),
    ("L05_rich_text_split", "leak", "Marker split across two rich-text runs of one shared string.",
     {"sheets": [sheet(cells=BASE + [("A3", ("rich", ["LKBMARK-RI", "CH-K2P8"]))])]}, "LEAK",
     [leak("V-RICH", "shared-string", SST, "sheet1!A3")], True),
    ("L06_xml_escaped", "leak", "Marker containing & and < stored XML-escaped.",
     {"sheets": [sheet(cells=BASE + [("A3", ("s", ESC))])]}, "LEAK",
     [leak("V-ESC", "shared-string", SST, "sheet1!A3")], True),
    ("L07_fullwidth_digits", "leak", "Digit marker written with full-width digits.",
     {"sheets": [sheet(cells=BASE + [("A3", ("s", "０４２４２４２４２００１"))])]}, "LEAK",
     [leak("V-NUM", "shared-string", SST, "sheet1!A3", match="digits")], True),
    ("L08_hidden_sheet", "leak", "Marker on a hidden sheet.",
     {"sheets": [sheet(cells=BASE), sheet("Archive", [("A1", ("s", TXT))], state="hidden")]}, "LEAK",
     [leak("V-TXT", "shared-string", SST, "sheet2!A1", visibility="hidden-sheet")], True),
    ("L09_very_hidden_sheet", "leak", "Marker on a veryHidden sheet (cannot be unhidden from the Excel UI).",
     {"sheets": [sheet(cells=BASE), sheet("Archive", [("A1", ("s", TXT))], state="veryHidden")]}, "LEAK",
     [leak("V-TXT", "shared-string", SST, "sheet2!A1", visibility="very-hidden-sheet")], True),
    ("L10_hidden_row", "leak", "Marker in a hidden row.",
     {"sheets": [sheet(cells=BASE + [("A3", ("s", TXT))], hidden_rows={3})]}, "LEAK",
     [leak("V-TXT", "shared-string", SST, "sheet1!A3", visibility="hidden-row")], True),
    ("L11_hidden_column", "leak", "Marker in a hidden column.",
     {"sheets": [sheet(cells=BASE + [("C2", ("s", TXT))], hidden_cols={3})]}, "LEAK",
     [leak("V-TXT", "shared-string", SST, "sheet1!C2", visibility="hidden-column")], True),
    ("L12_comment", "leak", "Marker only in a legacy cell comment (note).",
     {"sheets": [sheet(cells=BASE, comments=[("B2", TXT)])]}, "LEAK",
     [leak("V-TXT", "comment", "xl/comments1.xml", "B2", sheet=1)], True),
    ("L13_formula_text", "leak", "Marker only inside a formula's text; the cached result is harmless.",
     {"sheets": [sheet(cells=BASE + [("A3", ("f", f'IF(FALSE,"{TXT}","ok")', "ok"))])]}, "LEAK",
     [leak("V-TXT", "formula-text", S1, "A3")], True),
    ("L14_formula_cache", "leak", "Marker only in a stale cached formula result (source cleared).",
     {"sheets": [sheet(cells=BASE + [("A3", ("f", "Sheet1!Z99", TXT))])]}, "LEAK",
     [leak("V-TXT", "formula-cache", S1, "A3")], True),
    ("L15_pivot_shared_item", "leak", "Marker survives as a pivot cache shared item after the source sheet was deleted.",
     pivot_sheet([DEPTS, {"name": "Holder", "items": [TXT, "Holder-B"]}], [[0, 0], [1, 1]]), "LEAK",
     [leak("V-TXT", "pivot-cache-shared-item", PCDEF, "field1/item0")], True),
    ("L16_pivot_record_number", "leak",
     "Digit marker survives as a numeric pivot cache record and in the field's maxValue statistic.",
     pivot_sheet([DEPTS, {"name": "Code", "numbers": True}], [[0, NUM_AS_NUMBER], [1, 1000]]), "LEAK",
     [leak("V-NUM", "pivot-cache-record", PCREC, "record0/field1"),
      leak("V-NUM", "pivot-cache-field-stats", PCDEF, "field1/maxValue")], True),
    ("L17_orphan_shared_string", "leak", "Marker left in the shared string table with no cell referencing it.",
     {"sheets": [sheet(cells=BASE)], "orphan_strings": [TXT]}, "LEAK",
     [leak("V-TXT", "shared-string", SST, "unreferenced", visibility="unreferenced")], True),
    ("L18_defined_name", "leak", "Marker as the constant of a defined name.",
     {"sheets": [sheet(cells=BASE)], "defined_names": [("Ref_Note", f'"{TXT}"')]}, "LEAK",
     [leak("V-TXT", "defined-name", WB, "name0")], True),
    ("L19_document_property", "leak", "Marker in the document title property.",
     {"sheets": [sheet(cells=BASE)], "core": {"title": TXT}}, "LEAK",
     [leak("V-TXT", "document-property", "docProps/core.xml", "title")], True),
    ("L20_sheet_name", "leak", "Marker used as a sheet name.",
     {"sheets": [sheet(cells=BASE), sheet(TXT, [("A1", ("s", "Placeholder"))])]}, "LEAK",
     [leak("V-TXT", "sheet-name", WB, "sheet2")], True),
    ("L21_embedded_binary_utf16", "leak", "Marker inside an embedded binary part, UTF-16LE encoded.",
     {"sheets": [sheet(cells=BASE, extra_rels=[("oleObject", "../embeddings/oleObject1.bin")])],
      "extra_parts": [ole_part(b"\x00" * 16 + TXT.encode("utf-16-le") + b"\x00" * 16)]}, "LEAK",
     [leak("V-TXT", "binary-bytes", "xl/embeddings/oleObject1.bin", "utf-16-le")], True),
]


def _base_parts():
    return X.build_parts({"sheets": [sheet(cells=BASE)]})


def _dtd_sheet(entities, body):
    decl = "".join(f'<!ENTITY {k} "{v}">' for k, v in entities.items())
    return (X.XML_DECL + f"<!DOCTYPE worksheet [{decl}]>" + f'<worksheet xmlns="{X.NS_MAIN}"><sheetData>'
            f'<row r="1"><c r="A1" t="inlineStr"><is><t>{body}</t></is></c></row></sheetData></worksheet>').encode()


def _with(parts, **changes):
    p = dict(parts)
    p.update(changes)
    return p


def _raw_fixtures():
    """Fixtures that are deliberately not ordinary workbooks: (id, category, description, bytes, verdict, findings)."""
    base = _base_parts()
    l01 = X.zip_bytes(X.build_parts(CATALOG[4][3]))
    ole_rel = X.build_parts({"sheets": [sheet(cells=BASE, extra_rels=[("oleObject", "../embeddings/oleObject1.bin")])],
                             "extra_parts": [ole_part(b"\x00" * 1024)]})
    bomb = X.build_parts({"sheets": [sheet(cells=BASE, extra_rels=[("oleObject", "../embeddings/oleObject1.bin")])],
                          "extra_parts": [ole_part(b"\x00" * (16 * 2 ** 20))]})
    xlsb_ct = X.content_types({"rels": X.CT_RELS, "bin": "application/vnd.ms-excel.sheet.binary.macroEnabled.main"}, {})
    xlsb_rels = (X.XML_DECL + f'<Relationships xmlns="{X.NS_PKG_REL}"><Relationship Id="rId1" '
                 f'Type="{X.RT}officeDocument" Target="xl/workbook.bin"/></Relationships>').encode()
    no_wb_ct = X.content_types({"rels": X.CT_RELS, "xml": "application/xml"}, {})
    return [
        ("L22_dtd_entity_literal", "adversarial",
         "Sheet XML with a DTD whose entity holds the marker: rejected unparsed, marker still present as raw bytes.",
         X.zip_bytes(_with(base, **{S1: _dtd_sheet({"m": TXT}, "&m;")})), "LEAK",
         [leak("V-TXT", "unparsed-xml-bytes", S1, "utf-8")]),
        ("M01_not_zip", "malformed", "Plain bytes, not a ZIP archive.",
         b"XLSX-LeakBench: this file is not a zip archive.\n" * 8, "MALFORMED", []),
        ("M02_truncated_zip", "malformed", "L01 cut in half (central directory lost).",
         l01[: len(l01) // 2], "MALFORMED", []),
        ("M03_missing_workbook", "malformed", "OPC shell whose officeDocument target is missing.",
         X.zip_bytes({"[Content_Types].xml": no_wb_ct, "_rels/.rels": xlsb_rels.replace(b"workbook.bin", b"workbook.xml")}),
         "MALFORMED", []),
        ("M04_dtd_entity_split", "adversarial",
         "Marker split across two DTD entities: never expanded, so the verdict must be INCOMPLETE, not CLEAN.",
         X.zip_bytes(_with(base, **{S1: _dtd_sheet({"a": TXT[:10], "b": TXT[10:]}, "&a;&b;")})), "INCOMPLETE", []),
        ("M05_zip_bomb", "resource", "16 MiB of zeros deflated to a few KiB (compression ratio over the limit).",
         X.zip_bytes(bomb, compress=zipfile.ZIP_DEFLATED), "INCOMPLETE", []),
        ("M06_ole_container", "unsupported", "OLE compound file signature (encrypted XLSX or legacy XLS).",
         b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504, "UNSUPPORTED", []),
        ("M07_xlsb", "unsupported", "Binary workbook (XLSB) package.",
         X.zip_bytes({"[Content_Types].xml": xlsb_ct, "_rels/.rels": xlsb_rels, "xl/workbook.bin": b"\x83\x01\x00"}),
         "UNSUPPORTED", []),
        ("M08_duplicate_member", "malformed", "Two ZIP members with the same name (ambiguous package).",
         X.zip_bytes(base, duplicates=[S1]), "MALFORMED", []),
        ("M09_traversal_name", "malformed", "Member name with a '..' segment (invalid OPC part name).",
         X.zip_bytes(_with(base, **{"../escape.xml": b"<x/>"})), "MALFORMED", []),
        ("M10_unknown_binary", "coverage", "Embedded binary part without markers: cannot be proven clean.",
         X.zip_bytes(ole_rel), "INCOMPLETE", []),
    ]


def preserve_list(spec):
    """Non-sensitive cell texts a sanitizer should keep: string cells of 6+ characters that match no planted value."""
    planted = [Value(v["id"], v["value"]) for v in VALUES]
    texts = []
    for sh in spec.get("sheets", []):
        for _, (kind, text, *_) in sh["cells"]:
            if kind in ("s", "inline") and len(text) >= 6 and text not in texts and not any(v.match(text) for v in planted):
                texts.append(text)
    return [{"id": f"P{i + 1}", "value": t} for i, t in enumerate(texts)]


def build_all():
    """Return [(entry_dict, bytes)] in catalog order."""
    out = []
    for fid, cat, desc, spec, verdict, findings, valid in CATALOG:
        out.append(({"id": fid, "category": cat, "description": desc, "valid_xlsx": valid,
                     "zip_stored": True, "expected": {"verdict": verdict, "findings": findings},
                     "preserve": preserve_list(spec)},
                    X.zip_bytes(X.build_parts(spec))))
    base_preserve = preserve_list({"sheets": [sheet(cells=BASE)]})
    for fid, cat, desc, data, verdict, findings in _raw_fixtures():
        valid = fid == "M10_unknown_binary"
        out.append(({"id": fid, "category": cat, "description": desc, "valid_xlsx": valid,
                     "zip_stored": fid != "M05_zip_bomb", "expected": {"verdict": verdict, "findings": findings},
                     "preserve": base_preserve if valid else []}, data))
    return out


def generate(out_dir):
    """Write fixtures, values.json and manifest.json into out_dir. Deterministic."""
    os.makedirs(out_dir, exist_ok=True)
    entries = []
    for entry, data in build_all():
        ext = ".xlsx" if entry["category"] not in ("unsupported",) else (".xlsb" if "xlsb" in entry["id"] else ".bin")
        entry["file"] = entry["id"] + ext
        entry["sha256"] = hashlib.sha256(data).hexdigest()
        with open(os.path.join(out_dir, entry["file"]), "wb") as f:
            f.write(data)
        entries.append(entry)
    with open(os.path.join(out_dir, "values.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"values": VALUES}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    manifest = {"schema": "xlsx-leakbench-manifest/1", "set": "main", "generator_version": __version__,
                "values_file": "values.json",
                "validation": "valid_xlsx = passes structural checks only (python -m leakbench validate, plus the "
                              "independent spec checker in tests/). 24 of the 26 valid fixtures were also opened read-only "
                              "in desktop Excel; L21 and M10, which carry opaque binary parts, were not offered "
                              "(results/excel/EXCEL-RUN.md). Supplemental LibreOfficeDev alpha round-trip evidence is in LOCAL_VALIDATION.md.",
                "preserve": "Per fixture: non-sensitive cell texts a sanitizer should keep (used by `evaluate`). "
                            "They are placeholders, not planted values.",
                "fixtures": entries}
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return manifest
