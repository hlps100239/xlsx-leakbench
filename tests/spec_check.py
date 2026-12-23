"""Independent structural checker for the fixtures.

Written from ECMA-376 (Part 2: OPC packaging; Part 1: SpreadsheetML schema sequences and
constraints) and Excel's documented limits, NOT from leakbench/xlsxpkg.py: it imports nothing
from leakbench, so a mistake shared by the fixture writer and the built-in validator does not
pass silently. It is structural only and cannot tell whether Excel or LibreOffice will open a
file. It reads members without limits, so use it on the bundled fixtures only.
"""
import io
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
import xml.parsers.expat as expat

CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
PR_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
SML = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
OR = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
R_ID = "{%s}id" % OR
SP = "application/vnd.openxmlformats-officedocument.spreadsheetml."
WORKBOOK_CTS = {SP + "sheet.main+xml", SP + "template.main+xml",
                "application/vnd.ms-excel.sheet.macroEnabled.main+xml",
                "application/vnd.ms-excel.template.macroEnabled.main+xml"}
REL_TARGET_CT = {
    OR + "/officeDocument": WORKBOOK_CTS,
    OR + "/worksheet": {SP + "worksheet+xml"},
    OR + "/sharedStrings": {SP + "sharedStrings+xml"},
    OR + "/styles": {SP + "styles+xml"},
    OR + "/comments": {SP + "comments+xml"},
    OR + "/vmlDrawing": {"application/vnd.openxmlformats-officedocument.vmlDrawing"},
    OR + "/pivotCacheDefinition": {SP + "pivotCacheDefinition+xml"},
    OR + "/pivotCacheRecords": {SP + "pivotCacheRecords+xml"},
    OR + "/pivotTable": {SP + "pivotTable+xml"},
    OR + "/oleObject": {"application/vnd.openxmlformats-officedocument.oleObject"},
    OR + "/extended-properties": {"application/vnd.openxmlformats-officedocument.extended-properties+xml"},
    PR_NS + "/metadata/core-properties": {"application/vnd.openxmlformats-package.core-properties+xml"},
}
ROOT_FOR_CT = {
    SP + "sheet.main+xml": (SML, "workbook"),
    SP + "worksheet+xml": (SML, "worksheet"),
    SP + "sharedStrings+xml": (SML, "sst"),
    SP + "styles+xml": (SML, "styleSheet"),
    SP + "comments+xml": (SML, "comments"),
    SP + "pivotCacheDefinition+xml": (SML, "pivotCacheDefinition"),
    SP + "pivotCacheRecords+xml": (SML, "pivotCacheRecords"),
    SP + "pivotTable+xml": (SML, "pivotTableDefinition"),
    "application/vnd.openxmlformats-package.relationships+xml": (PR_NS, "Relationships"),
    "application/vnd.openxmlformats-package.core-properties+xml":
        ("http://schemas.openxmlformats.org/package/2006/metadata/core-properties", "coreProperties"),
    "application/vnd.openxmlformats-officedocument.extended-properties+xml":
        ("http://schemas.openxmlformats.org/officeDocument/2006/extended-properties", "Properties"),
}
# xsd:sequence orders from sml.xsd (CT_Workbook, CT_Worksheet, CT_Stylesheet, ...)
WORKBOOK_SEQ = ["fileVersion", "fileSharing", "workbookPr", "workbookProtection", "bookViews", "sheets",
                "functionGroups", "externalReferences", "definedNames", "calcPr", "oleSize", "customWorkbookViews",
                "pivotCaches", "smartTagPr", "smartTagTypes", "webPublishing", "fileRecoveryPr",
                "webPublishObjects", "extLst"]
WORKSHEET_SEQ = ["sheetPr", "dimension", "sheetViews", "sheetFormatPr", "cols", "sheetData", "sheetCalcPr",
                 "sheetProtection", "protectedRanges", "scenarios", "autoFilter", "sortState", "dataConsolidate",
                 "customSheetViews", "mergeCells", "phoneticPr", "conditionalFormatting", "dataValidations",
                 "hyperlinks", "printOptions", "pageMargins", "pageSetup", "headerFooter", "rowBreaks", "colBreaks",
                 "customProperties", "cellWatches", "ignoredErrors", "smartTags", "drawing", "legacyDrawing",
                 "legacyDrawingHF", "drawingHF", "picture", "oleObjects", "controls", "webPublishItems",
                 "tableParts", "extLst"]
