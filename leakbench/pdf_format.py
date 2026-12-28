"""Conservative PDF text inspection and explicitly lossy local reconstruction.

No source PDF objects are carried into exports. The parser runs in a bounded
child and reports never include source strings, object names, or paths.
"""
from __future__ import annotations

import base64
from collections import defaultdict
from io import BytesIO
import json
import importlib.metadata
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import textwrap
import unicodedata
import xml.etree.ElementTree as ET

from .discovery import recognize
from .fileio import open_regular, stat_identity

MAX_FILE = 8 << 20
MAX_TEXT = 1 << 20
MAX_PAGES = 200
MAX_OBJECTS = 3000
MAX_STRINGS = 30000
MAX_TARGETS = 1000
MAX_STREAM = 2 << 20
MAX_WORK = 8 << 20
MAX_VALUES_BYTES = 1 << 20
MAX_OUTPUT = 16 << 20
TIMEOUT = 30
DEPENDENCIES = ("pypdf==6.21.4", "pdfminer.six==20251230")


class _Refused(Exception):
    pass


def _report(status="INCOMPLETE", *, findings=(), blockers=(), **extra):
    return {"format": "pdf", "status": status, "exit_code": 1 if status == "LEAK" else
            0 if status in {"SCANNED", "VERIFIED_COPY_CREATED"} else 2,
            "coverage_complete": not blockers and status in {"SCANNED", "LEAK", "VERIFIED_COPY_CREATED"},
            "findings": list(findings), "candidate_count": len(findings),
            "blockers": sorted(set(blockers)), "automatic_release_authorized": False,
            "scope": "Supported PDF text and parsed strings; no guarantee of anonymity.", **extra}


def _refused(reason):
    return _report("REFUSED", blockers=[reason], output_created=False, lossy=True)


def _known(known_values):
    if isinstance(known_values, (str, bytes)):
        raise _Refused("INVALID_TARGETS")
    values = tuple(known_values or ())
    if len(values) > MAX_TARGETS or any(type(v) is not str or not 1 <= len(v) <= 4096
                                        for v in values):
        raise _Refused("INVALID_TARGETS")
    if sum(len(v.encode("utf-8")) for v in values) > MAX_VALUES_BYTES:
        raise _Refused("TARGET_LIMIT")
    return tuple(dict.fromkeys(values))


def _compact(s):
    return "".join(unicodedata.normalize("NFKC", s).split())


def _canon(s):
    return " ".join(s.split())


def _scan_filename(path, targets):
    name = os.path.basename(os.fspath(path))
    return any(v in name or _compact(v) and _compact(v) in _compact(name) for v in targets)


def _snapshot(path):
    with open_regular(path) as (stream, before):
        if before.st_size > MAX_FILE:
            raise _Refused("FILE_SIZE_LIMIT")
        data = stream.read(MAX_FILE + 1)
        if len(data) > MAX_FILE or len(data) != before.st_size or stat_identity(os.fstat(stream.fileno())) != stat_identity(before):
            raise _Refused("SOURCE_CHANGED_OR_LIMIT")
    if stat_identity(os.stat(path)) != stat_identity(before):
        raise _Refused("SOURCE_CHANGED_OR_LIMIT")
    return data, stat_identity(before)


def _run(operation, data, *, known=(), replacements=None):
    # Do not send source data to an external process/service or through the
    # command line. This is a local helper with input over an anonymous pipe.
    request = json.dumps({"op": operation, "data": base64.b64encode(data).decode("ascii"),
                          "known": known, "replacements": replacements or {}}, ensure_ascii=True).encode("ascii")
    package_parent = str(Path(__file__).resolve().parent.parent)
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--pdf-worker"]
    else:
        # Isolated mode ignores PYTHONPATH, user site, and the untrusted cwd.
        # Add only this installed package/source location, not the input directory.
        cmd = [sys.executable, "-I", "-c", "import sys;sys.path.insert(0,sys.argv[1]);"
               "from leakbench.pdf_format import _worker;_worker()", package_parent]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    # Pass only ordinary OS loader/temp/locale settings. No CMap path, Python
    # path, proxy credentials, API keys, or service/network environment.
    keep = {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "TMPDIR",
            "LANG", "LC_ALL", "LC_CTYPE"}
    env = {k:v for k,v in os.environ.items() if k.upper() in keep}
    if getattr(sys, "frozen", False) and os.name == "posix":
        # The approved bundled shared-library directory, not inherited paths.
        bundled = getattr(sys, "_MEIPASS", None)
        if bundled:
            env["LD_LIBRARY_PATH"] = bundled
    try:
        result = subprocess.run(cmd, cwd=str(Path(__file__).resolve().parent.parent), input=request,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=TIMEOUT,
                                check=False, creationflags=flags, env=env)
        if result.returncode or len(result.stdout) > MAX_OUTPUT * 2:
            return {"report": _report("INCOMPLETE", blockers=["PDF_HELPER_FAILURE"])}
        parsed = json.loads(result.stdout)
        if type(parsed) is not dict or type(parsed.get("report")) is not dict:
            raise ValueError
        return parsed
    except subprocess.TimeoutExpired:
        return {"report": _report("INCOMPLETE", blockers=["PDF_HELPER_TIMEOUT"])}
    except Exception:
        return {"report": _report("INCOMPLETE", blockers=["PDF_HELPER_FAILURE"])}


