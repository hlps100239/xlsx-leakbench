"""Local, ordinal evidence grading. No raw values, identifiers, paths or automatic release."""
from __future__ import annotations
from collections import Counter
import os
import stat
import hashlib

from .discovery import analyze, text_variants
from .verify import verify, DEFAULT_LIMITS, check_values, Value
from .opaque import inspect_opaque, local_auto_detector
from .xlsxpkg import validate_package, split_ref

POLICY_VERSION = "evidence-v1"
# Evidence strength, not probability; impact is independent and conditional on the candidate being genuine.
RULES = {
    "email": (80, "MODERATE"), "tw_personal_id": (85, "HIGH"),
    "tw_business_id_candidate": (55, "MODERATE"), "tw_mobile": (75, "MODERATE"),
    "tw_landline": (65, "MODERATE"), "nanp_phone_candidate": (65, "MODERATE"),
    "payment_card_candidate": (75, "HIGH"), "aws_access_key": (90, "CRITICAL"),
    "github_token": (90, "CRITICAL"), "openai_anthropic_key": (90, "CRITICAL"),
    "google_api_key": (90, "CRITICAL"), "slack_token": (90, "CRITICAL"),
    "stripe_key": (90, "CRITICAL"), "jwt": (85, "CRITICAL"),
    "credential": (85, "CRITICAL"), "private_key_marker": (90, "CRITICAL"),
    "person_name_context": (65, "MODERATE"), "address_context": (65, "HIGH"),
    "person_name_column_candidate": (60, "MODERATE"), "address_column_candidate": (60, "HIGH"),
    "account_column_candidate": (55, "HIGH"), "credential_column_candidate": (80, "CRITICAL"),
    "phone_column_candidate": (60, "MODERATE"), "date_of_birth_column_candidate": (60, "HIGH"),
    "selected_column_candidate": (70, "UNSPECIFIED"),
}
IMPACT = {"UNSPECIFIED": 0, "MODERATE": 1, "HIGH": 2, "CRITICAL": 3}
_AUTO_STATES = {"CLEAN", "LEAK", "INCOMPLETE", "MALFORMED", "UNSUPPORTED"}
_OPAQUE_STATES = {"MATCHES_FOUND", "INCOMPLETE", "RISKS_PRESENT", "NO_MATCHES_IN_SCOPE"}

def _state(value, allowed):
    return value if type(value) is str and value in allowed else "INCOMPLETE"

def _count(value):
    return value if type(value) is int and 0 <= value <= 10_000_000 else 0

def _row(source, categories, count, basis, score, impact, ambiguous=False):
    if score is None:
        action = "REVIEW_BLOCKER"
        strength = "UNKNOWN"
    elif score >= 85 and not ambiguous:
        action = "REDACT_OR_RESTRICT"
        strength = "STRONG"
    elif score >= 60:
        action = "REVIEW_THEN_REDACT_IF_CONFIRMED"
        strength = "MODERATE"
    else:
        action = "REVIEW_BEFORE_LEAVING"
        strength = "WEAK"
    return {"source": source, "categories": list(categories), "count": count, "count_basis": basis,
            "evidence_score": score, "evidence_strength": strength, "potential_impact": impact,
            "ambiguous_context": ambiguous, "recommended_action": action}

def known_filename_match(path, values):
    """Known-value pre-share filename test; legacy content verifier stays unchanged."""
    if not values:return False
    basename=os.path.basename(os.fspath(path))
    targets=[Value(i,v) for i,v in check_values(values)]
    return any(target.match(variant) for variant in text_variants(basename) for target in targets)


def _coordinate_samples(points):
    return [{"sheet_ordinal":idx,"row":row,"column":col} for idx,row,col in sorted(set(points))[:10]]

def _known_coordinates(findings):
    samples=set()
    for f in findings:
        if f.get("kind") not in {"cell","inline-string","inline-string-phonetic","formula-text","formula-cache","formula-derived-literal"}:
            continue
        idx, ref=f.get("sheet"),f.get("where")
        parsed=split_ref(ref) if isinstance(ref,str) else None
        if type(idx) is int and 1<=idx<=10000 and parsed and 1<=parsed[0]<=16384 and 1<=parsed[1]<=1048576:
            samples.add((idx,parsed[1],parsed[0]))
            if len(samples)>=10:break
    return _coordinate_samples(samples)

