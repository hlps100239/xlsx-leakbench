# Changelog

## 0.8.0 (alpha)

- Unified three-step privacy review for XLSX, supported DOCX/PPTX and text PDF; preserve existing Excel API and benchmark. Explicit mask/token consent and scope blockers; neutral output, original hash verification.
- New local exact-token pseudonymization and encrypted vault with random session tokens, secure password prompt, unknown/risky-token refusal, bilingual prompt GUI. No automatic AI interception or upload.
- Office exact XML rewrite and independent target residue checks; optional validated printer metadata removal. PDF explicit lossy reconstruction only, independently re-extracted, source gaps reported separately.
- Add synthetic adversarial and native-writer tests, hash-locked optional runtime dependencies, installed-wheel and frozen GUI verification, third-party notices and comparison evidence.

## 0.7.0 (alpha)

- Independent security audit: detect sensitive values in foreign XML structural attributes, element/attribute QNames, namespace declarations and unused prefixes; refuse unsupported structural redaction. Reject nonregular input and bound file hashing. Exact known filename-only matches now independently block risk/guard without changing legacy content-verifier semantics.
- Improve three-step GUI with English/Traditional Chinese, optional exact local targets and existing output folder selection, explicit risk/coverage/layer descriptions, folder opening, explicit lossy confirmation and real GUI command help. No unchecked content or automatic sharing is authorized.
- Add reproducible Windows x64 portable bundle recipe (experimental unsigned, checked frozen GUI, hash-pinned build-time dependencies), complete synthetic sdist materials and installed-source test, package links, private reporting and reorganized onboarding.

## 0.6.0 (alpha)

- Default desktop mode is a three-step workflow: select a workbook (automatic risk scan), review categorized scores and partial numeric locations, then explicitly mask all candidates including uncertain/weak and create a newly named verified copy. No raw values shown or automatically released. The original stays unchanged. Separate explicit lossy visible-data export remains available; unsupported or residual risk fails closed.
- Add `quick` CLI with read-only default and explicit `--mask-all` / `--visible-data-only`. The previous desktop tools remain under `--advanced`. Verified output is staged, risk-checked and atomically installed without overwriting. Test mixed evidence grades, unchanged controls, source changes, collision, refusal and lossy consent.

## 0.5.1 (alpha)

- Fix intermittent Windows/Python 3.13 conservative false blocks caused by path-stat and handle-fstat ctime disagreement. Preserve both independent full timestamp snapshots, cross-method file identity checks and bounded byte hashing; all existing fail-closed behavior and evidence grades remain. Add repeated and simulated cross-method metadata regression tests.

## 0.5.0 (alpha)

- Add read-only combined privacy evidence grading (risk command and desktop mode), retaining independent coverage blockers and explicit adjudication guidance. Versioned ordinal rules, not probabilities; no automatic release, edits, encryption, feedback collection or network service. See [risk grading](docs/RISK_GRADING.md).
- Correct structural validation to refuse worksheet row/column coordinates beyond Excel grid limits; an out-of-range reference is not eligible for a numeric risk locator.

## 0.4.1 (alpha)

- Extend bounded opaque review to recover printable binary/UTF-16 and explicit Base64 text while retaining fail-closed coverage gaps.
- Add optional separately installed pinned spaCy English NER review; aggregate counts only, independent of automatic clearance.
- Add a synthetic two-case quick-start demo and upstream acknowledgements.

- Harden local credential discovery: capture complete bounded quoted password/secret values (including whitespace and quoted JSON keys), detect redaction-prefixed values rather than ignoring arbitrary prefixes, and recognize longer JWT-shaped values.
- Refuse release when malformed or oversized credential syntax cannot be safely verified, including oversized bearer tokens and ambiguous short credentials; extend the explicit data-only fallback with the same uncertain-credential refusal.
- Add synthetic credential regression tests. No cloud request or additional runtime dependency.

## 0.4.0 (2026-12-23; alpha)

