"""Known-value residue verifier for XLSX packages.

Reads a workbook without executing or resolving anything, inside fixed
resource bounds, and reports *where* known values survive. Reports carry
value IDs and locations only, never the values themselves.
"""
import datetime
import json
import os
import re
import unicodedata
import zipfile
import zlib
import xml.etree.ElementTree as ET
import xml.parsers.expat as expat
from decimal import Decimal, InvalidOperation

from . import __version__
from .xlsxpkg import local, rel_type, resolve_target, source_for_rels, split_ref
from .zipguard import central_preflight, local_layout
from .fileio import open_regular, bounded_digest, stat_identity

EXIT_CODES = {"CLEAN": 0, "LEAK": 1, "INCOMPLETE": 2, "UNSUPPORTED": 2, "MALFORMED": 2}
EXIT_USAGE = 3
DEFAULT_LIMITS = {
    "max_file_bytes": 200 * 2 ** 20,
    "max_members": 10_000,
    "max_member_bytes": 64 * 2 ** 20,
    "max_total_bytes": 512 * 2 ** 20,
    "max_ratio": 200,             # uncompressed/compressed, checked for members above ratio_floor_bytes
    "ratio_floor_bytes": 2 ** 20,
    "max_xml_elements": 2_000_000,
    "max_findings": 1000,         # LEAK is certain after the first finding; past this the scan stops early
    "max_scan_work": 2_000_000_000,   # values x text units (per 4 KiB); past this the scan stops (INCOMPLETE)
}
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
SEP = r"[\s\-./()]"
DATE_FMT_IDS = set(range(14, 23)) | set(range(27, 37)) | set(range(45, 48)) | set(range(50, 59))
IMAGE_MAGIC = {"png": (b"\x89PNG\r\n\x1a\n",), "jpg": (b"\xff\xd8\xff",), "jpeg": (b"\xff\xd8\xff",),
               "gif": (b"GIF87a", b"GIF89a"), "bmp": (b"BM",), "tif": (b"II*\x00", b"MM\x00*"),
               "tiff": (b"II*\x00", b"MM\x00*"), "wmf": (b"\xd7\xcd\xc6\x9a", b"\x01\x00\x09\x00", b"\x02\x00\x09\x00")}
IMAGE_GAP = "image: pixels not OCR'd and compressed metadata not decoded; raw bytes scanned only"
CHECKED_KINDS = [
    "cell", "inline-string", "inline-string-phonetic", "shared-string", "shared-string-phonetic", "formula-text",
    "formula-cache", "formula-derived-literal", "comment", "sheet-name", "defined-name", "document-property", "pivot-cache-field-name",
    "pivot-cache-shared-item", "pivot-cache-field-stats", "pivot-cache-record", "worksheet-other",
    "xml", "xml-comment", "xml-processing-instruction", "part-name", "binary-bytes", "unparsed-xml-bytes",
]
# Attributes that only hold indexes, counts, ids or GUIDs. The generic pass skips them so a digit value
# cannot "match" a structural number; every other attribute is checked.
STRUCTURAL_ATTRS = frozenset({
    "fmtid", "pid", "sheetId", "localSheetId", "numFmtId", "xfId", "fontId", "fillId", "borderId", "dxfId",
    "count", "uniqueCount", "cacheId", "fld", "sqlType", "hierarchy", "level", "mappingCount", "uid",
    "documentId", "rupBuild", "lastEdited", "lowestEdited", "authorId",
})
_STRUCTURAL_NAMESPACES = frozenset({
    "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "http://schemas.openxmlformats.org/officeDocument/2006/custom-properties",
    "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",
    "http://schemas.microsoft.com/office/spreadsheetml/2014/revision",
    "http://schemas.microsoft.com/office/spreadsheetml/2015/revision2",
    "http://schemas.microsoft.com/office/spreadsheetml/2016/revision3",
})
_STRUCTURAL_GUID = re.compile(r"\{?[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}?")
# The standard schema itself contains ordinary words such as "name". Do not
# mistake these *fixed* QName tokens for user data. Unrecognized QNames in
# these namespaces and every foreign QName are still inspected.
_FIXED_SCHEMA_NAMESPACES = _STRUCTURAL_NAMESPACES | frozenset({
    "http://schemas.openxmlformats.org/package/2006/relationships",
    "http://schemas.openxmlformats.org/package/2006/content-types",
    "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes",
    "http://schemas.openxmlformats.org/drawingml/2006/main",
    "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "http://www.w3.org/XML/1998/namespace",
    "http://purl.org/dc/elements/1.1/",
    "http://purl.org/dc/terms/",
    "http://www.w3.org/2001/XMLSchema-instance",
})
_FIXED_PREFIXES = frozenset({"", "r", "x", "a", "c", "xdr", "cp", "dc", "dcterms", "xsi",
                             "vt", "xml", "xr", "xr2", "xr3"})
# Exact tokens in the ordinary package vocabulary, not substring exceptions.
_FIXED_XML_TOKENS = frozenset({
    "name", "Name", "workbook", "worksheet", "sheetData", "sheet", "sheets",
    "sheetId", "bookViews", "workbookView", "workbookPr", "calcPr", "r", "c", "t", "s", "v",
    "row", "is", "inlineStr", "f", "rPr", "rFont", "space", "id", "Id", "Type",
    "Target", "TargetMode", "Relationships", "Relationship", "Types", "Default",
    "Override", "Extension", "ContentType", "PartName", "dimension", "ref",
    "cols", "col", "min", "max", "hidden", "view", "sheetViews", "sheetView",
    "uniqueCount", "count", "sst", "si", "styles", "styleSheet", "numFmtId",
    "numFmt", "xf", "xfId", "font", "fontId", "fill", "fillId", "border", "borderId",
    "cellXfs", "cellStyleXfs", "cellStyle", "cellStyles", "val", "value", "type",
    "number", "text", "property", "fmtid", "pid", "coreProperties", "Properties",
    "creator", "title", "subject", "description", "comments", "comment", "author",
    "authors", "authorId", "commentList", "extLst", "ext", "uri", "uid",
    "documentId", "definedNames", "definedName", "localSheetId", "pivotCacheDefinition",
    "pivotCacheRecords", "pivotTableDefinition", "cacheId", "cacheFields", "cacheField",
    "sharedItems", "x", "n", "b", "d", "e", "m", "formatCode",
})


