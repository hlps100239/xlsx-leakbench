# Threat model

The original XLSX-LeakBench verifier answers one question: does a known value survive in this workbook, and where? v0.4 additionally offers deterministic/contextual discovery and conservative independently verified sanitization; see [privacy scope and threat controls](docs/PRIVACY_V04.md). This page says what it protects, what it trusts, and what it does not cover.

## Assets

1. **The values file.** It holds the secrets you are checking for, so it must never appear in any output, error, report or log.
2. **The user's machine.** Checking an untrusted workbook must not run code, fetch anything, write files outside the report directory, or exhaust memory.
3. **The correctness of a CLEAN or "requirements met" answer.** A wrong "clean" is the most harmful failure, because it can lead someone to publish a leaking file.

## Trust boundaries

| Input | Trust | Handling |
|---|---|---|
| Workbook under test | **Untrusted.** It may be malformed, hostile or huge. | Bounded ZIP reads, DTD/entity refusal in expat before any tree is built, element limits. Nothing is executed or resolved (SPEC §6). |
| Values file | **Trusted, but secret.** It may still be malformed. | Size, count and length limits. IDs must be opaque and must not overlap a value. Errors name the entry number only (SPEC §4). |
| Fixture manifest (`evaluate`, `bench`) | **Semi-trusted.** It may come from a third party. | Plain file names only. Paths are contained after resolving symlinks and junctions, with size, count and field checks. Errors are generic (SPEC §10). |
| Sanitizer output folder | **Untrusted.** It holds the sanitizer's files. | It is read only. Each output gets the same verification as an untrusted workbook. A link out of the folder is not followed. |
| `provenance.json` in the output folder | **Untrusted.** | At most 1 MiB, parsed as JSON and copied into the report after redaction. |

## Threats and mitigations

| Threat | Mitigation | Tested by |
|---|---|---|
| A ZIP bomb or huge member exhausts memory | Chunked decompression with per-member, total and ratio caps; the verdict is INCOMPLETE, never CLEAN | M05 and the limit-boundary tests |
| XXE or billion laughs | DOCTYPE and entity declarations abort expat in every encoding, including UTF-16 without a BOM | L22, M04 and the encoding tests |
| A traversal or duplicate member name | The package is reported MALFORMED and nothing is extracted to disk | M08, M09 |
| Two members whose names differ only in ASCII case, so readers may pick different copies | Reported MALFORMED by the verifier and flagged by the validator (OPC treats the names as equal) | `TestLimits` in `tests/test_v03.py` |
| A file with a huge number of findings or text units ties up the machine | Hash-set duplicate detection (linear, not quadratic); `max_findings` stops the scan with the verdict still LEAK; `max_scan_work` stops it with INCOMPLETE; both reported in `coverage.limits_hit` | `TestLimits` (100,000-cell flood) |
| A value hides where v0.2's walkers did not look: a defined-name comment, a pivot field caption, an inline phonetic run, an XML comment or processing instruction, a custom property name | Specific walkers for these places, plus a residual pass over everything a walker does not claim; comments and PIs come from the same expat pass that refuses DTDs | `TestWalkerBlindSpots` (a positive and a negative case each) |
| A manifest path reads a file elsewhere (`../`, absolute, device name, symlink or junction) | Plain-name regex, device-name check and `realpath` containment | `TestEvaluateHardening` |
| A value leaks through a report, error or ID | IDs are opaque and checked against values; every untrusted report string that mentions a value in any matched, normalized or numeric form is replaced whole; errors never quote input; no tracebacks | `TestInputRobustness`, `TestRedaction` and the report scans in tests and `tools/check.py` |
| A value equal to a fixed token (`CLEAN`, `cell`) corrupts the report or its exit code | Fixed schema fields are never redacted; the coincidence is documented (SPEC §7) | `TestRedaction` |
| Hostile values break the redactor (regex syntax, surrogates, huge numbers) | Literal replacement, a UTF-8 encodability check and bounded digit mode | `TestInputRobustness` |
| A false CLEAN because a part was not understood | Unknown binaries, refused XML and Power Query give INCOMPLETE; images are reported as an explicit coverage gap | M10, C04 and the coverage tests |
| A sanitizer "passes" by deleting everything | Value-presence checks on listed non-sensitive texts, plus clean controls; failures give exit 2 | Evaluate tests and the C02 over-redaction result |
| A tampered or substituted fixture | Each input's sha256 is checked against the manifest; a mismatch gives `input-error` and exit 2 | `TestEvaluateHardening` |

