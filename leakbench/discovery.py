"""Local-only automatic discovery; reports never serialize source values or source-controlled names."""
from __future__ import annotations

from collections import Counter
import os
import re
import struct
import unicodedata
import zipfile
from urllib.parse import unquote

from .verify import (
    DEFAULT_LIMITS, OLE_MAGIC, Scan, _Stop, _scan_zip, _text, _kids, _opc_key, _as_decimal,
)
from .xlsxpkg import local, split_ref
from .zipguard import central_preflight
from .fileio import open_regular, stat_identity

MAX_DISCOVERY_UNITS = 1_000_000
MAX_DISCOVERY_CHARS = 32 * 2**20
MAX_DISCOVERY_VALUES = 1000
MAX_UNIT_CHARS = 1 << 20
PRIVACY_LIMITS = {**DEFAULT_LIMITS, "max_member_bytes": 32 * 2**20, "max_total_bytes": 128 * 2**20,
                  "max_xml_elements": 500_000, "max_scan_work": 20_000_000}

# All expressions have bounded repetitions; no backtracking on unbounded nested quantifiers.
_EMAIL = re.compile(r"(?<![A-Z0-9._%+\-])[A-Z0-9._%+\-]{1,64}@[A-Z0-9\-]{1,63}(?:\.[A-Z0-9\-]{1,63}){1,7}(?![A-Z0-9._%+\-])", re.I | re.ASCII)
_TW_ID = re.compile(r"(?<![A-Z0-9])[A-Z][1289][0-9]{8}(?![A-Z0-9])", re.I | re.ASCII)
_TW_OLD_ARC = re.compile(r"(?<![A-Z0-9])[A-Z][A-D][0-9]{8}(?![A-Z0-9])", re.I | re.ASCII)
_UBN = re.compile(r"(?<![A-Za-z0-9])[0-9]{8}(?![A-Za-z0-9])")
_MOBILE = re.compile(r"(?<![A-Za-z0-9])(?:\+886[ \-]?9|09)[0-9](?:[ \-]?[0-9]){7}(?![0-9])")
_TW_FORMATTED_LANDLINE = re.compile(
    r"(?<![A-Za-z0-9])(?:\(0[2-8][0-9]{0,2}\)[ .-]*|0[2-8][0-9]{0,2}[ .-]+|\+886[ .-]?[2-8][0-9]{0,2}[ .-]+)[0-9]{3,4}[ .-]?[0-9]{4}(?![0-9])")
_NANP = re.compile(
    r"(?<![A-Za-z0-9])(?:\+1[ .-]?(?:\([2-9][0-9]{2}\)|[2-9][0-9]{2})[ .-]?|"
    r"\([2-9][0-9]{2}\)[ .-]?|[2-9][0-9]{2}[ .-])[2-9][0-9]{2}[ .-]?[0-9]{4}(?![0-9])")
