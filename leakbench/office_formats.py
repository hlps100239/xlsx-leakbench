"""Conservative local Word/PowerPoint OPC inspection and literal safe-copy transformation.

No external resource resolution, Office execution, network, or raw values in reports.
A successful copy means only that explicit source literals were removed in the supported scope.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import os
import posixpath
import re
import stat
import shutil
import struct
import zlib
import tempfile
import unicodedata
from xml.dom import Node, minidom
from xml.parsers import expat
import zipfile

from .discovery import recognize, text_variants
from .fileio import open_regular, bounded_digest, stat_identity
from .zipguard import central_preflight, local_layout
from .risk import RULES

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
CP = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
EP = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
CUSTOM = "http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"
VT = "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"
DC = "http://purl.org/dc/elements/1.1/"
DCT = "http://purl.org/dc/terms/"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
THUMB_RT = "http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail"
PRINTER_RT = RT + "printerSettings"
PRINTER_CT = "application/vnd.openxmlformats-officedocument.presentationml.printerSettings"
_OPTIONAL_WARNINGS = {"THUMBNAIL_UNINSPECTED", "PRINTER_SETTINGS_UNINSPECTED"}
XMLNS = "http://www.w3.org/2000/xmlns/"
XML = "http://www.w3.org/XML/1998/namespace"
BIB = "http://schemas.openxmlformats.org/officeDocument/2006/bibliography"
DS = "http://schemas.openxmlformats.org/officeDocument/2006/customXml"
MAIN = {
    "docx": ("word/document.xml", W, "document", "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"),
    "pptx": ("ppt/presentation.xml", P, "presentation", "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"),
}
# Intentionally stricter than Excel's larger archive budget.
MAX_FILE = 100 * 2**20
MAX_TOTAL = 64 * 2**20
MAX_MEMBER = 16 * 2**20
MAX_PARTS = 2048
MAX_ELEMENTS = 250_000
MAX_DEPTH = 128
MAX_VALUE = 256
MAX_TARGETS = 1000
MAX_SCAN_CHARS = 64 * 2**20
MAX_MATCH_UNITS = 2_000_000_000
MAX_UNIT = 1 * 2**20
MAX_FINDINGS = 5000
_SAFE_THUMB = re.compile(r"^docProps/thumbnail\.(?:jpeg|jpg|png)$", re.I)
_SAFE_PRINTER = re.compile(r"^ppt/printerSettings/printerSettings[1-9][0-9]{0,4}\.bin$")
_SAFE_PART = re.compile(r"^[^\\\x00-\x1f\x7f?#%:]+$")
_TEXT_NAMES = {(W, "t"), (W, "delText"), (A, "t"), (P, "text")}
_PARAGRAPHS = {(W, "p"), (A, "p")}
_SAFE_METADATA = {
    CP: {"category", "contentStatus", "keywords", "lastModifiedBy", "version"},
    DC: {"creator", "title", "subject", "description", "identifier", "language"},
    EP: {"Company", "Manager", "HyperlinkBase", "Template"},
}
_SAFE_VT = {"lpstr", "lpwstr", "bstr"}
# Author/initial, bookmark, shape metadata and similar user text are scanned.
_SAFE_ATTRS = {
    (W, "comment"): {(W, "author"), (W, "initials")},
    (W, "ins"): {(W, "author")},
    (W, "del"): {(W, "author")},
    (W, "moveFrom"): {(W, "author")},
    (W, "moveTo"): {(W, "author")},
    (P, "cmAuthor"): {(None, "name"), (None, "initials")},
    (P, "cSld"): {(None, "name")},
    (P, "cNvPr"): {(None, "name"), (None, "descr"), (None, "title")},
    (A, "cNvPr"): {(None, "name"), (None, "descr"), (None, "title")},
}
_WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_SAFE_ATTRS[(_WP, "docPr")] = {(None, "name"), (None, "descr"), (None, "title")}
_NOTE = ("Only recognized textual candidates and supplied literal matches in supported OOXML are checked. "
         "Unknown identifiers, compressed or encoded data, and layout equivalence are not guaranteed. "
         "A verified copy is not approval to distribute.")
class OfficeFormatError(Exception):
    """Fixed safe code; never include document-controlled strings."""


def _err(code):
    raise OfficeFormatError(code)


def _q(el):
    return (el.namespaceURI, el.localName)


def _children(el):
    return [c for c in el.childNodes if c.nodeType == Node.ELEMENT_NODE]


def _walk(root):
    stack = [root]
    while stack:
        el = stack.pop()
        yield el
        stack.extend(reversed(_children(el)))


def _text_children(el):
    return [c for c in el.childNodes if c.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE)]


def _is_xml_text(s):
    return all(c in "\t\n\r" or 32 <= ord(c) <= 0xd7ff or 0xe000 <= ord(c) <= 0xfffd or 0x10000 <= ord(c) <= 0x10ffff for c in s)


def _known(values):
    if isinstance(values, str):
        _err("INVALID_TARGETS")
    if values is None:
        return ()
    result = []
    for index, v in enumerate(values):
        if index >= MAX_TARGETS:
            _err("TARGET_LIMIT")
        if not isinstance(v, str) or not 2 <= len(v) <= MAX_VALUE or not v.strip() or not _is_xml_text(v):
            _err("INVALID_TARGETS")
        if v not in result:
            result.append(v)
    return tuple(result)


def _regex(values):
    return re.compile("|".join(re.escape(s) for s in sorted(values, key=lambda s: (-len(s), s)))) if values else None


def _variants_match(s, rx, norm_rx):
    if rx is None:
        return set()
    matches = set(m.group(0) for m in rx.finditer(s))
    if not norm_rx:
        return matches
    for variant in text_variants(s):
        matches.update(m.group(0) for m in norm_rx.finditer(variant))
    return matches


def _kind(path):
    try:
        suffix = Path(path).suffix.lower().lstrip(".")
    except (TypeError, ValueError, OSError):
        return "unsupported"
    return suffix if suffix in MAIN else "unsupported"


def _report(fmt, blockers=(), *, findings=(), parts=0, count=0, removed=0, removed_printer=0, status=None, source_count=0):
    b = sorted(set(blockers))
    return {
        "format": fmt, "status": status or ("BLOCKED" if set(b) - _OPTIONAL_WARNINGS else
                                            "CANDIDATES" if findings else "BLOCKED" if b else "CLEAN"),
        "findings": list(findings), "coverage": {"complete": not b, "parts_checked": parts,
        "blockers": b, "safe_to_rewrite": not (set(b) - _OPTIONAL_WARNINGS)},
        "transformed_count": count, "removed_thumbnails": removed, "removed_printer_settings": removed_printer, "source_count": source_count,
        "note": _NOTE,
    }


def _parse_xml(raw):
    # A complete first pass prevents DOM allocations until size/depth are bounded.
    count = depth = 0
    xp = expat.ParserCreate(namespace_separator="|")
    def start(_name, attrs):
        nonlocal count, depth
        depth += 1
        count += 1 + len(attrs)
        if count > MAX_ELEMENTS or depth > MAX_DEPTH:
            _err("XML_LIMIT")
    def end(_name):
        nonlocal depth
        depth -= 1
    def forbidden(*_args):
        _err("XML_DTD_OR_ENTITY")
    def namespace(_prefix, _uri):
        nonlocal count
        count += 1
        if count > MAX_ELEMENTS:
            _err("XML_LIMIT")
    xp.StartElementHandler, xp.EndElementHandler = start, end
    xp.StartNamespaceDeclHandler = namespace
    xp.StartDoctypeDeclHandler = xp.EntityDeclHandler = xp.ExternalEntityRefHandler = forbidden
    try:
        xp.Parse(raw, True)
        dom = minidom.parseString(raw)
        return dom, count
    except OfficeFormatError:
        raise
    except Exception:
        _err("XML_MALFORMED")


def _rels_source(name):
    if name == "_rels/.rels":
        return ""
    d, b = posixpath.split(name)
    if not d.endswith("/_rels") or not b.endswith(".rels"):
        _err("RELATIONSHIP_LAYOUT")
    return posixpath.join(posixpath.dirname(d), b[:-5])


def _internal_target(name, target):
    if not target or not _SAFE_PART.fullmatch(target) or target.startswith("//") or target.endswith("/"):
        _err("RELATIONSHIP_TARGET")
    resolved = posixpath.normpath(target.lstrip("/") if target.startswith("/") else
                                  posixpath.join(posixpath.dirname(_rels_source(name)), target))
    if resolved.startswith("../") or resolved in ("", ".", "..") or resolved.startswith("/"):
        _err("RELATIONSHIP_TARGET")
    return resolved


def _semantic_tree(dom):
    """Canonical narrow comparison, rejecting hidden comments/PIs or extra attrs."""
    def node_repr(node):
        attrs = []
        namespaces = []
        for i in range(node.attributes.length):
            attr = node.attributes.item(i)
            if attr.namespaceURI == XMLNS:
                namespaces.append(attr.value)
            else:
                attrs.append((_q(attr), attr.value))
        contents = []
        for child in node.childNodes:
            if child.nodeType == Node.ELEMENT_NODE:
                contents.append(node_repr(child))
            elif child.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE) and not child.data.strip():
                continue
            else:
                _err("UNKNOWN_CUSTOM_XML_CONTENT")
        return (_q(node), tuple(sorted(attrs, key=repr)), tuple(sorted(set(namespaces))), tuple(contents))
    for child in dom.childNodes:
        if child is not dom.documentElement and not (child.nodeType == Node.TEXT_NODE and not child.data.strip()):
            _err("UNKNOWN_CUSTOM_XML_CONTENT")
    return node_repr(dom.documentElement)


def _empty_bibliography(xml, parts):
    """Allow only the exact content of python-docx's empty built-in bibliography.

    This is not a generic custom XML exemption: arbitrary XML, populated
    bibliographies and extra namespaces remain blockers. Known literals in
    even this template are still examined.
    """
    expected = {
        "customXml/item1.xml": '<b:Sources xmlns:b="'+BIB+'" xmlns="'+BIB+'" SelectedStyle="/APA.XSL" StyleName="APA"/>',
        "customXml/_rels/item1.xml.rels": '<Relationships xmlns="'+REL+'"><Relationship Id="rId1" Type="'+RT+'customXmlProps" Target="itemProps1.xml"/></Relationships>',
        "customXml/itemProps1.xml": '<ds:datastoreItem xmlns:ds="'+DS+'" ds:itemID="{EF278816-EC6F-A645-907D-7F25AECB1D4A}"><ds:schemaRefs><ds:schemaRef ds:uri="'+BIB+'"/></ds:schemaRefs></ds:datastoreItem>',
    }
    if set(expected) != {n for n in parts if n.lower().startswith("customxml/")}:
        return False
    try:
        return all(_semantic_tree(xml[n]) == _semantic_tree(minidom.parseString(raw)) for n, raw in expected.items())
    except (OfficeFormatError, KeyError):
        return False


def _read_member(stream, item):
    """Reject trailing compressed-stream data rather than treating it as clean."""
    if item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or item.flag_bits & ~0x080e:
        _err("ZIP_ENCRYPTED_OR_UNSUPPORTED")
    if item.compress_size > MAX_MEMBER + 65536:
        _err("ZIP_MEMBER_LIMIT")
    stream.seek(item.header_offset)
    header = stream.read(30)
    n, x = struct.unpack_from("<HH", header, 26)
    stream.seek(item.header_offset + 30 + n + x)
    data = stream.read(item.compress_size)
    if len(data) != item.compress_size:
        _err("ZIP_MEMBER_SIZE_MISMATCH")
    if item.compress_type == zipfile.ZIP_STORED:
        raw = data
    else:
        try:
            decoder = zlib.decompressobj(-15)
            raw = decoder.decompress(data, item.file_size + 1)
            if not decoder.eof or decoder.unconsumed_tail or decoder.unused_data:
                _err("ZIP_AMBIGUOUS_COMPRESSED_STREAM")
        except zlib.error:
            _err("ZIP_AMBIGUOUS_COMPRESSED_STREAM")
    if len(raw) != item.file_size or zlib.crc32(raw) & 0xffffffff != item.CRC:
        _err("ZIP_MEMBER_SIZE_OR_CRC")
    return raw


class _Package:
    def __init__(self, path, fmt):
        self.path = Path(path)
        self.fmt = fmt
        self.parts = {}
        self.xml = {}
        self.blockers = set()
        self.thumb = set()
        self.thumb_rels = []
        self.thumb_overrides = []
        self.printer = set()
        self.printer_rels = []
        self.optional_default_nodes = []
        self.printer_overrides = []
        self.digest = None
        if fmt not in MAIN:
            _err("UNSUPPORTED_FORMAT")
        try:
            with open_regular(path) as (f, info):
                if info.st_size > MAX_FILE or info.st_size < 22:
                    _err("FILE_SIZE_LIMIT_OR_INVALID")
                self.digest = bounded_digest(f, MAX_FILE, info)
                issue = central_preflight(f, info.st_size, MAX_PARTS)
                if issue:
                    _err("ZIP_ENVELOPE")
                f.seek(0)
                with zipfile.ZipFile(f, "r") as z:
                    fatal, extra = local_layout(z)
                    if fatal:
                        _err("ZIP_ENVELOPE")
                    if z.comment or extra:
                        self.blockers.add("ZIP_OPAQUE_METADATA")
                    seen = set()
                    total = 0
                    for item in z.infolist():
                        name = item.filename
                        key = unicodedata.normalize("NFC", name).casefold()
                        if (name.startswith("/") or name.endswith("/") or not _SAFE_PART.fullmatch(name)
                                or any(seg in ("", ".", "..") for seg in name.split("/")) or key in seen):
                            _err("ZIP_UNSAFE_OR_DUPLICATE_NAME")
                        seen.add(key)
                        if (item.flag_bits & 1 or stat.S_ISLNK(item.external_attr >> 16)):
                            _err("ZIP_ENCRYPTED_OR_UNSUPPORTED")
                        if item.comment or item.extra:
                            self.blockers.add("ZIP_OPAQUE_METADATA")
                        if item.file_size > MAX_MEMBER or (item.file_size > 2**20 and item.file_size > 200*max(1, item.compress_size)):
                            _err("ZIP_MEMBER_LIMIT")
                        total += item.file_size
                        if total > MAX_TOTAL:
                            _err("ZIP_TOTAL_LIMIT")
                        raw = _read_member(f, item)
                        self.parts[name] = raw
                if bounded_digest(f, MAX_FILE, info) != self.digest:
                    _err("SOURCE_CHANGED")
        except OfficeFormatError:
            raise
        except Exception:
            _err("UNREADABLE_OR_MALFORMED_PACKAGE")
        self._parse()

    def _parse(self):
        elements = 0
        if "[Content_Types].xml" not in self.parts or "_rels/.rels" not in self.parts:
            _err("MISSING_PACKAGE_ROOT")
        for name, raw in self.parts.items():
            low = name.lower()
            printer_name = self.fmt == "pptx" and bool(_SAFE_PRINTER.fullmatch(name))
            if ((low.endswith(".bin") and not printer_name) or "/embeddings/" in low or "vbaproject" in low or
                    low.startswith("_xmlsignatures/")):
                self.blockers.add("MACRO_EMBEDDED_SIGNATURE_OR_CUSTOM_XML")
            if low.endswith((".xml", ".rels")):
                dom, count = _parse_xml(raw)
                self.xml[name] = dom
                elements += count
                if elements > MAX_ELEMENTS:
                    _err("XML_TOTAL_LIMIT")
            elif not _SAFE_THUMB.fullmatch(name) and not printer_name:
                self.blockers.add("OPAQUE_OR_UNSUPPORTED_PART")
        if any(n.lower().startswith("customxml/") for n in self.parts) and not _empty_bibliography(self.xml, self.parts):
            self.blockers.add("MACRO_EMBEDDED_SIGNATURE_OR_CUSTOM_XML")
        root = self.xml["[Content_Types].xml"].documentElement
        if _q(root) != (CT, "Types"):
            _err("CONTENT_TYPE_LAYOUT")
        defaults, overrides = {}, {}
        for el in _children(root):
            if _q(el) == (CT, "Default"):
                key, val = el.getAttribute("Extension").lower(), el.getAttribute("ContentType")
                if not key or key in defaults or not val:
                    _err("CONTENT_TYPE_LAYOUT")
                defaults[key] = val
                if key in ("bin", "jpeg", "jpg", "png"):
                    self.optional_default_nodes.append((key, el))
            elif _q(el) == (CT, "Override"):
                key, val = el.getAttribute("PartName"), el.getAttribute("ContentType")
                if not key.startswith("/") or key[1:] not in self.parts or key[1:] in overrides or not val:
                    _err("CONTENT_TYPE_LAYOUT")
                overrides[key[1:]] = val
                if _SAFE_THUMB.fullmatch(key[1:]):
                    self.thumb_overrides.append(el)
                if self.fmt == "pptx" and _SAFE_PRINTER.fullmatch(key[1:]):
                    self.printer_overrides.append(el)
            else:
                _err("CONTENT_TYPE_LAYOUT")
        main, ns, local, typ = MAIN[self.fmt]
        if main not in self.xml or overrides.get(main) != typ or _q(self.xml[main].documentElement) != (ns, local):
            _err("FORMAT_MAIN_MISMATCH")
        for name in self.parts:
            if name == "[Content_Types].xml":
                continue
            ct = overrides.get(name, defaults.get(name.rsplit(".", 1)[-1].lower()))
            if not ct:
                _err("UNDECLARED_PACKAGE_PART")
            if any(x in ct.lower() for x in ("macroenabled", "vbaproject", "digital-signature", "oleobject", "encrypted")):
                self.blockers.add("MACRO_EMBEDDED_SIGNATURE_OR_CUSTOM_XML")
            # Any custom MIME encoding hidden inside an XML suffix is not certified.
            if name in self.xml and not (ct.lower().endswith("+xml") or ct.lower() in ("text/xml", "application/xml")):
                self.blockers.add("UNSUPPORTED_XML_CONTENT_TYPE")
        mains = []
        thumb_refcounts = Counter()
        printer_refcounts = Counter()
        relations_by_source = {}
        for name, dom in self.xml.items():
            if not name.lower().endswith(".rels"):
                continue
            if not name.endswith(".rels"):
                _err("RELATIONSHIP_LAYOUT")
            if _q(dom.documentElement) != (REL, "Relationships"):
                _err("RELATIONSHIP_LAYOUT")
            source = _rels_source(name)
            if source and source not in self.parts:
                _err("RELATIONSHIP_SOURCE")
            ids = set()
            relations_by_source[source] = ids
            for el in _children(dom.documentElement):
                if _q(el) != (REL, "Relationship"):
                    _err("RELATIONSHIP_LAYOUT")
                rid, rtype, rtarget = (el.getAttribute(k) for k in ("Id", "Type", "Target"))
                if not rid or not rtype or not rtarget or rid in ids:
                    _err("RELATIONSHIP_LAYOUT")
                ids.add(rid)
                if rtype.rsplit("/", 1)[-1].lower() in {
                    "oleobject", "package", "vbaproject", "attachedtemplate",
                    "control", "externallink", "afchunk", "webextension",
                }:
                    self.blockers.add("ACTIVE_OR_EMBEDDED_RELATIONSHIP")
                mode = el.getAttribute("TargetMode")
                if mode == "External":
                    self.blockers.add("EXTERNAL_RELATIONSHIP")
                    continue
                if mode not in ("", "Internal"):
                    _err("RELATIONSHIP_LAYOUT")
                target = _internal_target(name, rtarget)
                if target not in self.parts:
                    _err("MISSING_RELATIONSHIP_TARGET")
                if rtype == RT+"officeDocument":
                    if name != "_rels/.rels":
                        _err("RELATIONSHIP_LAYOUT")
                    mains.append(target)
                if self.fmt == "pptx" and _SAFE_PRINTER.fullmatch(target):
                    printer_refcounts[target] += 1
                    if name == "ppt/_rels/presentation.xml.rels" and rtype == PRINTER_RT:
                        self.printer.add(target)
                        self.printer_rels.append((rid, target, rtarget, el))
                    else:
                        self.blockers.add("OPAQUE_OR_UNSUPPORTED_PART")
                elif rtype == PRINTER_RT and self.fmt == "pptx":
                    self.blockers.add("OPAQUE_OR_UNSUPPORTED_PART")
                if _SAFE_THUMB.fullmatch(target):
                    thumb_refcounts[target] += 1
                    if name == "_rels/.rels" and rtype == THUMB_RT:
                        self.thumb.add(target)
                        self.thumb_rels.append(el)
                    else:
                        self.blockers.add("OPAQUE_OR_UNSUPPORTED_PART")
        if mains != [main]:
            _err("FORMAT_MAIN_RELATIONSHIP")
        # Validate explicit relationship ID references in ordinary XML.
        # Source-local IDs can repeat across different parts; never use a
        # global set that would conceal a dangling reference.
        for name, dom in self.xml.items():
            if name.endswith(".rels"):
                continue
            allowed = relations_by_source.get(name, set())
            for el in _walk(dom.documentElement):
                for i in range(el.attributes.length):
                    a = el.attributes.item(i)
                    if a.namespaceURI == RT[:-1] and a.localName in ("id", "embed", "link") and a.value not in allowed:
                        _err("MISSING_EXPLICIT_RELATIONSHIP")
        for part in self.parts:
            if _SAFE_THUMB.fullmatch(part):
                ct = overrides.get(part, defaults.get(part.rsplit(".", 1)[-1].lower()))
                if part not in self.thumb or thumb_refcounts[part] != 1 or ct not in ("image/jpeg", "image/png"):
                    self.blockers.add("OPAQUE_OR_UNSUPPORTED_PART")
                # Require image magic, not a renamed opaque container or macro.
                elif not (self.parts[part].startswith(b"\xff\xd8\xff") if ct == "image/jpeg" else
                          self.parts[part].startswith(b"\x89PNG\r\n\x1a\n")):
                    self.blockers.add("OPAQUE_OR_UNSUPPORTED_PART")
        if self.thumb:
            self.blockers.add("THUMBNAIL_UNINSPECTED")
        self._validate_optional_printer(defaults, overrides, printer_refcounts)
        # Known fields are dynamic/structural and can reconstruct other values.
        for dom in self.xml.values():
            for el in _walk(dom.documentElement):
                if _q(el) in {(W, "instrText"), (W, "delInstrText"), (W, "fldSimple"), (W, "dataBinding")}:
                    self.blockers.add("DYNAMIC_FIELD_OR_BINDING")
                # Foreign XML extensions may carry encoded material.
                if _q(el) not in _TEXT_NAMES and any(re.fullmatch(r"[A-Za-z0-9+/=_-]{512,}", n.data.strip()) for n in _text_children(el)):
                    self.blockers.add("OPAQUE_XML_PAYLOAD")

    def _validate_optional_printer(self, defaults, overrides, counts):
        """Only the optional implicit PresentationML printer-settings part.

        ECMA-376 Part 1 §15.2.14 permits at most one, implicitly related from
        Presentation; the printer part has no relationships of its own.
        Require exact type/path, one inbound edge and no explicit r:id usage.
        This is not a generic removal mechanism for any .bin part.
        """
        possible = {p for p in self.parts if self.fmt == "pptx" and _SAFE_PRINTER.fullmatch(p)}
        if not possible:
            return
        if len(possible) != 1 or possible != self.printer or len(self.printer_rels) != 1:
            self.blockers.add("OPAQUE_OR_UNSUPPORTED_PART")
            return
        rid, target, rtarget, _ = self.printer_rels[0]
        # Reject ambiguous or unsupported content declaration, outbound
        # relationship part (even empty), multiple references or wrong MIME.
        base, filename = posixpath.split(target)
        relation_part = posixpath.join(base, "_rels", filename + ".rels")
        if (counts[target] != 1 or overrides.get(target, defaults.get("bin")) != PRINTER_CT or
                relation_part in self.parts):
            self.blockers.add("OPAQUE_OR_UNSUPPORTED_PART")
            return
        # Printer is implicit: presentation XML must not refer to the rid
        # explicitly. Reject direct path references anywhere else as well.
        for name, dom in self.xml.items():
            if name in ("[Content_Types].xml", "ppt/_rels/presentation.xml.rels"):
                continue
            for element in _walk(dom.documentElement):
                for i in range(element.attributes.length):
                    val = element.attributes.item(i).value
                    if (name == "ppt/presentation.xml" and val == rid) or target in val or rtarget in val:
                        self.blockers.add("OPAQUE_OR_UNSUPPORTED_PART")
                        return
                for n in _text_children(element):
                    if target in n.data or rtarget in n.data or (name == "ppt/presentation.xml" and n.data.strip() == rid):
                        self.blockers.add("OPAQUE_OR_UNSUPPORTED_PART")
                        return
        self.blockers.add("PRINTER_SETTINGS_UNINSPECTED")


    def verify_source(self):
        try:
            with open_regular(self.path) as (f, info):
                if bounded_digest(f, MAX_FILE, info) != self.digest:
                    _err("SOURCE_CHANGED")
        except OfficeFormatError:
            raise
        except Exception:
            _err("SOURCE_CHANGED")

    def remove_optional_caches(self):
        removed = self.thumb | self.printer
        for node in self.thumb_rels:
            node.parentNode.removeChild(node)
        for _, _, _, node in self.printer_rels:
            node.parentNode.removeChild(node)
        for node in self.thumb_overrides + self.printer_overrides:
            if node.getAttribute("PartName")[1:] in removed:
                node.parentNode.removeChild(node)
        removed_extensions = {name.rsplit(".", 1)[-1].lower() for name in removed}
        for extension, node in self.optional_default_nodes:
            if extension in removed_extensions and not any(name.lower().endswith("."+extension) for name in self.parts if name not in removed):
                node.parentNode.removeChild(node)
        return len(self.thumb), len(self.printer)

    def write(self, stage):
        with zipfile.ZipFile(stage, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for name in self.parts:
                if name not in (self.thumb | self.printer):
                    # Keep unchanged XML bytes where possible? DOM serialization is
                    # deliberately used only on changed parts below via _changed.
                    raw = (self.xml[name].toxml(encoding="UTF-8") if name in self.changed else self.parts[name])
                    z.writestr(name, raw)

    changed: set  # per instance set by transform


def _bucket(name):
    # Fixed category only, never the actual member name.
    n = name.lower()
    if n.startswith("docprops/"):
        return "metadata"
    if "/comments" in n or "/comment" in n:
        return "comments"
    if "/notes" in n:
        return "speaker_notes"
    if "/header" in n or "/footer" in n:
        return "header_footer"
    if "/slidemaster" in n or "/slidelayout" in n:
        return "master_layout"
    if n.endswith(".rels") or n == "[content_types].xml":
        return "package_structure"
    return "content"


def _paragraph_group(el):
    """Group text nodes in paragraph, but never join across nested paragraphs."""
    result = []
    stack = list(reversed(_children(el)))
    while stack:
        c = stack.pop()
        if _q(c) in _PARAGRAPHS:
            continue
        if _q(c) in _TEXT_NAMES:
            result.extend(_text_children(c))
        else:
            stack.extend(reversed(_children(c)))
    return result


def _safe_text(el):
    ns, local = _q(el)
    if (ns, local) in _TEXT_NAMES or local in _SAFE_METADATA.get(ns, set()):
        return True
    # Only actual docProps custom-property string values, never arbitrary vt nodes.
    if ns == VT and local in _SAFE_VT:
        parent = el.parentNode
        while parent is not None and parent.nodeType == Node.ELEMENT_NODE:
            if _q(parent) == (CUSTOM, "property") or parent.namespaceURI == EP:
                return True
            if parent.namespaceURI != VT:
                break
            parent = parent.parentNode
    return False


def _typed_numbering_id(nodes, name):
    # CT_LongHexNumber template IDs in the actual Word numbering part are
    # 32-bit internal hexadecimal labels, not ordinary numeric text. This
    # exemption is automatic-only. Exact known-value scans still inspect it.
    if name != "word/numbering.xml" or isinstance(nodes, str) or len(nodes) != 1:
        return False
    n = nodes[0]
    return (n.nodeType == Node.ATTRIBUTE_NODE and _q(n) == (W, "val")
            and _q(n.ownerElement) in {(W, "tmpl"), (W, "nsid")}
            and bool(re.fullmatch(r"[A-Fa-f0-9]{8}", n.value)))


def _context_name(nodes):
    if isinstance(nodes, str) or not nodes:
        return False
    n = nodes[0]
    if n.nodeType == Node.ATTRIBUTE_NODE:
        return _q(n) in {(W, "author"), (W, "initials"), (None, "initials")} or (
            _q(n) == (None, "name") and _q(n.ownerElement) == (P, "cmAuthor"))
    parent = n.parentNode
    return parent is not None and parent.nodeType == Node.ELEMENT_NODE and _q(parent) in {
        (DC, "creator"), (CP, "lastModifiedBy"), (EP, "Manager"), (EP, "Company")
    }


def _aggregate_text(dom, compact=False):
    stack = [dom]
    data = []
    while stack:
        node = stack.pop()
        if node.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE):
            if not compact or node.data.strip() or (
                node.parentNode.nodeType == Node.ELEMENT_NODE and _q(node.parentNode) in _TEXT_NAMES
            ):
                data.append(node.data)
        stack.extend(reversed(node.childNodes))
    return "".join(data)


def _units(pkg):
    # kind, list of text or attribute nodes (or immutable string), rewritable, part.
    for name, dom in pkg.xml.items():
        bucket = _bucket(name)
        assigned = set()
        for el in _walk(dom.documentElement):
            if _q(el) not in _PARAGRAPHS:
                continue
            group = _paragraph_group(el)
            if group:
                assigned.update(id(n) for n in group)
                yield bucket, group, True, name
        # DOM tree iteration includes comments, PIs outside the root as well.
        stack = [dom]
        while stack:
            node = stack.pop()
            if node.nodeType == Node.ELEMENT_NODE:
                yield "package_structure", node.tagName, False, name
                if node.namespaceURI:
                    yield "package_structure", node.namespaceURI, False, name
                for i in range(node.attributes.length):
                    attr = node.attributes.item(i)
                    yield "package_structure", attr.name, False, name
                    attr_safe = _q(attr) in _SAFE_ATTRS.get(_q(node), ())
                    yield bucket if attr_safe else "package_structure", [attr], attr_safe, name
                own = [n for n in _text_children(node) if id(n) not in assigned]
                if own:
                    yield bucket, own, _safe_text(node), name
            elif node.nodeType == Node.COMMENT_NODE:
                # Comments can be removed/replaced without structural references.
                yield "xml_comment", [node], True, name
            elif node.nodeType == Node.PROCESSING_INSTRUCTION_NODE:
                yield "package_structure", node.target, False, name
                yield "package_structure", node.data, False, name
            stack.extend(reversed(node.childNodes))
    for name in pkg.parts:
        yield "package_structure", name, False, name
    yield "filename", pkg.path.name, False, None


def _node_text(n):
    return n.value if n.nodeType == Node.ATTRIBUTE_NODE else n.data


def _unit_text(nodes):
    return nodes if isinstance(nodes, str) else "".join(_node_text(n) for n in nodes)


class _Budget:
    def __init__(self, targets):
        self.chars, self.match_work = 0, 0
        self.targets = max(1, targets)
    def count(self, s):
        self.chars += len(s)
        self.match_work += len(s)*self.targets
        if len(s) > MAX_UNIT or self.chars > MAX_SCAN_CHARS or self.match_work > MAX_MATCH_UNITS:
            _err("SCAN_BUDGET")


def _analyze(pkg, known):
    known_rx = _regex(known)
    norm_rx = _regex(tuple(set(unicodedata.normalize("NFKC", v) for v in known)))
    # Preserve exact provided key even if normalized match found only in variant.
    normalized_to_source = defaultdict(set)
    for value in known:
        normalized_to_source[unicodedata.normalize("NFKC", value)].add(value)
    candidates, findings = set(), Counter()
    observed = defaultdict(set)
    hits = 0
    budget = _Budget(len(known))
    for bucket, nodes, can_edit, name in _units(pkg):
        s = _unit_text(nodes)
        if not s:
            continue
        budget.count(s)
        matched = set()
        for m in _variants_match(s, known_rx, norm_rx):
            vals = normalized_to_source.get(unicodedata.normalize("NFKC", m), {m})
            for val in vals:
                matched.add(("known_value", val))
        # Skip recognizer for fixed XML QNames/URI labels only when not an
        # actual source attribute; known values still check every unit above.
        # All strings, including attributes, names, and paths are recognized.
        for kind, val in (() if _typed_numbering_id(nodes, name) else recognize(s)):
            if kind in ("credential_incomplete", "private_key_marker"):
                pkg.blockers.add("UNSUPPORTED_CREDENTIAL")
                continue
            if not 2 <= len(val) <= MAX_VALUE:
                pkg.blockers.add("UNSUPPORTED_CANDIDATE_LENGTH")
                continue
            matched.add((kind, val))
        if _context_name(nodes):
            value = s.strip()
            if value and value != "REDACTED":
                if 2 <= len(value) <= MAX_VALUE:
                    matched.add(("person_name_context", value))
                elif len(value) > MAX_VALUE:
                    pkg.blockers.add("UNSUPPORTED_CANDIDATE_LENGTH")
        for kind, val in matched:
            candidates.add(val)
            observed[name].add(val)
            hits += 1
            findings[(bucket, kind)] += 1
            if len(candidates) > MAX_TARGETS or hits > MAX_FINDINGS:
                _err("CANDIDATE_BUDGET")
            if not can_edit and bucket != "filename":
                pkg.blockers.add("UNREWRITABLE_STRUCTURAL_CANDIDATE")
            # Normalized/escaped candidates that aren't exact literals are
            # detectable but not transformed, except filename itself.
            if val not in s and bucket != "filename":
                pkg.blockers.add("UNREWRITABLE_ENCODED_CANDIDATE")
    # Check text split by unexpected structural boundaries independently of
    # rewrite groups. Candidates found only in these projections are not
    # rewritten; report the blocker. Known candidate retained elsewhere after
    # rewrite is also refused by the independent postcheck.
    for name, dom in pkg.xml.items():
        for s in dict.fromkeys((_aggregate_text(dom), _aggregate_text(dom, compact=True))):
            if not s:
                continue
            budget.count(s)
            cross = {(kind, val) for kind, val in recognize(s) if kind in {
                "email", "tw_personal_id", "tw_mobile", "aws_access_key", "github_token",
                "openai_anthropic_key", "google_api_key", "slack_token", "stripe_key", "jwt",
                "private_key_marker", "credential_incomplete"}}
            for m in _variants_match(s, known_rx, norm_rx):
                for val in normalized_to_source.get(unicodedata.normalize("NFKC", m), {m}):
                    cross.add(("known_value", val))
            for kind, val in cross:
                if kind in ("credential_incomplete", "private_key_marker"):
                    pkg.blockers.add("UNSUPPORTED_CREDENTIAL")
                elif (val not in observed[name] and 2 <= len(val) <= MAX_VALUE and
                      not (kind != "known_value" and any(other in val for other in observed[name]))):
                    candidates.add(val)
                    findings[("cross_structure", kind)] += 1
                    hits += 1
                    pkg.blockers.add("UNREWRITABLE_CROSS_STRUCTURE_CANDIDATE")
                    if len(candidates) > MAX_TARGETS or hits > MAX_FINDINGS:
                        _err("CANDIDATE_BUDGET")
    rows = [{"part": part, "category": kind,
             "score": 100 if kind == "known_value" else RULES.get(kind, (40, ""))[0],
             "occurrences": count} for (part, kind), count in sorted(findings.items())]
    return tuple(sorted(candidates)), rows


def inspect_document(path, *, known_values=()):
    fmt = _kind(path)
    try:
        pkg = _Package(path, fmt)
        _, rows = _analyze(pkg, _known(known_values))
        pkg.verify_source()
        return _report(fmt, pkg.blockers, findings=rows, parts=len(pkg.xml))
    except OfficeFormatError as e:
        return _report(fmt, [str(e)])
    except Exception:
        return _report(fmt, ["INSPECTION_FAILED"])


def extract_candidate_values(path, *, known_values=()):
    """Local-only helper: never serialize, log, display or send its returned literals."""
    fmt = _kind(path)
    try:
        pkg = _Package(path, fmt)
        values, _ = _analyze(pkg, _known(known_values))
        pkg.verify_source()
        if set(pkg.blockers) - _OPTIONAL_WARNINGS:
            _err("INSPECTION_BLOCKED")
        return values
    except OfficeFormatError:
        raise
    except Exception:
        _err("INSPECTION_FAILED")


def _literal_mapping(replacements):
    if not isinstance(replacements, dict) or not replacements:
        _err("EMPTY_OR_INVALID_REPLACEMENTS")
    keys = _known(replacements)
    if len(keys) != len(replacements):
        _err("INVALID_REPLACEMENTS")
    normalized_keys = [unicodedata.normalize("NFKC", key) for key in keys]
    if len(set(normalized_keys)) != len(keys):
        _err("AMBIGUOUS_NORMALIZED_TARGETS")
    raw, norm = _regex(keys), _regex(normalized_keys)
    for key, value in replacements.items():
        if not isinstance(value, str) or not value or len(value) > MAX_VALUE or not _is_xml_text(value):
            _err("INVALID_REPLACEMENTS")
        if _variants_match(value, raw, norm):
            _err("REPLACEMENT_CONTAINS_SOURCE")
    return raw, norm


def _set_node(node, value):
    if node.nodeType == Node.ATTRIBUTE_NODE:
        node.value = value
    else:
        if node.nodeType == Node.COMMENT_NODE and ("--" in value or value.endswith("-")):
            _err("UNSAFE_XML_COMMENT_REPLACEMENT")
        if node.nodeType == Node.CDATA_SECTION_NODE and "]]>" in value:
            _err("UNSAFE_CDATA_REPLACEMENT")
        node.data = value
        # OOXML run whitespace may be stripped by Office without xml:space.
        parent = node.parentNode
        if parent and parent.nodeType == Node.ELEMENT_NODE and _q(parent) in _TEXT_NAMES and value.strip() != value:
            parent.setAttributeNS(XML, "xml:space", "preserve")


def _replace_nodes(nodes, regex, mapping):
    strings = [_node_text(n) for n in nodes]
    s = "".join(strings)
    matches = list(regex.finditer(s))
    if not matches:
        return Counter()
    # Apply matches in reverse offset order, moving replacements spanning
    # formatting runs into the first affected run and preserving other runs.
    starts = []
    offset = 0
    for text in strings:
        starts.append(offset); offset += len(text)
    from bisect import bisect_right
    out = Counter()
    for m in reversed(matches):
        a, b = m.span()
        i = bisect_right(starts, a)-1
        j = bisect_right(starts, b-1)-1
        # Multiple empty text nodes can share a start; find nonempty carrier.
        while i < len(strings)-1 and not strings[i]:
            i += 1
        while j > 0 and not strings[j]:
            j -= 1
        replacement = mapping[m.group()]
        ia, jb = a-starts[i], b-starts[j]
        if i == j:
            strings[i] = strings[i][:ia] + replacement + strings[i][jb:]
        else:
            strings[i] = strings[i][:ia] + replacement
            for k in range(i+1, j):
                strings[k] = ""
            strings[j] = strings[j][jb:]
        out[m.group()] += 1
    for node, value in zip(nodes, strings):
        if value != _node_text(node):
            _set_node(node, value)
    return out


def _verify_residual(pkg, regex, normalized_regex, target_count):
    """Independent Expat event-based postcheck, no DOM rewrite-unit reuse."""
    budget = _Budget(target_count)
    def checked(s):
        if s:
            budget.count(s)
            if _variants_match(s, regex, normalized_regex):
                _err("POSTCHECK_RESIDUE")
    for name, raw in pkg.parts.items():
        checked(name)
        if name not in pkg.xml:
            _err("POSTCHECK_UNSCANNED_PART")
        # Includes lexical prefix/name markup and encoded plain XML. It may
        # conservatively block textual matches in fixed schema strings.
        for encoding in ("utf-8", "utf-16-le", "utf-16-be"):
            if encoding == "utf-8" or raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                decoded = raw.decode(encoding, errors="replace")
                # Independent XML event stream below covers escaped text and
                # entities. This pass is only used for bytewise known literals;
                # bounded member length remains enforced by package parser.
                for offset in range(0, len(decoded), MAX_UNIT-MAX_VALUE):
                    chunk = decoded[offset:offset+MAX_UNIT]
                    budget.count(chunk)
                    if regex.search(chunk):
                        _err("POSTCHECK_RESIDUE")
        xp = expat.ParserCreate(namespace_separator="|")
        xp.namespace_prefixes = True
        stack = []
        aggregate = []
        compact_aggregate = []
        paragraph_stack = []
        current_tags = []
        def start(tag, attrs):
            checked(tag)
            stack.append([])
            current_tags.append(tag)
            if tuple(tag.split("|")[:2]) in _PARAGRAPHS:
                paragraph_stack.append((len(stack), []))
            for k, v in attrs.items():
                checked(k); checked(v)
        def chars(s):
            if stack:
                stack[-1].append(s)
            aggregate.append(s)
            if s.strip() or (current_tags and tuple(current_tags[-1].split("|")[:2]) in _TEXT_NAMES):
                compact_aggregate.append(s)
            for _, buf in paragraph_stack:
                buf.append(s)
        def end(_tag):
            checked("".join(stack.pop()))
            current_tags.pop()
            if paragraph_stack and paragraph_stack[-1][0] == len(stack)+1:
                checked("".join(paragraph_stack.pop()[1]))
        xp.StartElementHandler = start
        xp.EndElementHandler = end
        xp.CharacterDataHandler = chars
        xp.CommentHandler = checked
        xp.ProcessingInstructionHandler = lambda target, data: (checked(target), checked(data))
        xp.StartNamespaceDeclHandler = lambda prefix, uri: (checked(prefix), checked(uri))
        xp.StartDoctypeDeclHandler = lambda *_: _err("XML_DTD_OR_ENTITY")
        try:
            xp.Parse(raw, True)
        except OfficeFormatError:
            raise
        except Exception:
            _err("POSTCHECK_XML_MALFORMED")
        # Across paragraph/run splitting. Oversize parts are safely refused.
        checked("".join(aggregate))
        checked("".join(compact_aggregate))


def transform_document(path, out, *, replacements, remove_printer_settings=False):
    """Apply only caller-approved literal mappings; create a new verified copy.

    Original untouched; output path must not exist. Restoring a token to its
    original text is possible with reversed exact mapping, not byte-perfect
    restoration of original per-run formatting.
    """
    fmt = _kind(path)
    stage = None
    published_stage = None
    private_dir = None
    try:
        out = Path(out)
        if _kind(out) != fmt or fmt not in MAIN:
            _err("OUTPUT_FORMAT_MISMATCH")
        if os.path.lexists(out):
            _err("OUTPUT_EXISTS")
        raw, norm = _literal_mapping(replacements)
        pkg = _Package(path, fmt)
        if set(pkg.blockers) - _OPTIONAL_WARNINGS:
            return _report(fmt, pkg.blockers, parts=len(pkg.xml))
        if pkg.printer and remove_printer_settings is not True:
            return _report(fmt, set(pkg.blockers) | {"PRINTER_SETTINGS_REMOVAL_NOT_APPROVED"}, parts=len(pkg.xml))
        # Do not invoke automatic recognition here: placeholders in credential
        # contexts are intentionally candidates; exact maps can be selective.
        pkg.changed = set()
        count = Counter()
        budget = _Budget(len(replacements))
        filename_matches = set()
        for bucket, nodes, safe, name in _units(pkg):
            s = _unit_text(nodes)
            if not s:
                continue
            budget.count(s)
            targets = _variants_match(s, raw, norm)
            if not targets:
                continue
            if bucket == "filename":
                # Never embed supplied private data into the created filename.
                for v in replacements:
                    if v in s or unicodedata.normalize("NFKC", v) in targets:
                        filename_matches.add(v)
                continue
            if not safe:
                _err("UNREWRITABLE_STRUCTURAL_TARGET")
            changed = _replace_nodes(nodes, raw, replacements)
            if not changed:
                _err("UNREWRITABLE_ENCODED_TARGET")
            count.update(changed)
            pkg.changed.add(name)
        # A supplied target not observed anywhere cannot be certified as
        # transformed. Overlaps that leave residues are caught independently.
        if set(replacements) - set(count) - filename_matches:
            _err("TARGET_NOT_OBSERVED")
        if _variants_match(out.name, raw, norm):
            _err("OUTPUT_FILENAME_RESIDUE")
        removed, removed_printer = pkg.remove_optional_caches()
        if removed or removed_printer:
            pkg.changed.add("[Content_Types].xml")
        if removed:
            pkg.changed.add("_rels/.rels")
        if removed_printer:
            pkg.changed.add("ppt/_rels/presentation.xml.rels")
        # Never write an unverified candidate into the destination folder;
        # that folder may be automatically synced. Stage first in local temp.
        private_dir = tempfile.TemporaryDirectory(prefix="leakbench-office-private-")
        stage = Path(private_dir.name) / ("stage" + out.suffix)
        pkg.write(stage)
        verified = _Package(stage, fmt)
        if verified.blockers:
            return _report(fmt, verified.blockers, parts=len(verified.xml))
        _verify_residual(verified, raw, norm, len(replacements))
        verified.verify_source()
        pkg.verify_source()
        fd, tmp = tempfile.mkstemp(prefix=".leakbench-office-verified-", suffix=out.suffix, dir=out.parent)
        published_stage = Path(tmp)
        with os.fdopen(fd, "wb") as output_file, open_regular(stage) as (source_file, source_info):
            if source_info.st_size > MAX_FILE:
                _err("FILE_SIZE_LIMIT_OR_INVALID")
            shutil.copyfileobj(source_file, output_file, 1 << 20)
        with open_regular(published_stage) as (check, check_info):
            if bounded_digest(check, MAX_FILE, check_info) != verified.digest:
                _err("POSTCHECK_COPY_CHANGED")
        pkg.verify_source()
        os.link(published_stage, out)
        return _report(fmt, status="VERIFIED_COPY_CREATED", parts=len(verified.xml),
                       count=sum(count.values()), removed=removed, removed_printer=removed_printer, source_count=len(set(count)|filename_matches))
    except OfficeFormatError as e:
        return _report(fmt, [str(e)])
    except Exception:
        return _report(fmt, ["TRANSFORM_FAILED"])
    finally:
        if published_stage is not None:
            try: published_stage.unlink()
            except OSError: pass
        if private_dir is not None:
            try: private_dir.cleanup()
            except OSError: pass