## Out of scope

**Not detected:**
- Unknown personal data beyond the documented discover rules. The known-value verifier only finds values you list; contextual/rule-based discovery is not universal NER.
- Text inside images (no OCR).
- Values inside VBA, OLE embeddings, the data model or nested packages, beyond a raw UTF-8/UTF-16 byte scan. These parts make the verdict INCOMPLETE.
- Values transformed beyond the forms in SPEC §4: split across cells, arbitrarily rebuilt by formulas (simple literal concatenation is checked and unsupported dynamic string formulas are flagged), hashed, truncated, or dates written in non-ISO field orders.

**Not covered:**
- Encrypted workbooks, XLSB, legacy XLS and ODS. These are reported UNSUPPORTED, or are not handled.
- Whether a file opens correctly in Excel or LibreOffice in general. The structural checks are not an Excel-open test. One Excel build opened 48 files read-only (SPEC §9); a separate four-file LibreOfficeDev alpha round-trip trial is reported in LOCAL_VALIDATION.md; it does not establish general compatibility.
- The safety of opening a sanitizer's output in Excel. `tools/excel_probe.ps1` disables macros and opens read-only, but it is meant for this project's own files. Do not point it at untrusted workbooks.
- Semantic preservation (types, formats, formulas, layout). Preservation checks value presence only.
- A malicious sanitizer. `evaluate` never runs it, so isolating it is the user's job (see the fair test plan in COMPETITORS.md).
- Side channels on a shared machine, and the security of wherever you store the values file.

## Reporting a security issue

See [SECURITY.md](SECURITY.md) for responsible private reporting. Never include real workbooks, sensitive values or exploit details in public issues.

## Combined preflight and opaque inspection

The optional [guard and opaque inspector](OPAQUE_INSPECTION.md) expose structural risks and incomplete coverage separately from matches. External content is never fetched. Embedded archive traversal is bounded; an unknown structure is a review/block condition, not evidence that it is clean. Optional OCR uses a supported local Linux sandbox with a restricted process and no network sockets; unsupported platforms or sandbox failures stay incomplete. A text/OCR match is only a candidate. Desktop UI summaries are count/status-only, with no source values or exception text.

### Data-only reconstruction

The explicitly lossy [data-only mode](DATA_ONLY.md) does not carry source parts into the output. It omits hidden or structurally ambiguous source cells, formulas/derived caches, embedded/active data, original sheet names and metadata, then independently verifies a fresh minimal package. It cannot render Excel's complex visual semantics, discover arbitrary unknown PII or preserve source functionality. Refusals and empty outputs remain possible. This mode is intentionally separate from conservative original-format sanitization.

## v0.8 document and token boundary

- Masking remains the default irreversible action. Reversible mode is explicit; each document or prompt session gets independently randomized opaque tokens. Context, repeated tokens and frequency remain visible; token membership is not remote reply authentication or replay protection. The vault's authenticated encryption protects stored mappings against offline reading/tampering only when a strong password is chosen. Lost password or mapping cannot be recovered. Never upload the vault, known-value list, original or restored text.
- Recognized passwords, API keys, private keys and other credentials are rejected by the reversible path, including when supplied as exact values. Unknown semantics can still be missed; risk scores are evidence levels, not calibrated probabilities.
- Restoration is exact local plain text, with unknown/mutated/risky-context tokens withheld; no fuzzy matching, automatic URL/HTML/code execution, external request or rewriting an untrusted reply into Office/CSV. Do not copy restored text back to AI.
- Supported Office scanning and rewriting is bounded; active parts, nested packages, custom XML/data binding, fields, charts/SmartArt and unknown structural references may block. Known-target raw UTF-8/16 and decoded XML checks complement the shared Office parser, but do not prove universal semantic PII recognition or independent full-coverage detection. Source file hash is checked across each transform.
- PDF parser checks and new output re-extraction do not prove rendered appearance or source completeness. Text-only reconstruction may explicitly discard known source structures; layout, formatting and graphical content are lost. Images, encryption, attachments, unsupported active content and other opaque structures refuse.
- Files are processed locally; this is not an OS sandbox. Memory, pagefile, clipboard history, screenshots, malware, backups, filesystem ACLs and cloud sync are external risks. Choose non-synced private local directories, keep vault away from shared output, and do not send real examples in issue reports.