def inspect_document(path, *, known_values=()):
    """Read-only, JSON-safe candidate report; errors are fixed non-secret codes."""
    try:
        targets = _known(known_values)
        data, identity = _snapshot(path)
        obj = _run("inspect", data, known=targets)
        if stat_identity(os.stat(path)) != identity:
            return _report(blockers=["SOURCE_CHANGED_OR_LIMIT"])
        report = obj["report"]
        if _scan_filename(path, targets):
            report["findings"].append({"category": "known_value", "location": {"kind": "filename"}})
            report["candidate_count"] += 1
            if report["status"] == "SCANNED":
                report.update(status="LEAK", exit_code=1)
        return report
    except _Refused as exc:
        return _report(blockers=[str(exc)])
    except Exception:
        return _report("MALFORMED", blockers=["LOCAL_INPUT_ERROR"])


def extract_candidate_values(path, *, known_values=(), allow_lossy=False):
    """Private in-memory values. Never print, log or include in public reports."""
    try:
        targets = _known(known_values)
        data, identity = _snapshot(path)
        obj = _run("candidates", data, known=targets)
        r = obj["report"]
        if not (r.get("coverage_complete") or (allow_lossy is True and r.get("text_only_eligible"))) or stat_identity(os.stat(path)) != identity:
            raise ValueError
        return tuple(obj.get("values", ()))
    except Exception:
        raise ValueError("PDF_COVERAGE_INCOMPLETE") from None


def transform_document(path, out, *, replacements: dict[str, str], allow_lossy=False):
    """Build a new text-only PDF, only after explicit loss-of-layout consent."""
    if allow_lossy is not True:
        return _refused("EXPLICIT_LOSSY_CONSENT_REQUIRED")
    stage = None
    try:
        if type(replacements) is not dict:
            raise _Refused("INVALID_REPLACEMENTS")
        targets = _known(replacements)
        if any(type(v) is not str or not v or len(v) > 4096 or any(ord(c) < 32 for c in v) for v in replacements.values()):
            raise _Refused("INVALID_REPLACEMENTS")
        if sum(len(v.encode("utf-8")) for v in replacements.values()) > MAX_VALUES_BYTES:
            raise _Refused("TARGET_LIMIT")
        if any(a in b or _compact(a) and _compact(a) in _compact(b) for a in targets for b in replacements.values()):
            raise _Refused("REPLACEMENT_CONTAINS_TARGET")
        dest = Path(out).absolute()
        if dest.suffix.lower() != ".pdf" or os.path.lexists(dest) or dest == Path(path).absolute():
            raise _Refused("OUTPUT_MUST_BE_NEW_PDF")
        if _scan_filename(dest, targets):
            raise _Refused("OUTPUT_NAME_CONTAINS_TARGET")
        data, ident = _snapshot(path)
        obj = _run("transform", data, known=targets, replacements=replacements)
        report = obj["report"]
        if report.get("status") != "VERIFIED_COPY_CREATED" or not report.get("output_created"):
            return _refused((report.get("blockers") or ["PDF_POSTCHECK_REFUSED"])[0])
        output = base64.b64decode(obj["output"], validate=True)
        if not output.startswith(b"%PDF-") or len(output) > MAX_OUTPUT:
            raise _Refused("PDF_HELPER_INVALID_OUTPUT")
        if stat_identity(os.stat(path)) != ident:
            raise _Refused("SOURCE_CHANGED_OR_LIMIT")
        fd, name = tempfile.mkstemp(prefix=".leakbench-pdf-", suffix=".pdf", dir=dest.parent)
        stage = Path(name)
        with os.fdopen(fd, "wb") as stream:
            stream.write(output)
            stream.flush()
            os.fsync(stream.fileno())
        if stat_identity(os.stat(path)) != ident or stage.read_bytes() != output:
            raise _Refused("COPY_OR_SOURCE_CHANGED")
        # Atomic no-replace publish on the same filesystem; fail if unavailable.
        os.link(stage, dest)
        return report
    except _Refused as exc:
        return _refused(str(exc))
    except Exception:
        return _refused("LOCAL_OPERATION_FAILED")
    finally:
        if stage is not None:
            try:
                stage.unlink(missing_ok=True)
            except OSError:
                pass


def _limits(pypdf):
    return pypdf.apply_configuration(
        maximum_declared_stream_length=MAX_STREAM, array_based_stream_maximum_output_length=MAX_STREAM,
        array_maximum_element_count=20000, dictionary_maximum_element_count=10000,
        zlib_maximum_output_length=MAX_STREAM, zlib_maximum_recovery_input_length=MAX_STREAM,
        lzw_maximum_output_length=MAX_STREAM, run_length_maximum_output_length=MAX_STREAM,
        stream_filters_maximum_length=2, stream_decoding_work_maximum_length=MAX_WORK,
        stream_parsing_work_maximum_count=100000, page_tree_maximum_depth=32,
        page_tree_maximum_entries=MAX_OBJECTS, page_tree_maximum_page_entries=MAX_OBJECTS,
        xform_maximum_invocations_per_extraction=100)