- Add local deterministic and contextual PII/credential discovery, explicit sensitive-column selection, opt-in ambiguous header handling, and conservative safe-copy redaction with independent verification. See [privacy coverage](docs/PRIVACY_V04.md).
- Preserve original OOXML markup/non-target bytes and UTF-16 encoding; redact supported text, numeric cells, comments/person metadata, chart string caches, hyperlinks, document properties and pivot string data. Refuse unsafe references and opaque content. Optional constant-only stale-cache removal does not change formulas.
- Harden exact formatted digit matching and bounded separator normalization, ZIP central/local preflight, metadata coverage, relationship case/spelling resolution and typed cell attributes; detect pure literal formula concatenation, mark unsupported dynamic string formulas incomplete.
- Improve memory use by releasing decompressed package members before reading the next and avoiding per-cell claim maps.
- Add 38 v0.4 regression tests and a repeatable local synthetic timing benchmark. No cloud token or runtime dependency added.

- Add an explicit lossy data-only fallback, reconstructing a fresh minimal workbook from structurally visible ordinary cells while omitting original formulas, hidden/ambiguous cells, caches, embedded objects and metadata. Verified outputs use the independent output gate.
- Optimize discovery and lexical sanitation without weakening checks. Independent P04 comparison demonstrates 36% lower auto-sanitation wall time and 63.8% lower sampled peak RSS; 162/162 compared outcome records are unchanged.
- Add separate bounded nested/opaque inspection, optional Linux OCR, combined guard, offline Tk GUI and independent public comparator evidence. Integrate MIT metadata and public provenance.

## 0.3.0 (unreleased)

