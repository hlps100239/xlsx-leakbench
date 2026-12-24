"""Combined conservative, local pre-sharing check. No source-controlled reports."""
from __future__ import annotations
import argparse
import json
from .discovery import discover, parse_columns
from .opaque import inspect_opaque, local_auto_detector
from .risk import known_filename_match
from .verify import load_values, verify


def guard(path, values=None, *, ocr=False, columns=None, inferred_columns=True):
    """Run schema-aware discovery and strict known-value verification, then inspect opaque data.

    Risk flags (e.g., a chart or external relationship) are *not* confirmed leaks.
    Root generic text is not pattern-scanned twice: the opaque callback only covers
    nested/opaque text, metadata and ZIP labels beyond the schema-aware detector.
    Known checks cover both layers. A verdict is scoped, never a safety certificate.
    """
    try:
        automatic=discover(path,columns=columns,inferred_columns=inferred_columns)
        known=verify(path,values,strict=True) if values else None
        opaque=inspect_opaque(path,values or (),detector=local_auto_detector,ocr=ocr,detector_scope="nested-and-opaque")
        auto_count=int(automatic.get("candidate_values",0))
        known_count=len(known.get("findings",[])) if known else 0
        filename_match=known_filename_match(path,values) if values else False
        known_count+=int(filename_match)
        opaque_count=int(opaque.get("match_locations",0))
        incomplete=(not automatic.get("coverage_complete",False) or
                    bool(known and known.get("verdict") not in {"LEAK","CLEAN"}) or
                    bool(known and not known.get("coverage",{}).get("complete",False)) or
                    bool(opaque.get("scope_incomplete",True)))
        risk=int(opaque.get("risk_count",0))
        detected=bool(auto_count or known_count or opaque_count)
        status="MATCHES_FOUND" if detected else "INCOMPLETE" if incomplete else "RISKS_PRESENT" if risk else "NO_MATCHES_IN_SCOPE"
        return {"schema_version":1,"status":status,"exit_code":1 if detected else 2 if incomplete or risk else 0,
                "release_blocked":bool(detected or incomplete or risk),"scope_incomplete":incomplete,
                "candidate_values":auto_count,"known_match_locations":known_count,
                "known_values_verification_requested":bool(values),"known_filename_match":filename_match,"opaque_match_locations":opaque_count,
                "risk_count":risk,"gap_count":int(opaque.get("gap_count",0)),
                "layers":{"automatic":automatic.get("verdict"),"known":known.get("verdict") if known else "NOT_REQUESTED",
                           "opaque":opaque.get("status")},
                "note":"Counts can overlap. Candidates and structural risks require review; no detected match in the checked scope is not a universal privacy guarantee."}
    except Exception:
        return {"schema_version":1,"status":"INCOMPLETE","exit_code":2,"release_blocked":True,"scope_incomplete":True,
                "note":"Invalid input or a local check could not finish. No raw data included."}


class _PrivateParser(argparse.ArgumentParser):
    def error(self,message):self.exit(3,"invalid arguments; use --help\n")


def main(argv=None):
    p=_PrivateParser(description="Combined local privacy preflight (counts and coverage only)")
    p.add_argument("file");p.add_argument("--values");p.add_argument("--ocr",action="store_true")
    p.add_argument("--sensitive-column",action="append");p.add_argument("--no-inferred-columns",action="store_true")
    a=p.parse_args(argv)
    try:
        values=load_values(a.values) if a.values else None
        columns=parse_columns(a.sensitive_column)
        r=guard(a.file,values,ocr=a.ocr,columns=columns,inferred_columns=not a.no_inferred_columns)
    except Exception:
        r={"status":"INCOMPLETE","exit_code":2,"release_blocked":True,"note":"invalid input or configuration"}
    print(json.dumps(r,sort_keys=True));return r["exit_code"]

if __name__=="__main__":raise SystemExit(main())