REPEATABLE = {"conditionalFormatting"}
STYLES_SEQ = ["numFmts", "fonts", "fills", "borders", "cellStyleXfs", "cellXfs", "cellStyles", "dxfs",
              "tableStyles", "colors", "extLst"]
PCDEF_SEQ = ["cacheSource", "cacheFields", "cacheHierarchies", "kpis", "tupleCache", "calculatedItems",
             "calculatedMembers", "dimensions", "measureGroups", "maps", "extLst"]
PTABLE_SEQ = ["location", "pivotFields", "rowFields", "rowItems", "colFields", "colItems", "pageFields", "dataFields",
              "formats", "conditionalFormats", "chartFormats", "pivotHierarchies", "pivotTableStyleInfo", "filters",
              "rowHierarchiesUsage", "colHierarchiesUsage", "extLst"]
CELL_TYPES = {"b", "d", "e", "inlineStr", "n", "s", "str"}
MAX_ROW, MAX_COL = 1_048_576, 16_384


def qname(el):
    tag = el.tag
    return tuple(tag[1:].split("}", 1)) if tag.startswith("{") else ("", tag)


def name(el):
    return qname(el)[1]


def kid(el, n):
    return next((e for e in el if name(e) == n), None)


def size(el):
    return 0 if el is None else len(el)


def in_sequence(el, seq, repeatable=()):
    names = [name(e) for e in el]
    if any(n not in seq for n in names):
        return False
    if any(names.count(n) > 1 for n in set(names) if n not in repeatable):
        return False
    idx = [seq.index(n) for n in names]
    return idx == sorted(idx)


def cell_ref(text):
    m = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]*)", text or "")
    if not m:
        return None
    col = 0
    for ch in m.group(1):
        col = col * 26 + ord(ch) - 64
    row = int(m.group(2))
    return (row, col) if row <= MAX_ROW and col <= MAX_COL else None


def is_uint(text):
    return text is not None and text.isdigit()


def parse_xml(data):
    """Well-formed XML with no DOCTYPE (OPC forbids DTD declarations)."""
    p = expat.ParserCreate()

    def no_dtd(*_):
        raise ValueError("DOCTYPE")

    p.StartDoctypeDeclHandler = no_dtd
    p.Parse(data, True)
    # ECMA-376 Part 3 (Markup Compatibility): a consumer ignores elements in namespaces the root lists in
    # mc:Ignorable (Excel writes e.g. xr:revisionPtr). Elements in any other foreign namespace still fail.
    # shortcut: only the root's mc:Ignorable is honoured and mc:AlternateContent is skipped, not validated
    prefixes, root = {}, None
    for event, obj in ET.iterparse(io.BytesIO(data), events=("start-ns", "start")):
        if event == "start-ns":
            prefixes.setdefault(*obj)
        elif root is None:
            root = obj
    ignorable = {prefixes.get(p) for p in root.get("{%s}Ignorable" % MC, "").split()}
    _drop_ignorable(root, ignorable)
    return root


def _drop_ignorable(el, uris):
    for child in list(el):
        ns, local = qname(child)
        if ns in uris or (ns == MC and local == "AlternateContent"):
            el.remove(child)
        else:
            _drop_ignorable(child, uris)