def _QName_parts(qname, fallback_namespace=""):
    fields = qname.split("}")
    if len(fields) == 3:
        return tuple(fields)
    if len(fields) == 2:
        return fields[0], fields[1], ""
    return fallback_namespace, fields[0], ""



def _namespace(qname):
    return qname[1:].split("}", 1)[0] if qname.startswith("{") else ""


def _structural_attr(el, key, value):
    """Skip only typed structural fields, not arbitrary extension strings."""
    a = local(key)
    if a not in STRUCTURAL_ATTRS or _namespace(el.tag) not in _STRUCTURAL_NAMESPACES:
        return False
    namespace = _namespace(key)
    if namespace and namespace not in _STRUCTURAL_NAMESPACES:
        return False
    if a in {"fmtid", "uid", "documentId"} and _STRUCTURAL_GUID.fullmatch(value):
        return value.startswith("{") == value.endswith("}")
    return bool(re.fullmatch(r"[+-]?[0-9]{1,20}", value)) and a != "fmtid"


# definedName attributes that hold free text
DEFINED_NAME_TEXT = ("name", "comment", "description", "help", "statusBar", "customMenu", "shortcutKey")
# Report fields that only ever hold fixed tokens (enums, tool metadata, fixed notes). redact() never touches
# them, so a known value that happens to equal a token such as "CLEAN" cannot corrupt the report schema.
STATIC_FIELDS = frozenset({
    "tool", "version", "verdict", "exit_code", "kind", "match", "visibility", "reason", "notes", "checked_kinds",
    "values_checked", "ocr_performed", "limits_hit", "complete", "findings_truncated", "strict", "outcome",
    "note", "sha256", "output_sha256", "manifest_sha256", "values_sha256",   # fixed text and computed digests
})
# Subtrees copied from third-party JSON: their keys are data too.
OPAQUE_FIELDS = frozenset({"sanitizer", "sanitizer_provenance"})


class UsageError(Exception):
    pass


class UnsafeXML(Exception):
    pass


VALUES_LIMITS = {"max_file_bytes": 1 << 20, "max_values": 1000, "max_value_chars": 256}
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
ID_RULE = "id must be 1-64 characters from A-Z a-z 0-9 . _ - and start with a letter or digit"


def load_values(path):
    """Load {"values": [{"id": ..., "value": ...}, ...]}. Errors never echo a value or an id."""
    try:
        cap = VALUES_LIMITS["max_file_bytes"]
        with open_regular(path) as (f, info):
            if info.st_size > cap:
                raise UsageError(f"values file larger than {cap} bytes")
            raw = f.read(cap + 1)
            if len(raw) > cap or len(raw) != info.st_size or stat_identity(os.fstat(f.fileno())) != stat_identity(info):
                raise UsageError("values file changed or exceeded size limit")
            data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, RecursionError) as e:
        raise UsageError(f"cannot read values file: {type(e).__name__}") from None
    items = data.get("values") if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        raise UsageError("values file must contain a non-empty 'values' list")
    return check_values((it.get("id"), it.get("value")) if isinstance(it, dict) else (f"value-{i}", it)
                        for i, it in enumerate(items, 1))


def check_values(pairs):
    """Validate (id, value) pairs from any caller (file, API, manifest). Raises UsageError with generic text."""
    out, ids = [], set()
    for i, (vid, val) in enumerate(pairs, 1):
        where = f"values entry {i}"
        if i > VALUES_LIMITS["max_values"]:
            raise UsageError(f"more than {VALUES_LIMITS['max_values']} values")
        if not isinstance(vid, str) or not ID_RE.fullmatch(vid):
            raise UsageError(f"{where}: {ID_RULE}")
        if isinstance(val, bool) or not isinstance(val, (str, int)):
            raise UsageError(f"{where}: value must be a string")
        try:
            val = val if isinstance(val, str) else str(val)
        except ValueError:  # int too large to convert
            raise UsageError(f"{where}: value longer than {VALUES_LIMITS['max_value_chars']} characters") from None
        if len(val) > VALUES_LIMITS["max_value_chars"]:
            raise UsageError(f"{where}: value longer than {VALUES_LIMITS['max_value_chars']} characters")
        try:
            val.encode("utf-8")
        except UnicodeEncodeError:
            raise UsageError(f"{where}: value is not valid Unicode text (unpaired surrogate)") from None
        if len(_nfkc(val).strip()) < 3:
            raise UsageError(f"{where}: value shorter than 3 characters (too ambiguous to check)")
        if vid in ids:
            raise UsageError(f"{where}: duplicate id")
        ids.add(vid)
        out.append((vid, val))
    if not out:
        raise UsageError("values list is empty")
    vals = [Value(i, v) for i, v in out]
    for i, (vid, _) in enumerate(out, 1):  # ids are printed in reports, so an id must not reveal a value
        f = _nfkc(vid).casefold()
        if any(v.match(vid) or v.norm in f or (len(f) >= 4 and f in v.norm) for v in vals):
            raise UsageError(f"values entry {i}: id overlaps a known value; use an opaque id")
    return out


def _nfkc(s):
    return unicodedata.normalize("NFKC", s)


def _as_decimal(text):
    try:
        d = Decimal(text.strip())
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() and -40 < d.adjusted() < 40 else None


def excel_serials(d):
    """(1900-system serial, 1904-system serial) for a date; None where that system cannot represent it.

    The 1900 system counts 1900-01-01 as 1 and keeps Lotus 1-2-3's fictitious 1900-02-29 as serial 60, so
    dates from 1900-03-01 on are one day later than a plain day count. The 1904 system counts 1904-01-01 as 0.
    """
    s1900 = None
    if d >= datetime.date(1900, 3, 1):
        s1900 = (d - datetime.date(1899, 12, 30)).days
    elif d >= datetime.date(1900, 1, 1):
        s1900 = (d - datetime.date(1899, 12, 31)).days
    s1904 = (d - datetime.date(1904, 1, 1)).days if d >= datetime.date(1904, 1, 1) else None
    return s1900, s1904