def _automatic_rows(scan, locations=False):
    groups = Counter()
    samples = {}

    for value, kinds in scan.candidates.items():
        # Same exact value, regardless of repeated sightings; no extra score for duplicate or overlapping patterns.
        labels = tuple(sorted({k if k in RULES else "other_candidate" for k in kinds}))
        ambiguous = value in scan.ambiguous_values and all(k.endswith("_column_candidate") and k != "selected_column_candidate" for k in labels)
        groups[(labels, ambiguous)] += 1
        if locations:
            group_samples=samples.setdefault((labels,ambiguous),set())
            for point in sorted(scan.coordinate_samples.get(value,())):
                if len(group_samples)>=10:break
                group_samples.add(point)
    result = []
    for (labels, ambiguous), count in sorted(groups.items()):
        rules = [RULES.get(k, (40, "UNSPECIFIED")) for k in labels]
        strength = max(x[0] for x in rules)
        # Context alongside a pattern on exactly the same literal is modest corroboration, not independent probability.
        contextual = any(k.endswith("_column_candidate") or k.endswith("_context") for k in labels)
        pattern = any(not (k.endswith("_column_candidate") or k.endswith("_context")) for k in labels)
        if contextual and pattern:
            strength = min(95, strength + 5)
        if ambiguous:
            strength = min(strength, 49)
        impact = max((x[1] for x in rules), key=IMPACT.get)
        row=_row("automatic",labels,count,"distinct_literal_values_in_group",strength,impact,ambiguous)
        if locations:
            row["coordinate_samples"]=_coordinate_samples(samples.get((labels,ambiguous),()))
        result.append(row)
    return result

def _identity(path):
    def meta(s):
        return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    s = os.stat(path)
    cap = DEFAULT_LIMITS["max_file_bytes"]
    if not stat.S_ISREG(s.st_mode) or s.st_size > cap:
        raise OSError("unsupported input")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd,"rb") as f:
        first = os.fstat(f.fileno())
        # Windows 3.13 path stat and handle fstat can disagree on ctime even
        # for an unchanged file. Compare like-with-like across time; retain
        # cross-method device, inode, size and mtime checks on every platform.
        path_meta, handle_meta = meta(s), meta(first)
        cross_matches = (path_meta[:4] == handle_meta[:4] if os.name == "nt"
                         else path_meta == handle_meta)
        if not stat.S_ISREG(first.st_mode) or not cross_matches:
            raise OSError("unstable input")
        h=hashlib.sha256(); total=0
        while True:
            chunk=f.read(min(1<<20,cap-total+1))
            if not chunk: break
            total+=len(chunk)
            if total>cap: raise OSError("input limit")
            h.update(chunk)
        if (total != s.st_size or meta(os.fstat(f.fileno())) != handle_meta
                or meta(os.stat(path)) != path_meta):
            raise OSError("unstable input")
    # Preserve both full metadata snapshots (including both ctimes) for the
    # subsequent pre/post-scan comparison, plus the bounded byte digest.
    return (path_meta, handle_meta), h.digest()