def _raw_variants(value):
    for enc in ("utf-8", "utf-16-le", "utf-16-be", "cp1252"):
        try:
            yield value.encode(enc)
        except UnicodeError:
            pass


def _scan(data, known):
    import pypdf
    from pypdf.generic import (IndirectObject, DictionaryObject, ArrayObject, StreamObject,
                               TextStringObject, ByteStringObject, NameObject, ContentStream)
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTTextContainer

    blockers = set()
    discarded_structures = set()
    records = defaultdict(set)
    pages_text = []
    string_count = 0
    total_text = 0

    def collect(value, kind, index=None):
        nonlocal string_count, total_text
        if not value:
            return
        string_count += 1
        total_text += len(value)
        if string_count > MAX_STRINGS or total_text > MAX_TEXT:
            raise _Refused("TEXT_WORK_LIMIT")
        loc = (kind, index)
        for target in known:
            if target in value:
                records[target].add(("known_value", loc))
            elif _compact(target) and _compact(target) in _compact(value):
                records[target].add(("known_value_normalized_or_split", loc))
                blockers.add("NORMALIZED_OR_SPLIT_MATCH")
        for category, found in recognize(value):
            if category in {"credential_incomplete", "private_key_marker"}:
                blockers.add("UNSUPPORTED_CREDENTIAL_BODY")
            elif found and len(found) <= 4096:
                records[found].add((category, loc))
        if kind == "page_text":
            # Check bounded adjacent-line joins for obvious split identifiers.
            # Do not invent a longer candidate by extending an independently
            # recognized complete identifier on either side.
            lines = value.split("\n")
            if len(lines) > MAX_STRINGS:
                raise _Refused("TEXT_WORK_LIMIT")
            for a, b in zip(lines, lines[1:]):
                left, right = a.rstrip()[-512:], b.lstrip()[:512]
                if not left or not right:
                    continue
                joined = left + right
                alone = tuple(v for _,v in recognize(left)) + tuple(v for _,v in recognize(right))
                for category, found in recognize(joined):
                    pos = joined.find(found)
                    if pos >= 0 and pos < len(left) < pos + len(found) and not any(v in found for v in alone):
                        records[found].add((category, ("split_candidate", index)))
                        blockers.add("AUTOMATIC_SPLIT_CANDIDATE")
        if len(records) > MAX_TARGETS:
            raise _Refused("CANDIDATE_LIMIT")

    if not data.startswith(b"%PDF-") or not re.search(rb"%%EOF[\x00\t\r\n\f ]*\Z", data):
        return _report("MALFORMED", blockers=["INVALID_PDF_ENVELOPE"]), (), ()
    # Multiple revisions or ambiguous xref stream history: no optimistic verdict.
    if len(re.findall(rb"(?m)^startxref\s*$", data)) != 1 or len(re.findall(rb"(?m)^%%EOF\s*$", data)) != 1:
        blockers.add("INCREMENTAL_OR_AMBIGUOUS_REVISION")
    # Independently look for exact bytes for explicit values, including trailer,
    # unreferenced content, or comments. This is only additive evidence.
    for target in known:
        if any(needle and needle in data for needle in _raw_variants(target)):
            records[target].add(("known_value_raw_bytes", ("raw_pdf", None)))
    with _limits(pypdf):
        reader = pypdf.PdfReader(BytesIO(data), strict=True, root_object_recovery_limit=0,
                                 xref_stream_maximum_entries=MAX_OBJECTS)
        if reader.is_encrypted:
            return _report("UNSUPPORTED", blockers=["ENCRYPTED_PDF"]), (), ()
        if "/Prev" in reader.trailer or "/XRefStm" in reader.trailer or reader.xref_objStm:
            blockers.add("OBJECT_STREAM_OR_INCREMENTAL")
        refs = [(gen, num) for gen, offsets in reader.xref.items() for num in offsets if num]
        if len(refs) > MAX_OBJECTS:
            raise _Refused("OBJECT_COUNT_LIMIT")
        # Reject unindexed objects and duplicate declarations rather than ignore
        # alternate stale payloads. A false match inside stream data is a refusal.
        declared = [(int(g), int(n)) for n,g in re.findall(rb"(?m)^([0-9]{1,9})[ \t]+([0-9]{1,5})[ \t]+obj(?:\s|$)", data)]
        if len(declared) != len(set(declared)) or set(declared) != set(refs):
            blockers.add("UNINDEXED_OR_DUPLICATE_OBJECT")
        pages = reader.pages
        if len(pages) > MAX_PAGES or not len(pages):
            raise _Refused("PAGE_COUNT_LIMIT")
        allowed_streams = set()
        total_decoded = 0

        def refkey(obj):
            r = obj if isinstance(obj, IndirectObject) else getattr(obj, "indirect_reference", None)
            return (r.generation, r.idnum) if isinstance(r, IndirectObject) else id(obj)

        def supported_stream(obj):
            nonlocal total_decoded
            o = obj.get_object()
            if not isinstance(o, StreamObject):
                blockers.add("UNEXPECTED_CONTENT_STREAM")
                return False
            if refkey(obj) in allowed_streams:
                return True
            filters = o.get("/Filter", [])
            filters = filters.get_object() if isinstance(filters, IndirectObject) else filters
            if not isinstance(filters, (list, tuple)):
                filters = [filters]
            if any(str(f) not in {"/FlateDecode", "/ASCII85Decode", "/ASCIIHexDecode"} for f in filters):
                blockers.add("UNSUPPORTED_STREAM_ENCODING")
                return False
            if "/DecodeParms" in o:
                blockers.add("STREAM_DECODE_PARAMETERS")
                return False
            d = o.get_data()
            total_decoded += len(d)
            if len(d) > MAX_STREAM or total_decoded > MAX_WORK:
                raise _Refused("DECODE_WORK_LIMIT")
            allowed_streams.add(refkey(obj))
            # Raw decoded known markers are supplemental; normal extracted text
            # is independently checked before any reconstructed export.
            for target in known:
                if any(needle and needle in d for needle in _raw_variants(target)):
                    records[target].add(("known_value_decoded_stream", ("pdf_stream", None)))
            return True

        def recognized_discardable_stream(obj, kind):
            o = obj.get_object()
            if not supported_stream(obj):
                return
            data = o.get_data()
            if kind == "embedded_truetype_font":
                if not data.startswith((b"\0\1\0\0", b"true")):
                    blockers.add("UNSUPPORTED_EMBEDDED_FONT")
                    return
                # Glyph programs are not semantically inspected. Explicit
                # text-only export discards the entire recognized font program.
                discarded_structures.add(kind)
            elif kind == "xmp_xml":
                try:
                    text = data.decode("utf-8-sig")
                    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
                        raise ValueError
                    node = ET.fromstring(text)
                    for i, e in enumerate(node.iter()):
                        if i > 10000:
                            raise ValueError
                        collect(str(e.tag), "metadata_xml")
                        collect(e.text or "", "metadata_xml")
                        collect(e.tail or "", "metadata_xml")
                        for k, v in e.attrib.items():
                            collect(k, "metadata_xml")
                            collect(v, "metadata_xml")
                except Exception:
                    blockers.add("UNSUPPORTED_XMP_METADATA")
                    return
                discarded_structures.add(kind)

        # Permit only well-typed, bounded structures that are never copied to
        # the new text-only PDF. Their presence stays explicitly outside the
        # source's complete coverage, even after a successful new-copy export.
        for gen, num in refs:
            obj = reader.get_object(IndirectObject(num, gen, reader))
            if not isinstance(obj, DictionaryObject):
                continue
            if "/FontFile2" in obj and obj.get("/Type") == "/FontDescriptor":
                recognized_discardable_stream(obj.raw_get("/FontFile2"), "embedded_truetype_font")
            if "/Metadata" in obj and obj.get("/Type") == "/Catalog":
                met = obj.raw_get("/Metadata").get_object()
                if isinstance(met, StreamObject) and met.get("/Type") == "/Metadata" and met.get("/Subtype") == "/XML":
                    recognized_discardable_stream(obj.raw_get("/Metadata"), "xmp_xml")
            if "/StructTreeRoot" in obj and obj.get("/Type") == "/Catalog":
                st = obj.raw_get("/StructTreeRoot").get_object()
                if isinstance(st, DictionaryObject) and st.get("/Type") == "/StructTreeRoot":
                    discarded_structures.add("tagged_structure")

        # Catalog features with content outside straightforward page text.
        dangerous = {"/Annots", "/AcroForm", "/XFA", "/JavaScript", "/JS", "/OpenAction",
                     "/AA", "/EmbeddedFiles", "/Filespec", "/AF", "/Names", "/Outlines",
                     "/OCProperties", "/OC", "/RichMedia", "/Collection", "/Perms",
                     "/SigFlags", "/ByteRange", "/EF", "/PieceInfo", "/StructTreeRoot",
                     "/ActualText", "/Alt", "/AA", "/Metadata", "/XObject", "/Pattern",
                     "/Shading", "/ExtGState", "/FontFile", "/FontFile2", "/FontFile3"}

        # Page extraction reads only bounded text streams and ordinary fonts.
        for idx, page in enumerate(pages, 1):
            can_extract = True
            if any(k in page for k in ("/Annots", "/AA", "/PieceInfo", "/Group")):
                blockers.add("PAGE_EXTRA_CONTENT")
            try:
                if int(page.get("/Rotate", 0)) != 0 or tuple(page.cropbox) != tuple(page.mediabox):
                    blockers.add("PAGE_GEOMETRY_OR_CROP")
            except Exception:
                blockers.add("PAGE_GEOMETRY_OR_CROP")
            res = page.get("/Resources", DictionaryObject()).get_object()
            if any(k in res for k in ("/XObject", "/ExtGState", "/Pattern", "/Shading", "/Properties")):
                blockers.add("EXTERNAL_OR_OPAQUE_PAGE_CONTENT")
                # Do not invoke form XObjects or arbitrary nested streams.
                if "/XObject" in res:
                    can_extract = False
            fonts = res.get("/Font", DictionaryObject()).get_object()
            if not isinstance(fonts, DictionaryObject):
                raise _Refused("INVALID_FONT_RESOURCES")
            for f in fonts.values():
                f = f.get_object()
                if f.get("/Subtype") not in ("/Type1", "/TrueType", "/Type0"):
                    blockers.add("UNSUPPORTED_FONT")
                    can_extract = False
                if f.get("/ToUnicode") is not None:
                    can_extract = supported_stream(f.raw_get("/ToUnicode")) and can_extract
                # Font programs are never copied; unknown embedded fonts are a
                # coverage gap and prevent loss-of-layout conversion.
            if "/Contents" in page:
                c = page.raw_get("/Contents")
                actual = c.get_object()
                streams = actual if isinstance(actual, ArrayObject) else [c]
                for item in streams:
                    can_extract = supported_stream(item) and can_extract
            if not can_extract:
                blockers.add("PAGE_TEXT_UNVERIFIED")
                pages_text.append("")
                continue
            content = page.get_contents()
            if content is not None:
                # Keep common text-state operators; refuse drawings, clipping,
                # graphics-state opacity, hidden layers and inline images.
                allowed = {b"BT", b"ET", b"Tf", b"Tj", b"TJ", b"Tm", b"Td", b"TD", b"T*",
                           b"TL", b"Tc", b"Tw", b"Tz", b"Ts", b"Tr", b"'", b'"',
                           b"q", b"Q", b"cm", b"g", b"G", b"rg", b"RG", b"k", b"K"}
                ops = content.operations
                clip_index = None
                painted = False
                fill_white = False
                font_size = None
                rise = leading = 0.0
                line_x = line_y = 0.0
                in_text = False
                graphics_stack = []
                for oi, (args, op) in enumerate(ops):
                    # Some native office exporters clip to the physical page
                    # and add ordinary tagged-content markers. Accept only an
                    # initial near-exact full-page clip, never arbitrary clips.
                    if op == b"re" and not painted and clip_index is None and len(args)==4 and oi+2<len(ops):
                        box=page.mediabox
                        x,y,w,h=map(float,args)
                        if (ops[oi+1][1] in (b"W",b"W*") and ops[oi+2][1]==b"n"
                                and abs(x-float(box.left))<=.1 and abs(y-float(box.bottom))<=.1
                                and abs(x+w-float(box.right))<=.1 and abs(y+h-float(box.top))<=.1):
                            clip_index=oi
                            discarded_structures.add("full_page_clip")
                    if clip_index is not None and clip_index<=oi<=clip_index+2:
                        continue
                    # Track obvious hidden rendering and text origins, including
                    # Td-based native Office exports. This is not a full visual
                    # PDF rendering engine; unsupported transformations refuse.
                    if op == b"q":
                        graphics_stack.append((fill_white, font_size, rise, leading))
                    elif op == b"Q":
                        if not graphics_stack:
                            blockers.add("UNBALANCED_GRAPHICS_STATE")
                        else:
                            fill_white, font_size, rise, leading = graphics_stack.pop()
                    elif op in (b"g", b"rg", b"k"):
                        expected_args = {b"g":1,b"rg":3,b"k":4}[op]
                        if len(args) != expected_args or any(not 0 <= float(v) <= 1 for v in args):
                            blockers.add("UNSUPPORTED_TEXT_COLOR")
                        else:
                            fill_white = (all(float(v)>=.95 for v in args) if op in (b"g",b"rg") else
                                          all(float(v)<=.05 for v in args))
                    elif op == b"BT":
                        if in_text:
                            blockers.add("UNBALANCED_TEXT_STATE")
                        line_x = line_y = 0.0
                        in_text = True
                    elif op == b"ET":
                        if not in_text:
                            blockers.add("UNBALANCED_TEXT_STATE")
                        in_text = False
                    elif op == b"Tf" and len(args)==2:
                        font_size = float(args[1])
                    elif op == b"TL" and len(args)==1:
                        leading = float(args[0])
                    elif op == b"Ts" and len(args)==1:
                        rise = float(args[0])
                    elif op == b"Tz" and (len(args)!=1 or not 10<=float(args[0])<=500):
                        blockers.add("HIDDEN_OR_UNSUPPORTED_TEXT_SCALE")
                    elif op == b"Tm" and len(args)==6:
                        line_x,line_y = float(args[4]),float(args[5])
                    elif op in (b"Td",b"TD") and len(args)==2:
                        line_x += float(args[0])
                        line_y += float(args[1])
                        if op == b"TD":
                            leading = -float(args[1])
                    elif op == b"T*" and not args:
                        line_y -= leading
                    if op in (b"Tj",b"TJ",b"'",b'"'):
                        painted = True
                        if op in (b"'",b'"'):
                            line_y -= leading
                        if not in_text or font_size is None or not 1 < font_size <= 256:
                            blockers.add("HIDDEN_OR_UNSUPPORTED_FONT_SIZE")
                        if fill_white:
                            blockers.add("POSSIBLY_HIDDEN_WHITE_TEXT")
                        if not (float(page.mediabox.left) <= line_x < float(page.mediabox.right)
                                and float(page.mediabox.bottom) <= line_y+rise < float(page.mediabox.top)):
                            blockers.add("OFF_PAGE_TEXT")
                    if op == b"w" and len(args)==1:
                        continue
                    if op == b"BMC" and len(args)==1 and str(args[0])=="/Artifact":
                        discarded_structures.add("tagged_structure")
                        continue
                    if op == b"BDC" and len(args)==2 and str(args[0]) in ("/Standard","/Span","/P","/H1","/H2","/H3","/Artifact"):
                        props=args[1]
                        if isinstance(props, DictionaryObject) and set(map(str,props.keys()))=={"/MCID"} and type(props.get("/MCID")).__name__=="NumberObject":
                            discarded_structures.add("tagged_structure")
                            continue
                    if op==b"EMC" and not args:
                        discarded_structures.add("tagged_structure")
                        continue
                    if op not in allowed:
                        blockers.add("UNSUPPORTED_PAGE_OPERATOR")
                    if op == b"Tr" and (len(args) != 1 or args[0] != 0):
                        blockers.add("HIDDEN_TEXT_RENDER_MODE")
                    if op == b"cm" and tuple(args) != (1, 0, 0, 1, 0, 0):
                        blockers.add("PAGE_TEXT_TRANSFORM")
                    if op == b"Tm":
                        if len(args) != 6 or tuple(args[:4]) != (1, 0, 0, 1):
                            blockers.add("PAGE_TEXT_TRANSFORM")
                        elif not (float(page.mediabox.left) <= float(args[4]) <= float(page.mediabox.right)
                                  and float(page.mediabox.bottom) <= float(args[5]) <= float(page.mediabox.top)):
                            blockers.add("OFF_PAGE_TEXT")
                if graphics_stack or in_text:
                    blockers.add("UNBALANCED_PAGE_STATE")
            txt = page.extract_text() or ""
            if "\ufffd" in txt or "\x00" in txt:
                blockers.add("UNDECODABLE_PAGE_TEXT")
            pages_text.append(txt)
            collect(txt, "page_text", idx)

        # Walk all indexed objects, including unreferenced objects. Fixed
        # location categories prevent source-controlled names leaking to reports.
        seen = set()
        def walk(obj, depth=0):
            if depth > 64:
                raise _Refused("OBJECT_DEPTH_LIMIT")
            if isinstance(obj, IndirectObject):
                return
            if isinstance(obj, (DictionaryObject, ArrayObject)):
                key = id(obj)
                if key in seen:
                    return
                seen.add(key)
                if isinstance(obj, StreamObject):
                    if refkey(obj) not in allowed_streams:
                        blockers.add("OPAQUE_OR_UNRECOGNIZED_STREAM")
                if isinstance(obj, DictionaryObject):
                    for k, v in obj.items():
                        ks = str(k)
                        if ks in dangerous:
                            recognized = (
                                ks == "/FontFile2" and obj.get("/Type") == "/FontDescriptor"
                                and "embedded_truetype_font" in discarded_structures
                                and refkey(v) in allowed_streams
                                or ks == "/Metadata" and obj.get("/Type") == "/Catalog"
                                and "xmp_xml" in discarded_structures and refkey(v) in allowed_streams
                                or ks == "/StructTreeRoot" and obj.get("/Type") == "/Catalog"
                                and "tagged_structure" in discarded_structures
                            )
                            if not recognized:
                                blockers.add("UNSUPPORTED_DOCUMENT_FEATURE")
                        collect(ks, "object_string")
                        walk(v, depth+1)
                else:
                    for v in obj:
                        walk(v, depth+1)
            elif isinstance(obj, (TextStringObject, NameObject)):
                collect(str(obj), "object_string")
            elif isinstance(obj, ByteStringObject):
                b = bytes(obj)
                for enc in ("utf-8", "utf-16-be", "utf-16-le"):
                    try:
                        t = b.decode(enc)
                        if t.isprintable():
                            collect(t, "object_string")
                    except UnicodeError:
                        continue
        for gen, num in refs:
            walk(reader.get_object(IndirectObject(num, gen, reader)))
        walk(reader.trailer)

    # Cross-page and OCR/formatting split detection for explicit known values.
    combined = "\n".join(pages_text)
    for target in known:
        if _compact(target) and _compact(target) in _compact(combined) and not any(target in p for p in pages_text):
            records[target].add(("known_value_normalized_or_split", ("page_sequence", None)))
            blockers.add("NORMALIZED_OR_SPLIT_MATCH")
    # Only invoke the independent parser on allowed page/stream layouts.
    if not blockers:
        independent = []
        for pg in extract_pages(BytesIO(data), maxpages=MAX_PAGES + 1):
            independent.append("".join(el.get_text() for el in pg if isinstance(el, LTTextContainer)))
            if len(independent) > MAX_PAGES or sum(map(len, independent)) > MAX_TEXT:
                raise _Refused("INDEPENDENT_TEXT_LIMIT")
        if len(independent) != len(pages_text) or [_compact(x) for x in independent] != [_compact(x) for x in pages_text]:
            blockers.add("EXTRACTION_DISAGREEMENT")
        else:
            for idx, txt in enumerate(independent, 1):
                collect(txt, "independent_page_text", idx)
    findings = []
    for value, reasons in records.items():
        for category, (kind, index) in sorted(reasons):
            loc = {"kind": kind}
            if index is not None:
                loc["page"] = index
            findings.append({"category": category, "location": loc})
    eligible = not blockers
    full = eligible and not discarded_structures
    report = _report("LEAK" if findings else "INCOMPLETE" if not full else "SCANNED",
                     findings=findings, blockers=blockers, page_count=len(pages_text),
                     source_coverage_complete=full, text_only_eligible=eligible,
                     discarded_structures=sorted(discarded_structures))
    report["coverage_complete"] = full
    report["candidate_count"] = len(records)
    return report, tuple(records), tuple(pages_text)