_PHONE_LABEL = re.compile(r"(?:電話|市話|聯絡電話|phone|tel(?:ephone)?)\s*[:=：]\s*((?:\+886[ \-]?[2-8]|\(?0[2-8][0-9]?\)?)[ \-]?[0-9]{3,4}[ \-]?[0-9]{4})(?![0-9])", re.I)
_CARD = re.compile(r"(?<![A-Za-z0-9])[3456][0-9](?:[ \-]?[0-9]){11,17}(?![0-9])")
_SECRET_PATTERNS = (
    ("aws_access_key", re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Z0-9])")),
    ("github_token", re.compile(r"(?<![A-Za-z0-9_])(?:gh[pousr]_[A-Za-z0-9]{30,255}|github_pat_[A-Za-z0-9_]{35,240})(?![A-Za-z0-9_])")),
    ("openai_anthropic_key", re.compile(r"(?<![A-Za-z0-9_-])sk-(?:proj-|ant-api[0-9]{2}-)?[A-Za-z0-9_-]{20,240}(?![A-Za-z0-9_-])")),
    ("google_api_key", re.compile(r"(?<![A-Za-z0-9_-])AIza[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])")),
    ("slack_token", re.compile(r"(?<![A-Za-z0-9_-])xox[baprs]-[A-Za-z0-9-]{10,240}(?![A-Za-z0-9-])")),
    ("stripe_key", re.compile(r"(?<![A-Za-z0-9_])(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{12,240}(?![A-Za-z0-9])")),
    ("jwt", re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{4,2048}\.[A-Za-z0-9_-]{4,2048}\.[A-Za-z0-9_-]{4,2048}(?![A-Za-z0-9_\-])")),
)
_ASSIGNMENT = re.compile(r'(?i)(?<![A-Za-z0-9_])(?:password|passwd|pwd|api[_ -]?key|secret[_ -]?key|access[_ -]?token|client[_ -]?secret|密碼|金鑰)["\']?\s*[:=：]\s*')
_UNQUOTED_CREDENTIAL = re.compile(r'[^\s"\';,<>]{1,257}')
_LONG_JWT_PREFIX = re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{257}")

def assignment_values(text):
    """Capture complete bounded quoted values; flag uncertain or oversized syntax."""
    for m in _ASSIGNMENT.finditer(text):
        pos = m.end()
        if pos == len(text):
            continue  # label at end of cell, no value
        if text[pos] in ('"', "'"):
            quote = text[pos]
            start = pos + 1
            i = start
            while i < len(text) and i - start <= 256:
                if text[i] == quote:
                    value = text[start:i]
                    if value:
                        yield "credential", value
                    break
                if text[i] == "\\":
                    i += 1
                i += 1
            else:
                yield "credential_incomplete", "incomplete-quoted-assignment"
        else:
            value = _UNQUOTED_CREDENTIAL.match(text, pos)
            if value:
                yield "credential", value.group()

_BEARER = re.compile(r"(?i)\bBearer[ \t]+([A-Za-z0-9._~+/=-]{10,257})")
_URL_AUTH = re.compile(r"(?i)\b[a-z][a-z0-9+.-]{1,15}://[^\s/@:]{1,128}:([^\s/@]{3,128})@")
_PRIVATE_KEY = re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----")
# The header classifier is intentionally narrow; it only examines a first populated header row.
_HEADERS = {
    "person_name": {"name", "full name", "customer name", "employee name", "姓名", "客戶姓名", "員工姓名"},
    "address": {"address", "mailing address", "home address", "住址", "地址", "通訊地址", "戶籍地址"},
    "account": {"account", "username", "user name", "bank account", "帳號", "帳戶", "銀行帳號"},
    "credential": {"password", "passwd", "api key", "api_key", "secret", "access token", "密碼", "金鑰"},
    "phone": {"phone", "mobile", "telephone", "tel", "手機", "手機號碼", "電話", "聯絡電話"},
    "date_of_birth": {"date of birth", "dob", "birthday", "出生日期", "生日"},
}
_NAME = re.compile(r"(?i)(?:姓名|客戶姓名|employee name|full name)\s*[:=：]\s*([\w\u3400-\u9fff·. '\-]{2,100})")
_ADDRESS = re.compile(r"(?i)(?:地址|住址|通訊地址|mailing address|home address)\s*[:=：]\s*([^\r\n;；]{3,200})")
_TW_CODES = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (10,11,12,13,14,15,16,17,34,18,19,20,21,22,35,23,24,25,26,27,28,29,32,30,31,33)))


