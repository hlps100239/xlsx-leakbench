"""Minimal deterministic XLSX (OPC/SpreadsheetML) writer and structural validator.

Standard library only. The writer emits just enough SpreadsheetML for the
fixtures; the validator checks package-level consistency, not full schema
conformance (see SPEC.md, "Fixture validity").
"""
import io
import os
import posixpath
import re
import warnings
import zipfile
from contextlib import nullcontext
from .fileio import open_regular, stat_identity
from .zipguard import central_preflight
from xml.sax.saxutils import escape, quoteattr

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
CT = "application/vnd.openxmlformats-officedocument.spreadsheetml."
CT_WORKBOOK = CT + "sheet.main+xml"
CT_SHEET = CT + "worksheet+xml"
CT_SST = CT + "sharedStrings+xml"
CT_STYLES = CT + "styles+xml"
CT_COMMENTS = CT + "comments+xml"
CT_PCDEF = CT + "pivotCacheDefinition+xml"
CT_PCREC = CT + "pivotCacheRecords+xml"
CT_PTABLE = CT + "pivotTable+xml"
CT_CORE = "application/vnd.openxmlformats-package.core-properties+xml"
CT_APP = "application/vnd.openxmlformats-officedocument.extended-properties+xml"
CT_RELS = "application/vnd.openxmlformats-package.relationships+xml"
CT_VML = "application/vnd.openxmlformats-officedocument.vmlDrawing"
CT_OLE = "application/vnd.openxmlformats-officedocument.oleObject"
XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
FIXED_TIME = (1980, 1, 1, 0, 0, 0)


def local(tag):
    """Local name of an ElementTree tag or attribute key."""
    return tag.rsplit("}", 1)[-1]


def rel_type(uri):
    """'http://.../relationships/worksheet' -> 'worksheet'."""
    return (uri or "").rstrip("/").rsplit("/", 1)[-1]


def rels_part_for(part):
    d, b = posixpath.split(part)
    return posixpath.join(d, "_rels", b + ".rels")


def source_for_rels(rels_part):
    """'xl/_rels/workbook.xml.rels' -> 'xl/workbook.xml'; '_rels/.rels' -> ''."""
    d, b = posixpath.split(rels_part)
    return posixpath.join(posixpath.dirname(d), b[: -len(".rels")]) if b != ".rels" else ""


def resolve_target(rels_part, target):
    """Resolve a relationship Target to a package part name (no leading slash)."""
    if target.startswith("/"):
        return posixpath.normpath(target.lstrip("/"))
    base = posixpath.dirname(source_for_rels(rels_part))
    return posixpath.normpath(posixpath.join(base, target))


def col_letters(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def split_ref(ref):
    m = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})", ref or "")
    if not m:
        return None
    col = 0
    for ch in m.group(1):
        col = col * 26 + ord(ch) - 64
    return col, int(m.group(2))


def _t(text):
    space = ' xml:space="preserve"' if text != text.strip() else ""
    return f"<t{space}>{escape(text)}</t>"


# ---------------------------------------------------------------- writer