def _fresh_pdf(text_pages):
    """A new minimal PDF using a standard (non-embedded) Adobe CNS1 font.

    Only sanitized Unicode characters are represented in the output CMap.
    Independent readers must round-trip the exact visible text afterwards.
    """
    from pdfminer.cmapdb import CMapDB
    cmap = CMapDB.get_cmap("UniCNS-UCS2-H")
    text_pages = tuple(t.replace("\t", " ").replace("\r", "\n") for t in text_pages)
    allchars = set("".join(text_pages))
    allchars.discard("\n")
    if len(allchars) > 4096:
        raise _Refused("FONT_CHARACTER_LIMIT")
    encoded = {}
    used = {}
    for x in sorted(allchars):
        if ord(x) > 0xffff or ord(x) < 32:
            raise _Refused("UNSUPPORTED_OUTPUT_CHARACTER")
        ids = list(cmap.decode(x.encode("utf-16-be")))
        if len(ids) != 1 or ids[0] <= 0 or ids[0] > 65535 or ids[0] in used:
            raise _Refused("UNSUPPORTED_OUTPUT_CHARACTER")
        encoded[x] = ids[0]
        used[ids[0]] = x
    # Fixed content grammar, no original bytes or metadata. 10pt monospaced
    # visual cells with deliberate line wrapping; output text remains readable.
    pages = []
    for txt in text_pages:
        lines = []
        for line in txt.split("\n"):
            if not line:
                lines.append("")
            else:
                lines.extend(textwrap.wrap(line, width=48, break_long_words=False,
                                           break_on_hyphens=False, replace_whitespace=False))
        pages.extend(lines[i:i+48] for i in range(0, len(lines), 48))
    if not pages or len(pages) > MAX_PAGES:
        raise _Refused("OUTPUT_PAGE_LIMIT")
    longest = max((len(line) for lines in pages for line in lines), default=0)
    if longest > 512:
        raise _Refused("OUTPUT_LINE_LIMIT")
    page_width = max(595, 80 + 10*longest)
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
            b"<< /Type /Font /Subtype /Type0 /BaseFont /MSung-Light /Encoding /Identity-H /DescendantFonts [4 0 R] /ToUnicode 6 0 R >>",
            b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /MSung-Light /CIDSystemInfo << /Registry (Adobe) /Ordering (CNS1) /Supplement 1 >> /FontDescriptor 5 0 R /DW 1000 >>",
            b"<< /Type /FontDescriptor /FontName /MSung-Light /Flags 6 /FontBBox [-160 -249 1015 888] /ItalicAngle 0 /Ascent 752 /Descent -271 /CapHeight 737 /StemV 58 >>"]
    def stream(d):
        return (b"<< /Length %d >>\nstream\n" % len(d)) + d + b"\nendstream"
    c = ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
         "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
         "/CMapName /LeakBenchUnicode def\n/CMapType 2 def\n"
         "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n")
    entries = sorted(used.items())
    for i in range(0, len(entries), 100):
        group = entries[i:i+100]
        c += str(len(group)) + " beginbfchar\n" + "".join("<%04X> <%04X>\n" % (cid, ord(ch)) for cid, ch in group) + "endbfchar\n"
    c += "endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n"
    objs.append(stream(c.encode("ascii")))
    kids = []
    for lines in pages:
        num = len(objs) + 1
        kids.append("%d 0 R" % num)
        objs.append(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d 842] /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % (page_width,num+1)).encode("ascii"))
        body = b"BT /F1 10 Tf\n"
        for i,line in enumerate(lines):
            if not line:
                continue
            body += ("1 0 0 1 40 %d Tm <%s> Tj\n" % (800-i*16, "".join("%04X" % encoded[x] for x in line))).encode("ascii")
        body += b"ET\n"
        objs.append(stream(body))
    objs[1] = ("<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join(kids), len(kids))).encode("ascii")
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(pdf))
        pdf += ("%d 0 obj\n" % i).encode("ascii") + obj + b"\nendobj\n"
    xref = len(pdf)
    pdf += ("xref\n0 %d\n0000000000 65535 f \n" % (len(offsets)+1)).encode("ascii")
    pdf += b"".join(("%010d 00000 n \n" % n).encode("ascii") for n in offsets)
    pdf += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(offsets)+1,xref)).encode("ascii")
    if len(pdf) > MAX_OUTPUT:
        raise _Refused("OUTPUT_SIZE_LIMIT")
    return bytes(pdf)


