"""Three-step local review and verified-copy workflow.

Review is read-only. An explicit protect_all call consents to *all* detected
candidates, including weak/ambiguous suggestions. No automatic upload or release.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import os
import secrets
import shutil
import tempfile

from .risk import grade, _identity
from .sanitize import sanitize_copy
from .data_only import export_data_only
from .verify import check_values

@dataclass(frozen=True, repr=False)
class Review:
    source: Path = field(repr=False)
    identity: tuple | None = field(repr=False)
    values: tuple = field(repr=False)
    report: dict

def scan(source, values=None):
    """Read-only preview, with a private snapshot identity and no raw report data."""
    path = Path(source).absolute()
    selected = tuple(check_values(values)) if values else ()
    try:
        before = _identity(path)
        result = grade(path, selected, locations=True)
        after = _identity(path)
        if before != after or not result.get("coverage", {}).get("stable_input"):
            before = None
    except (OSError, TypeError, ValueError):
        before = None
        result = grade(path, selected, locations=True)
    if before is None:
        result = {**result, "status": "BLOCK", "exit_code": 2,
                  "scope_incomplete": True, "release_blocked": True,
                  "observed_blocker": True, "groups": [],
                  "coverage": {**result.get("coverage", {}), "stable_input": False}}
    return Review(path, before, selected, result)

def _blocked(reason, *, lossy=False):
    return {"status": "BLOCKED", "exit_code": 2, "output_created": False,
            "reason": reason, "lossy": lossy, "automatic_release_authorized": False}

def _filename():
    # Non-identifying, pattern-resistant filename; no source name or value.
    return "protected-" + "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz") for _ in range(16)) + ".xlsx"

class _Refused(Exception):
    pass

def protect_all(review, *, lossy=False, output_dir=None):
    """One explicit action, all recognized candidates; never exports unchecked bytes.

    An optional lossy route is a separate deliberate action, not a fallback taken
    without consent. A new copy is installed only after existing sanitizer checks,
    independent risk re-scan and source identity confirmation.
    """
    stage = None
    result = _blocked("NO_VERIFIED_COPY", lossy=lossy)
    try:
        if review.identity is None or _identity(review.source) != review.identity:
            raise _Refused("SOURCE_CHANGED_RESCAN")
        destination = Path(output_dir).absolute() if output_dir else review.source.parent
        if not destination.is_dir(): raise _Refused("OUTPUT_DIRECTORY_UNAVAILABLE")
        output = destination / _filename()
        with tempfile.TemporaryDirectory(prefix="leakbench-quick-private-") as d:
            # Check the actual final basename in every sanitizer and risk pass.
            candidate = Path(d) / output.name
            if lossy:
                cleaned = export_data_only(review.source, candidate, review.values)
            else:
                # The UI button explicitly says ALL including ambiguous; no silent consent.
                cleaned = sanitize_copy(review.source, candidate, review.values,
                                        auto=True, allow_ambiguous=True)
            if cleaned.get("exit_code") != 0 or not cleaned.get("output_created"):
                raise _Refused("SANITIZER_REFUSED")
            checked = grade(candidate, review.values)
            if (checked.get("status") != "NO_MATCHES_IN_SCOPE"
                    or checked.get("scope_incomplete") or checked.get("observed_blocker")
                    or not checked.get("coverage", {}).get("stable_input")):
                raise _Refused("POSTCHECK_REFUSED")
            if _identity(review.source) != review.identity:
                raise _Refused("SOURCE_CHANGED_RESCAN")
            # Install verified bytes only, in the chosen existing directory; no overwrite.
            ident = _identity(candidate)
            fd, name = tempfile.mkstemp(prefix=".leakbench-verified-", suffix=".xlsx",
                                        dir=destination)
            stage = Path(name)
            with os.fdopen(fd, "wb") as out, candidate.open("rb") as inp:
                shutil.copyfileobj(inp, out, length=1 << 20)
                out.flush()
                os.fsync(out.fileno())
            if (_identity(stage)[1] != ident[1] or _identity(candidate) != ident
                    or _identity(review.source) != review.identity):
                raise _Refused("COPY_OR_SOURCE_CHANGED")
        # Exit the private candidate context successfully before publishing locally.
        if _identity(stage)[1] != ident[1] or _identity(review.source) != review.identity:
            raise _Refused("COPY_OR_SOURCE_CHANGED")
        os.link(stage, output)
        result = {"status": "VERIFIED_COPY_CREATED", "exit_code": 0,
                      "output_created": True, "output_name": output.name,
                      "lossy": lossy, "automatic_release_authorized": False,
                      "scope": "No matches in checked scope; not a guarantee of anonymity."}
    except _Refused as exc:
        result = _blocked(str(exc), lossy=lossy)
    except Exception:
        result = _blocked("LOCAL_OPERATION_FAILED", lossy=lossy)
    finally:
        if stage is not None:
            try:
                stage.unlink(missing_ok=True)
            except OSError:
                result["temporary_cleanup_failed"] = True
    return result