def tw_id_valid(value):
    v = value.upper()
    if not (_TW_ID.fullmatch(v) or _TW_OLD_ARC.fullmatch(v)):
        return False
    code = _TW_CODES[v[0]]
    ds = [(_TW_CODES[v[1]] % 10) if v[1].isalpha() else int(v[1]), *map(int, v[2:])]
    return (code // 10 + (code % 10) * 9 + sum(n * w for n, w in zip(ds, (8,7,6,5,4,3,2,1,1)))) % 10 == 0


def tw_ubn_valid(value):
    if not re.fullmatch(r"[0-9]{8}", value) or len(set(value)) < 2:
        return False
    p = [int(n) * w for n, w in zip(value, (1,2,1,2,1,2,4,1))]
    total = sum(n // 10 + n % 10 for n in p)
    return total % 5 == 0 or (value[6] == "7" and (total + 1) % 5 == 0)


def luhn_valid(value):
    digits = re.sub(r"[^0-9]", "", value)
    if not 13 <= len(digits) <= 19 or len(set(digits)) < 2:
        return False
    total = 0
    for i, c in enumerate(reversed(digits)):
        n = int(c) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def normalized(text):
    return unicodedata.normalize("NFKC", text)


_EXCEL_ESCAPE = re.compile(r"_x([0-9a-fA-F]{4})_")
_COLOR_ATTRS = {"rgbColor@rgb","color@rgb","fgColor@rgb","bgColor@rgb","srgbClr@val","sysClr@lastClr",
                "tabColor@rgb","color@theme","color@indexed","color@auto"}

_GUID = re.compile(r"(?:\{[A-Fa-f0-9]{8}(?:-[A-Fa-f0-9]{4}){3}-[A-Fa-f0-9]{12}\}|"
                   r"[A-Fa-f0-9]{8}(?:-[A-Fa-f0-9]{4}){3}-[A-Fa-f0-9]{12})")

def schema_structural_value(text, loc):
    # Typed ARGB colors and threaded-comment internal GUID references are not
    # taxpayer/card numbers. Do not skip the same strings in ordinary data cells,
    # userId identity descriptors, or malformed attribute text.
    part, where = loc.get("part", ""), loc.get("where", "")
    color = (part == "xl/styles.xml" or part.startswith("xl/theme/") or
             part.startswith("xl/drawings/") or part.startswith("xl/worksheets/")) and (
             where in _COLOR_ATTRS and bool(re.fullmatch(r"[A-Fa-f0-9]{6}(?:[A-Fa-f0-9]{2})?", text)))
    guid = (part.lower().startswith(("xl/persons/","xl/threadedcomments/")) and
            where.rsplit("@",1)[-1].lower() in {"id","personid","parentid"} and bool(_GUID.fullmatch(text)))
    return color or guid


def excel_unescape(text):
    """Decode one SpreadsheetML ST_Xstring escape layer, including escaped underscores."""
    decoded = _EXCEL_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), text)
    if any(0xD800 <= ord(c) <= 0xDFFF for c in decoded):
        decoded = decoded.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return decoded


def text_variants(text):
    # ASCII without either supported escape marker is exactly its own variant.
    if text.isascii() and "%" not in text and "_x" not in text:
        return (text,)
    n = normalized(text)
    uri = unquote(n) if "%" in n else n
    dec = excel_unescape(n) if "_x" in n else n
    uri_dec = excel_unescape(uri) if "_x" in uri else uri
    return tuple(dict.fromkeys((text, n, uri, dec, uri_dec)))


