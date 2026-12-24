# Local privacy evidence triage (v0.5.0)

Run `python -m leakbench risk workbook.xlsx` for readable output or add `--json` for a fixed schema. Optional `--values private-values.json` uses the existing known-value verifier. `--sensitive-column 1:B` explicitly selects a column; `--no-inferred-columns` turns off inferred headers. `--ocr` requests bounded isolated OCR from the opaque reviewer; `--ner` requests the optional local English NER advisory review. The optional NER layer reports counts of reviewed and skipped/out-of-scope units when available; its coverage flag applies only to selected English lexical scope. The desktop risk mode supports existing column selection, known values and OCR; NER is CLI-only.

Risk grading does not edit the workbook, store candidate strings, upload data, select candidates for automatic remediation, or grant permission to share. Reports contain aggregate groups rather than raw values, source names, paths, hashes of candidates or raw labels. Optional `--locations` (on by default in desktop risk mode) supplies up to ten partial numeric sheet-ordinal/row/column samples per eligible group from structurally validated ordinary cells; shared strings, opaque content, NER and any unvalidated coordinates are omitted. These samples are not an exhaustive list. An independent bounded package validation failure blocks release. Distinct exact literal candidates are grouped by the same recognized category set and ambiguity; known/opaque counts are match locations from their respective scanners and NER counts are occurrences. They can overlap, so do not sum them as unique people/values. A reviewer can inspect their own workbook locally and choose explicit private values or columns; no feedback is persisted. Ambiguous column selection remains a separate consent decision in the original sanitize mode.

## Evidence v1 (ordinal rules)

Scores are **not probabilities, calibrated confidence percentages, severity scores or a legal assessment**. Potential impact is separate and conditional on the candidate being genuine. The grade is transparent policy, not empirical detection accuracy. Fixed rules are in `leakbench/risk.py`:

- 100: a user-specified target was matched by the existing exact/normalized verifier or opaque matcher. This proves a target match under those rules, not that a person/secret was identified.
- 85–90: strong format or checksum evidence (Taiwan personal ID, recognized credential prefixes, labeled credentials, private key marker, JWT). These can still be synthetic; require remedy before sharing or explicit restricted handling.
- 60–84: moderate evidence, including email/phone patterns, Luhn candidate, specific first-row labels and explicit selected columns.
- 40–59: weaker evidence, including business ID checksum alone, generic ambiguous headers, and advisory NER. Ambiguous inferred generic header-only evidence is capped at 49. Review before leaving; no automatic redaction.
- Same exact literal with both a contextual and pattern category receives +5 (maximum 95). Repeated appearances or overlapping regex hits alone do not increase a score.
- Unknown/uninspected or structural-only conditions have a null score, not reassuring zero; these block release independently. Known target and structural risk may coexist. An empty group list is not proof of absence.

`BLOCK` means strong evidence, a structural risk, or incomplete coverage; `REVIEW_REQUIRED` means review of weaker evidence or explicitly requested NER; `NO_MATCHES_IN_SCOPE` means no blocking group found by requested checks. Every result has `automatic_release_authorized=false`. Exit 2 indicates incomplete/structural blocker; exit 1 indicates evidence/advisory review; exit 0 indicates no match **only in scope**. Invalid configuration exits 3. Unsupported/malformed/encrypted input, budget exhaustion or failed requested NER independently blocks. An input metadata and bounded SHA-256 comparison before/after detects ordinary concurrent modifications; this is not an adversarial transactional filesystem snapshot. Reports never disclose the digest. Scan results and scores can evolve with policy version.

Remedy: redact confirmed values in a separate verified copy, rerun checks after changes, or keep the original restricted to authorized recipients using established encryption and access controls. Encryption does not remove PII or make the plaintext safe to upload to AI. No custom cryptography is implemented. For unresolved content, do not distribute; review or use an appropriately scoped alternate export. There is no automatic release.

## Primary references and limits

[NIST Privacy Framework privacy risk management practices](https://www.nist.gov/privacy-framework/privacy-framework/appendix-d) separates problematic data actions and their effects on individuals. This informed separating impact from evidence. Our tool cannot estimate probability of harm or assess legal compliance.

[Microsoft Purview sensitive information types](https://learn.microsoft.com/purview/sit-sensitive-information-type-learn-about) describes pattern evidence and contextual corroboration as distinct levels. This informed the ordinal evidence groups. The scores here are our transparent policy, not Microsoft's proprietary scales or a claim of equivalence.

See [privacy coverage](PRIVACY_V04.md) and [NER limitations](NER_REVIEW.md). Unknown names, novel identifiers, adversarial encodings, uninspected images and unsupported parts can evade detection. No guarantee that a workbook is anonymous or safe to disclose.

Independent synthetic audit: [results and scripts](../external-evidence/risk-grading-audit-2026-12-24/README.md).