class _Text:
    """One text unit with its normalized forms computed once, not once per value."""
    __slots__ = ("raw", "fold", "nfkc", "norm", "_dec", "_ndigits")

    def __init__(self, text):
        self.raw = text
        self.fold = text.casefold()
        ascii_only = text.isascii()   # NFKC leaves ASCII unchanged
        self.nfkc = text if ascii_only else _nfkc(text)
        self.norm = self.fold if ascii_only else self.nfkc.casefold()
        self._dec = self._ndigits = None

    @property
    def dec(self):
        if self._dec is None:
            self._dec = (_as_decimal(self.raw),)
        return self._dec[0]

    @property
    def ndigits(self):
        if self._ndigits is None:
            self._ndigits = sum(ch.isdigit() for ch in self.nfkc)
        return self._ndigits


class Value:
    def __init__(self, vid, raw):
        self.id, self.raw = vid, raw
        self.fold, self.norm = raw.casefold(), _nfkc(raw).casefold()
        self.esc = raw.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").casefold()
        digits = re.sub(r"\D", "", _nfkc(raw))
        self.digit_re = self.digit_exact_re = self.number = None
        self.ndigits = len(digits)
        numeric_text = _nfkc(raw).strip()
        if 8 <= len(digits) <= 64 and re.fullmatch(rf"\+?(\d|{SEP})+", numeric_text):
            # A formatted phone or account number may use multiple consecutive
            # separators (closing parenthesis plus space). Exact known spelling
            # is always a candidate, with digit-run boundaries on numeric ends;
            # the relaxed matcher tolerates a bounded separator run.
            left = r"(?<!\d)" if numeric_text[0].isdigit() else ""
            right = r"(?!\d)" if numeric_text[-1].isdigit() else ""
            self.digit_exact_re = re.compile(left + re.escape(numeric_text) + right)
            self.digit_re = re.compile(r"(?<!\d)" + (SEP + "{0,8}").join(digits) + r"(?!\d)")
            self.number, self.leading_zero = int(digits), digits.startswith("0")
        self.serials = None
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", raw.strip())
        if m:
            try:
                s = excel_serials(datetime.date(*map(int, m.groups())))
                self.serials = s if s != (None, None) else None
            except ValueError:  # not a real calendar date: matched as text/digits only
                pass
        self.byte_forms = {}
        for s in {raw, _nfkc(raw)}:
            for enc in ("utf-8", "utf-16-le", "utf-16-be"):
                self.byte_forms.setdefault(s.encode(enc, "surrogatepass"), enc)

    def match(self, text, date_style=False, date1904=False):
        t = text if isinstance(text, _Text) else _Text(text)
        # digit-only values skip substring matching: a longer digit run is a different number
        if self.digit_re is None:
            if self.fold in t.fold:
                return "text"
            if self.norm in t.norm:
                return "text-normalized"
        else:
            if t.ndigits >= self.ndigits and (self.digit_exact_re.search(t.nfkc) or self.digit_re.search(t.nfkc)):
                return "digits"
            d = t.dec
            if d is not None and d == d.to_integral_value() and int(d) == self.number:
                return "number-leading-zero-dropped" if self.leading_zero else "number"
        if date_style and self.serials:
            d, serial = t.dec, self.serials[1 if date1904 else 0]
            # int() keeps the day of a date-time serial such as 45000.75
            if d is not None and serial is not None and int(d) == serial:
                return "date-serial"
        return None

    def mentioned_in(self, text):
        """Broader than match(), for redaction: also the XML-escaped form and the integer inside longer text."""
        t = text if isinstance(text, _Text) else _Text(text)
        return bool(self.match(t)) or self.esc in t.fold or (self.number is not None and str(self.number) in t.nfkc)


class _Stop(Exception):
    """A scan limit was reached; the scan ends and the report says which limit."""