# Each gate is a necessary lexical condition for the unchanged associated
# regular expression, not a heuristic exclusion. No candidate surface is sampled.
_ASCII_DIGIT = re.compile("[0-9]")
_SECRET_PREFIXES = {
    "aws_access_key": ("AKIA","ASIA"),
    "github_token": ("ghp_","gho_","ghu_","ghs_","ghr_","github_pat_"),
    "openai_anthropic_key": ("sk-",),
    "google_api_key": ("AIza",),
    "slack_token": ("xox",),
    "stripe_key": ("sk_","rk_"),
    "jwt": ("eyJ",),
}
def recognize(text):
    """Return internal (kind, matched value) pairs. Do not log or serialize the returned values."""
    # URL and SpreadsheetML escapes can obscure text inside otherwise ordinary fields.
    for t in text_variants(text):
        if "@" in t:
            for match in _EMAIL.finditer(t):
                yield "email", match.group()
        digits = len(_ASCII_DIGIT.findall(t))
        if digits >= 8:
            for rx in (_TW_ID, _TW_OLD_ARC):
                for match in rx.finditer(t):
                    if tw_id_valid(match.group()):
                        yield "tw_personal_id", match.group()
            for m in _UBN.finditer(t):
                if tw_ubn_valid(m.group()):
                    yield "tw_business_id_candidate", m.group()
        if digits >= 10:
            for m in _MOBILE.finditer(t):
                yield "tw_mobile", m.group()
        labeled = ":" in t or "=" in t or "：" in t
        if digits >= 9 and labeled:
            for m in _PHONE_LABEL.finditer(t):
                yield "tw_landline", m.group(1)
        if digits >= 9:
            for m in _TW_FORMATTED_LANDLINE.finditer(t):
                yield "tw_landline", m.group()
        if digits >= 10:
            for m in _NANP.finditer(t):
                yield "nanp_phone_candidate", m.group()
        if digits >= 13:
            for m in _CARD.finditer(t):
                if luhn_valid(m.group()):
                    yield "payment_card_candidate", m.group()
        for kind, rx in _SECRET_PATTERNS:
            if any(prefix in t for prefix in _SECRET_PREFIXES[kind]):
                for m in rx.finditer(t):
                    yield kind, m.group()
        if labeled:
            for kind, value in assignment_values(t):
                if value != "REDACTED":
                    yield kind, value
        if "eyJ" in t and _LONG_JWT_PREFIX.search(t):
            yield "credential_incomplete", "oversized-jwt-prefix"
        for active, rx in (("bearer" in t.casefold(), _BEARER),
                           ("://" in t and "@" in t, _URL_AUTH)):
            if active:
                for m in rx.finditer(t):
                    v = m.group(1)
                    if v != "REDACTED":
                        yield "credential", v
        if labeled:
            for kind, rx in (("person_name_context", _NAME), ("address_context", _ADDRESS)):
                for m in rx.finditer(t):
                    yield kind, m.group(1).strip()
        if "-----BEGIN " in t and _PRIVATE_KEY.search(t):
            # The marker itself is a candidate; multiline opaque key bodies are not reconstructed.
            for m in _PRIVATE_KEY.finditer(t):
                yield "private_key_marker", m.group()


_AMBIGUOUS_HEADERS = {"name", "account", "address"}

def parse_columns(specs):
    """Parse non-sensitive sheet-index:column selections, e.g. 1:B."""
    out = {}
    for spec in specs or ():
        m = re.fullmatch(r"([1-9][0-9]{0,4}):([A-Z]{1,3})", spec.upper())
        if not m:
            raise ValueError("invalid sensitive-column selection")
        col = 0
        for c in m.group(2):
            col = col * 26 + ord(c) - 64
        if col > 16384 or int(m.group(1)) > 10000:
            raise ValueError("sensitive-column selection outside workbook bounds")
        out.setdefault(int(m.group(1)), set()).add(col)
    return out