def _rewrite(data, report, pages, replacements):
    if not report.get("text_only_eligible"):
        return {"report": _refused("SOURCE_COVERAGE_INCOMPLETE")}
    # Simultaneous longest-match substitution, not cascading sequential edits.
    if replacements:
        rx = re.compile("|".join(re.escape(v) for v in sorted(replacements, key=len, reverse=True)))
        count = 0
        result = []
        for page in pages:
            txt, n = rx.subn(lambda m: replacements[m.group()], page)
            result.append(txt)
            count += n
    else:
        result, count = list(pages), 0
    expected = "".join(_compact(p) for p in result)
    if not expected:
        return {"report": _refused("EMPTY_TEXT_REBUILD")}
    if any(_compact(t) and _compact(t) in expected for t in replacements):
        return {"report": _refused("SOURCE_TARGET_REMAINS")}
    output = _fresh_pdf(result)
    # Stronger than just reusing the same regex: independently extract from
    # freshly created objects, compare entire expected text, and check known
    # targets across extraction, decoded streams and raw bytes.
    verified, candidates, recovered = _scan(output, tuple(replacements))
    if not verified.get("coverage_complete") or "".join(_compact(p) for p in recovered) != expected:
        return {"report": _refused("INDEPENDENT_POSTCHECK_REFUSED")}
    if any(t in candidates for t in replacements):
        return {"report": _refused("SOURCE_TARGET_REMAINS")}
    # Tokens/replacement values in visible source text must remain exact, not
    # split across a page or a line by the lossy writer.
    for value in set(replacements.values()):
        if sum(p.count(value) for p in result) != sum(p.count(value) for p in recovered):
            return {"report": _refused("REPLACEMENT_ROUNDTRIP_FAILED")}
    return {"report": _report("VERIFIED_COPY_CREATED", output_created=True, lossy=True,
                               metadata_discarded=True, replacement_count=count,
                               source_coverage_complete=report.get("source_coverage_complete",False),
                               discarded_structures=report.get("discarded_structures",[]),
                               remaining_candidate_count=sum(v not in replacements.values() for v in candidates),
                               scope_note="Exact selected-target checks plus independent text round-trip, not universal PII."),
            "output": base64.b64encode(output).decode("ascii")}