def grade(path, values=None, *, ocr=False, columns=None, inferred_columns=True, ner=False, locations=False):
    """Read-only risk triage. Scanners keep their previous meanings. No probability or certification."""
    groups=[]; coverage={}; layers={}; before=None; ner_scope=None
    try: before=_identity(path)
    except (OSError,TypeError,ValueError): pass
    if before is None:
        # Never call any scanner on an unreadable, nonregular, oversized or unstable input.
        return {"schema_version":1,"policy_version":POLICY_VERSION,"status":"BLOCK","exit_code":2,
                "automatic_release_authorized":False,"release_blocked":True,"scope_incomplete":True,
                "coverage":{"automatic":False,"structure":False,"known":False if values else None,"opaque":False,"ner":False if ner else None,"stable_input":False},
                "layers":{"automatic":"INCOMPLETE","known":"INCOMPLETE" if values else "NOT_REQUESTED","opaque":"INCOMPLETE","ner":"REVIEW_INCOMPLETE" if ner else "NOT_REQUESTED"},
                "groups":[],"observed_blocker":True,"coordinate_scope":"None; input unchecked","ner_scope":None,"score_semantics":"Ordinal evidence only; no evidence grade for unchecked input.",
                "handling":"Do not distribute. Acquire a stable supported input for local review; no automatic release."}
    try:
        a=analyze(path,columns=columns,inferred_columns=inferred_columns,capture_coordinates=locations)
        report=a.finish()
        layers["automatic"]=_state(report.get("verdict"),_AUTO_STATES)
        coverage["automatic"]=bool(report.get("coverage_complete")) and layers["automatic"] in {"CLEAN","LEAK"}
        # Independently validate ordinary OOXML structure before trusting cell coordinates.
        coverage["structure"]=False
        if coverage["automatic"]:
            try: coverage["structure"]=not bool(validate_package(path,limits=a.limits))
            except Exception: pass
        groups.extend(_automatic_rows(a, locations and coverage["structure"]))

        if report.get("limits_hit"):
            # A detected but unsupported candidate may have no literal eligible for aggregation.
            groups.append(_row("automatic",("unsupported_candidate_or_scan_limit",),1,"unquantified_condition",None,"UNSPECIFIED"))
        del a
    except Exception:
        coverage["automatic"]=False; coverage["structure"]=False; layers["automatic"]="INCOMPLETE"
    if values:
        try:
            k=verify(path,values,strict=True)
            layers["known"]=_state(k.get("verdict"),_AUTO_STATES)
            coverage["known"]=layers["known"] in {"LEAK","CLEAN"} and bool(k.get("coverage",{}).get("complete"))
            if known_filename_match(path,values):
                groups.append(_row("known",("supplied_value_filename_match",),1,"reported_match_locations",100,"UNSPECIFIED"))
                if layers["known"]=="CLEAN":layers["known"]="LEAK"
            c=len(k.get("findings",[]))
            if c:
                row=_row("known",("supplied_value_match",),c,"reported_match_locations",100,"UNSPECIFIED")
                if locations and coverage.get("structure"):
                    row["coordinate_samples"]=_known_coordinates(k.get("findings",[]))
                groups.append(row)
        except Exception:
            coverage["known"]=False; layers["known"]="INCOMPLETE"
    else:
        coverage["known"]=None; layers["known"]="NOT_REQUESTED"
    try:
        o=inspect_opaque(path,values or (),detector=local_auto_detector,ocr=ocr,detector_scope="nested-and-opaque")
        layers["opaque"]=_state(o.get("status"),_OPAQUE_STATES)
        coverage["opaque"]=not bool(o.get("scope_incomplete",True)) and layers["opaque"]!="INCOMPLETE"
        known=set(); automatic=set()
        for e in o.get("events",[]):
            if e.get("type")=="match":
                code=e.get("code","")
                if code.startswith("KNOWN_VALUE_"): known.add(e.get("location"))
                elif code.startswith("AUTO_CANDIDATE_"): automatic.add(e.get("location"))
        if known: groups.append(_row("opaque",("supplied_value_match",),len(known),"reported_match_locations",100,"UNSPECIFIED"))
        if automatic: groups.append(_row("opaque",("generic_candidate",),len(automatic),"reported_match_locations",60,"UNSPECIFIED"))
        risk=_count(o.get("risk_count"))
        if risk: groups.append(_row("opaque",("structural_risk",),risk,"reported_risk_events",None,"UNSPECIFIED"))
        gap=_count(o.get("gap_count"))
        if gap: groups.append(_row("opaque",("uninspected_content",),gap,"reported_gap_events",None,"UNSPECIFIED"))
        if _count(o.get("match_locations")) and not (known or automatic):
            groups.append(_row("opaque",("unclassified_match",),_count(o["match_locations"]),"reported_match_locations",None,"UNSPECIFIED"))
    except Exception:
        coverage["opaque"]=False; layers["opaque"]="INCOMPLETE"
    if ner:
        ner_scope={"scope":"Selected English lexical fields only; advisory, not street-address recognition or general name coverage."}
        try:
            from .ner_review import review_workbook
            n=review_workbook(path)
            layers["ner"]=_state(n.get("verdict"),{"REVIEW_INCOMPLETE","REVIEW_REQUIRED"})
            coverage["ner"]=layers["ner"]=="REVIEW_REQUIRED" and not n.get("package_or_scope_gaps",True) and not n.get("limit_reached",True)
            for key in ("reviewed_text_units","nonenglish_or_nonlexical_units_skipped","other_nonempty_units_outside_review_scope"):
                if type(n.get(key)) is int:
                    ner_scope[key]=_count(n[key])
            for label in ("person_name_candidate","location_candidate","facility_candidate"):
                c=_count(n.get("candidate_occurrences",{}).get(label))
                if c: groups.append(_row("ner",(label,),c,"reported_advisory_occurrences",40,"MODERATE",True))
        except Exception:
            coverage["ner"]=False; layers["ner"]="REVIEW_INCOMPLETE"
    else:
        coverage["ner"]=None; layers["ner"]="NOT_REQUESTED"
    try: coverage["stable_input"]=before is not None and before==_identity(path)
    except (OSError,TypeError,ValueError): coverage["stable_input"]=False
    if not coverage["stable_input"]:
        for group in groups: group.pop("coordinate_samples",None)
    incomplete=any(x is False for x in coverage.values())
    strong=any(g["recommended_action"]=="REDACT_OR_RESTRICT" for g in groups)
    blockers=any(g["evidence_score"] is None for g in groups)
    status=("BLOCK" if incomplete or strong or blockers else "REVIEW_REQUIRED" if groups or ner else "NO_MATCHES_IN_SCOPE")
    # A positive finding takes precedence only for exit signaling when coverage is complete; unknown coverage always exit 2.
    exit_code=2 if incomplete or blockers else 1 if groups or ner else 0
    return {"schema_version":1,"policy_version":POLICY_VERSION,"status":status,"exit_code":exit_code,
            "automatic_release_authorized":False,"release_blocked":status!="NO_MATCHES_IN_SCOPE",
            "scope_incomplete":incomplete,"coverage":coverage,"layers":layers,"groups":groups,"ner_scope":ner_scope,
            "coordinate_scope":"Optional numeric cell samples only, maximum 10 per group; partial, shared strings/opaque/NER and unvalidated coordinates omitted." if locations else "Not requested",
            "observed_blocker":status!="NO_MATCHES_IN_SCOPE",
            "score_semantics":"Ordinal evidence strength, not probability, confidence percentage or total privacy risk. Counts overlap between layers.",
            "handling":"Do not distribute blocked files. Redact confirmed targets in a verified copy or restrict access using established encryption and authorized recipients; encryption does not remove data or make AI upload safe. Review weak/ambiguous evidence before deciding whether to leave it. No automatic edits or release."}

def format_text(report):
    lines=[f"Privacy evidence triage ({report['policy_version']})",f"Status: {report['status']}",f"Coverage incomplete: {report['scope_incomplete']}"]
    lines.append("Requested layers: " + ", ".join(f"{name}={state}" for name,state in report["layers"].items()))
    if report.get("ner_scope"):
        lines.append("NER is advisory for selected English lexical fields only; other languages/fields are outside its scope.")
    for g in report["groups"]:
        score="unknown" if g["evidence_score"] is None else str(g["evidence_score"])+"/100 ordinal"
        lines.append(f"- {g['source']} / {', '.join(g['categories'])}: {g['count']} {g['count_basis']}; {score}; impact {g['potential_impact']}; {g['recommended_action']}")
        if g.get("coordinate_samples"):
            lines.append("  Partial numeric cell samples: " + "; ".join(f"sheet {c['sheet_ordinal']}, row {c['row']}, column {c['column']}" for c in g["coordinate_samples"]))
    if not report["groups"]: lines.append("No candidate group reported; this is not release approval.")
    lines.extend([report["score_semantics"],report["handling"]])
    return "\n".join(lines)