class Discovery(Scan):
    def __init__(self, limits=None, columns=None, inferred_columns=True, capture_coordinates=False):
        super().__init__([], {**PRIVACY_LIMITS, **(limits or {})})
        self.strict = True
        self.candidates = {}  # exact internal value -> category set; never returned in public report
        self.detected = Counter()
        self.locations = Counter()
        self.units = self.chars = 0
        self._detected_at = set()
        self.columns = columns or {}
        self.inferred_columns = inferred_columns
        self.ambiguous_values = set()
        self.capture_coordinates = capture_coordinates
        self.coordinate_samples = {} if capture_coordinates else None

    def _bounded(self, size):
        self.units += 1
        self.chars += size
        if size > MAX_UNIT_CHARS or self.units > MAX_DISCOVERY_UNITS or self.chars > MAX_DISCOVERY_CHARS:
            self.limits_hit.append("discovery_scan_budget")
            raise _Stop

    def add_candidate(self, kind, val, loc):
        if kind == "credential_incomplete":
            self.limits_hit.append("unsupported_credential_syntax")
            return
        if len(val) == 2 and kind.startswith("person_name"):
            # A two-character name is a valid contextual candidate but cannot be safely reused
            # as an unconstrained known-value replacement across the workbook.
            self.limits_hit.append("short_contextual_candidate")
        elif len(val) < 3 or len(val) > 256:
            self.limits_hit.append("unsupported_candidate_length")
            return
        if len(self.candidates) >= MAX_DISCOVERY_VALUES and val not in self.candidates:
            self.limits_hit.append("discovery_value_budget")
            raise _Stop
        self.candidates.setdefault(val, set()).add(kind)
        if self.capture_coordinates and loc.get("kind") in {"cell","inline-string","inline-string-phonetic","formula-text","formula-cache","formula-derived-literal","contextual-cell"}:
            idx, ref = loc.get("sheet"), loc.get("where")
            parsed = split_ref(ref) if isinstance(ref,str) else None
            if type(idx) is int and 1 <= idx <= 10000 and parsed and 1 <= parsed[0] <= 16384 and 1 <= parsed[1] <= 1048576:
                samples=self.coordinate_samples.setdefault(val,set())
                if len(samples)<10:
                    samples.add((idx,parsed[1],parsed[0]))
        # Source-controlled values/paths are never included in output, even if unrecognized.
        category = loc.get("kind", "other")
        dedup = (kind, val, category, loc.get("part"), loc.get("where"))
        if dedup not in self._detected_at:
            self._detected_at.add(dedup)
            self.detected[kind] += 1
            self.locations[category] += 1
            if len(self._detected_at) > self.limits["max_findings"]:
                self.limits_hit.append("max_findings")
                raise _Stop

    def unit(self, text, loc, date_style=False):
        if not text or schema_structural_value(text, loc):
            return
        self._bounded(len(text))
        for kind, value in recognize(text):
            self.add_candidate(kind, value, loc)

    def bytes_unit(self, data, loc):
        # opaque bytes cannot be exhaustively recognized; underlying scan reports coverage gaps
        for enc in ("utf-8", "utf-16-le", "utf-16-be"):
            if len(data) > MAX_UNIT_CHARS:
                self.limits_hit.append("opaque_byte_discovery_limit")
                return
            self.unit(data.decode(enc, errors="replace"), loc)

    def contextual(self, roots, model):
        sst = roots.get(model["sst"])
        shared = [_text(si) for si in _kids(sst, "si")] if sst is not None else []
        selected_seen = set()
        for idx, (part, state) in model["sheets"].items():
            if part not in roots:
                continue
            header = None
            selected = self.columns.get(idx, set())
            if not selected and not self.inferred_columns:
                continue
            for sd in _kids(roots[part], "sheetData"):
                if header is not None and not header and not selected:
                    break
                for row in _kids(sd, "row"):
                    cells = {}
                    for c in _kids(row, "c"):
                        ref = c.get("r", "")
                        pos = split_ref(ref)
                        if not pos:
                            continue
                        if pos[0] in selected:
                            selected_seen.add((idx,pos[0]))
                        elif header is not None and pos[0] not in header:
                            # Pattern discovery already scanned every cell. This
                            # separate pass only needs the selected/header columns.
                            continue
                        t = c.get("t", "n")
                        v = next(iter(_kids(c, "v")), None)
                        inl = next(iter(_kids(c, "is")), None)
                        text = _text(inl) if inl is not None else (v.text or "" if v is not None else "")
                        if t == "s":
                            text = shared[int(text)] if text.isdigit() and len(text) <= 9 and int(text) < len(shared) else ""
                        if text:
                            cells[pos[0]] = (text, ref)
                    if not cells:
                        continue
                    first = header is None
                    if first:
                        header = {}
                        if self.inferred_columns:
                            header = {col: (label, normalized(value).strip().casefold() in _AMBIGUOUS_HEADERS)
                                      for col, (value, _) in cells.items()
                                      for label, names in _HEADERS.items()
                                      if normalized(value).strip().casefold() in names}
                        if not header and not selected:
                            break
                    for col, (value, ref) in cells.items():
                        if col in selected:
                            category, ambiguous = "selected_column_candidate", False
                        elif not first and col in header:
                            label, ambiguous = header[col]
                            category = label + "_column_candidate"
                        else:
                            continue
                        v = normalized(value).strip()
                        if v == "REDACTED" or (category != "credential_column_candidate" and category != "selected_column_candidate" and v.upper() in {"N/A", "NONE", "NULL", "-", "UNKNOWN"}):
                            continue
                        self._bounded(len(v))
                        if len(v) > 256 or len(v) < 3 and not (len(v) == 2 and category.startswith("person_name")):
                            self.limits_hit.append("unsupported_contextual_value")
                            continue
                        self.add_candidate(category, v, {"kind":"contextual-cell","part":part,"where":ref,"sheet":idx})
                        if ambiguous:
                            self.ambiguous_values.add(v)
        if set((idx,col) for idx,cols in self.columns.items() for col in cols)-selected_seen:
            self.problems.append("selected column not found")
        # Rich drawing text: concatenate runs in text-body/paragraph without crossing paragraphs.
        for part, root in roots.items():
            if "drawings/" not in part and "charts/" not in part:
                continue
            for el in root.iter():
                if local(el.tag) == "p":
                    joined = _text(el, skip=())
                    if joined:
                        self.unit(joined, {"kind": "drawing-rich-text", "part": part, "where": "paragraph"})

    def finish(self):
        complete = not (self.fatal or self.not_inspected or self.problems or self.gaps or self.limits_hit)
        verdict = ("LEAK" if self.candidates else self.fatal[0] if self.fatal else "CLEAN" if complete else "INCOMPLETE")
        return {
            "verdict": verdict, "exit_code": {"CLEAN": 0, "LEAK": 1}.get(verdict, 2),
            "coverage_complete": complete, "candidate_values": len(self.candidates),
            "categories": dict(sorted(self.detected.items())),
            "location_kinds": dict(sorted(self.locations.items())),
            "parts_parsed": len(self.parsed),
            "ambiguous_context_candidates": len(self.ambiguous_values),
            "opaque_parts": len(self.not_inspected) + len(self.gaps),
            "limits_hit": sorted(set(self.limits_hit)),
            "note": "CLEAN means no candidate detected under the documented rules; not a universal PII or safety guarantee.",
        }


