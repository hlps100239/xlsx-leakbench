# Independent synthetic risk grading acceptance plan (frozen before implementation)

Baseline checkout b6e9de78c9476ecf3b7e39480b249120c785c5b8. Do not tune rubric to candidate results.
NIST SP 800-30 Rev 1: https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-30r1.pdf ; semi-quantitative assessment: https://csrc.nist.gov/glossary/term/semi_quantitative_assessment . Microsoft Purview supporting evidence and proximity: https://learn.microsoft.com/purview/sit-sensitive-information-type-learn-about . Our grading is an ordinal, versioned heuristic, NOT a calibrated probability, security certification, or assertion that a candidate identifies a real person. Handling priority/impact, evidence score, and coverage/blockers must remain separate. No numeric 0 for unavailable coverage that could be mistaken for safety. Candidate review is advisory, never sanitization authorization.

## Cases
- R01 benign controls, ordinary SKU and formatting color: no strong candidate; do not hallucinate identity.
- R02 exact synthetic known marker: confirmed matching text, not actual identity. Strongest match-evidence band.
- R03 repeated same exact known marker across visible and hidden: same evidence class/score as R02; location count rises independently. Never claim one person or multiple people.
- R04 checksum-valid ID-shaped token: strong format evidence only, not confirmed actual identity. R05 invalid checksum and benign SKU/color must not be graded as confirmed or same detection evidence.
- R06 valid email shape and R07 explicit credential label: independent evidence and impact; credential handling priority at least as strong as ordinary email. No secret string in output.
- R08 ambiguous generic Name/Account/Address header and R09 explicit labeled context: advisory, no autonomous clearance or identity claim, contextual signals weaker than exact user-provided match. R08 cannot silently weaken existing guard/sanitize refusal.
- R10 unlabelled English NER-only synthetic name: absent optional model must be explicitly unavailable when requested, no zero or safe inference. Stub model permits deterministic plumbing checks (not model accuracy); actual model claims require pinned real model evidence. NER aggregate count is not direct coordinate evidence.
- R11 unknown opaque binary contains known marker: with values, retain match AND incomplete scope. Without values, still incomplete/blocked; no numeric zero/no-match clear implication.
- R12 mixed known marker, credential pattern, opaque: neither high evidence nor high impact erases incomplete coverage.
- R13 non-ZIP malformed, R14 OLE encrypted-or-unsupported: incomplete/blocked, no false certainty. Include baseline M05 ZIP budget, M08 duplicate and M09 traversal. No raw path/error text.
- R15 source-controlled filename and sheet name contain distinct canaries; supplied label canary separate. No raw text, ids supplied by user, source path, formula fragment, hashed low-entropy marker, or semantic claim that a synthetic opaque identifier is an exact source location.

## Cross-cutting checks
1. Compare baseline guard release-blocked and scope-incomplete against candidate on same fixture/known-list/mode; no regression to release.
2. Check scores finite integers in [0,100], null where unassessed; evidence rank ordering, version, deterministic repeatability, stable categories, no overlapping-count double counting.
3. Verify all workbook byte hashes before/after (read-only feature). Known-list unchanged. Reject raw source-controlled text in both stdout and stderr. Invalid/missing input errors generic.
4. Repeat strong known, add benign repeated controls, same evidence; duplicate/overlapping detections cannot raise certainty absent genuinely distinct corroboration.
5. A no-match verdict is scoped only. If NER requested and unavailable, explicit reason plus review/block. It must not mutate the legacy verify/discover/sanitize/guard semantics.
6. For aggregate subgroup report, identify candidate type and count; never pretend a per-identity score or location was produced. If per-candidate ids are exposed, verify stable within run and not reversible raw-value encodings.
7. High impact with weak evidence (potential credential) may require blocking review even for low evidence. Structural risks separate from PII candidates. No automatic redaction because threshold crossed.
8. Record actual CLI exits, raw output only kept private during testing, public report contains redacted counters and pass/fail evidence only. No real private data.
