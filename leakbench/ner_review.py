"""Optional, local English NER review; never a clearance or remediation verdict.

Uses the spaCy English small model also used by the project's Presidio audit.
No third-party code or models bundled. No implicit model downloads.
"""
from __future__ import annotations
from collections import Counter
from importlib import metadata
import os
import re
import zipfile
from .discovery import PRIVACY_LIMITS, inspect_zip_envelope, schema_structural_value
from .verify import Scan, _Stop, _scan_zip, OLE_MAGIC
from .zipguard import central_preflight
from .fileio import open_regular, stat_identity

MODEL = "en_core_web_sm"
MODEL_VERSION = "3.8.0"
SPACY_VERSION = "3.8.13"
MAX_UNITS = 5000
MAX_TOTAL_CHARS = 1 << 20
MAX_FIELD_CHARS = 8192
LABELS = {"PERSON": "person_name_candidate", "GPE": "location_candidate",
          "LOC": "location_candidate", "FAC": "facility_candidate"}
_REVIEW_KINDS = frozenset({"review-text", "cell", "inline-string", "shared-string",
                           "comment", "formula-cache", "formula-derived-literal",
                           "sheet-name", "defined-name", "pivot-cache-field-name",
                           "pivot-cache-shared-item", "pivot-cache-record"})
_ENGLISH = re.compile(r"[A-Za-z]{2}")

def _load_model():
    # Check metadata before any dependency import. Use only explicitly installed package.
    if metadata.version("spacy") != SPACY_VERSION or metadata.version(MODEL) != MODEL_VERSION:
        raise RuntimeError("unsupported installed model version")
    import spacy
    nlp = spacy.load(MODEL, exclude=["tagger", "parser", "attribute_ruler", "lemmatizer"])
    if "ner" not in nlp.pipe_names or nlp.meta.get("version") != MODEL_VERSION:
        raise RuntimeError("unsupported model pipeline")
    nlp.max_length = MAX_FIELD_CHARS + 1
    return nlp

class _Review(Scan):
    # QName and namespace tokens are not selected natural-language fields.
    inspect_xml_names = False

    def __init__(self, model):
        super().__init__([], PRIVACY_LIMITS.copy())
        self.strict = True
        self.model = model
        self.units = self.chars = self.nonenglish_skipped = self.examined = self.out_of_scope = 0
        self.counts = Counter()
        self.queue = []
    def _flush(self):
        if not self.queue:
            return
        queued, self.queue = self.queue, []
        # One worker, no remote/model service; no raw text/offsets in reports.
        for doc in self.model.pipe(queued, batch_size=16, n_process=1):
            for ent in doc.ents:
                category = LABELS.get(ent.label_)
                if category:
                    self.counts[category] += 1
    def unit(self, text, loc, date_style=False):
        self.examined += 1
        if self.examined > MAX_UNITS or (text and len(text) > MAX_FIELD_CHARS):
            self.limits_hit.append("ner_review_text_budget")
            raise _Stop
        if loc.get("kind") not in _REVIEW_KINDS:
            self.out_of_scope += bool(text)
            return
        if not text or schema_structural_value(text, loc):
            return
        if not _ENGLISH.search(text):
            self.nonenglish_skipped += 1
            return
        if (len(text) > MAX_FIELD_CHARS or self.units >= MAX_UNITS
                or self.chars + len(text) > MAX_TOTAL_CHARS):
            self.limits_hit.append("ner_review_text_budget")
            raise _Stop
        self.units += 1
        self.chars += len(text)
        self.queue.append(text)
        if len(self.queue) >= 16:
            self._flush()
    def bytes_unit(self, data, loc):
        # Not a binary/OCR reviewer: never interpret those as reliably inspected.
        if data:
            self.gaps.append({"reason": "opaque_data_outside_english_ner"})
    def report(self):
        return {"verdict": "REVIEW_INCOMPLETE" if self.fatal or self.limits_hit or self.gaps or self.not_inspected or self.problems else "REVIEW_REQUIRED",
                "automatic_clearance": False, "release_blocked": True,
                "model": MODEL, "model_version": MODEL_VERSION,
                "reviewed_text_units": self.units, "reviewed_characters": self.chars,
                "nonenglish_or_nonlexical_units_skipped": self.nonenglish_skipped,
                "other_nonempty_units_outside_review_scope": self.out_of_scope,
                "candidate_occurrences": {k: self.counts[k] for k in sorted(set(LABELS.values()))},
                "limit_reached": bool(self.limits_hit), "package_or_scope_gaps": bool(self.fatal or self.gaps or self.not_inspected or self.problems),
                "language_scope": "English selected lexical fields only; locations are not complete street addresses"}

def _unavailable():
    return {"verdict": "REVIEW_INCOMPLETE", "automatic_clearance": False, "release_blocked": True,
            "reason": "local_ner_unavailable_or_failed", "model": MODEL, "model_version": MODEL_VERSION}

def review_text(texts):
    """Review an iterable of text fields; returns only aggregate advisory counts."""
    try:
        scan = _Review(_load_model())
        try:
            for text in texts:
                if type(text) is not str:
                    scan.limits_hit.append("invalid_text_field")
                    break
                scan.unit(text, {"kind": "review-text"})
        except _Stop:
            pass
        scan._flush()
        return scan.report()
    except Exception:
        return _unavailable()

def review_workbook(path):
    """Apply the same advisory model to existing bounded OOXML lexical extraction."""
    try:
        scan = _Review(_load_model())
        with open_regular(path) as (f, initial):
            size = initial.st_size
            if size > scan.limits["max_file_bytes"]:
                scan.fatal = ("INCOMPLETE", "file limit")
                return scan.report()
            if f.read(8) == OLE_MAGIC:
                scan.fatal = ("UNSUPPORTED", "OLE")
                return scan.report()
            scan.fatal = central_preflight(f, size, scan.limits["max_members"])
            if scan.fatal:
                return scan.report()
            try:
                with zipfile.ZipFile(f) as z:
                    inspect_zip_envelope(z, scan, size)
                    if not scan.fatal:
                        if z.comment or any(i.comment or i.extra for i in z.infolist()):
                            scan.gaps.append({"reason": "archive metadata"})
                        _scan_zip(z, scan)
            except _Stop:
                pass
            if stat_identity(os.fstat(f.fileno())) != stat_identity(initial):
                scan.problems.append("input changed during scan")
        scan._flush()
        return scan.report()
    except Exception:
        # Dependencies' exceptions can contain source text/path. Never echo them.
        return _unavailable()


def main(argv=None):
    """Review a workbook without ever signaling automated clearance."""
    import json
    import sys
    args = sys.argv[1:] if argv is None else list(argv)
    if args == ["--help"] or args == ["-h"]:
        print("Usage: python -m leakbench.ner_review WORKBOOK.xlsx")
        print("Optional local English NER; exit 2 means human review is required.")
        return 0
    if len(args) != 1 or args[0].startswith("-"):
        print("Usage: python -m leakbench.ner_review WORKBOOK.xlsx", file=sys.stderr)
        return 3
    print(json.dumps(review_workbook(args[0]), sort_keys=True))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