def inspect_zip_envelope(z, scan, size):
    """Reject ambiguous local/central ZIP layouts and count otherwise opaque metadata.

    A central directory alone misses local extra fields, preamble/trailing bytes,
    and unreferenced local records. Compare every local record boundary without
    decompressing anything. Fresh sanitized output removes normal ZIP metadata.
    """
    infos = sorted(z.infolist(), key=lambda info: info.header_offset)
    if len(infos) > scan.limits["max_members"]:
        scan.fatal = ("INCOMPLETE", "member count over limit")
        return
    stream = z.fp
    def opaque(reason, start, count):
        scan.gaps.append({"reason": reason})
        if 0 < count <= MAX_UNIT_CHARS:
            stream.seek(start)
            scan.bytes_unit(stream.read(count), {"kind": "zip-envelope-metadata"})
    if infos and infos[0].header_offset != 0:
        opaque("archive envelope ambiguity", 0, infos[0].header_offset)
    for idx, info in enumerate(infos):
        stream.seek(info.header_offset)
        fixed = stream.read(30)
        if len(fixed) != 30 or fixed[:4] != b"PK\x03\x04":
            scan.fatal = ("MALFORMED", "invalid local record")
            return
        _, _, flags, _, _, _, _, _, _, nlen, xlen = struct.unpack("<4s5H3I2H", fixed)
        extra_pos = info.header_offset + 30 + nlen
        if xlen:
            opaque("member metadata", extra_pos, xlen)
        end = extra_pos + xlen + info.compress_size
        next_start = infos[idx+1].header_offset if idx+1 < len(infos) else z.start_dir
        gap = next_start - end
        if gap < 0:
            scan.fatal = ("MALFORMED", "overlapping local records")
            return
        if flags & 8:
            if gap not in (12,16,20,24):
                opaque("archive envelope ambiguity", end, gap)
                continue
            stream.seek(end)
            desc = stream.read(gap)
            if gap in (16,24):
                if desc[:4] != b"PK\x07\x08":
                    opaque("archive envelope ambiguity", end, gap)
                    continue
                desc = desc[4:]
            actual = struct.unpack("<III" if len(desc)==12 else "<IQQ",desc)
            if actual != (info.CRC, info.compress_size, info.file_size):
                opaque("archive envelope ambiguity", end, gap)
        elif gap:
            opaque("archive envelope ambiguity", end, gap)
    eocd = size - 22 - len(z.comment)
    if eocd < 0:
        scan.fatal = ("MALFORMED", "missing end record")
        return
    stream.seek(eocd)
    tail = stream.read(22)
    if len(tail) != 22 or tail[:4] != b"PK\x05\x06":
        scan.gaps.append({"reason": "archive envelope ambiguity"})
        return
    _, disk, cd_disk, n1, n2, cd_size, offset, comment_size = struct.unpack("<4s4H2IH", tail)
    if disk or cd_disk or n1!=len(infos) or n2!=len(infos) or comment_size!=len(z.comment) or (
        z.start_dir + cd_size != eocd or offset!=z.start_dir
    ):
        scan.gaps.append({"reason": "archive envelope ambiguity"})