def check(path):
    """Return a list of violations; [] means the package passes every rule here."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        return ["not a ZIP archive"]
    errs = []
    with z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        for i in infos:
            segs = i.filename.split("/")
            if (i.filename.startswith("/") or "\\" in i.filename or i.is_dir()
                    or any(s in ("", ".", "..") or s.endswith(".") for s in segs)):
                errs.append(f"invalid part name {i.filename!r}")
            if i.flag_bits & 1 or i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                errs.append(f"{i.filename}: encrypted or unsupported compression")
        if len({n.lower() for n in names}) != len(names):
            errs.append("part names are not unique (case-insensitive)")
        parts = {n: z.read(n) for n in names}
    if "[Content_Types].xml" not in parts:
        return errs + ["no [Content_Types].xml"]
    try:
        types = parse_xml(parts["[Content_Types].xml"])
    except Exception as e:
        return errs + [f"[Content_Types].xml unreadable ({type(e).__name__})"]
    if qname(types) != (CT_NS, "Types"):
        errs.append("[Content_Types].xml root is not Types")
    defaults, overrides = {}, {}
    for e in types:
        if qname(e) == (CT_NS, "Default"):
            ext = (e.get("Extension") or "").lower()
            if not ext or ext in defaults:
                errs.append(f"bad or duplicate Default {ext!r}")
            defaults[ext] = e.get("ContentType")
        elif qname(e) == (CT_NS, "Override"):
            pn = (e.get("PartName") or "").lower()
            if not pn.startswith("/") or pn in overrides:
                errs.append(f"bad or duplicate Override {pn!r}")
            overrides[pn] = e.get("ContentType")
        else:
            errs.append("unexpected element in [Content_Types].xml")
    lower = {n.lower() for n in names}
    for pn in overrides:
        if pn[1:] not in lower:
            errs.append(f"Override for missing part {pn}")

    def ctype(n):
        ext = n.rsplit("/", 1)[-1].rsplit(".", 1)
        return overrides.get("/" + n.lower()) or (defaults.get(ext[1].lower()) if len(ext) == 2 else None)

    roots = {}
    for n in names:
        if n == "[Content_Types].xml":
            continue
        c = ctype(n)
        if not c:
            errs.append(f"{n}: no content type")
            continue
        if c.endswith("xml") or c == "application/vnd.openxmlformats-officedocument.vmlDrawing":
            try:
                roots[n] = parse_xml(parts[n])
            except Exception as e:
                errs.append(f"{n}: not well-formed XML without DTD ({type(e).__name__})")
                continue
            if c in ROOT_FOR_CT and qname(roots[n]) != ROOT_FOR_CT[c]:
                errs.append(f"{n}: root element does not match content type")

    # ---- relationships (OPC)
    rels = {}
    for n in names:
        if not n.endswith(".rels"):
            continue
        folder, base = posixpath.split(n)
        if posixpath.basename(folder) != "_rels":
            errs.append(f"{n}: relationships part outside a _rels folder")
            continue
        src = posixpath.join(posixpath.dirname(folder), base[:-len(".rels")])
        if src and src not in parts:
            errs.append(f"{n}: source part {src} missing")
        if n not in roots:
            continue
        m = rels.setdefault(src, {})
        for r in roots[n]:
            rid, ty, tgt = r.get("Id"), r.get("Type"), r.get("Target")
            if qname(r) != (PR_NS, "Relationship") or not ty or tgt is None:
                errs.append(f"{n}: malformed Relationship")
                continue
            if not rid or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", rid) or rid in m:
                errs.append(f"{n}: bad or duplicate Id {rid!r}")
            if r.get("TargetMode", "Internal") == "External":
                m[rid] = (ty, None)
                continue
            t = posixpath.normpath(tgt[1:] if tgt.startswith("/") else posixpath.join(posixpath.dirname(src), tgt))
            m[rid] = (ty, t)
            if t not in parts:
                errs.append(f"{n}: {rid} targets missing part {t}")
            elif ty in REL_TARGET_CT and ctype(t) not in REL_TARGET_CT[ty]:
                errs.append(f"{n}: {rid} relationship type does not match target content type")
            elif ty == OR + "/image" and not (ctype(t) or "").startswith("image/"):
                errs.append(f"{n}: {rid} image relationship to a non-image part")

    office = [t for ty, t in rels.get("", {}).values() if ty == OR + "/officeDocument"]
    if len(office) != 1 or office[0] not in roots:
        return errs + ["package needs exactly one officeDocument relationship to a readable workbook"]
    wb_name = office[0]
    wb, wb_rels = roots[wb_name], rels.get(wb_name, {})
    if qname(wb) != (SML, "workbook"):
        return errs + ["officeDocument root is not a SpreadsheetML workbook"]
    if not in_sequence(wb, WORKBOOK_SEQ):
        errs.append("workbook children violate CT_Workbook sequence")

    def targets(rel_map, short):
        return [t for ty, t in rel_map.values() if ty == OR + "/" + short]

    # ---- styles
    n_xf = 0
    styles = targets(wb_rels, "styles")
    if len(styles) > 1:
        errs.append("more than one styles part")
    if styles and styles[0] in roots:
        st = roots[styles[0]]
        if not in_sequence(st, STYLES_SEQ):
            errs.append("styleSheet children violate CT_Stylesheet sequence")
        for coll in st:
            if coll.get("count") not in (None, str(len(coll))):
                errs.append(f"styles {name(coll)} count attribute does not match")
        n_font, n_fill, n_border = (size(kid(st, k)) for k in ("fonts", "fills", "borders"))
        custom_fmts = {e.get("numFmtId") for e in (kid(st, "numFmts") or [])}
        n_style_xf = size(kid(st, "cellStyleXfs"))
        cell_xfs = kid(st, "cellXfs")
        n_xf = size(cell_xfs)
        if not n_xf:
            errs.append("styles has no cellXfs/xf")
        for coll_name in ("cellStyleXfs", "cellXfs"):
            for xf in (kid(st, coll_name) or []):
                for attr, limit in (("fontId", n_font), ("fillId", n_fill), ("borderId", n_border)):
                    v = xf.get(attr, "0")
                    if not is_uint(v) or int(v) >= limit:
                        errs.append(f"{coll_name} xf {attr} out of range")
                fmt = xf.get("numFmtId", "0")
                if not is_uint(fmt) or (int(fmt) >= 164 and fmt not in custom_fmts):
                    errs.append(f"{coll_name} xf numFmtId undefined")
                if coll_name == "cellXfs" and xf.get("xfId") is not None and (
                        not is_uint(xf.get("xfId")) or int(xf.get("xfId")) >= n_style_xf):
                    errs.append("cellXfs xf xfId out of range")
    else:
        errs.append("workbook has no styles part")

    # ---- shared strings
    n_sst = None
    ssts = targets(wb_rels, "sharedStrings")
    if len(ssts) > 1:
        errs.append("more than one sharedStrings part")
    if ssts and ssts[0] in roots:
        sst = roots[ssts[0]]
        if any(name(e) != "si" for e in sst):
            errs.append("sst has a non-si child")
        n_sst = sum(1 for e in sst if name(e) == "si")
        if sst.get("uniqueCount") not in (None, str(n_sst)):
            errs.append("sst uniqueCount does not match si count")
        for si in sst:
            if not in_sequence(si, ["t", "r", "rPh", "phoneticPr"], repeatable={"r", "rPh"}):
                errs.append("si children violate CT_Rst")
            for run in (e for e in si if name(e) == "r"):
                if not in_sequence(run, ["rPr", "t"]) or kid(run, "t") is None:
                    errs.append("rich-text run needs exactly one t")

    # ---- sheets
    sheets_el = kid(wb, "sheets")
    sheets = list(sheets_el) if sheets_el is not None else []
    if not sheets or any(name(s) != "sheet" for s in sheets):
        errs.append("workbook needs a sheets element with sheet children")
    seen_names, seen_ids, sheet_parts = set(), set(), []
    for s in sheets:
        nm, sid, state = s.get("name") or "", s.get("sheetId"), s.get("state", "visible")
        if (not 1 <= len(nm) <= 31 or re.search(r"[\[\]:*?/\\]", nm) or nm[0] == "'" or nm[-1] == "'"
                or nm.lower() in seen_names):
            errs.append("sheet name violates Excel naming rules or is duplicated")
        seen_names.add(nm.lower())
        if not is_uint(sid) or int(sid) < 1 or sid in seen_ids:
            errs.append("sheetId missing, zero or duplicated")
        seen_ids.add(sid)
        if state not in ("visible", "hidden", "veryHidden"):
            errs.append("invalid sheet state")
        ty, t = wb_rels.get(s.get(R_ID), (None, None))
        if ty != OR + "/worksheet" or t not in roots or t in sheet_parts:
            errs.append("sheet r:id does not resolve to its own worksheet part")
            continue
        sheet_parts.append(t)
    if sheets and not any(s.get("state", "visible") == "visible" for s in sheets):
        errs.append("no visible sheet")
    names_el = kid(wb, "definedNames")
    for d in (names_el if names_el is not None else []):
        dn = d.get("name") or ""
        if (not re.fullmatch(r"[A-Za-z_\\][A-Za-z0-9_.\\]*", dn) or cell_ref(dn.upper())
                or re.fullmatch(r"[RrCc]\d*|[Rr]\d+[Cc]\d+", dn) or not (d.text or "").strip()):
            errs.append("invalid defined name")
        lsid = d.get("localSheetId")
        if lsid is not None and (not is_uint(lsid) or int(lsid) >= len(sheets)):
            errs.append("definedName localSheetId out of range")

    pivot_tables = []
    for part in sheet_parts:
        ws, srels = roots[part], rels.get(part, {})
        if qname(ws) != (SML, "worksheet"):
            errs.append(f"{part}: not a worksheet")
            continue
        if not in_sequence(ws, WORKSHEET_SEQ, REPEATABLE) or kid(ws, "sheetData") is None:
            errs.append(f"{part}: children violate CT_Worksheet sequence or lack sheetData")
        for el in ws.iter():
            if R_ID in el.attrib and el.attrib[R_ID] not in srels:
                errs.append(f"{part}: r:id {el.attrib[R_ID]} has no relationship")
        last = 0
        for col in (kid(ws, "cols") or []):
            lo, hi = col.get("min"), col.get("max")
            if not (is_uint(lo) and is_uint(hi)) or not last < int(lo) <= int(hi) <= MAX_COL:
                errs.append(f"{part}: col ranges invalid or overlapping")
                break
            last = int(hi)
        last_row = 0
        for row in (kid(ws, "sheetData") or []):
            r = row.get("r")
            if name(row) != "row" or not is_uint(r) or not last_row < int(r) <= MAX_ROW:
                errs.append(f"{part}: rows missing r or not strictly ascending")
                break
            last_row, last_col = int(r), 0
            for c in row:
                pos = cell_ref(c.get("r"))
                if name(c) != "c" or not pos or pos[0] != last_row or pos[1] <= last_col:
                    errs.append(f"{part}: cell ref invalid or out of order in row {r}")
                    break
                last_col = pos[1]
                t, s = c.get("t", "n"), c.get("s", "0")
                v = kid(c, "v")
                if t not in CELL_TYPES:
                    errs.append(f"{part}: invalid cell type {t!r}")
                if not is_uint(s) or int(s) >= max(n_xf, 1):
                    errs.append(f"{part}: cell style index out of range")
                if not in_sequence(c, ["f", "v", "is", "extLst"]):
                    errs.append(f"{part}: cell children out of order")
                if t == "s" and (v is None or not is_uint(v.text) or n_sst is None or int(v.text) >= n_sst):
                    errs.append(f"{part}: shared string index invalid")
                elif t == "n" and v is not None and (v.text or kid(c, "f") is None):
                    # v is ST_Xstring; an empty <v/> after <f> means "no cached result" (openpyxl writes this)
                    try:
                        float(v.text)
                    except (TypeError, ValueError):
                        errs.append(f"{part}: numeric cell value not a number")
                elif t == "b" and (v is None or v.text not in ("0", "1")):
                    errs.append(f"{part}: boolean cell value not 0/1")
                elif t == "inlineStr" and kid(c, "is") is None:
                    errs.append(f"{part}: inlineStr cell without is")
        comments = targets(srels, "comments")
        ld = kid(ws, "legacyDrawing")
        if ld is not None and srels.get(ld.get(R_ID), (None,))[0] != OR + "/vmlDrawing":
            errs.append(f"{part}: legacyDrawing does not point to a vmlDrawing")
        if comments and ld is None:
            errs.append(f"{part}: comments without legacyDrawing (Excel needs the VML shapes)")
        for cpart in comments:
            croot = roots.get(cpart)
            if croot is None:
                continue
            if not in_sequence(croot, ["authors", "commentList", "extLst"]) or kid(croot, "commentList") is None:
                errs.append(f"{cpart}: children violate CT_Comments")
                continue
            n_auth = size(kid(croot, "authors"))
            for cm in kid(croot, "commentList"):
                aid = cm.get("authorId")
                if not cell_ref(cm.get("ref")) or not is_uint(aid) or int(aid) >= n_auth or kid(cm, "text") is None:
                    errs.append(f"{cpart}: invalid comment")
        pivot_tables += targets(srels, "pivotTable")

    # ---- pivot caches and tables
    caches = {}
    pc_el = kid(wb, "pivotCaches")
    for pc in (pc_el if pc_el is not None else []):
        cid = pc.get("cacheId")
        ty, t = wb_rels.get(pc.get(R_ID), (None, None))
        if not is_uint(cid) or cid in caches or ty != OR + "/pivotCacheDefinition" or t not in roots:
            errs.append("pivotCache entry invalid")
            continue
        caches[cid] = t
    shared_counts = {}
    for cid, dpart in caches.items():
        d = roots[dpart]
        if not in_sequence(d, PCDEF_SEQ) or kid(d, "cacheSource") is None or kid(d, "cacheFields") is None:
            errs.append(f"{dpart}: children violate CT_PivotCacheDefinition")
            continue
        fields = list(kid(d, "cacheFields"))
        if kid(d, "cacheFields").get("count") not in (None, str(len(fields))):
            errs.append(f"{dpart}: cacheFields count mismatch")
        shared, ranges = [], []
        for f in fields:
            si = kid(f, "sharedItems")
            n_items = size(si)
            if si is not None and si.get("count") not in (None, str(n_items)):
                errs.append(f"{dpart}: sharedItems count mismatch")
            if name(f) != "cacheField" or not f.get("name"):
                errs.append(f"{dpart}: cacheField without name")
            lo, hi = (si.get("minValue"), si.get("maxValue")) if si is not None else (None, None)
            ranges.append((float(lo), float(hi)) if lo is not None and hi is not None else None)
            shared.append(n_items)
        shared_counts[cid] = shared
        ty, rpart = rels.get(dpart, {}).get(d.get(R_ID), (None, None))
        if ty != OR + "/pivotCacheRecords" or rpart not in roots:
            errs.append(f"{dpart}: r:id does not resolve to pivotCacheRecords")
            continue
        recs = list(roots[rpart])
        if any(name(r) != "r" for r in recs) or roots[rpart].get("count") not in (None, str(len(recs))):
            errs.append(f"{rpart}: records malformed or count mismatch")
        if d.get("recordCount") not in (None, str(len(recs))):
            errs.append(f"{dpart}: recordCount does not match records")
        for r in recs:
            if len(r) != len(fields):
                errs.append(f"{rpart}: record width differs from cacheFields")
                break
            for j, item in enumerate(r):
                tag, v = name(item), item.get("v")
                if tag not in ("m", "n", "b", "e", "s", "d", "x"):
                    errs.append(f"{rpart}: unknown record item {tag}")
                elif tag == "x" and (not is_uint(v) or int(v) >= shared[j]):
                    errs.append(f"{rpart}: x index outside sharedItems")
                elif tag == "n":
                    try:
                        num = float(v)
                    except (TypeError, ValueError):
                        errs.append(f"{rpart}: n value not a number")
                        continue
                    if ranges[j] and not ranges[j][0] <= num <= ranges[j][1]:
                        errs.append(f"{rpart}: number outside the field's minValue/maxValue")
    all_tables = [n for n, r in roots.items() if qname(r) == (SML, "pivotTableDefinition")]
    if sorted(all_tables) != sorted(set(pivot_tables)):
        errs.append("pivot table part not owned by exactly one worksheet relationship")
    for tpart in set(pivot_tables):
        pt = roots.get(tpart)
        if pt is None:
            continue
        cid = pt.get("cacheId")
        if not (pt.get("name") and pt.get("dataCaption")) or cid not in caches:
            errs.append(f"{tpart}: missing name/dataCaption or unknown cacheId")
            continue
        if caches[cid] not in targets(rels.get(tpart, {}), "pivotCacheDefinition"):
            errs.append(f"{tpart}: does not relate to its cache definition")
        if not in_sequence(pt, PTABLE_SEQ) or kid(pt, "location") is None:
            errs.append(f"{tpart}: children violate CT_pivotTableDefinition")
            continue
        loc = kid(pt, "location")
        if not all(loc.get(a) is not None for a in ("ref", "firstHeaderRow", "firstDataRow", "firstDataCol")):
            errs.append(f"{tpart}: location lacks required attributes")
        pfields = list(kid(pt, "pivotFields") or [])
        if len(pfields) != len(shared_counts[cid]):
            errs.append(f"{tpart}: pivotFields count differs from cacheFields")
            continue
        for j, pf in enumerate(pfields):
            for it in (kid(pf, "items") or []):
                x = it.get("x")
                if x is not None and (not is_uint(x) or int(x) >= shared_counts[cid][j]):
                    errs.append(f"{tpart}: pivotField item outside sharedItems")
        for f in (kid(pt, "rowFields") or []):
            x = f.get("x")
            if x != "-2" and (not is_uint(x) or int(x) >= len(pfields)):
                errs.append(f"{tpart}: rowFields index out of range")
    return errs
