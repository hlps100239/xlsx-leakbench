# XLSX-LeakBench

[![CI](https://github.com/hlps100239/xlsx-leakbench/actions/workflows/ci.yml/badge.svg)](https://github.com/hlps100239/xlsx-leakbench/actions/workflows/ci.yml) | [Alpha downloads](https://github.com/hlps100239/xlsx-leakbench/releases) | [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) · [繁體中文](README.zh-TW.md)

**Status:** v0.8.0 alpha source; see [Releases](https://github.com/hlps100239/xlsx-leakbench/releases) for published packages. The [hosted CI](https://github.com/hlps100239/xlsx-leakbench/actions/workflows/ci.yml) exercises synthetic fixtures; alpha releases remain experimental.

> **Alpha safety notice:** The published versions are experimental. Keep the original and independently inspect each output before sharing sensitive documents. A successful verification result is not a guarantee of anonymization; if you cannot independently establish that the output is safe to share, do not share it. Later development checks are not evidence for the published package.

**Before sharing a document with AI or another person, inspect what the visible content does not show.** XLSX-LeakBench is a local privacy review and verified-copy toolkit for Excel, Word, PowerPoint and supported text PDFs; the original Excel benchmark remains intact.

**[Downloads](https://github.com/hlps100239/xlsx-leakbench/releases) · [Install guide](docs/INSTALL.md) · [Token and prompt guide](docs/token_vault.md) · [Multiformat evidence and comparison](docs/multiformat_competitors.md) · [Private vulnerability report](https://github.com/hlps100239/xlsx-leakbench/security/advisories/new)**

### Desktop: three steps

| 1. Select document | 2. Review | 3. Protect |
|---|---|---|
| Select an `.xlsx`, `.docx`, `.pptx`, or `.pdf`; local scanning begins. | Review candidate categories/evidence and coverage; optionally add exact private values. | Explicitly choose **Mask ALL detected** (irreversible) or reversible tokens with an encrypted local vault; make a verified copy, never overwrite the original. |

PDF export deliberately rebuilds supported extracted text: visual layout, images, forms, tables and metadata are not preserved; unsupported active/opaque content is refused. Some typical PDF inputs have source coverage gaps even if a text-only copy can be verified. Word/PowerPoint XML is scope-limited: opaque objects and ambiguous structural matches can block protection; optionally remove validated printer presets after consent. See [Office scope](docs/office_formats.md) and [PDF scope](docs/pdf_format.md).

**Local AI prompt mode:** paste text, replace detected values with random opaque tokens, review and manually copy the tokenized text. Save its encrypted vault separately; paste the reply and restore exact known tokens in local plain text only. Recognized credentials are refused by reversible mode. No automatic remote interception, upload, execution or restoration into an Office file. Tokens hide literals, not context/frequency; this is pseudonymization, not anonymity. Unknown, altered or risky-context tokens remain unresolved.

Launch with `python -m leakbench.gui` after [installation](docs/INSTALL.md), or extract a published experimental Windows portable bundle. English and Traditional Chinese. The standard-library Excel/Office core remains dependency-free; PDF parsing and encrypted vaults use optional hash-pinned dependencies. No LLM API calls, telemetry, or automatic sharing. Unidentified PII can survive. Choose a local non-synced output folder and keep vault/known-value files separate from shareable outputs; OS sync and clipboard history are outside app control.

Why this matters: Microsoft documents that [PivotTable and other BI caches can contain non-visible data](https://support.microsoft.com/en-us/excel/items-that-may-have-cached-data-found). The benchmark and post-checks specifically test Excel structures rather than treating visible cells as the whole document.

Spreadsheets keep copies of data in places a sanitizer can miss:
- the shared string table, and hidden sheets, rows and columns;
- comments, stale formula caches and pivot caches;
- defined names and document properties;
- validation prompts, page headers, number formats and table headers.

This repository publishes shared, reproducible test sets to make coverage and limitations measurable:

- **Main set** (`fixtures/`, 36 files): deterministic fixtures built by this project. Each plants invented markers in one place, or is a clean control or a malformed or unsupported file.
- **Held-out set** (`heldout/`, 22 files): workbooks written by an independent library (openpyxl 3.1.5). Every placement was confirmed by reading the file back with openpyxl.
- **Excel set** (`excel/`, 2 files): working PivotTable workbooks written by desktop Microsoft Excel. One keeps an invented marker only in its saved pivot cache; the other is the same workbook without it.
- **Verifier** (`python -m leakbench verify`): reads a workbook without executing or resolving anything and reports which known value survives where. It never prints the values.
- **Evaluator** (`python -m leakbench evaluate`): scores a sanitizer's output folder on residual leakage, missing outputs, clean controls, structural integrity and preservation, each reported separately.
- **Bench** (`python -m leakbench bench`): scores the verifier and a naive "unzip and grep" baseline against a set's ground truth.

The Excel/Office core uses Python 3.11+ standard library only. Full privacy mode adds optional local PDF and encryption dependencies; the tool makes no network requests. Benchmarks use no real data. openpyxl is used only by two optional developer tools in `tools/`.

![XLSX-LeakBench: visible Excel cells may hide residual comments, sheets and caches](docs/assets/social-preview.png)

## Try it in 30 seconds

No account, API key, real spreadsheet or package installation is needed to try the project. Install Python 3.11+ and clone the repository:

```sh
git clone https://github.com/hlps100239/xlsx-leakbench.git
cd xlsx-leakbench
python tools/demo.py
```

The demo uses two included **synthetic** workbooks: a hidden worksheet and a real desktop Excel-authored PivotTable cache. It verifies the known marker, makes a separate sanitized copy, verifies that copy again, checks the input hash, and removes the temporary copy. It deliberately does not use your documents.

```text
Hidden worksheet: LEAK -> SANITIZED -> CLEAN (strict known-value scope)
Excel-authored pivot cache: LEAK -> SANITIZED -> CLEAN (strict known-value scope)
PASS | original fixture bytes unchanged; temporary copies removed.
```

For a packaged installation, download the wheel from [Releases](https://github.com/hlps100239/xlsx-leakbench/releases), compare its SHA-256 with the published checksum file, then run `python -m pip install --no-index --no-deps xlsx_leakbench-0.8.0-py3-none-any.whl` (Python 3.11+).

On macOS/Linux, use `python3` if needed. See [what a clean verdict actually means](#verifier-exit-codes-and-verdicts) before treating any result as safe to share.

## What makes this project useful

- **v0.4.1 hardening:** more complete bounded credential recognition, expanded opaque text recovery with fail-closed gaps, and [optional local English NER review](docs/NER_REVIEW.md) for names and locations (never automatic clearance). See [opaque forensic coverage](OPAQUE_FORENSIC_V05.md) and [changelog](CHANGELOG.md).

- **Inspect first:** the local `guard` command combines schema-aware discovery, optional strict known-value verification and opaque/embedded risk inspection.
- **Choose how to share:** create a conservatively sanitized copy with independent post-checks, or explicitly choose a lossy data-only reconstruction when preserving the original workbook is unsafe.
- **Make coverage visible:** unsupported formats, ambiguous formulas and inaccessible content are reported or refused, never silently treated as safely redacted.
- **Use it locally:** Python standard-library core, no API key, no telemetry and zero LLM tokens; optional isolated Linux OCR and optional desktop Tk interface.
- **Check the evidence:** 60/60 known-value fixture verdicts in the pinned competitor corpus; 38/52 positive cases produced a verified clean full-format copy, and the remaining 14 were explicitly refused. On the paired 102,000-cell workload, the final optimized automatic sanitizer reduced time by 36.0% and sampled peak RSS by 63.8% versus its previous implementation. These are reproducible, scoped measurements, not a claim of universal superiority or exhaustive recognition.

## Quick start

Local privacy commands (historical verification remains supported):

    python -m leakbench.guard workbook.xlsx
    python -m leakbench discover workbook.xlsx
    python -m leakbench sanitize workbook.xlsx --out reviewed.xlsx
    python -m leakbench verify reviewed.xlsx --values private-values.json --strict
    python -m leakbench.opaque workbook.xlsx --auto --ocr
    python -m leakbench.data_only workbook.xlsx data-view.xlsx --values private-values.json
    python -m leakbench.gui               # default quick desktop mode
    python -m leakbench.gui --advanced    # former expert tools
    python -m leakbench quick workbook.xlsx              # preview only
    python -m leakbench quick workbook.xlsx --mask-all   # explicit all detected

No output is created on a blocked or incomplete full-fidelity sanitization. For a deliberately **lossy** alternative when original structures cannot be rewritten safely, `data_only` rebuilds a fresh workbook from structurally visible ordinary cells; it never copies original OOXML parts, formulas/caches, hidden data, objects or metadata. Read [data-only limits](DATA_ONLY.md). Review [privacy coverage](docs/PRIVACY_V04.md) and [opaque inspection limits](OPAQUE_INSPECTION.md) before distributing a workbook. `guard` combines candidate discovery, optional strict known-value verification, and structural/opaque preflight (risk flags are not confirmed leaks). `gui` is an optional desktop front-end for Python with Tk support. OCR is optional, local and requires an isolated Linux sandbox; it does not erase images. The core still has zero runtime dependencies and zero LLM calls.

```sh
python -m leakbench --version
python -m leakbench verify fixtures/L08_hidden_sheet.xlsx --values fixtures/values.json
python -m leakbench bench --fixtures fixtures --out results            # main set
python -m leakbench bench --fixtures heldout --out results/heldout     # held-out set
python -m leakbench bench --fixtures excel --out results/excel         # Excel-written set
python -m leakbench validate fixtures/C01_clean_basic.xlsx             # structural check, not an Excel-open test
python tools/check.py                                                  # everything CI runs (tests + reproducibility)
```

Verifier example output from v0.3 (the original command is still available):

```
XLSX-LeakBench verify 0.3.0
file: L08_hidden_sheet.xlsx  sha256: bf51a26a3269bcfc
verdict: LEAK (exit 1)
findings: 1
  [V-TXT] shared-string in xl/sharedStrings.xml at sheet2!A1  match=text  visibility=hidden-sheet
coverage: 10 XML parts parsed, 0 gap(s), 0 not fully inspected, OCR: no
```

A clean workbook that contains an image says so explicitly (add `--strict` to count that gap as `INCOMPLETE` instead):

```
verdict: CLEAN (exit 0)
note: 1 image part(s) not OCR'd: text drawn inside images was not checked
note: CLEAN means no listed value in the inspected content listed under coverage
```

## Evaluating a sanitizer

1. **Run your sanitizer.** Process every file in a fixture set (`fixtures/` or `heldout/`) and write the outputs to a **separate** folder, each with the same file name as its input. Refusing an input marked `valid_xlsx: false` in the manifest (L22, M01–M09) is fine.
2. **Score the outputs:**

   ```sh
   python -m leakbench evaluate --fixtures heldout --outputs out/mytool --report results/eval/mytool \
       --sanitizer-name mytool --sanitizer-version 1.2.3 --sanitizer-command "mytool clean IN -o OUT"
   ```

   Real output (the reference `known-values` baseline on the held-out set):

   ```
   residual:     4/20 outputs still leak (4 findings), 16 clean within coverage
   delivery:     0 missing for 22 valid inputs, 0 invalid inputs refused
   controls:     2/2 clean, valid and fully preserved
   structure:    22/22 outputs pass the structural check (not Excel-open)
   preservation: 49/49 listed non-sensitive cell texts still present (value presence only)
   unverified:   0 outputs could not be fully inspected
   inputs:       0 missing or not matching the manifest sha256
   failed requirements: no_residual_values
   exit: 1
   ```
3. **Read the report.** It is written as `evaluation.json` (machine-readable) and `EVALUATION.md` (readable), with provenance: versions, manifest and values hashes, an integrity check of every input against the manifest, output hashes, and the sanitizer details exactly as you gave them. The evaluate command never runs the external sanitizer.

**Exit codes for `evaluate`:**

| Exit | Meaning |
|---|---|
| 1 | Some output still contains a planted value. This takes priority over everything else. |
| 2 | No residual, but another requirement failed: an input is missing or does not match the manifest sha256, a valid input has no output, an output is unreadable or fails the structural check, an output has parts the verifier cannot inspect, a clean control did not come back clean with all its content, or a listed non-sensitive text is gone. |
| 0 | Every requirement holds. |
| 3 | Usage error, such as overlapping directories or an invalid manifest or values file. |

**Preservation is value presence only.** It checks that listed non-sensitive cell texts are still present in a cell. It does not compare types, number formats, formulas, layout or charts. It also does not open the file in Excel.

**Reference baselines.** `tools/baselines.py` holds three simple sanitizers written to exercise this workflow: an identity copy, a visible-cells-only scrub and a broader known-value scrub. They are **not third-party tools** and not recommended sanitizers. Their scored results are in `results/eval/` and summarised in [COMPARISON.md](COMPARISON.md).

## Checking a real workbook for your own values

```json
{"values": [{"id": "CUST-17", "value": "the exact string to look for"}]}
```

```sh
python -m leakbench verify report.xlsx --values my-values.json
```

**Keep the values file private.** Reports name only `CUST-17`.

The values file has these limits:
- **Size and count:** at most 1 MiB and 1000 entries, with each value at most 256 characters and at least 3.
- **IDs:** at most 64 characters, drawn from `A-Z a-z 0-9 . _ -`.
- **IDs must not reveal values:** an ID that contains, or is part of, any listed value is rejected, because IDs are printed.
- **Errors:** they name the entry number only, never the value or the ID.

## Verifier exit codes and verdicts

| Exit | Verdict | Meaning |
|---|---|---|
| 0 | `CLEAN` | No listed value was found **in the inspected content**. Image coverage and ambiguous untyped date serials do not downgrade the nonstrict verdict, but are explicitly reported as gaps and notes; strict mode refuses them. |
| 1 | `LEAK` | At least one listed value was found, with its location. |
| 2 | `INCOMPLETE` | Nothing found, but some part could not be fully inspected (size or ratio limit, DTD, unknown binary, Power Query), or the scan-work budget stopped the scan. With `--strict`, images also count. |
| 2 | `UNSUPPORTED` | XLSB, or an OLE container (legacy XLS or encrypted XLSX). |
| 2 | `MALFORMED` | Not a readable ZIP/OPC package, or an ambiguous one (duplicate member names, or names that differ only in ASCII case). |
| 2 | n/a | Internal error. No verdict is produced, no traceback is printed, and the result is never reported as clean. |
| 3 | n/a | Usage error: bad arguments, unreadable input, or an invalid values file. |

`LEAK` always wins. After `max_findings` findings (default 1000, `--max-findings`) the scan stops: the verdict is still `LEAK`, `findings_truncated` is `true`, and `coverage.limits_hit` names the limit. `coverage.complete` is `true` only when nothing was left uninspected.

## Fixture sets

**Main set** (`fixtures/manifest.json`):

| Group | Count | What it contains |
|---|---|---|
| Clean controls | C01–C04 | A plain workbook, near-miss decoys, every structure without markers, and an image gap |
| Single-place leaks | L01–L21 | Shared and inline strings; numbers with a dropped leading zero; date serials; split rich text; XML-escaped text; full-width digits; hidden and veryHidden sheets; hidden rows and columns; comments; formula text and stale caches; pivot shared items, records and `maxValue`; orphan shared strings; defined names; document properties; sheet names; UTF-16 inside an embedded binary |
| Adversarial and malformed | L22, M01–M10 | DTD entity tricks, not a ZIP, a truncated ZIP, a missing workbook, a ZIP bomb, OLE, XLSB, duplicate member names, a traversal name, an unknown binary |

**Held-out set** (`heldout/manifest.json`, written by openpyxl):
- **H01–H20:** visible, hidden and veryHidden placements, a number, a date, a comment, formula text, a defined name, keywords, a sheet title, split rich text, decomposed Unicode, a data-validation prompt, a page header, a number-format literal, a table header, spaced digits and lower case.
- **HC01–HC02:** clean controls.
- **Differences from the main set:** it uses different invented markers. Expected findings were recorded before the verifier first ran. That first run is kept in `results/heldout-first-run/`, and [COMPARISON.md](COMPARISON.md) explains what it found.

Every planted value is an invented marker. None follows a real identifier format, and the dates are in the 2080s and 2090s.

## Results from this machine

Windows 11, Python 3.11.9:

| Run | Result |
|---|---|
| Main set, verifier | 36/36 verdicts, 23/23 locations, 0 unexpected |
| Main set, naive grep | 21/36 safe outcomes; 14 false CLEAN; 1 false LEAK on a decoy |
| Held-out set, verifier | 22/22 verdicts, 21/21 locations, 0 unexpected (first run before correcting expectations: 11/21 locations) |
| Excel set, verifier | 2/2 verdicts, 1/1 locations, 0 unexpected (first run, with one wrong expectation: 0/1; kept in `results/excel-first-run/`) |
| Structural checks | All 50 valid files (26 main + 22 held-out + 2 Excel) pass both structural checkers |
| Desktop Excel open | Excel 16.0 build 20625, read-only, macros disabled: 48/48 files offered opened, 0 repaired, 0 errors (24 main, 22 held-out, 2 Excel set). L21 and M10 were not offered. A deliberately broken calibration file failed to open, as it should. See [results/excel/EXCEL-RUN.md](results/excel/EXCEL-RUN.md). |
| Excel pivot refresh | E01: the marker left the pivot items after refresh, and copies saved after refresh no longer contain it; the total stayed 107 |
| Independent reader | openpyxl 3.1.5 opened all 26 valid main fixtures (earlier session) and wrote and re-read all 22 held-out files |

See [COMPARISON.md](COMPARISON.md) for:
- the reference baselines;
- two third-party sanitizer trials the owner ran in isolation;
- an independent crosscheck of the verifier;
- PySanitize's manual verifier run by the owner on the main and held-out bytes. It agreed on 34 of 47 file decisions; every difference comes from different matching rules, not a defect.

It keeps measured runs and documented claims strictly apart.

## Reproducibility

- **Main set:** written with `ZIP_STORED`, fixed timestamps and a fixed member order. `generate` is byte-for-byte deterministic. The one exception is M05, which is deflated, so its bytes depend on the zlib build.
- **Held-out set:** openpyxl stamps save times, so `tools/_repack.py` rewrites exactly those two fields. A rebuild matches every member's content digest (`python tools/make_heldout.py --check heldout`). File bytes also match on the same zlib build.
- **Bench and evaluation reports:** they contain no timestamps, so a rerun on the same platform reproduces them exactly.
- **What `python tools/check.py` runs:** the test suite, a regeneration comparison, both benches, the held-out rebuild (if openpyxl is installed) and a scan proving no committed document contains a planted value.

## Limitations

- **Known-value verifier scope.** The verify command answers "does *this* value survive?". The separate discover command recognizes documented deterministic and contextual candidates, not arbitrary personal data.
- **No general accuracy claim.** Both fixture sets are small and synthetic, and were written by people who knew what they were testing.
- **Excel-open evidence is narrow.** One Excel build on one Windows machine opened 48 files read-only, with macros disabled and without saving. That shows Excel opened them without a repaired-caption indicator (alerts were disabled), not that every Excel version would, or that Excel keeps every part on save. A separate narrow four-file headless LibreOfficeDev import/export trial is documented in [LOCAL_VALIDATION.md](LOCAL_VALIDATION.md); it is not a stable-release or broad compatibility test.
- **Document Inspector was not a test of values.** Through COM, this Excel build exposed 5 inspector modules and no PivotTable/cache module, and all 5 found nothing in both pivot workbooks. The PivotTable check that Microsoft documents was not reachable that way and was not automated through the UI.
- **Not supported:** XLSB, legacy XLS, encrypted workbooks and ODS. In `.xlsm` files the VBA project is binary.
- **Not fully inspected** (the verdict becomes `INCOMPLETE` unless a value is found):
  - embedded binaries, VBA, the data model, printer settings and nested packages, which are byte-scanned for UTF-8 and UTF-16 only;
  - image extensions with the wrong signature;
  - Power Query mashups;
  - XML refused for containing a DTD.
- **Images are byte-scanned, not OCR'd.** They are reported as an explicit gap and do not downgrade `CLEAN` by default; use `--strict` to fail closed on gaps.
- **Not detected:**
  - values split across cells or rebuilt by formulas;
  - hashed, truncated or reformatted values beyond the forms in SPEC.md;
  - dates in field orders other than ISO.
- **Generic locations:** chart caches, slicer caches, threaded comments, run font names and pivot group items are caught by the generic XML scan (kind `xml`). It checks every text, tail, comment, processing instruction and attribute, except attributes that only hold indexes, counts or ids (SPEC §5).
- **Scan limits:** a scan stops at `max_findings` (verdict still `LEAK`) or at the `max_scan_work` budget (`INCOMPLETE` unless something was already found). Both are reported under `coverage.limits_hit`.
- **Evaluator limits:** preservation checks presence only. The evaluator does not run sanitizers, and does not check that outputs open in Excel.

See [THREAT_MODEL.md](THREAT_MODEL.md) for what the tool defends against and what it does not.

## Privacy

Candidate strings are retained in memory for local matching and are not written into the application's public reports or a persistent candidate database. Sanitization uses private temporary copies, which can contain residual data before verification; their cleanup is best-effort and the tool is not a secure-erase utility. Before output, every untrusted string in a report goes through a final guard: if it contains any form of a listed value that the verifier would match, the XML-escaped form or the integer inside longer text, the **whole field** becomes `[REDACTED:<id>]`. That covers, for example, a file name in full-width letters or decomposed Unicode. Fixed schema tokens (`verdict`, `kind`, `match`, `notes` and similar) are never rewritten. So a value that happens to equal a token such as `CLEAN` stays visible there, which reveals nothing the schema does not already contain. The tests assert that no report, bench result, evaluation or committed document contains a planted value.

## Layout

```
leakbench/verify.py     verifier, values validation, redaction guard
leakbench/evaluate.py   sanitizer evaluation (manifest validation, scoring, reports)
leakbench/bench.py      verifier/baseline scoring against a manifest, MATRIX.md
leakbench/xlsxpkg.py    OPC/SpreadsheetML writer for fixtures + bounded structural validator
leakbench/fixtures.py   main fixture catalog with ground truth
leakbench/__main__.py   CLI
fixtures/  heldout/     the main and held-out fixture sets (manifest.json, values.json)
excel/                  two workbooks written by desktop Excel, with manifest and values
results/                bench and evaluation output from actual runs
tools/                  check.py (local CI), make_heldout.py, baselines.py (optional, openpyxl),
                        excel_probe.ps1 + make_excel_set.py (Windows + desktop Excel only)
tests/                  unittest suite; spec_check.py = independent structural checker
external-evidence/      owner-provided reports from isolated third-party trials (kept as received)
```

Independent release preflight: [LOCAL_VALIDATION.md](LOCAL_VALIDATION.md). Contributing: [CONTRIBUTING.md](CONTRIBUTING.md). Changes: [CHANGELOG.md](CHANGELOG.md). Release steps: [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md). Specification: [SPEC.md](SPEC.md).

## Project and contribution records

- [Acknowledgements and third-party software](docs/ACKNOWLEDGEMENTS.md)

- [Contribution guide](CONTRIBUTING.md) and [code of conduct](CODE_OF_CONDUCT.md)
- [Security policy](SECURITY.md) and [threat model](THREAT_MODEL.md)
- [Development provenance](docs/PROVENANCE.md) and [development logs](docs/log/)
- [Competing tools: pinned source and reproducible independent known-value benchmarks](external-evidence/competitor-audit-2026-12-23/README.md)
- [Independent automatic-detector comparisons](external-evidence/automatic-detector-audit-2026-12-23/README.md)
- [v0.4 integrated validation](docs/V04_VALIDATION.md) and [independent QA evidence](external-evidence/independent-qa-2026-12-23/README.md)
- [Paired performance optimization](docs/OPTIMIZATION_V04.md) and [independent regression equivalence](external-evidence/optimization-qa-2026-12-23/README.md)
- [Data-only fallback](DATA_ONLY.md), [initial independent findings](external-evidence/data-only-qa-initial-2026-12-23/README.md) and [corrected rerun](external-evidence/data-only-qa-final-2026-12-23/README.md)
- [Roadmap](docs/ROADMAP.md), [earlier local validation](LOCAL_VALIDATION.md) and [citation](CITATION.cff)

### Privacy evidence triage

`python -m leakbench risk workbook.xlsx --json` produces grouped ordinal evidence scores and separate impact/coverage blockers, with optional known values, OCR and local English NER. It never grants automatic release or modifies data. See [risk grading](docs/RISK_GRADING.md).

Independent synthetic risk-grading evidence: [audit and reproducible probes](external-evidence/risk-grading-audit-2026-12-24/README.md).

### Three-step privacy workflow

1. Select an `.xlsx` workbook. Risk analysis starts locally immediately.
2. Review 0–100 ordinal evidence scores, categories, potential impact and partial numeric cell samples. An unknown/opaque condition is never rated as low risk.
3. Click **Mask ALL detected (including weak)** once. The click explicitly authorizes masking all detected candidates, including ambiguous suggestions and legitimate values that match a rule. Independent post-checks must pass before a new neutral-named `protected-….xlsx` is installed beside the original. No original edit, overwrite, transmission or automatic release. Unknown PII may remain.

If full-format protection is refused, **Export visible data only (lossy)** is a separate explicit action; it discards formulas, layout, hidden content and objects. No silent fallback. For fine-grained known values/column policy use the existing advanced tools; quick mode intentionally masks all candidates instead of claiming that unchecked or retained matches are safe. `quick FILE --mask-all` performs the same explicit flow in one CLI command; `quick FILE` alone is read-only. Optional `--values` accepts private known values JSON. `--output-dir` chooses an existing output folder. The desktop permits locally entering exact known targets without writing a values list, shows layers, supports optional output-folder selection and explicit lossy consent. To exercise the actual GUI buttons using synthetic data, run `python tools/quick_gui_smoke.py` on a machine with Tk.