def analyze(path, limits=None, columns=None, inferred_columns=True, *, capture_coordinates=False):
    """Internal result includes ephemeral sensitive candidate strings; use discover() for public output."""
    scan = Discovery(limits, columns, inferred_columns, capture_coordinates)
    try:
        with open_regular(path) as (f, initial):
            size = initial.st_size
            if size > scan.limits["max_file_bytes"]:
                scan.fatal = ("INCOMPLETE", "file over limit")
                return scan
            if f.read(8) == OLE_MAGIC:
                scan.fatal = ("UNSUPPORTED", "OLE")
                return scan
            scan.unit(os.path.basename(path), {"kind": "file-name"})
            scan.fatal = central_preflight(f, size, scan.limits["max_members"])
            if scan.fatal:
                return scan
            with zipfile.ZipFile(f) as z:
                inspect_zip_envelope(z, scan, size)
                if scan.fatal:
                    return scan
                # ZIP metadata is not part of the OOXML tree and must not be mistaken for fully-inspected content.
                if z.comment:
                    scan.bytes_unit(z.comment, {"kind": "zip-comment"})
                    scan.gaps.append({"reason": "archive comment"})
                for info in z.infolist():
                    if info.comment or info.extra:
                        scan.bytes_unit(info.comment + info.extra, {"kind": "zip-member-metadata"})
                        scan.gaps.append({"reason": "member metadata"})
                _scan_zip(z, scan)
            if stat_identity(os.fstat(f.fileno())) != stat_identity(initial):
                scan.problems.append("input changed during scan")
    except _Stop:
        pass
    except (OSError, zipfile.BadZipFile, ValueError, OverflowError, UnicodeError):
        scan.fatal = ("MALFORMED", "unreadable package")
    return scan


def discover(path, limits=None, columns=None, inferred_columns=True):
    return analyze(path, limits, columns, inferred_columns).finish()
