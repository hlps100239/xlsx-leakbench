"""Unified local file review and staged copy creation. No network or upload.

Raw candidate strings are deliberately private in-memory values, never reports.
The older Excel quick workflow remains unchanged for ordinary masking.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import os
import secrets
import shutil
import tempfile
import re
import zipfile
import xml.parsers.expat as expat

from . import quick
from .risk import _identity, RULES, _row, known_filename_match
from .verify import Value, check_values, DEFAULT_LIMITS, _read_member
from .fileio import open_regular
from .zipguard import central_preflight

FORMATS = frozenset({"xlsx", "docx", "pptx", "pdf"})
SCOPE = "Checked scope only; not a guarantee of anonymity or permission to share."
_CATEGORIES = frozenset(RULES) | {
    "supplied_value_match", "known_value", "exact_target", "exact_known_value",
    "credential_incomplete", "other_candidate", "unclassified_match", "known_target", "known_literal"
}


# Fixed, non-sensitive adapter diagnostics only. Never echo arbitrary XML names,
# PDF strings, exception text, source paths, or attacker-controlled blocker data.
_BLOCKER_CODES = frozenset("""
AMBIGUOUS_NORMALIZED_TARGETS CANDIDATE_BUDGET CONTENT_TYPE_LAYOUT FILE_SIZE_LIMIT_OR_INVALID
FORMAT_MAIN_MISMATCH FORMAT_MAIN_RELATIONSHIP INSPECTION_BLOCKED INSPECTION_FAILED INVALID_REPLACEMENTS
INVALID_TARGETS MISSING_PACKAGE_ROOT MISSING_RELATIONSHIP_TARGET OUTPUT_EXISTS OUTPUT_FILENAME_RESIDUE
OUTPUT_FORMAT_MISMATCH POSTCHECK_RESIDUE POSTCHECK_UNSCANNED_PART POSTCHECK_XML_MALFORMED
RELATIONSHIP_LAYOUT RELATIONSHIP_SOURCE RELATIONSHIP_TARGET REPLACEMENT_CONTAINS_SOURCE
SCAN_BUDGET SOURCE_CHANGED TARGET_LIMIT TARGET_NOT_OBSERVED UNDECLARED_PACKAGE_PART
UNREADABLE_OR_MALFORMED_PACKAGE UNREWRITABLE_ENCODED_TARGET UNREWRITABLE_STRUCTURAL_TARGET
UNSAFE_CDATA_REPLACEMENT UNSAFE_XML_COMMENT_REPLACEMENT UNSUPPORTED_FORMAT XML_DTD_OR_ENTITY
XML_LIMIT XML_MALFORMED XML_TOTAL_LIMIT ZIP_ENCRYPTED_OR_UNSUPPORTED ZIP_ENVELOPE
ZIP_MEMBER_LIMIT ZIP_MEMBER_SIZE_MISMATCH ZIP_TOTAL_LIMIT ZIP_UNSAFE_OR_DUPLICATE_NAME
ZIP_OPAQUE_METADATA MACRO_EMBEDDED_SIGNATURE_OR_CUSTOM_XML OPAQUE_OR_UNSUPPORTED_PART UNSUPPORTED_XML_CONTENT_TYPE
EXTERNAL_RELATIONSHIP THUMBNAIL_UNINSPECTED PRINTER_SETTINGS_UNINSPECTED PRINTER_SETTINGS_REMOVAL_NOT_APPROVED DYNAMIC_FIELD_OR_BINDING OPAQUE_XML_PAYLOAD
UNSUPPORTED_CREDENTIAL UNSUPPORTED_CANDIDATE_LENGTH UNREWRITABLE_STRUCTURAL_CANDIDATE
UNREWRITABLE_ENCODED_CANDIDATE UNREWRITABLE_CROSS_STRUCTURE_CANDIDATE TRANSFORM_FAILED
EMPTY_OR_INVALID_REPLACEMENTS CANDIDATE_LIMIT COPY_OR_SOURCE_CHANGED DECODE_WORK_LIMIT EMPTY_TEXT_REBUILD
ENCRYPTED_PDF EXPLICIT_LOSSY_CONSENT_REQUIRED EXTERNAL_OR_OPAQUE_PAGE_CONTENT EXTRACTION_DISAGREEMENT
FILE_SIZE_LIMIT FONT_CHARACTER_LIMIT HIDDEN_TEXT_RENDER_MODE INCREMENTAL_OR_AMBIGUOUS_REVISION
INDEPENDENT_POSTCHECK_REFUSED INDEPENDENT_TEXT_LIMIT INVALID_FONT_RESOURCES INVALID_PDF_ENVELOPE
LOCAL_INPUT_ERROR LOCAL_OPERATION_FAILED NORMALIZED_OR_SPLIT_MATCH OBJECT_COUNT_LIMIT OBJECT_DEPTH_LIMIT
OBJECT_STREAM_OR_INCREMENTAL OFF_PAGE_TEXT OPAQUE_OR_UNRECOGNIZED_STREAM OPTIONAL_PDF_DEPENDENCIES_REQUIRED
OPTIONAL_PDF_DEPENDENCY_VERSION OUTPUT_LINE_LIMIT OUTPUT_MUST_BE_NEW_PDF OUTPUT_NAME_CONTAINS_TARGET
OUTPUT_PAGE_LIMIT OUTPUT_SIZE_LIMIT PAGE_COUNT_LIMIT PAGE_EXTRA_CONTENT PAGE_GEOMETRY_OR_CROP
PAGE_TEXT_TRANSFORM PAGE_TEXT_UNVERIFIED PDF_COVERAGE_INCOMPLETE PDF_HELPER_FAILURE
PDF_HELPER_INVALID_OUTPUT PDF_HELPER_TIMEOUT PDF_PARSE_OR_VALIDATION_FAILURE PDF_POSTCHECK_REFUSED
REPLACEMENT_CONTAINS_TARGET REPLACEMENT_ROUNDTRIP_FAILED SOURCE_CHANGED_OR_LIMIT
SOURCE_COVERAGE_INCOMPLETE SOURCE_TARGET_REMAINS STREAM_DECODE_PARAMETERS TEXT_WORK_LIMIT
UNDECODABLE_PAGE_TEXT UNEXPECTED_CONTENT_STREAM UNINDEXED_OR_DUPLICATE_OBJECT UNSUPPORTED_CREDENTIAL_BODY
UNSUPPORTED_DOCUMENT_FEATURE UNSUPPORTED_FONT UNSUPPORTED_OUTPUT_CHARACTER UNSUPPORTED_PAGE_OPERATOR
UNSUPPORTED_STREAM_ENCODING
""".split())


def _blockers(raw):
    top = raw.get("blockers")
    coverage = raw.get("coverage", {})
    supplied = top if isinstance(top, (list, tuple)) else (coverage.get("blockers", ()) if isinstance(coverage, dict) else ())
    if not isinstance(supplied, (list, tuple)):
        return []
    return sorted({x if type(x) is str and x in _BLOCKER_CODES else "UNSPECIFIED_FORMAT_LIMIT"
                   for x in supplied})


@dataclass(frozen=True, repr=False)
class Review:
    source: Path = field(repr=False)
    identity: tuple | None = field(repr=False)
    values: tuple = field(repr=False)
    format: str
    report: dict
    excel: quick.Review | None = field(default=None, repr=False)


class Refused(Exception):
    pass


def _adapter(kind):
    if kind in ("docx", "pptx"):
        from . import office_formats
        return office_formats
    if kind == "pdf":
        from . import pdf_format
        return pdf_format
    raise Refused("UNSUPPORTED_FORMAT")


def _blocked(reason, *, lossy=False, action="mask", vault_created=False):
    return {"status": "BLOCKED", "exit_code": 2, "output_created": False,
            "reason": reason, "lossy": bool(lossy), "action": action,
            "vault_created": bool(vault_created), "automatic_release_authorized": False,
            "scope": SCOPE}


def _report(kind, raw, stable):
    coverage = raw.get("coverage", {})
    if not isinstance(coverage, dict):
        coverage = {}
    complete = bool(raw.get("coverage_complete", coverage.get("complete", False))) and stable
    safe = bool(coverage.get("safe_to_rewrite", complete) or (kind=="pdf" and raw.get("text_only_eligible") is True)) and stable
    rows = []
    grouped = {}; samples = {}
    allowed_parts={"document_body","slide_content","speaker_notes","notes","comments","metadata","package_structure","xml_comment","filename","word_body","presentation","document_properties","headers_footers","other_xml","word_header_footer","slide","slides","word_document","word_header","word_footer","doc_properties","word_comments","pptx_comments","pptx_slide","pptx_notes","cross_structure"}
    for finding in raw.get("findings", ()):
        if not isinstance(finding, dict):
            continue
        kind_id = finding.get("category", "")
        key = kind_id if isinstance(kind_id, str) and kind_id in _CATEGORIES else "other_candidate"
        if "known" in key or key == "exact_target":
            key = "supplied_value_match"
        count = finding.get("occurrences", 1)
        if type(count) is not int or count < 1:
            count = 1
        grouped[key] = min(grouped.get(key, 0) + count, 10_000_000)
        part=finding.get("part")
        if type(part) is str and part in allowed_parts:
            samples.setdefault(key,set()).add(part)
        loc=finding.get("location")
        if isinstance(loc,dict):
            page=loc.get("page")
            if type(page) is int and 1<=page<=10000:
                samples.setdefault(key,set()).add("page "+str(page))
    for cat, count in sorted(grouped.items()):
        known = cat == "supplied_value_match"
        score, impact = (100, "HIGH") if known else RULES.get(cat, (50, "UNSPECIFIED"))
        rows.append(_row("known" if known else "automatic", (cat,), count,
                         "occurrences", score, impact))
        rows[-1]["surface_samples"]=sorted(samples.get(cat,()))[:3]
    if not complete:
        rows.append(_row("opaque", ("uninspected_content",), 1, "coverage_gap", None,
                         "UNSPECIFIED"))
    source_state = raw.get("status")
    ok = source_state in {"SCANNED", "CLEAN", "CANDIDATES", "LEAK"} and stable
    if not ok and not (source_state == "BLOCKED" and coverage.get("safe_to_rewrite") is True) and not (kind=="pdf" and raw.get("text_only_eligible") is True):
        safe = False
    candidate = bool(grouped) or source_state in {"CANDIDATES", "LEAK"}
    if not complete or not ok:
        status, code = "BLOCK", 2
    elif candidate:
        status, code = "REVIEW_REQUIRED", 1
    else:
        status, code = "NO_MATCHES_IN_SCOPE", 0
    # Only fixed labels/numeric counts from the format adapter reach public output.
    return {"format": kind, "status": status, "exit_code": code,
            "groups": rows, "scope_incomplete": not complete,
            "observed_blocker": not complete or candidate,
            "coverage": {"stable_input": stable, "complete": complete,
                         "safe_to_rewrite": safe, "blockers": _blockers(raw),
                         "text_only_eligible": kind=="pdf" and raw.get("text_only_eligible") is True,
                         "discarded_structures": [v for v in raw.get("discarded_structures",()) if v in {"embedded_truetype_font","xmp_xml","tagged_structure","full_page_clip"}]},
            "source_status": source_state if source_state in
                {"SCANNED", "CLEAN", "CANDIDATES", "LEAK", "BLOCKED", "INCOMPLETE", "MALFORMED", "UNSUPPORTED"}
                else "INCOMPLETE",
            "scope": SCOPE}


def scan(source, values=None):
    """Read-only preview. Values are private existing (id, value) pairs."""
    path = Path(source).absolute()
    kind = path.suffix.lower().lstrip(".")
    selected = tuple(check_values(values)) if values else ()
    from .token_vault import _checked_path
    try:
        _checked_path(path)
    except Exception:
        report=_report(kind if kind in FORMATS else "unsupported",{"status":"INCOMPLETE"},False)
        report["reason"]="UNSUPPORTED_INPUT_PATH"
        return Review(path,None,selected,kind,report)
    if kind == "xlsx":
        preview = quick.scan(path, selected)
        report = {**preview.report, "format": kind}
        return Review(path, preview.identity, selected, kind, report, preview)
    if kind not in FORMATS:
        return Review(path, None, selected, "unsupported",
                      _report("unsupported", {"status": "UNSUPPORTED"}, False))
    try:
        before = _identity(path)
        raw = _adapter(kind).inspect_document(path, known_values=tuple(v for _, v in selected))
        stable = before == _identity(path)
        return Review(path, before if stable else None, selected, kind, _report(kind, raw, stable))
    except ImportError:
        report = _report(kind, {"status": "INCOMPLETE"}, False)
        report["reason"] = "OPTIONAL_FORMAT_DEPENDENCY_MISSING"
    except Exception:
        report = _report(kind, {"status": "INCOMPLETE"}, False)
        report["reason"] = "LOCAL_SCAN_FAILED_OR_UNSUPPORTED"
    return Review(path, None, selected, kind, report)


_CREDENTIALS = frozenset(key for key, (_, impact) in RULES.items() if impact == "CRITICAL") | {
    "credential_incomplete", "private_key_marker", "credential", "password", "api_key"
}


def _contains_credential(report):
    return any(category in _CREDENTIALS for group in report.get("groups", ())
               for category in group.get("categories", ()))


def _new_name(fmt):
    return "protected-" + "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz") for _ in range(16)) + "." + fmt


def _xls_candidates(review):
    from .discovery import analyze
    from .sanitize import _known
    internal = analyze(review.source)
    if (not internal.finish()["coverage_complete"]
            or any("private_key_marker" in kinds or "credential_incomplete" in kinds
                   for kinds in internal.candidates.values())):
        raise Refused("EXCEL_SCOPE_INCOMPLETE")
    known = _known(review.source, review.values)
    if known.fatal or known.not_inspected or known.gaps or known.limits_hit or known.problems:
        raise Refused("EXCEL_KNOWN_SCOPE_INCOMPLETE")
    ids = {f["value_id"] for f in known.findings}
    vals = [v for i, v in review.values
            if i in ids or known_filename_match(review.source, ((i, v),))]
    return tuple(dict.fromkeys((*internal.candidates, *vals)))


def _mask_map(values):
    # Fixed neutral human-readable markers; don't leave a sensitive known value.
    targets = [Value(str(i), raw) for i, raw in enumerate(values)]
    for marker in ("REDACTED", "OMITTED", "MASKED",
                   "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz") for _ in range(24))):
        if not any(v.match(marker) for v in targets):
            return dict.fromkeys(values, marker)
    raise Refused("CANNOT_GENERATE_SAFE_MASK")


def _secondary_zip_residue(path, values):
    """Additional exact known-target check, separate from adapter rewriting.

    Raw bytes/metadata and independent Expat events include split XML text.
    This deliberately favors refusal when fixed XML structure happens to match.
    Detection still is not a fully independent or universally complete classifier.
    """
    if not values:
        return
    if len(values) > 1000 or sum(len(v) for v in values) > 256_000:
        raise Refused("SECONDARY_VERIFICATION_LIMIT")
    text_rx = re.compile("|".join(re.escape(v) for v in sorted(values,key=len,reverse=True)))
    encoded = set()
    for raw in values:
        for enc in ("utf-8","utf-16-le","utf-16-be"):
            encoded.add(raw.encode(enc,"strict"))
    byte_rx = re.compile(b"|".join(re.escape(v) for v in sorted(encoded,key=len,reverse=True)))
    work = 0; byte_work = 0
    def check_text(value):
        nonlocal work
        if value:
            work += len(value)
            if work > 640 * 2**20:
                raise Refused("SECONDARY_VERIFICATION_LIMIT")
            if text_rx.search(value):
                raise Refused("SECONDARY_LITERAL_RESIDUE")
    def check_bytes(value):
        nonlocal byte_work
        byte_work += len(value)*max(1,len(encoded))
        if byte_work > 640*2**20:
            raise Refused("SECONDARY_VERIFICATION_LIMIT")
        if byte_rx.search(value):
            raise Refused("SECONDARY_LITERAL_RESIDUE")
    with open_regular(path) as (source, info):
        if central_preflight(source,info.st_size,DEFAULT_LIMITS["max_members"]):
            raise Refused("SECONDARY_PACKAGE_INVALID")
        with zipfile.ZipFile(source) as z:
            check_bytes(z.comment)
            budget=[0]
            for member in z.infolist():
                check_text(member.filename)
                check_bytes(member.extra+member.comment)
                if member.is_dir(): continue
                payload, why = _read_member(z,member,DEFAULT_LIMITS,budget)
                if why:
                    raise Refused("SECONDARY_VERIFICATION_LIMIT")
                check_bytes(payload)
                if member.filename.rsplit(".",1)[-1].lower() not in {"xml","rels","vml"}:
                    raise Refused("SECONDARY_UNCHECKED_PART")
                parser = expat.ParserCreate(namespace_separator="|")
                aggregate=[];size=0;elements=0
                def start(tag, attrs):
                    nonlocal elements
                    elements+=1
                    if elements>DEFAULT_LIMITS["max_xml_elements"]:
                        raise Refused("SECONDARY_VERIFICATION_LIMIT")
                    check_text(tag)
                    for key,val in attrs.items():
                        check_text(key);check_text(val)
                def data(text):
                    nonlocal size
                    size+=len(text)
                    if size>DEFAULT_LIMITS["max_member_bytes"]:
                        raise Refused("SECONDARY_VERIFICATION_LIMIT")
                    check_text(text)
                    aggregate.append(text)
                def forbidden(*_args):
                    raise Refused("SECONDARY_PACKAGE_INVALID")
                parser.StartElementHandler=start
                parser.CharacterDataHandler=data
                parser.StartNamespaceDeclHandler=lambda prefix,uri: (check_text(prefix),check_text(uri))
                parser.CommentHandler=check_text
                parser.ProcessingInstructionHandler=lambda target,data: (check_text(target),check_text(data))
                parser.StartDoctypeDeclHandler=forbidden
                parser.EntityDeclHandler=forbidden
                parser.ExternalEntityRefHandler=forbidden
                parser.Parse(payload,True)
                check_text("".join(aggregate))


def _stage_copy(candidate, destination):
    fd, name = tempfile.mkstemp(prefix=".leakbench-verified-", suffix=candidate.suffix,
                                dir=destination)
    stage = Path(name)
    try:
        with os.fdopen(fd, "wb") as dst, candidate.open("rb") as src:
            shutil.copyfileobj(src, dst, length=1 << 20)
            dst.flush()
            os.fsync(dst.fileno())
        return stage
    except BaseException:
        stage.unlink(missing_ok=True)
        raise


def protect(review, *, action="mask", lossy=False, output_dir=None,
            vault_path=None, password=None, remove_printer_settings=False):
    """Explicit action: mask irreversibly or create a token copy and local vault.

    The token vault is saved before publishing the document copy. Token recovery is
    from literal local text only; no promise of reconstructing the original file.
    """
    if action not in ("mask", "tokenize"):
        return _blocked("INVALID_ACTION")
    if review.format=="xlsx" and action=="mask" and review.excel is not None:
        from .token_vault import _checked_path
        try:
            _checked_path(Path(output_dir).absolute() if output_dir else review.source.parent)
        except Exception:
            return _blocked("UNSAFE_OUTPUT_DIRECTORY",lossy=lossy)
        return {**quick.protect_all(review.excel, lossy=lossy, output_dir=output_dir),
                "action": "mask", "format": "xlsx", "vault_created": False}
    stage = None
    vault_created = False
    result = _blocked("NO_VERIFIED_COPY", action=action, lossy=lossy)
    try:
        if review.identity is None or _identity(review.source) != review.identity:
            raise Refused("SOURCE_CHANGED_RESCAN")
        if review.format not in FORMATS:
            raise Refused("UNSUPPORTED_FORMAT")
        if review.format == "pdf" and not lossy:
            raise Refused("PDF_REQUIRES_EXPLICIT_LOSSY_CONSENT")
        if lossy and review.format != "pdf":
            raise Refused("LOSSY_ACTION_UNSUPPORTED")
        if review.format != "xlsx" and not review.report.get("coverage", {}).get("safe_to_rewrite"):
            raise Refused("FORMAT_SCOPE_INCOMPLETE")
        destination = Path(output_dir).absolute() if output_dir else review.source.parent
        from .token_vault import _checked_path
        try:
            _checked_path(destination)
        except Exception:
            raise Refused("UNSAFE_OUTPUT_DIRECTORY") from None
        if not destination.is_dir():
            raise Refused("OUTPUT_DIRECTORY_UNAVAILABLE")
        if review.format == "xlsx":
            values = _xls_candidates(review)
        else:
            options = {"allow_lossy": lossy} if review.format == "pdf" else {}
            values = _adapter(review.format).extract_candidate_values(
                review.source, known_values=tuple(v for _, v in review.values), **options)
        values = tuple(dict.fromkeys(values))
        vault = None
        if not values and review.format in ("docx","pptx"):
            raise Refused("NO_CANDIDATES_TO_MASK")
        if action == "tokenize":
            if _contains_credential(review.report):
                raise Refused("CREDENTIALS_REQUIRE_IRREVERSIBLE_MASK")
            if not values:
                raise Refused("NO_CANDIDATES_TO_TOKENIZE")
            if vault_path is None or not password:
                raise Refused("ENCRYPTED_LOCAL_VAULT_REQUIRED")
            vault_path = Path(vault_path).absolute()
            if (vault_path.exists() or vault_path.is_symlink()
                    or not vault_path.parent.is_dir()
                    or vault_path.resolve() == review.source.resolve()
                    or vault_path.suffix.lower() != ".lbvault"):
                raise Refused("VAULT_MUST_BE_NEW_LBVAULT")
            from .token_vault import TokenVault
            vault = TokenVault()
            replacements = vault.replacements(values)
        else:
            replacements = _mask_map(values)
        from .discovery import recognize, text_variants
        targets = [Value(str(i),v) for i,v in enumerate(set(values)|{v for _,v in review.values})]
        for _ in range(20):
            name = _new_name(review.format)
            if (Path(name).name == name and Path(name).suffix == "."+review.format
                    and not any(recognize(name))
                    and not any(v.match(variant) for v in targets for variant in text_variants(name))):
                output = destination / name
                if not output.exists() and not output.is_symlink():
                    break
        else:
            raise Refused("OUTPUT_FILENAME_UNAVAILABLE_OR_SENSITIVE")
        with tempfile.TemporaryDirectory(prefix="leakbench-document-private-") as d:
            candidate = Path(d) / output.name
            if review.format == "xlsx":
                from .sanitize import sanitize_copy, _val_pairs
                checked = sanitize_copy(review.source, candidate, _val_pairs(values), auto=False,
                                        replacements=replacements)
                success = checked.get("output_created", False) and checked.get("exit_code") == 0
            else:
                adapter = _adapter(review.format)
                kw = ({"allow_lossy": True} if review.format == "pdf" else
                      {"remove_printer_settings": True} if remove_printer_settings else {})
                checked = adapter.transform_document(review.source, candidate,
                                                     replacements=replacements, **kw)
                success = checked.get("status") == "VERIFIED_COPY_CREATED"
                if success:
                    # Format independent second detection after adapter's known-value verification.
                    # Only exact issued values are ignored; unknown/composite token matches block.
                    post = set(adapter.extract_candidate_values(candidate, known_values=()))
                    if post - set(replacements.values()):
                        raise Refused("POSTCHECK_REFUSED")
            if not success or not candidate.is_file() or candidate.is_symlink():
                result = _blocked("SANITIZER_REFUSED", action=action, lossy=lossy)
                result["blockers"] = _blockers(checked)
                return result
            if review.format != "pdf":
                _secondary_zip_residue(candidate, values)
            if _identity(review.source) != review.identity:
                raise Refused("SOURCE_CHANGED_RESCAN")
            ident = _identity(candidate)
            stage = _stage_copy(candidate, destination)
            if _identity(stage)[1] != ident[1] or _identity(candidate) != ident:
                raise Refused("COPY_OR_SOURCE_CHANGED")
        if _identity(review.source) != review.identity or _identity(stage)[1] != ident[1]:
            raise Refused("COPY_OR_SOURCE_CHANGED")
        if vault:
            try:
                vault.save(vault_path, password)
            except ImportError:
                raise Refused("VAULT_CRYPTO_DEPENDENCY_MISSING") from None
            except Exception:
                raise Refused("VAULT_SAVE_FAILED") from None
            vault_created = True
        if _identity(review.source) != review.identity or _identity(stage)[1] != ident[1]:
            raise Refused("COPY_OR_SOURCE_CHANGED")
        _checked_path(destination)
        os.link(stage, output)  # no overwrite, same-directory atomic publish
        result = {"status": "VERIFIED_COPY_CREATED", "exit_code": 0,
                  "output_created": True, "output_name": output.name, "format": review.format,
                  "lossy": bool(lossy), "action": action, "vault_created": vault_created,
                  "candidate_value_count": len(values),
                  "removed_optional_metadata": bool(checked.get("removed_thumbnails") or checked.get("removed_printer_settings")),
                  "source_coverage_complete": not review.report.get("scope_incomplete",False),
                  "automatic_release_authorized": False, "scope": SCOPE}
    except Refused as e:
        result = _blocked(str(e), lossy=lossy, action=action, vault_created=vault_created)
    except ImportError:
        result = _blocked("OPTIONAL_DEPENDENCY_MISSING", lossy=lossy, action=action,
                          vault_created=vault_created)
    except Exception:
        result = _blocked("LOCAL_OPERATION_FAILED_OR_UNSUPPORTED", lossy=lossy, action=action,
                          vault_created=vault_created)
    finally:
        if stage is not None:
            try:
                stage.unlink(missing_ok=True)
            except OSError:
                result["temporary_cleanup_failed"] = True
    return result
