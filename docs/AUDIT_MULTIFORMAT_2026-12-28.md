# Multiformat audit, 2026-12-28

Base: public v0.7.0 commit `3e441f833bc7dbc47257ba4ecf4097fefb048ecb`. Scope: four-format local privacy review and exact local token workflow. All new test inputs are invented. No model service, user document, credential, or vault is used in public testing.

## Architecture and verification

Separate Office, PDF and reversible-token implementations were reviewed and integrated through one API/CLI and a bilingual three-step desktop workflow. A separate Claude Opus read-only architecture review checked threat boundaries, local restoration, PDF loss, and credential handling; this review is not a runtime certification. Independent synthetic QA used native-writer fixtures, deliberate hostile package modifications, source hashes and separately parsed output bytes.

- Office: strict package/XML traversal, candidate extraction, narrow rewrite or explicit refusal. Standard native basic Word/PPTX fixtures succeeded; printer preset removal is opt-in. Unknown opaque/active content blocks. A secondary raw package / decoded XML known-value residue pass complements adapter verification.
- Excel: existing irreversible mask/advanced workflow preserved, plus exact token mapping for supported textual spans. Numeric/typed/formula mutation and ambiguous mappings conservatively refuse. Known-value fixture bytes remain unchanged.
- PDF: separate parser agreement, newly reconstructed text and independent extraction of output. Explicit loss consent; incomplete source coverage remains reported. Native simple exports may qualify for text-only reconstruction; complex ones can refuse.
- Reversible tokens: random per session, exact known mapping, encrypted authenticated vault, no recognized credentials, no fuzzy restore, unsafe output contexts withheld. User controls local copy/paste. No claim of provider interception, same-session replay prevention, anonymity, universal semantic PII recall, or complete protection from local OS threats.

## Evidence

Individual final isolated worker suites: Office 24 methods; PDF 18; token 25. Independent final combined adversarial suite: 28/28, zero skipped, 40.952s on cloud, including POSIX PTY and available LibreOffice native-export fixtures. Hash-pinned fresh venv installed public runtime packages and independent test dependencies (cryptography 51.0.1 reporting OpenSSL 4.1.1). Installed wheel smoke from outside source checkout exercised supported DOCX/PPTX/PDF tokenization and exact local prompt restoration. Build/release jobs additionally gate the actual Windows frozen GUI; cloud results are not evidence of a Windows run.

The first full regression run found a version-only regeneration mismatch in the existing synthetic manifest; updated generator_version to match 0.8.0 without changing fixture payloads or benchmark requirements. Fresh full dependency regression: 340 tests, 339 passes and one optional POSIX PTY dependency skip (the same PTY test passed in independent QA), 71.298s. Three committed core benchmark row sets reproduced exactly; planted-value scan and package metadata checks passed. See [adversarial evidence](multiformat_qa.md), [competitor findings](multiformat_competitors.md), [limitations](../THREAT_MODEL.md) and [license notices](third-party/README.md). Competing projects already offer combinations of four formats, reversible tokens, OCR or postchecks. We do not claim first/best or superiority without scoped independent measurements.

## Provenance

The public development history includes implementation, synthetic tests, this bounded audit, pinned dependency inputs and reproduction commands. Raw AI transcripts and local environment data are intentionally not included. The original maintainers retain the final release decision; this record identifies review contributions without claiming solely human authorship.