def _pipe(which, mode):
    existing = getattr(sys, which)
    if existing is not None:
        return existing.buffer
    if os.name == "nt":
        # PyInstaller --windowed suppresses sys.stdin/stdout. Recover only the
        # inherited anonymous pipes passed by subprocess, never console/device I/O.
        import ctypes
        import msvcrt
        get_std = ctypes.windll.kernel32.GetStdHandle
        get_std.argtypes = (ctypes.c_ulong,)
        get_std.restype = ctypes.c_void_p
        handle = get_std(-10 if which == "stdin" else -11)
        if not handle or handle == ctypes.c_void_p(-1).value:
            raise OSError("PDF helper pipe unavailable")
        is_pipe = ctypes.windll.kernel32.GetFileType
        is_pipe.argtypes = (ctypes.c_void_p,)
        is_pipe.restype = ctypes.c_ulong
        if is_pipe(handle) != 3:
            raise OSError("PDF helper pipe required")
        fd = msvcrt.open_osfhandle(handle, os.O_BINARY | (os.O_RDONLY if mode == "rb" else os.O_WRONLY))
        return os.fdopen(fd, mode, closefd=False)
    raise OSError("PDF helper pipe unavailable")


def _worker():
    # Silence parser diagnostics: they can include source values. Bound the
    # subprocess lifetime in the caller and memory/CPU additionally on POSIX.
    logging.disable(logging.CRITICAL)
    try:
        if os.name == "posix":
            import resource
            for limit, wanted in ((resource.RLIMIT_AS, 768 << 20), (resource.RLIMIT_CPU, 20)):
                soft, hard = resource.getrlimit(limit)
                cap = min([wanted] + [x for x in (soft, hard) if x != resource.RLIM_INFINITY])
                resource.setrlimit(limit, (cap, cap))
        if any(importlib.metadata.version(p.split("==")[0]) != p.split("==")[1] for p in DEPENDENCIES):
            raise _Refused("OPTIONAL_PDF_DEPENDENCY_VERSION")
        req = json.loads(_pipe("stdin", "rb").read(MAX_FILE*2+MAX_VALUES_BYTES*3+1))
        data = base64.b64decode(req["data"], validate=True)
        if len(data) > MAX_FILE:
            raise _Refused("FILE_SIZE_LIMIT")
        known = _known(req.get("known"))
        report, values, pages = _scan(data, known)
        reply = {"report": report}
        if req["op"] == "candidates" and report.get("text_only_eligible"):
            reply["values"] = values
        if req["op"] == "transform":
            reply = _rewrite(data, report, pages, req["replacements"])
    except _Refused as exc:
        reply = {"report": _report(blockers=[str(exc)])}
    except (ImportError, importlib.metadata.PackageNotFoundError):
        reply = {"report": _report("UNSUPPORTED", blockers=["OPTIONAL_PDF_DEPENDENCIES_REQUIRED"])}
    except Exception:
        reply = {"report": _report("MALFORMED", blockers=["PDF_PARSE_OR_VALIDATION_FAILURE"])}
    out = _pipe("stdout", "wb")
    out.write(json.dumps(reply, ensure_ascii=True).encode("ascii"))
    out.flush()