def build_parts(spec):
    """Build {part_name: bytes} for a workbook spec (see fixtures.py for the shape)."""
    sst, sst_index = [], {}

    def sst_add(key, xml):
        if key not in sst_index:
            sst_index[key] = len(sst)
            sst.append(xml)
        return sst_index[key]

    parts, overrides, defaults = {}, {}, {"rels": CT_RELS, "xml": "application/xml"}
    wb_rels = []  # (type, target)
    sheets_xml = []
    for i, sh in enumerate(spec["sheets"], 1):
        sheet_part = f"xl/worksheets/sheet{i}.xml"
        sheet_rels = []
        rows = {}
        for ref, cell in sh.get("cells", []):
            col, row = split_ref(ref)
            rows.setdefault(row, []).append((col, ref, cell))
        out = [XML_DECL, f'<worksheet xmlns="{NS_MAIN}" xmlns:r="{NS_R}">']
        if sh.get("hidden_cols"):
            out.append("<cols>" + "".join(
                f'<col min="{c}" max="{c}" width="9.14" hidden="1" customWidth="1"/>'
                for c in sorted(sh["hidden_cols"])) + "</cols>")
        out.append("<sheetData>")
        for row in sorted(rows):
            hidden = ' hidden="1"' if row in sh.get("hidden_rows", ()) else ""
            out.append(f'<row r="{row}"{hidden}>')
            for _, ref, cell in sorted(rows[row]):
                kind, val = cell[0], cell[1]
                if kind == "s":
                    out.append(f'<c r="{ref}" t="s"><v>{sst_add(val, "<si>" + _t(val) + "</si>")}</v></c>')
                elif kind == "rich":
                    runs = "".join(f"<r>{'<rPr><b/></rPr>' if j else ''}{_t(p)}</r>" for j, p in enumerate(val))
                    out.append(f'<c r="{ref}" t="s"><v>{sst_add(("rich",) + tuple(val), "<si>" + runs + "</si>")}</v></c>')
                elif kind == "inline":
                    out.append(f'<c r="{ref}" t="inlineStr"><is>{_t(val)}</is></c>')
                elif kind == "n":
                    out.append(f'<c r="{ref}"><v>{val}</v></c>')
                elif kind == "date":  # val is an Excel serial; style 1 = numFmtId 14
                    out.append(f'<c r="{ref}" s="1"><v>{val}</v></c>')
                elif kind == "f":  # (f, formula, cached_string)
                    out.append(f'<c r="{ref}" t="str"><f>{escape(val)}</f><v>{escape(cell[2])}</v></c>')
                else:
                    raise ValueError(f"unknown cell kind {kind}")
            out.append("</row>")
        out.append("</sheetData>")
        if sh.get("comments"):
            n = len([p for p in parts if p.startswith("xl/comments")]) + 1
            sheet_rels.append(("comments", f"../comments{n}.xml"))
            sheet_rels.append(("vmlDrawing", f"../drawings/vmlDrawing{n}.vml"))
            overrides[f"/xl/comments{n}.xml"] = CT_COMMENTS
            defaults["vml"] = CT_VML
            parts[f"xl/comments{n}.xml"] = _comments_xml(sh["comments"])
            parts[f"xl/drawings/vmlDrawing{n}.vml"] = _vml(sh["comments"])
            out.append(f'<legacyDrawing r:id="rId{len(sheet_rels)}"/>')
        if sh.get("pivot"):
            sheet_rels.append(("pivotTable", "../pivotTables/pivotTable1.xml"))
        for ptype, target in sh.get("extra_rels", []):
            sheet_rels.append((ptype, target))
        out.append("</worksheet>")
        parts[sheet_part] = "".join(out).encode("utf-8")
        overrides["/" + sheet_part] = CT_SHEET
        if sheet_rels:
            parts[rels_part_for(sheet_part)] = _rels(sheet_rels)
        wb_rels.append(("worksheet", f"worksheets/sheet{i}.xml"))
        state = f' state="{sh["state"]}"' if sh.get("state", "visible") != "visible" else ""
        sheets_xml.append(f'<sheet name={quoteattr(sh["name"])} sheetId="{i}"{state} r:id="rId{i}"/>')

    for extra in spec.get("orphan_strings", []):
        sst_add(("orphan", extra), "<si>" + _t(extra) + "</si>")

    wb_rels.append(("styles", "styles.xml"))
    parts["xl/styles.xml"] = STYLES_XML.encode("utf-8")
    overrides["/xl/styles.xml"] = CT_STYLES
    if sst:
        wb_rels.append(("sharedStrings", "sharedStrings.xml"))
        refs = sum(1 for sh in spec["sheets"] for _, c in sh.get("cells", []) if c[0] in ("s", "rich"))
        parts["xl/sharedStrings.xml"] = (XML_DECL + f'<sst xmlns="{NS_MAIN}" count="{refs}" uniqueCount="{len(sst)}">'
                                         + "".join(sst) + "</sst>").encode("utf-8")
        overrides["/xl/sharedStrings.xml"] = CT_SST

    wb = [XML_DECL, f'<workbook xmlns="{NS_MAIN}" xmlns:r="{NS_R}">', "<sheets>", *sheets_xml, "</sheets>"]
    if spec.get("defined_names"):
        wb.append("<definedNames>" + "".join(
            f"<definedName name={quoteattr(n)}>{escape(f)}</definedName>" for n, f in spec["defined_names"])
            + "</definedNames>")
    wb.append('<calcPr calcId="191029"/>')
    if spec.get("pivot"):
        wb_rels.append(("pivotCacheDefinition", "pivotCache/pivotCacheDefinition1.xml"))
        wb.append(f'<pivotCaches><pivotCache cacheId="1" r:id="rId{len(wb_rels)}"/></pivotCaches>')
        parts.update(_pivot_parts(spec["pivot"]))
        overrides["/xl/pivotCache/pivotCacheDefinition1.xml"] = CT_PCDEF
        overrides["/xl/pivotCache/pivotCacheRecords1.xml"] = CT_PCREC
        overrides["/xl/pivotTables/pivotTable1.xml"] = CT_PTABLE
    wb.append("</workbook>")
    parts["xl/workbook.xml"] = "".join(wb).encode("utf-8")
    overrides["/xl/workbook.xml"] = CT_WORKBOOK
    parts["xl/_rels/workbook.xml.rels"] = _rels(wb_rels)

    core = spec.get("core", {})
    parts["docProps/core.xml"] = (
        XML_DECL + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"'
        ' xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/"'
        ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f'<dc:title>{escape(core.get("title", "LeakBench fixture"))}</dc:title>'
        "<dc:creator>XLSX-LeakBench generator</dc:creator>"
        '<dcterms:created xsi:type="dcterms:W3CDTF">2000-01-01T00:00:00Z</dcterms:created>'
        "</cp:coreProperties>").encode("utf-8")
    parts["docProps/app.xml"] = (
        XML_DECL + '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        "<Application>XLSX-LeakBench</Application></Properties>").encode("utf-8")
    overrides["/docProps/core.xml"] = CT_CORE
    overrides["/docProps/app.xml"] = CT_APP
    parts["_rels/.rels"] = (
        XML_DECL + f'<Relationships xmlns="{NS_PKG_REL}">'
        f'<Relationship Id="rId1" Type="{RT}officeDocument" Target="xl/workbook.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        f'<Relationship Id="rId3" Type="{RT}extended-properties" Target="docProps/app.xml"/>'
        "</Relationships>").encode("utf-8")

    for name, data, ctype in spec.get("extra_parts", []):
        parts[name] = data
        ext = name.rsplit(".", 1)[-1].lower()
        if defaults.get(ext) != ctype:
            overrides["/" + name] = ctype
    parts["[Content_Types].xml"] = content_types(defaults, overrides)
    return parts


def content_types(defaults, overrides):
    return (XML_DECL + f'<Types xmlns="{NS_CT}">'
            + "".join(f'<Default Extension="{e}" ContentType="{c}"/>' for e, c in sorted(defaults.items()))
            + "".join(f'<Override PartName="{p}" ContentType="{c}"/>' for p, c in sorted(overrides.items()))
            + "</Types>").encode("utf-8")


def _rels(rels):
    return (XML_DECL + f'<Relationships xmlns="{NS_PKG_REL}">'
            + "".join(f'<Relationship Id="rId{i}" Type="{RT}{t}" Target="{target}"/>'
                      for i, (t, target) in enumerate(rels, 1))
            + "</Relationships>").encode("utf-8")


def _comments_xml(comments):
    body = "".join(f'<comment ref="{ref}" authorId="0"><text>{_t(text)}</text></comment>' for ref, text in comments)
    return (XML_DECL + f'<comments xmlns="{NS_MAIN}"><authors><author>Fixture</author></authors>'
            f"<commentList>{body}</commentList></comments>").encode("utf-8")


def _vml(comments):
    shapes = []
    for k, (ref, _) in enumerate(comments):
        col, row = split_ref(ref)
        shapes.append(
            f'<v:shape id="_x0000_s{1025 + k}" type="#_x0000_t202" style="position:absolute;margin-left:59.25pt;'
            'margin-top:1.5pt;width:108pt;height:59.25pt;z-index:1;visibility:hidden" fillcolor="#ffffe1" o:insetmode="auto">'
            '<v:fill color2="#ffffe1"/><v:shadow on="t" color="black" obscured="t"/><v:path o:connecttype="none"/>'
            '<v:textbox style="mso-direction-alt:auto"><div style="text-align:left"></div></v:textbox>'
            '<x:ClientData ObjectType="Note"><x:MoveWithCells/><x:SizeWithCells/>'
            f"<x:Anchor>{col}, 15, {row - 1}, 2, {col + 2}, 15, {row + 2}, 16</x:Anchor><x:AutoFill>False</x:AutoFill>"
            f"<x:Row>{row - 1}</x:Row><x:Column>{col - 1}</x:Column></x:ClientData></v:shape>")
    return ('<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office"'
            ' xmlns:x="urn:schemas-microsoft-com:office:excel">'
            '<o:shapelayout v:ext="edit"><o:idmap v:ext="edit" data="1"/></o:shapelayout>'
            '<v:shapetype id="_x0000_t202" coordsize="21600,21600" o:spt="202" path="m,l,21600r21600,l21600,xe">'
            '<v:stroke joinstyle="miter"/><v:path gradientshapeok="t" o:connecttype="rect"/></v:shapetype>'
            + "".join(shapes) + "</xml>").encode("utf-8")


def _pivot_parts(pv):
    """pv = {"source_sheet", "fields": [{"name", "items": [...]} | {"name", "numbers": True}], "records": [[...]]}.

    Field 0 is the row field; the pivot table renders it on the sheet that owns pv
    (the sheet must contain the rendered labels at A3:A{n}).
    """
    fields, recs = pv["fields"], pv["records"]
    cf = []
    for f in fields:
        if "items" in f:
            items = "".join(f"<s v={quoteattr(s)}/>" for s in f["items"])
            cf.append(f'<cacheField name={quoteattr(f["name"])} numFmtId="0"><sharedItems count="{len(f["items"])}">{items}</sharedItems></cacheField>')
        else:
            nums = [int(r[fields.index(f)]) for r in recs]
            cf.append(f'<cacheField name={quoteattr(f["name"])} numFmtId="0"><sharedItems containsSemiMixedTypes="0" '
                      f'containsString="0" containsNumber="1" containsInteger="1" minValue="{min(nums)}" maxValue="{max(nums)}"/></cacheField>')
    ncols = col_letters(len(fields))
    definition = (XML_DECL + f'<pivotCacheDefinition xmlns="{NS_MAIN}" xmlns:r="{NS_R}" r:id="rId1" refreshOnLoad="0" '
                  f'createdVersion="6" refreshedVersion="6" minRefreshableVersion="3" recordCount="{len(recs)}">'
                  f'<cacheSource type="worksheet"><worksheetSource ref="A1:{ncols}{len(recs) + 1}" sheet={quoteattr(pv["source_sheet"])}/></cacheSource>'
                  f'<cacheFields count="{len(fields)}">{"".join(cf)}</cacheFields></pivotCacheDefinition>')
    rows = []
    for r in recs:
        cells = "".join(f'<x v="{v}"/>' if "items" in f else f'<n v="{v}"/>' for f, v in zip(fields, r))
        rows.append(f"<r>{cells}</r>")
    records = (XML_DECL + f'<pivotCacheRecords xmlns="{NS_MAIN}" xmlns:r="{NS_R}" count="{len(recs)}">'
               + "".join(rows) + "</pivotCacheRecords>")
    n = len(fields[0]["items"])
    pfields = [f'<pivotField axis="axisRow" showAll="0"><items count="{n + 1}">'
               + "".join(f'<item x="{k}"/>' for k in range(n)) + '<item t="default"/></items></pivotField>']
    pfields += ['<pivotField showAll="0"/>'] * (len(fields) - 1)
    row_items = "".join("<i><x/></i>" if k == 0 else f'<i><x v="{k}"/></i>' for k in range(n)) + '<i t="grand"><x/></i>'
    table = (XML_DECL + f'<pivotTableDefinition xmlns="{NS_MAIN}" name="PivotTable1" cacheId="1" applyNumberFormats="0" '
             'applyBorderFormats="0" applyFontFormats="0" applyPatternFormats="0" applyAlignmentFormats="0" '
             'applyWidthHeightFormats="1" dataCaption="Values" updatedVersion="6" minRefreshableVersion="3" '
             'useAutoFormatting="1" itemPrintTitles="1" createdVersion="6" indent="0" outline="1" outlineData="1">'
             f'<location ref="A3:A{4 + n}" firstHeaderRow="1" firstDataRow="1" firstDataCol="0"/>'
             f'<pivotFields count="{len(fields)}">{"".join(pfields)}</pivotFields>'
             f'<rowFields count="1"><field x="0"/></rowFields><rowItems count="{n + 1}">{row_items}</rowItems>'
             '<colItems count="1"><i/></colItems>'
             '<pivotTableStyleInfo name="PivotStyleLight16" showRowHeaders="1" showColHeaders="1" showRowStripes="0" '
             'showColStripes="0" showLastColumn="1"/></pivotTableDefinition>')
    return {
        "xl/pivotCache/pivotCacheDefinition1.xml": definition.encode("utf-8"),
        "xl/pivotCache/pivotCacheRecords1.xml": records.encode("utf-8"),
        "xl/pivotCache/_rels/pivotCacheDefinition1.xml.rels": _rels([("pivotCacheRecords", "pivotCacheRecords1.xml")]),
        "xl/pivotTables/pivotTable1.xml": table.encode("utf-8"),
        "xl/pivotTables/_rels/pivotTable1.xml.rels": _rels([("pivotCacheDefinition", "../pivotCache/pivotCacheDefinition1.xml")]),
    }


STYLES_XML = (XML_DECL + f'<styleSheet xmlns="{NS_MAIN}">'
              '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="14" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')

PART_ORDER = ("[Content_Types].xml", "_rels/.rels", "docProps/", "xl/workbook.xml", "xl/_rels/")


def zip_bytes(parts, compress=zipfile.ZIP_STORED, order=None, duplicates=()):
    """Deterministic ZIP: fixed timestamps, fixed attributes, stable member order."""
    names = order or sorted(parts, key=lambda n: (next((i for i, p in enumerate(PART_ORDER) if n.startswith(p)), 99), n))
    buf = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # duplicate names are written on purpose by one fixture
        with zipfile.ZipFile(buf, "w") as z:
            for name in list(names) + list(duplicates):
                info = zipfile.ZipInfo(name, FIXED_TIME)
                info.compress_type = compress
                info.create_system = 0
                info.external_attr = 0
                z.writestr(info, parts[name])
    return buf.getvalue()


# ---------------------------------------------------------------- validator

def validate_package(src, limits=None):
    """Structural checks for an XLSX package given as bytes or a file path. Returns problems ([] = passes).

    Uses the verifier's resource limits and safe XML parser, so it is safe on untrusted input;
    a part it refuses to read makes the package fail (it was not validated).
    """
    from .verify import DEFAULT_LIMITS, UnsafeXML, _read_member, safe_parse  # verify imports this module
    lim = {**DEFAULT_LIMITS, **(limits or {})}
    source = nullcontext((io.BytesIO(src), None)) if isinstance(src, (bytes, bytearray)) else open_regular(src)
    problems, parts = [], {}
    try:
        with source as (stream, initial):
            size = len(src) if initial is None else initial.st_size
            if size > lim["max_file_bytes"]:
                return ["file larger than max_file_bytes: not validated"]
            preflight = central_preflight(stream, size, lim["max_members"])
            if preflight:
                return [preflight[1]]
            with zipfile.ZipFile(stream) as z:
                infos = [i for i in z.infolist() if not i.is_dir()]
                if len(infos) > lim["max_members"]:
                    return ["member count over max_members: not validated"]
                names = [i.filename for i in infos]
                present = set(names)
                if len(names) != len(present):
                    problems.append("duplicate part names")
                elif len(present) != len({n.encode("utf-8", "surrogatepass").lower() for n in present}):
                    problems.append("part names that differ only in ASCII case (equivalent in OPC)")
                for n in names:
                    if n.startswith("/") or "\\" in n or ":" in n or ".." in n.split("/"):
                        problems.append(f"invalid part name {n!r}")
                budget = [0]
                for info in infos:
                    if info.filename in parts:
                        continue
                    data, why = _read_member(z, info, lim, budget)
                    if why:
                        problems.append(f"{info.filename}: not validated ({why})")
                    else:
                        parts[info.filename] = data
            if initial is not None and stat_identity(os.fstat(stream.fileno())) != stat_identity(initial):
                return ["input changed during validation"]
    except (zipfile.BadZipFile, OSError) as e:
        return [f"not a ZIP archive: {type(e).__name__}"]
    roots = {}
    for n, b in parts.items():
        if n.endswith((".xml", ".rels", ".vml")):
            try:
                roots[n] = safe_parse(b, lim["max_xml_elements"])
            except UnsafeXML as e:
                problems.append(f"{n}: {e}")
    ct = roots.get("[Content_Types].xml")
    if ct is None:
        return problems + ["missing [Content_Types].xml"]
    defaults = {e.get("Extension", "").lower(): e.get("ContentType") for e in ct if local(e.tag) == "Default"}
    overrides = {e.get("PartName"): e.get("ContentType") for e in ct if local(e.tag) == "Override"}

    def ctype(n):
        return overrides.get("/" + n) or defaults.get(n.rsplit(".", 1)[-1].lower())

    for n in present:
        if n != "[Content_Types].xml" and not ctype(n):
            problems.append(f"{n}: no content type")
    for p in overrides:
        if p.lstrip("/") not in present:
            problems.append(f"content type override for missing part {p}")
    rels = {}
    for n, root in roots.items():
        if not n.endswith(".rels"):
            continue
        src = source_for_rels(n)
        if src and src not in present:
            problems.append(f"{n}: relationships for missing source part")
        ids = set()
        for r in root:
            rid = r.get("Id")
            if rid in ids:
                problems.append(f"{n}: duplicate relationship Id {rid}")
            ids.add(rid)
            if r.get("TargetMode") == "External":
                continue
            target = resolve_target(n, r.get("Target", ""))
            rels[(src, rid)] = (rel_type(r.get("Type")), target)
            if target not in present:
                problems.append(f"{n}: {rid} target {target} missing")
    office = [t for (s, _), (ty, t) in rels.items() if s == "" and ty == "officeDocument"]
    if len(office) != 1 or ctype(office[0]) != CT_WORKBOOK or office[0] not in roots:
        return problems + ["package has no single SpreadsheetML workbook part"]
    wb_name = office[0]
    wb = roots[wb_name]
    sheets = [e for e in wb.iter() if local(e.tag) == "sheet"]
    if not sheets:
        problems.append("workbook has no sheets")
    if not any(s.get("state", "visible") == "visible" for s in sheets):
        problems.append("workbook has no visible sheet")
    seen = set()
    sst_count = None
    for (s, _), (ty, t) in rels.items():
        if s == wb_name and ty == "sharedStrings" and t in roots:
            sis = [e for e in roots[t] if local(e.tag) == "si"]
            sst_count = len(sis)
            if roots[t].get("uniqueCount") not in (None, str(sst_count)):
                problems.append("sharedStrings uniqueCount does not match <si> count")
    for s in sheets:
        name = s.get("name", "")
        if not name or len(name) > 31 or re.search(r"[\[\]:*?/\\]", name) or name.lower() in seen:
            problems.append(f"invalid or duplicate sheet name at sheetId {s.get('sheetId')}")
        seen.add(name.lower())
        rid = next((v for k, v in s.attrib.items() if local(k) == "id" and k.startswith("{")), None)
        ty, part = rels.get((wb_name, rid), (None, None))
        if ty != "worksheet" or ctype(part or "") != CT_SHEET or part not in roots:
            problems.append(f"sheetId {s.get('sheetId')}: r:id does not resolve to a worksheet part")
            continue
        problems += _check_sheet(part, roots[part], sst_count)
    problems += _check_pivots(roots, rels, wb_name)
    return problems


def _check_sheet(part, root, sst_count):
    problems = []
    kids = [local(e.tag) for e in root]
    if "sheetData" not in kids:
        return [f"{part}: missing sheetData"]
    order = ["sheetPr", "dimension", "sheetViews", "sheetFormatPr", "cols", "sheetData"]
    pos = [order.index(k) for k in kids if k in order]
    if pos != sorted(pos):
        problems.append(f"{part}: worksheet children out of schema order")
    if "legacyDrawing" in kids and kids.index("legacyDrawing") < kids.index("sheetData"):
        problems.append(f"{part}: legacyDrawing before sheetData")
    sheet_data = root[kids.index("sheetData")]
    last_row = 0
    for row in sheet_data:
        r = int(row.get("r", last_row + 1))
        if r <= last_row or r > 1048576:
            problems.append(f"{part}: rows not ascending or outside worksheet bounds")
        last_row, last_col = r, 0
        for c in row:
            parsed = split_ref(c.get("r", ""))
            if not parsed or parsed[1] != r or parsed[0] <= last_col or parsed[0] > 16384:
                problems.append(f"{part}: bad or unordered cell ref in row {r}")
                continue
            last_col = parsed[0]
            v = next((e for e in c if local(e.tag) == "v"), None)
            if c.get("t") == "s":
                if sst_count is None or v is None or not (v.text or "").isdigit() or int(v.text) >= sst_count:
                    problems.append(f"{part}: shared string index out of range at {c.get('r')}")
    return problems


def _check_pivots(roots, rels, wb_name):
    problems = []
    cache_ids = {e.get("cacheId") for n, r in roots.items() if n == wb_name for e in r.iter() if local(e.tag) == "pivotCache"}
    for n, root in roots.items():
        tag = local(root.tag)
        if tag == "pivotTableDefinition" and root.get("cacheId") not in cache_ids:
            problems.append(f"{n}: cacheId not declared in workbook pivotCaches")
        if tag == "pivotCacheDefinition":
            fields = [e for e in root.iter() if local(e.tag) == "cacheField"]
            recs_part = next((t for (s, _), (ty, t) in rels.items() if s == n and ty == "pivotCacheRecords"), None)
            if recs_part not in roots:
                problems.append(f"{n}: pivotCacheRecords part missing")
                continue
            recs = [r for r in roots[recs_part] if local(r.tag) == "r"]
            if root.get("recordCount") not in (None, str(len(recs))):
                problems.append(f"{n}: recordCount does not match records")
            if any(len(r) != len(fields) for r in recs):
                problems.append(f"{recs_part}: record width does not match cacheFields")
    return problems