class Scan:
    def __init__(self, values, limits):
        self.values = [Value(i, v) for i, v in values]
        self.limits = limits
        self.findings, self.problems, self.limits_hit = [], [], []
        self.parsed, self.gaps, self.not_inspected = [], [], []
        self.fatal = None  # (verdict, reason)
        self.date1904 = False
        self._seen, self.work, self.strict = set(), 0, False
        self._ambiguous_dates = set()

    def _spend(self, n):
        # one work unit ~ one value checked against up to 4 KiB of text
        self.work += len(self.values) * (1 + n // 4096)
        if self.work > self.limits["max_scan_work"]:
            self.limits_hit.append("max_scan_work")
            self.problems.append("scan work budget (max_scan_work) reached: the rest of the package was not checked")
            raise _Stop

    def _add(self, f):
        key = frozenset(f.items())
        if key in self._seen:
            return
        if len(self.findings) >= self.limits["max_findings"]:
            self.limits_hit.append("max_findings")
            raise _Stop
        self._seen.add(key)
        self.findings.append(f)

    def unit(self, text, loc, date_style=False):
        if not text:
            return
        self._spend(len(text))
        t = _Text(text)
        for v in self.values:
            how = v.match(t, date_style, self.date1904)
            if how:
                self._add({"value_id": v.id, "match": how, **loc})
            elif (not date_style and loc.get("kind") in ("cell", "formula-cache") and v.serials
                  and v.match(t, True, self.date1904) == "date-serial"):
                key = (loc.get("part"), loc.get("where"))
                if key not in self._ambiguous_dates:
                    self._ambiguous_dates.add(key)
                    self.gaps.append({"part": loc.get("part"), "where": loc.get("where"),
                                      "reason": "untyped date-serial ambiguity: number coincides with known date"})

    def bytes_unit(self, data, loc):
        self._spend(len(data) // 16)   # bytes.__contains__ is a C scan, far cheaper per byte than match()
        for v in self.values:
            for form, enc in v.byte_forms.items():
                if form in data:
                    self._add({"value_id": v.id, "match": "raw-bytes", **loc, "where": enc})
                    break


# ------------------------------------------------------------ safe reading

def _read_member(z, info, lim, budget):
    """Bounded read. Returns (bytes, None) or (None, reason)."""
    if info.flag_bits & 0x1:
        return None, "encrypted ZIP member"
    if info.file_size > lim["max_member_bytes"]:
        return None, "declared size over max_member_bytes"
    if info.file_size > lim["ratio_floor_bytes"] and info.file_size > lim["max_ratio"] * max(info.compress_size, 1):
        return None, "compression ratio over max_ratio (possible ZIP bomb)"
    cap = min(lim["max_member_bytes"], lim["max_total_bytes"] - budget[0])
    out = bytearray()
    try:
        with z.open(info) as f:
            while True:
                chunk = f.read(1 << 16)
                if not chunk:
                    break
                out += chunk
                if len(out) > cap:
                    return None, "decompressed size over limit"
    except (zipfile.BadZipFile, NotImplementedError, zlib.error, EOFError, RuntimeError, OSError) as e:
        return None, f"unreadable member ({type(e).__name__})"
    budget[0] += len(out)
    return bytes(out), None


def safe_parse(data, max_elements, extras=None, xml_names=None):
    """Parse XML with no DTD, no entities, no external resolution, bounded element count.

    The checks run inside expat on a first pass, so they see the document in whatever
    encoding expat itself detects (UTF-8, UTF-16LE/BE with or without BOM, declared
    8-bit encodings); nothing is built until that pass succeeds. ElementTree drops
    comments and processing instructions, so a caller that passes a list as extras gets
    them from that same pass as ("comment", text) and ("pi", "target data") pairs.
    """
    p = expat.ParserCreate(namespace_separator="}" if xml_names is not None else None)
    if xml_names is not None:
        p.namespace_prefixes = True
        def declare(prefix, uri):
            if prefix and prefix not in _FIXED_PREFIXES:
                xml_names.add(("qname", prefix))
            if uri and uri not in _FIXED_SCHEMA_NAMESPACES:
                xml_names.add(("namespace", uri))
        p.StartNamespaceDeclHandler = declare
    count = [0]

    def refuse(*_):
        raise UnsafeXML("DTD/entity declaration rejected (not parsed, not expanded)")

    def start(name=None, attrs=None):
        count[0] += 1
        if count[0] > max_elements:
            raise UnsafeXML("element count over max_xml_elements")
        if xml_names is not None and name is not None:
            def inspect(qname, fallback=""):
                namespace, localname, prefix = _QName_parts(qname, fallback)
                if (namespace in _FIXED_SCHEMA_NAMESPACES and
                        localname in _FIXED_XML_TOKENS and prefix in _FIXED_PREFIXES):
                    return
                xml_names.add(("qname", prefix + ":" + localname if prefix else localname))
            namespace, _, _ = _QName_parts(name)
            inspect(name)
            for key in attrs:
                inspect(key, namespace)

    p.StartDoctypeDeclHandler = p.EntityDeclHandler = refuse
    p.StartElementHandler = start
    if extras is not None:
        def comment(text):
            start()   # comments and PIs count toward the same element bound
            extras.append(("comment", text))

        def pi(target, body):
            start()
            extras.append(("pi", f"{target} {body}"))
        p.CommentHandler, p.ProcessingInstructionHandler = comment, pi
    try:
        p.Parse(data, True)
        return ET.fromstring(data)
    except (expat.ExpatError, ET.ParseError) as e:
        raise UnsafeXML(f"not well-formed XML ({type(e).__name__})") from None


# ------------------------------------------------------------ main entry

def verify(path, values, limits=None, strict=False):
    """strict=True makes image and untyped date-serial ambiguities a reason for INCOMPLETE."""
    lim = {**DEFAULT_LIMITS, **(limits or {})}
    scan = Scan(check_values(values), lim)
    scan.strict = bool(strict)
    report = {"tool": "xlsx-leakbench-verify", "version": __version__, "file": os.path.basename(path)}
    try:
        with open_regular(path) as (fh, info):
            size = info.st_size
            report["sha256"] = None
            if size > lim["max_file_bytes"]:
                scan.fatal = ("INCOMPLETE", "file larger than max_file_bytes")
            else:
                head = fh.read(8)
                report["sha256"] = bounded_digest(fh, lim["max_file_bytes"], info).hex()
                if head == OLE_MAGIC:
                    scan.fatal = ("UNSUPPORTED", "OLE compound file (encrypted XLSX or legacy XLS); not inspected")
                else:
                    try:
                        scan.fatal = central_preflight(fh, size, lim["max_members"])
                        if not scan.fatal:
                            with zipfile.ZipFile(fh) as z:
                                _scan_zip(z, scan)
                    except zipfile.BadZipFile:
                        scan.fatal = ("MALFORMED", "not a readable ZIP/OPC package")
                    except _Stop:
                        pass  # the limit is recorded in scan.limits_hit
                if stat_identity(os.fstat(fh.fileno())) != stat_identity(info):
                    scan.problems.append("input changed during scan")
    except OSError as e:
        raise UsageError(f"cannot read input file: {type(e).__name__}") from None
    return _finish(report, scan)


def _opc_key(name):
    """OPC compares part names as case-insensitive ASCII (ECMA-376 Part 2); bytes.lower() folds ASCII only."""
    return name.encode("utf-8", "surrogatepass").lower()


def _sha256(fh):
    return bounded_digest(fh, DEFAULT_LIMITS["max_file_bytes"], os.fstat(fh.fileno())).hex()


def _scan_zip(z, scan):
    lim = scan.limits
    layout_issue, local_extras = local_layout(z)
    if layout_issue:
        scan.fatal = layout_issue
        return
    if type(scan) is Scan:
        # Legacy known-value verifier now recognizes ZIP metadata as an independent
        # privacy surface. Unknown metadata remains incomplete, even with no raw match.
        opaque = bool(z.comment or local_extras or any(i.comment or i.extra for i in z.infolist()))
        if opaque:
            scan.not_inspected.append({"part": "ZIP metadata", "reason": "ZIP metadata: raw byte search only"})
            scan.bytes_unit(z.comment, {"kind": "binary-bytes", "part": "ZIP metadata"})
            for i in z.infolist():
                if i.comment or i.extra:
                    scan.bytes_unit(i.comment + i.extra, {"kind": "binary-bytes", "part": "ZIP metadata"})
            for start, count in local_extras:
                z.fp.seek(start)
                scan.bytes_unit(z.fp.read(count), {"kind": "binary-bytes", "part": "ZIP metadata"})
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > lim["max_members"]:
        scan.fatal = ("INCOMPLETE", "member count over max_members")
        return
    names = [i.filename for i in infos]
    if len(names) != len(set(names)):
        scan.fatal = ("MALFORMED", "duplicate ZIP member names (ambiguous package)")
        return
    if len(names) != len({_opc_key(n) for n in names}):
        scan.fatal = ("MALFORMED", "ZIP member names that differ only in ASCII case (equivalent OPC part names)")
        return
    bad = [n for n in names if n.startswith("/") or "\\" in n or ":" in n or ".." in n.split("/")]
    if bad:
        scan.fatal = ("MALFORMED", f"{len(bad)} member name(s) are not valid OPC part names")
        return
    budget, raw_names, roots = [0], set(), {}
    xml_name_parts = {}
    for info in infos:
        name = info.filename
        scan.unit(name, {"kind": "part-name", "part": name, "where": ""})
        data, why = _read_member(z, info, lim, budget)
        if why:
            scan.not_inspected.append({"part": name, "reason": why})
            continue
        raw_names.add(name)
        ext = name.rsplit(".", 1)[-1].lower()
        if ext in ("xml", "rels", "vml", "svg"):
            extras = []
            try:
                names_in_part = set() if getattr(scan, "inspect_xml_names", True) else None
                roots[name] = safe_parse(data, lim["max_xml_elements"], extras, names_in_part)
                if names_in_part:
                    xml_name_parts[name] = names_in_part
                scan.parsed.append(name)
                for i, (what, text) in enumerate(extras):
                    kind = "xml-comment" if what == "comment" else "xml-processing-instruction"
                    scan.unit(text, {"kind": kind, "part": name, "where": f"{what}{i}"})
                if ext == "svg":
                    scan.gaps.append({"part": name, "reason": "svg: text checked as XML; embedded raster images not OCR'd"})
            except UnsafeXML as e:
                scan.not_inspected.append({"part": name, "reason": str(e)})
                scan.bytes_unit(data, {"kind": "unparsed-xml-bytes", "part": name})
        else:
            scan.bytes_unit(data, {"kind": "binary-bytes", "part": name})
            if _is_image(ext, data):
                scan.gaps.append({"part": name, "reason": IMAGE_GAP})
            else:
                why = "image extension without a matching image signature" if ext in IMAGE_MAGIC or ext == "emf" else "binary part"
                scan.not_inspected.append({"part": name, "reason": why + ": byte-scanned (utf-8/utf-16) only"})
        # Release decompressed member bytes before reading the next part.
        del data
    if "[Content_Types].xml" not in raw_names:
        if not any(n["part"] == "[Content_Types].xml" for n in scan.not_inspected):
            scan.fatal = ("MALFORMED", "missing [Content_Types].xml (not an OPC package)")
        return
    ct = roots.get("[Content_Types].xml")
    defaults = {e.get("Extension", "").lower(): e.get("ContentType", "") for e in ct if local(e.tag) == "Default"} if ct is not None else {}
    overrides = {e.get("PartName", ""): e.get("ContentType", "") for e in ct if local(e.tag) == "Override"} if ct is not None else {}

    def ctype(n):
        return overrides.get("/" + n) or defaults.get(n.rsplit(".", 1)[-1].lower(), "")

    rels = _all_rels(roots)
    # Case-equivalent OPC names resolve to their canonical member so that typed
    # date/shared-string checks still run. Noncanonical or missing targets may
    # indicate inconsistent packaging; never report a complete CLEAN verdict.
    canonical = {_opc_key(n): n for n in names}
    exact = set(names)
    for entries in rels.values():
        for rid, (ty, target) in list(entries.items()):
            if target is None or target in exact:
                continue
            actual = canonical.get(_opc_key(target))
            if actual is not None:
                entries[rid] = (ty, actual)
                scan.problems.append("noncanonical relationship target spelling")
            else:
                scan.problems.append("internal relationship target missing")
    office = [t for t in rels.get("", {}).values() if t[0] == "officeDocument" and t[1] is not None]
    if len(office) != 1:
        scan.problems.append("missing or ambiguous officeDocument relationship")
    wb = office[0][1] if office else "xl/workbook.xml"
    if wb.endswith(".bin") or "binary" in ctype(wb):
        scan.fatal = ("UNSUPPORTED", "binary workbook (XLSB) is not supported")
        return
    if wb not in roots:
        if wb in raw_names or any(n["part"] == wb for n in scan.not_inspected):
            scan.problems.append("workbook part could not be parsed")
        else:
            scan.fatal = ("MALFORMED", "workbook part missing")
        _generic_all(scan, roots, set())
        return
    model = _model(roots, rels, wb, scan)
    done = set()
    _walk_workbook(scan, wb, roots[wb]); done.add(wb)
    sst_refs = {}
    for idx, (part, state) in model["sheets"].items():
        if part in roots and local(roots[part].tag) == "worksheet":
            _walk_sheet(scan, part, roots[part], idx, state, model["date_xfs"], sst_refs)
            done.add(part)
    if model["sst"] in roots:
        _walk_sst(scan, model["sst"], roots[model["sst"]], sst_refs)
        done.add(model["sst"])
    for part, root in roots.items():
        tag = local(root.tag)
        if part in done:
            continue
        if tag == "sst":
            _walk_sst(scan, part, root, {})
        elif tag == "worksheet":
            _walk_sheet(scan, part, root, 0, "unreferenced", model["date_xfs"], {})
        elif tag == "comments":
            _walk_comments(scan, part, root, model["comment_sheet"].get(part))
        elif tag == "pivotCacheDefinition":
            _walk_pivot_def(scan, part, root)
        elif tag == "pivotCacheRecords":
            _walk_pivot_records(scan, part, root)
        elif tag == "DataMashup":  # Power Query: a base64 ZIP inside XML; text scan cannot see into it
            scan.not_inspected.append({"part": part, "reason": "Power Query mashup: base64 package not decoded"})
            continue
        elif part.startswith("docProps/"):  # text and attributes, e.g. a custom property's name
            _generic(scan, part, root, set(), "document-property")
        else:
            continue
        done.add(part)
    _generic_all(scan, roots, done)
    if hasattr(scan, "contextual"):
        scan.contextual(roots, model)
    # Add lexical structural-name coverage after ordinary data scanning, without
    # exposing raw XML names in reports or rescanning repeated identical tags.
    for part, items in xml_name_parts.items():
        for index, (kind, text) in enumerate(sorted(items), 1):
            scan.unit(text, {"kind": "xml", "part": part, "where": f"{kind}-{index}"})


def _is_image(ext, data):
    if ext == "emf":
        return data[:4] == b"\x01\x00\x00\x00" and data[40:44] == b" EMF"
    return any(data.startswith(m) for m in IMAGE_MAGIC.get(ext, ()))


def _all_rels(roots):
    """{source_part: {rId: (type_local, target_part_or_None)}}"""
    out = {}
    for name, root in roots.items():
        if not name.endswith(".rels"):
            continue
        m = out.setdefault(source_for_rels(name), {})
        for r in root:
            external = r.get("TargetMode") == "External"
            m[r.get("Id")] = (rel_type(r.get("Type")), None if external else resolve_target(name, r.get("Target", "")))
    return out


def _rid(el):
    return next((v for k, v in el.attrib.items() if k.startswith("{") and local(k) == "id"), None)


def _model(roots, rels, wb, scan):
    root = roots[wb]
    wb_rels = rels.get(wb, {})
    for el in root:
        if local(el.tag) == "workbookPr" and el.get("date1904") in ("1", "true"):
            scan.date1904 = True
    sheets = {}
    for idx, s in enumerate((e for e in root.iter() if local(e.tag) == "sheet"), 1):
        ty, part = wb_rels.get(_rid(s), (None, None))
        if ty != "worksheet" or part is None or part not in roots:
            # chartsheets are not worksheet cells, and their chart content is checked generically.
            if ty != "chartsheet" or part is None or part not in roots:
                scan.problems.append("sheet relationship or sheet part could not be resolved")
        sheets[idx] = (part, s.get("state", "visible"))
    sst = next((t for ty, t in wb_rels.values() if ty == "sharedStrings"), None)
    styles = next((t for ty, t in wb_rels.values() if ty == "styles"), None)
    date_xfs = set()
    if styles in roots:
        custom = {}
        for el in roots[styles].iter():
            if local(el.tag) == "numFmt":
                code = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", el.get("formatCode", ""))
                custom[el.get("numFmtId")] = bool(re.search(r"[dmy]", code, re.I))
        xfs = next((e for e in roots[styles] if local(e.tag) == "cellXfs"), [])
        for i, xf in enumerate(xf for xf in xfs if local(xf.tag) == "xf"):
            fid = xf.get("numFmtId", "0")
            if (fid.isdigit() and int(fid) in DATE_FMT_IDS) or custom.get(fid):
                date_xfs.add(i)
    comment_sheet = {}
    for idx, (part, _) in sheets.items():
        for ty, t in rels.get(part, {}).values():
            if ty == "comments":
                comment_sheet[t] = idx
    return {"sheets": sheets, "sst": sst, "date_xfs": date_xfs, "comment_sheet": comment_sheet}


def _kids(el, name):
    return [e for e in el if local(e.tag) == name]


def _text(el, skip=("rPh",)):
    """Concatenated <t> text under el, ignoring phonetic runs."""
    out, stack = [], [el]
    while stack:
        e = stack.pop()
        if local(e.tag) in skip:
            continue
        if local(e.tag) == "t" and e.text:
            out.append(e.text)
        stack.extend(reversed(list(e)))
    return "".join(out)


def _t_texts(root):
    """Claims the text of every <t> under root (already reported as part of a joined string)."""
    return {t: {"#text"} for t in root.iter() if local(t.tag) == "t"}


def _walk_workbook(scan, part, root):
    claimed = {}
    for i, s in enumerate((e for e in root.iter() if local(e.tag) == "sheet"), 1):
        scan.unit(s.get("name"), {"kind": "sheet-name", "part": part, "where": f"sheet{i}"})
        claimed[s] = {"name"}
    for i, d in enumerate(e for e in root.iter() if local(e.tag) == "definedName"):
        scan.unit(d.text, {"kind": "defined-name", "part": part, "where": f"name{i}"})
        for a in DEFINED_NAME_TEXT:
            scan.unit(d.get(a), {"kind": "defined-name", "part": part, "where": f"name{i}@{a}"})
        claimed[d] = {"#text", *DEFINED_NAME_TEXT}
    _generic(scan, part, root, set(), "xml", claimed)


def _visibility(state, row_hidden, col_hidden):
    if state == "veryHidden":
        return "very-hidden-sheet"
    if state == "hidden":
        return "hidden-sheet"
    if row_hidden:
        return "hidden-row"
    return "hidden-column" if col_hidden else "visible"


_LITERAL = r'"(?:[^"]|"")*"'
_LITERAL_CONCAT = re.compile(rf"\s*=?\s*{_LITERAL}(?:\s*&\s*{_LITERAL})+\s*")
_LITERAL_FN = re.compile(rf"\s*=?\s*(?:CONCAT(?:ENATE)?)\s*\(\s*{_LITERAL}(?:\s*[,;]\s*{_LITERAL})+\s*\)\s*", re.I)
_STRING_FN = re.compile(r"\b(?:CONCAT(?:ENATE)?|TEXTJOIN|CHAR|UNICHAR|REPT|SUBSTITUTE|REPLACE|MID|LEFT|RIGHT|TEXT|HYPERLINK|INDIRECT|WEBSERVICE)\s*\(", re.I)

def literal_formula_result(text):
    """Evaluate only a string-literal concatenation; never execute Excel formula code."""
    if text and (_LITERAL_CONCAT.fullmatch(text) or _LITERAL_FN.fullmatch(text)):
        return "".join(m[1:-1].replace('""','"') for m in re.findall(_LITERAL, text))
    return None


def _dynamic_string_formula(text):
    outside_literals = re.sub(_LITERAL, "", text or "")
    return "&" in outside_literals or bool(_STRING_FN.search(outside_literals))


_ROW_FIELDS = frozenset({"r", "s", "spans", "hidden", "ht", "customHeight", "customFormat", "outlineLevel",
                         "collapsed", "thickTop", "thickBot", "ph"})
_CELL_FIELDS = frozenset({"r", "s", "t", "cm", "vm", "ph"})
_FORMULA_FIELDS = frozenset({"ref", "si", "t"})

def _residual_node(scan, part, el, skip_fields, check_text=True):
    """Scan just one element's nonstructural fields, not its descendants."""
    name = local(el.tag)
    if check_text and el.text and el.text.strip():
        scan.unit(el.text, {"kind": "worksheet-other", "part": part, "where": name})
    if el.tail and el.tail.strip():
        scan.unit(el.tail, {"kind": "worksheet-other", "part": part, "where": name + "+tail"})
    for k, v in el.attrib.items():
        a = local(k)
        if (k != a or a not in skip_fields) and not _structural_attr(el, k, v):
            scan.unit(v, {"kind": "worksheet-other", "part": part, "where": name + "@" + a})


def _walk_sheet(scan, part, root, idx, state, date_xfs, sst_refs):
    hidden_cols = []
    for cols in _kids(root, "cols"):
        for c in _kids(cols, "col"):
            if c.get("hidden") in ("1", "true"):
                hidden_cols.append((int(c.get("min", 0)), int(c.get("max", 0))))
    handled = set()
    for sd in _kids(root, "sheetData"):
        handled.add(sd)
        _residual_node(scan, part, sd, ())
        row_no = 0
        for row in sd:
            if local(row.tag) != "row":
                _generic(scan, part, row, set(), "worksheet-other")
                continue
            row_no = int(row.get("r") or row_no + 1)
            _residual_node(scan, part, row, _ROW_FIELDS)
            row_hidden = row.get("hidden") in ("1", "true")
            col_no = 0
            for c in row:
                if local(c.tag) != "c":
                    _generic(scan, part, c, set(), "worksheet-other")
                    continue
                parsed = split_ref(c.get("r", ""))
                _residual_node(scan, part, c, _CELL_FIELDS)
                col_no = parsed[0] if parsed else col_no + 1
                ref = c.get("r") or f"{_col(col_no)}{row_no}"
                vis = _visibility(state, row_hidden, any(a <= col_no <= b for a, b in hidden_cols))
                t = c.get("t", "n")
                f = v = inl = None
                for child in c:
                    tag = local(child.tag)
                    if tag == "f" and f is None:
                        f = child
                    elif tag == "v" and v is None:
                        v = child
                    elif tag == "is" and inl is None:
                        inl = child
                    else:
                        _generic(scan, part, child, set(), "worksheet-other")
                loc = {"part": part, "sheet": idx, "where": ref, "visibility": vis}
                if f is not None:
                    scan.unit(f.text, {"kind": "formula-text", **loc})
                    _residual_node(scan, part, f, _FORMULA_FIELDS, False)
                    derived = literal_formula_result(f.text)
                    if derived is not None:
                        scan.unit(derived, {"kind": "formula-derived-literal", **loc})
                    elif _dynamic_string_formula(f.text):
                        scan.problems.append("dynamic string formula cannot be evaluated without Excel")
                    for child in f:
                        _generic(scan, part, child, set(), "worksheet-other")
                vtext = v.text if v is not None else None
                if v is not None:
                    _residual_node(scan, part, v, (), False)
                    for child in v:
                        _generic(scan, part, child, set(), "worksheet-other")
                if inl is not None:
                    scan.unit(_text(inl), {"kind": "inline-string", **loc})
                    for ph in _kids(inl, "rPh"):
                        scan.unit(_text(ph, skip=()), {"kind": "inline-string-phonetic", **loc})
                    _generic(scan, part, inl, set(), "worksheet-other", _t_texts(inl))
                if t == "s":
                    if vtext and vtext.strip().isdigit():
                        sst_refs.setdefault(int(vtext), []).append((f"sheet{idx}!{ref}", vis))
                else:
                    s = c.get("s", "0")
                    scan.unit(vtext, {"kind": "formula-cache" if f is not None else "cell", **loc},
                              date_style=t == "n" and s.isdigit() and int(s) in date_xfs)
    _generic(scan, part, root, handled, "worksheet-other")


def _col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _walk_sst(scan, part, root, sst_refs):
    for i, si in enumerate(_kids(root, "si")):
        refs = sst_refs.get(i, [])
        vis = "unreferenced" if not refs else ("visible" if any(v == "visible" for _, v in refs) else refs[0][1])
        where = ",".join(r for r, _ in refs) or "unreferenced"
        scan.unit(_text(si), {"kind": "shared-string", "part": part, "where": where, "index": i, "visibility": vis})
        for ph in _kids(si, "rPh"):
            scan.unit(_text(ph, skip=()), {"kind": "shared-string-phonetic", "part": part, "where": where, "index": i})
    _generic(scan, part, root, set(), "xml", _t_texts(root))  # run properties such as font names


def _walk_comments(scan, part, root, sheet_idx):
    claimed = {}
    for cl in _kids(root, "commentList"):
        for c in _kids(cl, "comment"):
            loc = {"kind": "comment", "part": part, "where": c.get("ref", "")}
            if sheet_idx:
                loc["sheet"] = sheet_idx
            scan.unit(_text(c), loc)
            claimed.update(_t_texts(c))
    _generic(scan, part, root, set(), "xml", claimed)


def _walk_pivot_def(scan, part, root):
    claimed = {}
    for fi, cf in enumerate(e for e in root.iter() if local(e.tag) == "cacheField"):
        loc = {"kind": "pivot-cache-field-name", "part": part}
        scan.unit(cf.get("name"), {**loc, "where": f"field{fi}"})
        scan.unit(cf.get("caption"), {**loc, "where": f"field{fi}@caption"})
        claimed[cf] = {"name", "caption"}
        for si in _kids(cf, "sharedItems"):
            for attr in ("minValue", "maxValue", "minDate", "maxDate"):
                scan.unit(si.get(attr), {"kind": "pivot-cache-field-stats", "part": part, "where": f"field{fi}/{attr}"})
            claimed[si] = {"minValue", "maxValue", "minDate", "maxDate"}
            for ii, item in enumerate(si):
                loc = {"kind": "pivot-cache-shared-item", "part": part}
                scan.unit(item.get("v"), {**loc, "where": f"field{fi}/item{ii}"})
                scan.unit(item.get("c"), {**loc, "where": f"field{fi}/item{ii}@c"})   # item caption
                claimed[item] = {"v", "c"}
    # the rest (calculated-field formulas, group items, refreshedBy, source names) is checked generically
    _generic(scan, part, root, set(), "xml", claimed)


def _walk_pivot_records(scan, part, root):
    claimed = {}
    for ri, r in enumerate(_kids(root, "r")):
        for fi, item in enumerate(r):
            if local(item.tag) != "x":
                scan.unit(item.get("v"), {"kind": "pivot-cache-record", "part": part, "where": f"record{ri}/field{fi}"})
                claimed[item] = {"v"}
    _generic(scan, part, root, set(), "xml", claimed)


def _generic(scan, part, root, skip, kind, claimed=None):
    """Every text node, tail and attribute value outside the skipped subtrees.

    claimed maps an element to what a specialized walker already reported for it (attribute local names,
    "#text"), so nothing is reported twice. Index, count and id attributes (STRUCTURAL_ATTRS, and v on a
    pivot <x> index) are skipped: a structural number is not a known value even when the digits agree.
    """
    claimed = claimed or {}
    stack = [root]
    while stack:
        el = stack.pop()
        if el in skip:
            continue
        name, done = local(el.tag), claimed.get(el, ())
        if "#text" not in done:
            scan.unit(el.text, {"kind": kind, "part": part, "where": name})
        scan.unit(el.tail, {"kind": kind, "part": part, "where": name + "+tail"})
        for k, v in el.attrib.items():
            a = local(k)
            pivot_index = (el.tag == "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}x"
                           and k == "v" and bool(re.fullmatch(r"[0-9]+", v)))
            if (k != a or a not in done) and not _structural_attr(el, k, v) and not pivot_index:
                scan.unit(v, {"kind": kind, "part": part, "where": f"{name}@{a}"})
        stack.extend(el)


def _generic_all(scan, roots, done):
    for part, root in roots.items():
        if part not in done:
            _generic(scan, part, root, set(), "xml")


# ------------------------------------------------------------ verdict and output

def _finish(report, scan):
    strict = scan.strict
    if scan.fatal:
        scan.problems.insert(0, scan.fatal[1])
    complete = not (scan.fatal or scan.not_inspected or scan.problems or scan.limits_hit or (strict and scan.gaps))
    if scan.findings:
        verdict = "LEAK"   # a finding is certain whatever else was or was not inspected
    elif scan.fatal:
        verdict = scan.fatal[0]
    else:
        verdict = "CLEAN" if complete else "INCOMPLETE"
    truncated = "max_findings" in scan.limits_hit
    notes = []
    if truncated:
        notes.append(f"findings stopped at max_findings ({scan.limits['max_findings']}); the scan ended there, "
                     "so later parts were not checked")
    image_gaps = sum(str(g.get("reason", "")).startswith(("image:", "svg:")) for g in scan.gaps)
    if image_gaps:
        notes.append(f"{image_gaps} image part(s) not OCR'd: text drawn inside images was not checked"
                     + (" (strict mode: counted as incomplete)" if strict else ""))
    if scan._ambiguous_dates:
        notes.append(f"{len(scan._ambiguous_dates)} untyped numeric location(s) coincide with a known date serial; "
                     "the input does not establish whether they represent dates or ordinary numbers"
                     + (" (strict mode: counted as incomplete)" if strict else " (use strict mode to refuse ambiguity)"))
    if verdict == "CLEAN":
        notes.append("CLEAN means no listed value in the inspected content listed under coverage")
    report.update({
        "verdict": verdict,
        "exit_code": EXIT_CODES[verdict],
        "strict": strict,
        "notes": notes,
        "values_checked": [v.id for v in scan.values],
        "findings": scan.findings,
        "findings_truncated": truncated,
        "coverage": {
            "complete": complete,
            "parts_parsed": len(scan.parsed),
            "ocr_performed": False,
            "coverage_gaps": scan.gaps,
            "not_inspected": scan.not_inspected,
            "limits_hit": scan.limits_hit,
            "checked_kinds": CHECKED_KINDS,
        },
        "problems": scan.problems,
    })
    return redact(report, scan.values)


def redact(report, values):
    """Last-line guard: no known value, or a normalized or numeric form of one, may appear in a report.

    Any untrusted string (file and part names, locations, problems) that mentions a value through any form
    match() accepts, the XML-escaped form, or the integer inside longer text is replaced *as a whole* by
    [REDACTED:<ids>], so no partial or normalized form survives beside the token. Fields in STATIC_FIELDS
    hold only fixed tokens and are never changed; a value that equals such a fixed string (say "CLEAN")
    therefore stays visible there, which reveals nothing the tool's own schema does not already contain.
    Inside OPAQUE_FIELDS (JSON supplied by a third party) keys and numbers are checked as well.
    values: Value objects or (id, value) pairs.
    """
    vals = [v if isinstance(v, Value) else Value(*v) for v in values]

    def token(s):
        t = _Text(s)
        ids = [v.id for v in vals if v.mentioned_in(t)]
        return f"[REDACTED:{','.join(ids)}]" if ids else None

    def clean(x, opaque):
        if isinstance(x, str):
            return token(x) or x
        if opaque and isinstance(x, (int, float)) and not isinstance(x, bool):
            return token(str(x)) or x
        if isinstance(x, list):
            return [clean(i, opaque) for i in x]
        if isinstance(x, dict):
            out = {}
            for k, i in x.items():
                if not opaque and k in STATIC_FIELDS:
                    out[k] = i
                    continue
                nk = (token(k) or k) if opaque and isinstance(k, str) else k
                while nk in out:   # two keys redacted to the same token
                    nk += "+"
                out[nk] = clean(i, opaque or k in OPAQUE_FIELDS)
            return out
        return x
    return clean(report, False)


def format_text(report):
    lines = [f"XLSX-LeakBench verify {report['version']}",
             f"file: {report['file']}  sha256: {(report.get('sha256') or 'n/a')[:16]}",
             f"verdict: {report['verdict']} (exit {report['exit_code']})"]
    lines += [f"note: {n}" for n in report["notes"]]
    lines.append(f"findings: {len(report['findings'])}" + (" (truncated)" if report.get("findings_truncated") else ""))
    for f in report["findings"]:
        extra = "".join(f"  {k}={f[k]}" for k in ("sheet", "visibility") if k in f)
        lines.append(f"  [{f['value_id']}] {f['kind']} in {f['part']} at {f['where'] or '-'}  match={f['match']}{extra}")
    cov = report["coverage"]
    lines.append(f"coverage: {cov['parts_parsed']} XML parts parsed, {len(cov['coverage_gaps'])} gap(s), "
                 f"{len(cov['not_inspected'])} not fully inspected, OCR: no"
                 + (f", limits hit: {', '.join(cov['limits_hit'])}" if cov.get("limits_hit") else ""))
    for g in cov["coverage_gaps"]:
        lines.append(f"  gap: {g['part']}: {g['reason']}")
    for n in cov["not_inspected"]:
        lines.append(f"  not inspected: {n['part']}: {n['reason']}")
    for p in report["problems"]:
        lines.append(f"problem: {p}")
    return "\n".join(lines)
