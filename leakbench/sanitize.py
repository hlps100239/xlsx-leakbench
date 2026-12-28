"""Lossless lexical patching of an explicit subset of XLSX structures.

No workbook libraries, macros, external resolution or network. Never overwrites,
never publishes a candidate copy without a separate residual scan and OPC validation.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
from urllib.parse import unquote
import zipfile
import xml.parsers.expat as expat
from xml.sax.saxutils import escape

from .discovery import analyze, recognize, text_variants, PRIVACY_LIMITS
from .verify import (
    DEFAULT_LIMITS, Scan, Value, UsageError, _Stop, _scan_zip, _read_member,
    check_values, verify, _text, literal_formula_result,
)
from .xlsxpkg import local, validate_package
from .zipguard import central_preflight
from .fileio import open_regular, bounded_digest, stat_identity

_XML_EXTENSIONS = {"xml", "rels", "vml"}
_ATTR = re.compile(rb"\s+([^\s=<>/]+)\s*=\s*([\"'])(.*?)\2", re.S)
_SAFE_META_TEXT = {"title", "subject", "creator", "lastModifiedBy", "description", "keywords",
                   "category", "identifier", "language", "version", "contentStatus", "Manager", "Company"}
_SAFE_CUSTOM_TYPES = {"lpwstr", "lpstr", "bstr", "i1", "i2", "i4", "i8", "int", "ui1", "ui2", "ui4", "ui8",
                      "uint", "r4", "r8", "decimal", "date", "filetime", "bool"}
_SAFE_STRING_METADATA = {"lpwstr", "lpstr", "bstr"}
_PIVOT_STRING_ANCESTORS = {"sharedItems", "r"}
_MASK = "REDACTED"


class Blocked(Exception):
    pass


class MatchBudget(list):
    """Bound sanitizer matching work separately from verification work."""
    def __init__(self, values, replacements=None):
        super().__init__(values)
        self.work = 0
        self.replacements = replacements
        self.used = set()

    def spend(self, size):
        self.work += len(self) * (1 + size // 4096)
        if self.work > PRIVACY_LIMITS["max_scan_work"]:
            raise Blocked("sanitize_match_budget")


def _match(values, text, *, date_style=False, date1904=False):
    if not text or not values:
        return False
    for variant in text_variants(text):
        if hasattr(values, "spend"):
            values.spend(len(variant))
        if any(v.match(variant, date_style, date1904) for v in values):
            return True
    return False


def _local(name):
    return name.rsplit(":", 1)[-1]


@dataclass(slots=True, eq=False)
class Node:
    tag: str
    start: int
    start_end: int
    parent: Node | None
    attrs: dict
    index: int
    text: str | list[str] | None = None
    children: tuple | list = ()
    end_start: int = 0
    end: int = 0
    self_closing: bool = False

    def ancestors(self):
        p = self.parent
        while p:
            yield p
            p = p.parent


class Patcher:
    """Use Expat's byte offsets; only changed lexical ranges are rewritten.

    Existing namespace prefixes, mc:Ignorable, extensions, formatting and
    relationship structure remain byte-for-byte otherwise. Non-UTF8 XML with
    changes is refused rather than transcode a potentially unusual workbook.
    """
    def __init__(self, data, limits, *, stream=None, consume=None):
        self.data = data
        self.stream = stream
        self.consume = consume
        self.nodes = []
        self.stack = []
        self.comments = []
        self.edits = {}
        self.parser = p = expat.ParserCreate(intern={})
        self.max_elements = limits["max_xml_elements"]
        self.count = 0

        def refuse(*_):
            raise Blocked("unsafe_xml")

        p.StartDoctypeDeclHandler = p.EntityDeclHandler = refuse
        p.ExternalEntityRefHandler = lambda *_: 0
        p.StartElementHandler = self._start
        p.EndElementHandler = self._end
        p.CharacterDataHandler = self._text
        p.CommentHandler = self._comment
        p.ProcessingInstructionHandler = self._pi
        try:
            p.Parse(data, True)
        except (expat.ExpatError, ValueError, UnicodeError):
            raise Blocked("unsupported_xml_encoding_or_syntax") from None
        finally:
            # Expat handlers hold bound-method references; drop the parser cycle.
            self.parser = None

    def _spend(self):
        self.count += 1
        if self.count > self.max_elements:
            raise Blocked("xml_element_limit")

    def _tag_end(self, start):
        # Ordinary XML start/closing tags fit the first-delimiter fast path.
        # A mixed-quote tag or a delimiter inside an attribute uses the exact
        # quote-aware fallback, so a lexical span never crosses a tag boundary.
        first = self.data.find(b">", start)
        if first < 0:
            raise Blocked("xml_lexical_boundary")
        head = self.data[start:first]
        doubles, singles = head.count(b'"'), head.count(b"'")
        if (not singles and doubles % 2 == 0) or (not doubles and singles % 2 == 0):
            return first + 1
        quote = None
        for i in range(start, len(self.data)):
            c = self.data[i]
            if quote:
                if c == quote:
                    quote = None
            elif c in (34, 39):
                quote = c
            elif c == 62:
                return i + 1
        raise Blocked("xml_lexical_boundary")

    def _start(self, name, attrs):
        self._spend()
        start = self.parser.CurrentByteIndex
        if self.data[start:start+1] != b"<":
            raise Blocked("non_utf8_xml")
        stop = self._tag_end(start)
        encoded = name.encode("utf8")
        if self.data[start+1:start+1+len(encoded)] != encoded:
            raise Blocked("unsupported_xml_encoding_or_syntax")
        # Attribute lexical ranges are computed only when an attribute is edited.
        # Expat independently validates all markup/attribute syntax during parsing.
        node = Node(_local(name), start, stop, self.stack[-1] if self.stack else None,
                    attrs, len(self.nodes), self_closing=self.data[stop-2:stop] == b"/>")
        if node.parent:
            if not node.parent.children:
                node.parent.children = [node]
            else:
                node.parent.children.append(node)
        self.nodes.append(node)
        self.stack.append(node)

    def _can_stream(self, node):
        """Only consume complete units under the exact worksheet/SST structural hierarchy.

        The consuming visitor never groups text across these boundaries. Other
        XML parts retain the full-tree fallback, including pivot references,
        chart paragraphs and metadata.
        """
        p = node.parent
        if self.stream == "sst":
            return node.tag == "si" and p is not None and p.tag == "sst" and p.parent is None
        if self.stream != "worksheet":
            return False
        if node.tag == "c":
            if p is None or p.tag != "row":
                return False
            p = p.parent
        elif node.tag == "row":
            pass
        elif node.tag == "sheetData":
            return p is not None and p.tag == "worksheet" and p.parent is None
        else:
            return False
        return (p is not None and p.tag == "sheetData" and p.parent is not None
                and p.parent.tag == "worksheet" and p.parent.parent is None)

    def _release(self, nodes):
        # Parent/child cycles would otherwise keep an entire worksheet alive
        # until a later GC pass. Break links immediately after recording edits.
        for node in nodes:
            node.parent = None
            node.children = ()

    def _end(self, name):
        node = self.stack.pop()
        if node.self_closing:
            node.end_start = node.end = node.start_end
        else:
            node.end_start = self.parser.CurrentByteIndex
            if self.data[node.end_start:node.end_start+2] != b"</":
                raise Blocked("xml_lexical_boundary")
            node.end = self._tag_end(node.end_start)
        if self.consume is not None and self._can_stream(node):
            parent = node.parent
            if not parent.children or parent.children[-1] is not node:
                raise Blocked("unexpected_stream_unit_boundary")
            nodes = self.nodes[node.index:]
            if not nodes or nodes[0] is not node:
                raise Blocked("unexpected_stream_unit_boundary")
            self.consume(self, nodes)
            parent.children.pop()
            del self.nodes[node.index:]
            self._release(nodes)

    def _text(self, text):
        if self.stack:
            node = self.stack[-1]
            if node.text is None:
                node.text = text
            elif isinstance(node.text, str):
                node.text = [node.text, text]
            else:
                node.text.append(text)

    def _comment(self, text):
        self._spend()
        start = self.parser.CurrentByteIndex
        end = self.data.find(b"-->", start)
        if end == -1 or not self.data[start:start+4] == b"<!--":
            raise Blocked("xml_lexical_boundary")
        self.comments.append((start, end + 3, text))

    def _pi(self, _target, _text):
        self._spend()

    def replace(self, start, stop, replacement):
        if stop < start:
            raise Blocked("invalid_patch_span")
        old = self.edits.get((start, stop))
        if old is not None and old != replacement:
            raise Blocked("conflicting_edits")
        if self.data[start:stop] != replacement:
            self.edits[(start, stop)] = replacement

    def leaf(self, node, text):
        if node.children or node.self_closing:
            raise Blocked("nonleaf_text")
        self.replace(node.start_end, node.end_start, escape(text).encode("utf8"))

    def attr(self, node, name, text):
        encoded = name.encode("utf8")
        start_tag = self.data[node.start:node.start_end]
        hits = [m for m in _ATTR.finditer(start_tag) if m.group(1) == encoded]
        if len(hits) != 1 or name not in node.attrs:
            raise Blocked("unsupported_xml_attribute_lexical_boundary")
        hit = hits[0]
        start, stop, q = node.start + hit.start(3), node.start + hit.end(3), hit.group(2)
        data = escape(text, {q.decode(): "&quot;" if q == b'"' else "&apos;"}).encode("utf8")
        self.replace(start, stop, data)

    def done(self):
        self._release(self.nodes)
        self.nodes.clear()
        out, pos = [], 0
        for (start, stop), replacement in sorted(self.edits.items()):
            if start < pos:
                raise Blocked("overlapping_edits")
            out.extend((self.data[pos:start], replacement))
            pos = stop
        out.append(self.data[pos:])
        return b"".join(out)


class Known(Scan):
    """Independent OOXML reader extended to compare percent-decoded and joined chart text."""
    def unit(self, text, loc, date_style=False):
        if text:
            for variant in text_variants(text):
                super().unit(variant, loc, date_style)


    def contextual(self, roots, model):
        for part, root in roots.items():
            if "drawings/" not in part and "charts/" not in part:
                continue
            for el in root.iter():
                if local(el.tag) == "p":
                    self.unit(_text(el, skip=()), {"kind": "drawing-rich-text", "part": part, "where": "paragraph"})


def _known(path, values):
    s = Known(values, dict(PRIVACY_LIMITS))
    s.strict = True
    try:
        with open_regular(path) as (f, initial):
            if initial.st_size > s.limits["max_file_bytes"]:
                s.fatal = ("INCOMPLETE", "file over limit")
                return s
            s.fatal = central_preflight(f, initial.st_size, s.limits["max_members"])
            if s.fatal:
                return s
            with zipfile.ZipFile(f) as z:
                if z.comment:
                    s.bytes_unit(z.comment, {"kind": "zip-metadata"})
                for info in z.infolist():
                    if info.comment or info.extra:
                        s.bytes_unit(info.comment + info.extra, {"kind": "zip-metadata"})
                _scan_zip(z, s)
            if stat_identity(os.fstat(f.fileno())) != stat_identity(initial):
                s.problems.append("input changed during scan")
    except _Stop:
        pass
    except (zipfile.BadZipFile, OSError, ValueError):
        s.fatal = ("MALFORMED", "bad package")
    return s


def _val_pairs(vals):
    # IDs are opaque and collision-checked against values. No user-provided IDs enter reports.
    # No hashes of personal values are disclosed; random ids remain in memory only.
    for _ in range(5):
        try:
            return check_values(("x" + secrets.token_hex(12), v) for v in vals) if vals else []
        except UsageError:
            continue
    raise Blocked("ambiguous_or_unsupported_values")


def _desc(node, tag):
    return any(p.tag == tag for p in node.ancestors())


def _subtree_leaves(node, tag, exclude=()):
    stack, out = list(reversed(node.children)), []
    while stack:
        n = stack.pop()
        if n.tag in exclude:
            continue
        if n.tag == tag and not n.children and n.text:
            out.append(n)
        stack.extend(reversed(n.children))
    return out


def _text_of(n):
    text = n.text
    return text if isinstance(text, str) else "".join(text or ())


def _safe_mask(values):
    return _MASK if not _match(values, _MASK) else ""


def _replacement_segments(values, texts):
    """Exact-only reversible substitution. Ambiguous spans must never guess."""
    joined = "".join(texts)
    if not _match(values, joined):
        return None
    spans = []
    for value in values:
        if not _match([value], joined):
            continue
        hits = ([m.span() for m in value.digit_exact_re.finditer(joined) if m.group()==value.raw]
                if value.digit_exact_re is not None else [m.span() for m in re.finditer(re.escape(value.raw), joined)])
        if not hits or len(spans) + len(hits) > 10_000:
            raise Blocked("non_exact_token_replacement")
        token = values.replacements[value.raw]
        spans.extend((start, end, token, value.raw) for start, end in hits)
    spans.sort()
    if not spans or any(a[1] > b[0] for a, b in zip(spans, spans[1:])):
        raise Blocked("overlapping_or_ambiguous_token_values")
    pos, index, out = 0, 0, []
    for text in texts:
        end = pos + len(text)
        cursor, pieces = pos, []
        while index < len(spans) and spans[index][1] <= pos:
            index += 1
        while index < len(spans) and spans[index][0] < end:
            a, b, token, raw = spans[index]
            left, right = max(a, pos), min(b, end)
            pieces.append(joined[cursor:left])
            if a >= pos:
                pieces.append(token)
                values.used.add(raw)
            cursor = right
            if b <= end:
                index += 1
            else:
                break
        pieces.append(joined[cursor:end])
        out.append("".join(pieces))
        pos = end
    if _match(values, "".join(out)):
        raise Blocked("token_replacement_residue")
    return out


def _masked_segments(values, texts):
    """Preserve benign surroundings when exact spans are safe, including across rich runs.
    For normalization, encoded text, numeric serialization or ambiguous matches,
    mask the entire logical unit instead of guessing offsets; verify either result.
    """
    if getattr(values, "replacements", None) is not None:
        return _replacement_segments(values, texts)
    joined = "".join(texts)
    if not _match(values, joined):
        return None
    mask = _safe_mask(values)
    fallback = [mask] + [""] * (len(texts) - 1)
    spans = []
    if hasattr(values, "spend"):
        values.spend(len(joined))
    for v in values:
        if not _match([v], joined):
            continue
        if v.digit_re is not None:
            if not joined.isascii():
                return fallback
            hits = [m.span() for m in v.digit_exact_re.finditer(joined)]
            hits.extend(m.span() for m in v.digit_re.finditer(joined))
        else:
            hits = [m.span() for m in re.finditer(re.escape(v.raw), joined)]
        if not hits or len(spans) + len(hits) > 10_000:
            return fallback
        spans.extend(hits)
    if not spans:
        return fallback
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a,b))
    pos, index, out = 0, 0, []
    for text in texts:
        end = pos + len(text)
        cursor, pieces = pos, []
        while index < len(merged) and merged[index][1] <= pos:
            index += 1
        while index < len(merged) and merged[index][0] < end:
            a,b = merged[index]
            left, right = max(a,pos), min(b,end)
            pieces.append(joined[cursor:left])
            if a >= pos:
                pieces.append(mask)
            cursor = right
            if b <= end:
                index += 1
            else:
                break
        pieces.append(joined[cursor:end])
        out.append("".join(pieces))
        pos = end
    return fallback if _match(values, "".join(out)) else out


def _masked_text(values, text):
    x = _masked_segments(values, [text])
    return x[0] if x is not None else text


def _constant_formula_result(text):
    derived = literal_formula_result(text)
    if derived is not None:
        return derived
    t = (text or "").strip().removeprefix("=").strip()
    if re.fullmatch(r'"(?:[^"]|"")*"', t):
        return t[1:-1].replace('""','"')
    if re.fullmatch(r"[+-]?[0-9]{1,32}(?:\.[0-9]{1,32})?(?:[Ee][+-]?[0-9]{1,3})?",t):
        return t
    return None


def _patch_xml_utf8(name, data, values, date_positions, token_for, counters, clear_stale_constant_cache):
    # Known values could occur inside non-UTF8 XML. If parsing lexical data requires
    # unsupported encodings, fail closed; do not silently reserialize a workbook.
    try:
        data.decode("utf-8-sig")
    except UnicodeError:
        # An unchanged UTF16 member is safe to carry forward only if the independent
        # strict residual scan later confirms no known value; an unknown encoding is refused.
        raise Blocked("unsupported_xml_encoding") from None
    m = re.search(rb"<\?xml[^>]{0,200}encoding\s*=\s*['\"]([^'\"]+)['\"]", data[:250], re.I)
    if m and m.group(1).lower() not in (b"utf-8", b"utf8", b"us-ascii", b"ascii"):
        raise Blocked("unsupported_xml_encoding")
    stream = ("worksheet" if name.startswith("xl/worksheets/") and name.endswith(".xml") else
              "sst" if name == "xl/sharedStrings.xml" else None)
    def consume(patch, nodes):
        _patch_nodes(name, patch, nodes, values, date_positions, token_for, counters, clear_stale_constant_cache)
    patch = Patcher(data, PRIVACY_LIMITS, stream=stream, consume=consume)
    consume(patch, patch.nodes)
    for start, stop, comment in patch.comments:
        if _match(values, comment):
            if values.replacements is not None:
                raise Blocked("xml_comment_requires_manual_token_review")
            patch.replace(start, stop, b"")
            counters["xml_comments"] += 1
    return patch.done()


def _patch_nodes(name, patch, nodes, values, date_positions, token_for, counters, clear_stale_constant_cache):
    """Same lexical rewrite rules for a complete part or bounded cell/SST subtree."""
    grouped = set()
    # Shared and inline text / legacy comments / rich drawing paragraphs / chart titles.
    for n in nodes:
        if n.tag not in ("si", "is", "rPh", "comment", "p"):
            continue
        if n.tag == "p" and ("drawings/" not in name and "charts/" not in name):
            continue
        if n.tag in ("si", "is") and not (name.startswith("xl/") and ("sharedStrings" in name or "worksheets/" in name)):
            continue
        if n.tag == "comment" and "comments" not in name.lower():
            continue
        if n.tag == "rPh" and not name.startswith("xl/"):
            continue
        leaves = _subtree_leaves(n, "t", ("rPh",) if n.tag != "rPh" else ())
        if not leaves:
            continue
        replacement = _masked_segments(values, [_text_of(t) for t in leaves])
        if replacement is not None:
            for t, replacement_text in zip(leaves, replacement):
                if id(t) not in grouped:
                    patch.leaf(t, replacement_text)
                    grouped.add(id(t))
            counters["rich_text_units"] += 1
    for n in nodes:
        tag, text = n.tag, _text_of(n)
        if tag == "c" and name.startswith("xl/worksheets/"):
            f = next((ch for ch in n.children if ch.tag == "f"), None)
            v = next((ch for ch in n.children if ch.tag == "v"), None)
            if v is None or n.attrs.get("t") == "s":
                continue
            val = _text_of(v)
            date = (name, n.attrs.get("r", "")) in date_positions
            if date or _match(values, val):
                if f is not None:
                    if values.replacements is not None:
                        raise Blocked("formula_cache_requires_manual_token_review")
                    const = _constant_formula_result(_text_of(f))
                    if not clear_stale_constant_cache or const is None or _match(values, const):
                        raise Blocked("formula_cache_or_formula_requires_review")
                    patch.replace(v.start,v.end,b"")
                    counters["stale_constant_formula_caches"] += 1
                    continue
                if n.attrs.get("t", "n") in ("str", "inlineStr"):
                    patch.leaf(v, _masked_text(values, val))
                else:
                    if values.replacements is not None:
                        raise Blocked("typed_cell_requires_manual_token_review")
                    # Preserve cell, style and all non-value markup; blank the numeric/date/error value.
                    patch.replace(v.start, v.end, b"")
                counters["cell_values"] += 1
            continue
        if tag == "f" and _match(values, text):
            raise Blocked("formula_requires_review")
        # Core/extended document properties: restrict to human-readable text fields.
        if name in ("docProps/core.xml", "docProps/app.xml") and tag in _SAFE_META_TEXT and not n.children:
            if _match(values, text):
                patch.leaf(n, _masked_text(values, text))
                counters["document_properties"] += 1
            continue
        if name == "docProps/custom.xml" and tag in _SAFE_CUSTOM_TYPES and not n.children and _match(values, text):
            if tag not in _SAFE_STRING_METADATA:
                raise Blocked("typed_custom_property_requires_review")
            patch.leaf(n, _masked_text(values, text))
            counters["document_properties"] += 1
            continue
        if ("comments" in name.lower() or "threadedcomment" in name.lower()) and tag in ("author", "text") and not n.children:
            if _match(values, text):
                patch.leaf(n, _masked_text(values, text))
                counters["comments"] += 1
            continue
        if name.startswith("xl/persons/") and tag == "person":
            for k, val in n.attrs.items():
                if _local(k) in ("displayName", "userId") and _match(values, val):
                    # The internal person id GUID is preserved; external userId is a separate
                    # identity descriptor and can be replaced with a unique opaque value.
                    patch.attr(n, k, token_for(val) if _local(k) == "userId" else _masked_text(values, val))
                    counters["comment_authors"] += 1
            continue
        if name.startswith("xl/worksheets/") and tag in ("oddHeader", "oddFooter", "evenHeader", "evenFooter",
                                                          "firstHeader", "firstFooter") and not n.children:
            if _match(values, text):
                patch.leaf(n, _masked_text(values, text))
                counters["headers_footers"] += 1
            continue
        if name.startswith("xl/worksheets/") and tag == "dataValidation":
            for k, val in n.attrs.items():
                if _local(k) in ("promptTitle", "prompt", "errorTitle", "error") and _match(values, val):
                    patch.attr(n, k, _masked_text(values, val))
                    counters["validation_messages"] += 1
            continue
        if name.startswith("xl/pivotCache/") and tag == "s" and n.parent and n.parent.tag in _PIVOT_STRING_ANCESTORS:
            for k, val in n.attrs.items():
                if _local(k) == "v" and _match(values, val):
                    patch.attr(n, k, token_for(val))
                    counters["pivot_string_values"] += 1
            continue
        if name.startswith("xl/pivotCache/") and tag == "pivotCacheDefinition":
            for k, val in n.attrs.items():
                if _local(k) == "refreshedBy" and _match(values, val):
                    patch.attr(n, k, _masked_text(values, val))
                    counters["document_properties"] += 1
            continue
        if name.startswith("xl/charts/") and tag == "v" and _desc(n, "strCache") and not n.children:
            if _match(values, text):
                patch.leaf(n, _masked_text(values, text))
                counters["chart_string_cache"] += 1
            continue
        if name.endswith(".rels") and tag == "Relationship":
            typ = n.attrs.get("Type", "")
            target = n.attrs.get("Target", "")
            if typ.endswith("/hyperlink") and n.attrs.get("TargetMode") == "External" and _match(values, target):
                if values.replacements is not None:
                    raise Blocked("hyperlink_requires_manual_token_review")
                patch.attr(n, "Target", "https://redacted.invalid/")
                counters["external_hyperlinks"] += 1
            continue
        if name.startswith("xl/worksheets/") and tag == "hyperlink":
            for k, val in n.attrs.items():
                if _local(k) in ("display", "tooltip") and _match(values, val):
                    patch.attr(n, k, _masked_text(values, val))
                    counters["hyperlink_labels"] += 1

def _patch_xml(name, data, values, date_positions, token_for, counters, clear_stale_constant_cache=False):
    # UTF-16 source may contain sensitive metadata. Transcode a temporary lexical
    # representation, reapply the original declaration and byte order after patching.
    if data.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        raise Blocked("unsupported_xml_encoding")
    bom = b""
    if data.startswith(b"\xff\xfe"):
        enc, bom = "utf-16-le", data[:2]
    elif data.startswith(b"\xfe\xff"):
        enc, bom = "utf-16-be", data[:2]
    elif data[:2] == b"<\x00":
        enc = "utf-16-le"
    elif data[:2] == b"\x00<":
        enc = "utf-16-be"
    else:
        return _patch_xml_utf8(name,data,values,date_positions,token_for,counters,clear_stale_constant_cache)
    try:
        original = data[len(bom):].decode(enc)
    except UnicodeError:
        raise Blocked("unsupported_xml_encoding") from None
    decl = re.match(r"(<\?xml[^>]{0,200}encoding\s*=\s*['\"])([^'\"]+)(['\"])", original, re.I)
    temporary = original
    if decl:
        if decl.group(2).lower().replace("-","") not in ("utf16","utf16le","utf16be"):
            raise Blocked("unsupported_xml_encoding")
        temporary = original[:decl.start(2)] + "UTF-8" + original[decl.end(2):]
    utf8 = temporary.encode("utf-8")
    patched = _patch_xml_utf8(name,utf8,values,date_positions,token_for,counters,clear_stale_constant_cache)
    if patched == utf8:
        return data
    result = patched.decode("utf-8")
    if decl:
        result = result[:decl.start(2)] + decl.group(2) + result[decl.start(2)+len("UTF-8"):]
    return bom + result.encode(enc)


def _sha(path):
    with open_regular(path) as (f, info):
        return bounded_digest(f, DEFAULT_LIMITS["max_file_bytes"], info)


def sanitize_copy(source, output, explicit=None, *, auto=True, columns=None, inferred_columns=True,
                  allow_ambiguous=False, clear_stale_constant_cache=False,
                  replacements=None):
    """Return counts only. A blocked or invalid output is never installed at output."""
    source, output = Path(source), Path(output)
    report = {"verdict": "INCOMPLETE", "exit_code": 2, "output_created": False, "counts": {}}
    tmp = None
    private_dir = None
    verified_stage = None
    try:
        if output.exists() or output.is_symlink() or source.resolve() == output.resolve():
            raise UsageError("output must be a new file")
        if output.suffix.lower() != ".xlsx" or not output.parent.is_dir():
            raise UsageError("output must be a new .xlsx in an existing directory")
        if source.stat().st_size > DEFAULT_LIMITS["max_file_bytes"]:
            raise Blocked("input_size_limit")
        original = _sha(source)
        # Custom replacements are deliberately separate from ordinary masking.
        # They are generated locally by the vault, never obtained from a network.
        if replacements is not None:
            from .token_vault import TOKEN_RE
            if (not isinstance(replacements, dict) or not replacements
                    or any(not isinstance(old, str) or not isinstance(new, str)
                           or not TOKEN_RE.fullmatch(new) or old == new
                           for old, new in replacements.items())
                    or len(set(replacements.values())) != len(replacements)):
                raise Blocked("invalid_token_replacements")
            if auto or clear_stale_constant_cache:
                raise Blocked("token_replacements_require_explicit_exact_mode")
        # Validate explicit values without ever putting them in a process argument or report.
        supplied = [v for _, v in check_values(explicit)] if explicit else []
        if replacements is not None and set(supplied) != set(replacements):
            raise Blocked("token_targets_do_not_match_mapping")
        if not auto and not supplied:
            raise UsageError("known-only mode requires a values file")
        if not auto and columns:
            raise UsageError("sensitive-column selection requires automatic mode")
        scan = analyze(source, columns=columns, inferred_columns=inferred_columns)
        if scan.fatal or scan.not_inspected or scan.limits_hit or scan.problems or any(
            g.get("reason") not in {"archive comment", "member metadata"} for g in scan.gaps
        ):
            raise Blocked("input_has_uninspected_or_unsupported_parts")
        if replacements is not None and scan.gaps:
            raise Blocked("zip_metadata_requires_manual_token_review")
        if validate_package(source):
            raise Blocked("input_structure_validation_failed")
        if auto and any("private_key_marker" in kinds for kinds in scan.candidates.values()):
            raise Blocked("private_key_requires_manual_review")
        if auto and not allow_ambiguous:
            for value in scan.ambiguous_values:
                if value not in supplied and all(k.endswith("_column_candidate") and k != "selected_column_candidate"
                                                for k in scan.candidates.get(value, ())):
                    raise Blocked("ambiguous_header_candidate_requires_opt_in")
        raws = list(dict.fromkeys(supplied + (list(scan.candidates) if auto else [])))
        pairs = _val_pairs(raws)
        values = MatchBudget((Value(i, raw) for i, raw in pairs), replacements)
        if _match(values, output.name) or (auto and any(recognize(output.name))):
            raise UsageError("output filename may disclose sensitive data")
        report["selected_values"] = len(values)
        known = _known(source, pairs)
        if known.fatal or known.not_inspected or known.gaps or known.limits_hit or known.problems:
            raise Blocked("known_value_scan_incomplete")
        date_positions = {(f["part"], f.get("where", "")) for f in known.findings if f["match"] == "date-serial"}
        # Avoid redacting different pivot categories to the same token. Opaque random token
        # chosen per original category with no reversible map persisted.
        token_map = {}
        def token_for(v):
            if replacements is not None:
                return _masked_text(values, v)
            if v not in token_map:
                for _ in range(100):
                    token = "REDACTED-" + secrets.token_hex(5)
                    if not _match(values, token) and not any(recognize(token)):
                        token_map[v] = token
                        break
                else:
                    raise Blocked("cannot_generate_opaque_pivot_token")
            return token_map[v]
        from collections import Counter
        counts = Counter()
        # Hold potentially sensitive intermediate bytes only in a private OS temp directory.
        # Nothing is installed in the caller's folder until verification succeeds.
        private_dir = tempfile.TemporaryDirectory(prefix="leakbench-private-")
        tmp = Path(private_dir.name) / "candidate.xlsx"
        with open_regular(source) as (raw, input_info), zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            if input_info.st_size > DEFAULT_LIMITS["max_file_bytes"] or central_preflight(raw, input_info.st_size, PRIVACY_LIMITS["max_members"]):
                raise Blocked("input_read_limit")
            with zipfile.ZipFile(raw) as zin:
                budget = [0]
                for i in zin.infolist():
                    if i.is_dir():
                        continue
                    if _match(values, i.filename):
                        raise Blocked("sensitive_part_name_requires_review")
                    data, why = _read_member(zin, i, PRIVACY_LIMITS, budget)
                    if why:
                        raise Blocked("input_read_limit")
                    ext = i.filename.rsplit(".", 1)[-1].lower()
                    if ext not in _XML_EXTENSIONS:
                        raise Blocked("unsupported_non_xml_part")
                    # Do not skip any mutator pass merely because the independent
                    # pre-reader found nothing: a shared blind spot must not turn
                    # into a skipped repair. Streaming keeps this inexpensive.
                    new = _patch_xml(i.filename, data, values, date_positions, token_for, counts, clear_stale_constant_cache)
                    # Fresh metadata: no archive comment, per-member extra, comment, filename
                    # beyond the validated OPC part name, or machine timestamps.
                    info = zipfile.ZipInfo(i.filename, (1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(info, new)
                    if new != data:
                        counts["parts_changed"] += 1
        # OPC structural validation and separate reading passes, not a check of edits alone.
        if validate_package(tmp):
            raise Blocked("output_structure_validation_failed")
        post = _known(tmp, pairs)
        if post.findings:
            report["residual_count"] = len(post.findings)
            raise Blocked("sensitive_value_remains_in_unsupported_surface")
        if post.fatal or post.not_inspected or post.gaps or post.limits_hit or post.problems:
            raise Blocked("output_known_verification_incomplete")
        if pairs:
            legacy = verify(tmp, pairs, strict=True)
            if legacy["verdict"] != "CLEAN":
                raise Blocked("legacy_residual_verification_failed")
        post_auto = analyze(tmp, columns=columns, inferred_columns=inferred_columns)
        if replacements is not None:
            # Restrict exemption to exact, issued tokens. Unrecognized or composite
            # candidates still prevent an automatic verified copy.
            if set(post_auto.candidates) - set(replacements.values()):
                raise Blocked("output_has_unresolved_automatic_candidates")
            found_ids = {f["value_id"] for f in known.findings}
            present_values = {raw for vid, raw in pairs if vid in found_ids}
            if present_values - values.used:
                raise Blocked("not_all_observed_targets_tokenized")
        if not post_auto.finish()["coverage_complete"] or (auto and post_auto.finish()["verdict"] != "CLEAN"):
            raise Blocked("output_automatic_verification_failed")
        if _sha(source) != original:
            raise Blocked("input_changed_during_processing")
        # Hard-link installation is atomic/no-overwrite and same-directory; fail closed if
        # filesystem cannot support it. The temporary copy is always removed.
        fd, stage_name = tempfile.mkstemp(prefix=".leakbench-verified-", suffix=".xlsx", dir=output.parent)
        verified_stage = Path(stage_name)
        with os.fdopen(fd, "wb") as dst, tmp.open("rb") as src:
            shutil.copyfileobj(src, dst, length=1 << 20)
            dst.flush()
            os.fsync(dst.fileno())
        if _sha(verified_stage) != _sha(tmp):
            raise Blocked("verified_output_copy_mismatch")
        os.link(verified_stage, output)
        report.update(verdict="SANITIZED", exit_code=0, output_created=True, counts=dict(sorted(counts.items())),
                      known_verification="CLEAN", automatic_verification=post_auto.finish()["verdict"] if auto else ("TOKENS_ONLY" if replacements is not None else "not_requested"))
    except UsageError:
        raise
    except Blocked as e:
        report["reason"] = str(e)
    except (OSError, zipfile.BadZipFile, UnicodeError, ValueError, OverflowError, RuntimeError):
        report["reason"] = "safe_copy_failed"
    finally:
        if verified_stage is not None:
            try:
                verified_stage.unlink(missing_ok=True)
            except OSError:
                report["temporary_cleanup_failed"] = True
        if private_dir is not None:
            try:
                private_dir.cleanup()
            except OSError:
                report["temporary_cleanup_failed"] = True
    return report