**Added**
- **Excel set** (`excel/`): two working PivotTable workbooks written by desktop Microsoft Excel 16.0 (build 20625).
  - `E01` keeps an invented marker only in its saved pivot cache; `EC01` is the same workbook without it.
  - Only one field was normalized (`pivotCacheDefinition@refreshedBy`), and it is listed in the manifest.
  - The first bench run is kept in `results/excel-first-run/`. Its one wrong expectation (Excel stores an unused field's text inline in the cache records, not as a shared item) was corrected; the verifier was not changed.
- **Desktop Excel run** (`tools/excel_probe.ps1`, `tools/make_excel_set.py`, `results/excel/`):
  - 48 files opened read-only in a separate, invisible Excel instance with macros force-disabled: 0 repaired, 0 errors.
  - A broken calibration file was refused, as it should be.
  - The E01 marker left the pivot items after refresh, and copies saved after refresh no longer contain it.
  - Document Inspector, through COM, exposed no PivotTable module in this build, and its 5 modules found nothing in either file.
- **Strict mode** (`verify --strict`, `evaluate --strict`, `verify(..., strict=True)`): image gaps give INCOMPLETE.
- **Scan limits** `max_findings` (default 1000, `--max-findings`) and `max_scan_work`. New report fields: `findings_truncated`, `strict`, `coverage.complete` and `coverage.limits_hit`.
- **New kinds:** `inline-string-phonetic`, `xml-comment` and `xml-processing-instruction`.
- **COMPARISON.md C6:** PySanitize's manual verifier, run by the owner on the main and held-out bytes. It agreed on 34 of 47 file decisions; all 13 differences come from different matching rules. Also a narrow independent check, where both tools agreed 24/24.
- **Tests:** `tests/test_v03.py` (30 tests) and a CI job that builds the sdist and wheel and smoke-tests an offline install.

**Fixed** (correctness)
- **Redaction broke the schema.** With a known value equal to `CLEAN`, v0.2 replaced the verdict with a redaction token while still exiting 0. Fixed tokens are now never redacted; see SPEC §7 for the documented coincidence.
- **Redaction left normalized forms visible.** A file name in full-width letters matching an ASCII value was left as it was. Every untrusted field that mentions a value in any matched, case-folded, NFKC, escaped or numeric form is now replaced whole, and cross-value matches list every id.
- **Walker blind spots.** Each of these produced no finding in v0.2, even with the value present:
  - a defined-name `comment` (and `description`, `help`, `statusBar`, `customMenu`, `shortcutKey`);
  - a pivot `cacheField@caption` and an item caption `c`;
  - an inline string's `<rPh>` phonetic run;
  - XML comments and processing instructions;
  - custom document property names, because docProps were read for text only;
  - run properties such as font names in shared strings and comments;
  - pivot group items, calculated-field formulas and other attributes beside the walked ones;
  - `<v>` of boolean or error cells.

  A residual pass now covers whatever a walker does not claim. It skips attributes that only hold indexes, counts or ids, so structural numbers do not match.
- **Quadratic duplicate check.** In v0.2 a file with 300,000 findings did not finish in 10 minutes. Duplicates are now found with a hash set, and the findings cap stops the scan.
- **Case-colliding member names** (`XL/Workbook.xml` beside `xl/workbook.xml`) were CLEAN. They are now MALFORMED in the verifier and a problem in the validator.
- **Date serials:** January and February 1900 now use Excel's 1900 numbering (the fictitious 1900-02-29 is serial 60). Dates with no serial in a system (before 1900, or before 1904 in the 1904 system) no longer get a negative or shifted one.

**Changed**
- The redaction result is now whole-field: `"see X here"` becomes `"[REDACTED:id]"`, not `"see [REDACTED:id] here"`.
- The independent structural checker honours the root `mc:Ignorable` (ECMA-376 Part 3), which Excel's own workbooks need.
- Manifest validation notes now say which files were opened in Excel.
- Build backend: `setuptools>=70.1`. CI pins tool versions in `tools/ci-constraints.txt`.

## 0.2.0 (unreleased)

**Added**
- **Held-out set** (`heldout/`, 22 workbooks) written by openpyxl 3.1.5, independently of this project's writer.
  - Every placement was confirmed by reading the file back with openpyxl.
  - It adds locations the main set lacks: data-validation prompts, page headers, number-format literals, table column names, spaced digits, lower case and decomposed Unicode.
  - The first verifier run is kept in `results/heldout-first-run/`. Its expectations were corrected once (shared strings to inline strings), and the verifier was not changed.
- **`evaluate` command** for scoring a sanitizer's output folder.
  - It reports residual values, missing outputs, clean controls, structural integrity, unverified outputs and value-presence preservation separately.
  - It records provenance and writes `evaluation.json` and `EVALUATION.md`.
  - Exit codes: 1 for any residual (takes priority), otherwise 2 if any other requirement fails, 0 if all hold.
- **`preserve` lists in manifests:** non-sensitive cell texts a sanitizer should keep.
- **Reference baselines** in `tools/baselines.py` (identity, visible-cells, known-values) and their scored results in `results/eval/`. These are not third-party tools.
- **Oracle tests:** UTF-16 shared strings, numeric character references, CDATA, a string shared by visible and hidden cells, and parser-limit boundaries.
- **Comparison docs:**
  - `COMPETITORS.md`: eight related projects, each with a pinned version, documented command, documented scope and a fair test plan. None was run on the development machine.
  - `COMPARISON.md` Part C: two owner-run isolated trials, plus an independent crosscheck of 0.1.0 that agreed 24/24.
- **Project files:** `--version`, `pyproject.toml`, `tools/check.py`, a CI workflow, `THREAT_MODEL.md`, `CONTRIBUTING.md` and `RELEASE_CHECKLIST.md`.

**Fixed** (reported by the independent review of 0.1.0; regression-tested through the API and the CLI)
- A backslash in a value ID broke redaction. The ID is now restricted to `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`, and replacement is literal.
- Text that looked like a date but was not a real calendar date raised `ValueError`. It is now matched as digits only.
- An unpaired surrogate raised `UnicodeEncodeError`. It is now rejected with a generic message.
- A huge digit string raised `ValueError`. Values are now limited to 256 characters, and digit mode applies only to values with 8–64 digits.
- An ID equal to its value exposed the value in reports. IDs that overlap a value are now rejected.
- The values file is now bounded: 1 MiB, 1000 entries. Malformed or deeply nested JSON fails generically.
- Unexpected errors now exit 2 with no traceback and no verdict.

**Hardened (`evaluate`)**
- Manifest `file` and `values_file` must be plain names that resolve inside their directory after following symlinks and junctions.
- Windows device names are rejected.
- Size, count, hash format and ID uniqueness are checked.
- An output that escapes its directory is not read.

**Changed**
- Bench results no longer contain a timestamp, so reruns reproduce exactly.
- The independent structural checker now accepts an empty `<v/>` after a formula, which the schema allows and openpyxl writes.

## 0.1.0

- **Initial release:**
  - 36 deterministic synthetic fixtures with ground truth.
  - The known-value verifier, with verdicts, exit codes and a redaction guard.
  - The bench against a naive grep baseline.
  - A bounded structural validator and an independent ECMA-376-based checker.
