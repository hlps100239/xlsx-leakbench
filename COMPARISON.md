# Comparison

This file has three parts, and they must not be mixed:

- **Part A: runs on the development machine.** Numbers produced by executing this repository's code. The only third-party software involved is openpyxl, which writes the held-out set and two reference baselines, and desktop Microsoft Excel, which wrote the Excel set and opened files read-only (A4).
- **Part B: documented capabilities.** What other projects *say* they do. Pinned versions, commands and a fair test plan are in [COMPETITORS.md](COMPETITORS.md). A "claimed" entry is not a measured result.
- **Part C: third-party trials the owner ran in isolated environments.** None of it ran on the development machine.
  - Two public sanitizers (C2, C3) on a separate, independently generated set of 8 synthetic inputs. That set is neither the main 36-fixture suite nor this repository's `heldout/` set.
  - An independent crosscheck of the LeakBench verifier on those files (C5).
  - PySanitize's manual verifier on this repository's own v0.2 fixture bytes, main and held-out (C6). This compares two verifiers given the same known values; nothing was sanitized.

No part supports a claim of general accuracy. Every fixture set is small, synthetic and written by people who knew what they were testing.

## Part A: runs on the development machine

Windows 11, Python 3.11.9, openpyxl 3.1.5 (user site-packages; not a project dependency).

### A1. Verifier versus naive grep, main set (36 fixtures)

Source: `python -m leakbench bench`, full table in [results/MATRIX.md](results/MATRIX.md).
Naive grep means: unzip every member and search for the raw UTF-8 bytes of each value. It is a baseline, not a model of any named tool.

| | LeakBench verifier | Naive grep |
|---|---|---|
| Correct or safe verdicts (36) | 36 | 21 |
| Expected leak locations reported (23) | 23 | n/a |
| Unexpected findings | 0 | n/a |
| Leaky or uninspectable files reported CLEAN | 0 | 14 |
| Clean controls reported LEAK | 0 | 1 (`C02`) |

Where grep differs:
- Numbers stored without their leading zero (L03), dates stored as serials (L04, L16), values split across rich-text runs (L05).
- XML escapes (L06), full-width digits (L07), UTF-16 in a binary (L21) and DTD entities (M04).
- Packages that are malformed, unsupported or not fully inspectable (M03, M05, M07–M10).
- The decoy C02, where grep reports a leak.

### A2. Held-out set written by openpyxl (22 workbooks)

Source: `results/heldout/`. openpyxl chose every byte of these files; leakbench's builder was not used. Each case was read back with openpyxl before it was written, and expected findings were recorded before the verifier first ran.

| | First run (recorded as-is) | After correcting the expectations |
|---|---|---|
| Verdicts correct | 22/22 | 22/22 |
| Exact locations | 11/21 | 21/21 |
| Unexpected findings | 10 | 0 |
| Naive grep false CLEAN | 6 | 6 |

All 10 first-run mismatches were errors in the expectations, not in the verifier. The expectations assumed openpyxl writes text to the shared string table. The raw XML shows openpyxl 3.1.5 writes inline strings, which is where the verifier reported them. The first run is kept in `results/heldout-first-run/`. The verifier was not changed in response.

The run also found a strictness error in the independent structural checker: it rejected openpyxl's empty `<v/>` after a formula. The schema allows that, so the checker was relaxed for that one case.

New locations covered here and not in the main set:
- Data-validation prompts, page headers, number-format literals and table column names (H15–H18).
- Digits separated by spaces (H19), lower case (H20) and decomposed Unicode (H14).

### A3. Reference baselines scored by `python -m leakbench evaluate`

Source: `results/eval/`. The baselines live in `tools/baselines.py`: an identity copy, plus two openpyxl scrubs with the same simple matching that differ only in scope. They are **reference baselines written for this project, not third-party tools and not recommended sanitizers.** Invalid inputs (10 in the main set) are not offered to them.

| Set / baseline | Outputs still leaking | Clean controls OK | Preservation | Structure | Unverified |
|---|---|---|---|---|---|
| main / identity | 21/21 (22 findings) | 4/4 | 69/69 | 26/26 | 1 |
| main / visible-cells | 11/21 (12) | 3/4 | 68/69 | 26/26 | 0 |
| main / known-values | 3/21 (4) | 3/4 | 68/69 | 26/26 | 0 |
| held-out / identity | 20/20 (21) | 2/2 | 49/49 | 22/22 | 0 |
| held-out / visible-cells | 14/20 (14) | 2/2 | 49/49 | 22/22 | 0 |
| held-out / known-values | 4/20 (4) | 2/2 | 49/49 | 22/22 | 0 |

What these show:
- **The scorer works on real outputs.** The identity copy leaks everything and preserves everything; the scrubs fall in between.
- **Residuals the broader scrub leaves behind:**
  - Full-width digits (L07), decomposed Unicode (H14) and spaced digits (H19), which its simple matching misses.
  - Pivot caches (L15, L16), which openpyxl carries over untouched.
  - A table column name (H18), which openpyxl does not regenerate from the scrubbed header cell.
  - A stale custom number format (H17), which stays in `styles.xml` after the cell's format changed.
- **What openpyxl's own save removes:** cached formula results (L14), unreferenced shared strings (L17) and embedded binaries (L21, M10).
- **Over-redaction (C02):** both scrubs cut the marker out of a longer 13-digit decoy, so the decoy is no longer preserved. Preservation catches this, and residual counts would not.

### A4. Desktop Microsoft Excel (v0.3)

Source: `results/excel/` (`EXCEL-RUN.md`, `excel-run.json`, bench results) and `results/excel-first-run/`. Excel 16.0 build 20625 on this machine, driven by `tools/excel_probe.ps1` in a separate, invisible instance with macros force-disabled, read-only, never saving the originals.

| | Result |
|---|---|
| Normal open, read-only | 48/48 offered files opened: 24 valid main, 22 held-out and 2 Excel-written. 0 showed `[Repaired]`, 0 errors. L21 and M10 were not offered. |
| Calibration (out-of-range shared-string index) | refused to open (`0x800A03EC`) |
| Excel set, verifier | E01 LEAK at `pivotCacheRecords1.xml` `record1/field2`; EC01 CLEAN; 2/2 verdicts, 1/1 locations |
| Excel set, naive grep | 2/2 (the marker is plain ASCII in the cache) |
| E01 pivot refresh | the marker was among the pivot items before refresh and not after; the total stayed 107; copies saved after refresh contain no marker bytes (they are INCOMPLETE only because Excel added printer settings) |
| Document Inspector (Inspect only) | 5 modules exposed through COM, none for PivotTables or caches; all 5 found nothing in E01 and EC01. So it gave **no warning about the stale cache** through this route. That is a statement about this route, not about the PivotTable inspector Microsoft documents. |
| Local identity strings | none of the Office user name, Windows user name or computer name occurs in any part of the 48 files |

**What the first run found.** The expectation said the marker would be a pivot cache shared item. In fact Excel stored the text of a field that is not in the PivotTable layout inline in the cache records. The verifier reported it there. The expectation was corrected; the verifier was not changed. Excel's workbook also uses `mc:Ignorable` extension elements, which the independent checker wrongly rejected until it learned ECMA-376 Part 3.

**Limits of Part A:** The verifier, the main fixtures and the held-out expectations were written by the same project. The Excel evidence is one build on one machine, reading only, and covers opening, not saving. The separate four-file LibreOfficeDev alpha round-trip is in LOCAL_VALIDATION.md, not included in Part A. Images are never OCR'd (C04 is CLEAN with an explicit gap note).

## Part B: documented capabilities (not run)

See [COMPETITORS.md](COMPETITORS.md) for, per project:
- the pinned commit or version and the documented command;
- a location-by-location scope table;
- the fair test plan.

In short:
- **PII redactors:** PhilterDesktop and PySanitize. Both detect by PII type, so they need a custom rule before they will look at invented markers.
- **Column or config-driven anonymizers:** excel-anonymizer and data-deidentification.
- **Structural cleaner:** Latenspect.
- **Detectors that do not change files:** xlsx-audit, xlsx-metadata-audit and mySociety's excel_analyzer.
- **Microsoft Document Inspector:** documented to report PivotCache, SlicerCache and cube-formula caches without removing them ([support article](https://support.microsoft.com/en-us/office/items-that-may-have-cached-data-found-27cd3af4-efd7-4bb4-bee8-46315a2f83cc)).

## Part C: independent third-party trials run in isolation by the owner

Evidence: [external-evidence/](external-evidence/), provided by the owner and kept unchanged.
- **Nothing from these projects ran on the development machine**, and neither did the owner's generator or harness.
- The exact input and output workbooks, CLI reports and logs are in the owner's private archive, not in this repository.

### C1. The input set: a separate, independently generated held-out set

- **What it contains:** 8 synthetic workbooks written by openpyxl 3.1.5 with the owner's generator (`external-evidence/generate_inputs.py`).
  - 7 workbooks each carry one ASCII marker in one location: a visible cell, a hidden sheet, a hidden row, a comment, document metadata, formula text, or a defined name.
  - 1 is a clean control.
  - Every workbook also holds two benign cells that should survive.
- **This is a third set.** It is not the main 36-fixture suite, and not this repository's 22-workbook `heldout/` set. It was generated by the owner, not by this project's fixture code. Its numbers are never merged with Part A.
- **Ground truth:** an exact UTF-8 search for each marker over every decompressed ZIP member.
  - It is simpler than the LeakBench verifier and is sound only for these plain ASCII markers.
  - It is not a full safety guarantee.

### C2. Latenspect 0.14.0

| | |
|---|---|
| Package | `latenspect==0.14.0` from the official PyPI wheels (`latenspect-0.14.0-py3-none-any.whl`, sha256 `3442f4cdeccef027c28ebbdf9c369a01770145d0f49e5571edab66c3e7fdf3ac`). All 19 wheels installed are pinned by sha256 in `latenspect-0.14.0-results.json`. |
| Environment | A separate cloud sandbox, run on 2026-12-22: Linux, Python 3.12.16, isolated filesystem, cleared environment, read-only input and runtime mounts, separate output directory |
| Command | `latenspect clean INPUT.xlsx -o OUTPUT.xlsx --strip-metadata --remove-comments --no-config --format json` |
| Fixes applied (per the tool's report) | `ooxml.strip_properties` and `ooxml.remove_comments`, on every file |

| Input | Marker after cleaning |
|---|---|
| comment | removed |
| metadata | removed |
| visible | retained |
| hidden_sheet | retained |
| hidden_row | retained |
| formula | retained |
| defined_name | retained |
| control | none before or after |

- **Outputs:** 8/8 opened in openpyxl, and 8/8 kept both benign cells.
- **The tool's own reports:** for 8/8 files, Latenspect said the original was unchanged and verification was complete. These statements come from the tool. Input and output sha256 for each file are recorded in the results file.
- **Scope:** this run selected only metadata stripping and comment removal, and removed exactly those two markers (2/7). The other five markers sit in locations those options do not target. This is the expected behaviour of a narrowly scoped structural cleaner. **It is not a bug claim, and not a PII-detection score or a head-to-head ranking.**
- **Limitations:**
  - One configuration, on 8 files.
  - Plain ASCII markers only, so numeric, date and Unicode normalization and coverage gaps are not exercised.
  - Ground truth is the exact byte search in C1. The LeakBench verifier agreed with it on these files (C4).
  - The outputs were not opened in Excel.
  - The trial ran on Linux and Python 3.12, while Part A ran on Windows and Python 3.11.

### C3. data-deidentification `a2b4b82`

| | |
|---|---|
| Source | Commit `a2b4b82af36a7b04f50ad2ab486e23fe8d7e4f13`. npm lockfile dependencies were installed with install scripts disabled. |
| Environment | A disposable, isolated environment, with read-only `/inputs` and an empty, writable `/outputs` |
| How it was run | The repository's real `parseXlsx`/`generateXlsx`, called by the owner's harness (`data-deidentification-trial.ts`). The harness marked every exact marker occurrence in the text the parser exposes, imitating a user's manual selection. |
| Input set | The same 8 workbooks as C2 |

- **Outputs:** 8/8 opened in openpyxl, and 8/8 kept both benign cells.
- **Removed (3/7):** visible cell, hidden row, hidden sheet.
- **Remained (4/7):** comment, document metadata, formula text, defined name. None of these reached the text the parser exposes for editing.
- **The control** stayed clean.
- **Scope:** this tests the parse, edit and regenerate path with explicit edits. It does not test automatic PII detection or overall product quality, and the remaining markers are scope observations, not bug claims.

### C4. Reading the two trials together

**Not a ranking:** the two trials used different configurations and test different things, so they do not rank the tools.

**Factual observation:**
- Under these configurations, each tool removed only the locations its configuration covers: comments and metadata for Latenspect; visible, hidden-row and hidden-sheet cells for data-deidentification.
- Neither removed the formula text or the defined name.

LeakBench itself does not sanitize anything.

### C5. Independent crosscheck of the LeakBench 0.1.0 verifier

Source: `external-evidence/independent-crosscheck.md`, `leakbench-independent-crosscheck.json`.
- **Files checked:** all 24 workbooks from these trials, the 8 originals plus 16 tool outputs.
- **Result:** the verifier agreed with the exact-byte ground truth on 24/24 (16 LEAK, 8 CLEAN), with no coverage gaps or uninspected parts.
- **What it does not exercise:** the markers are plain ASCII, so this set does not test numeric or date normalization or coverage gaps.

The same review reported five input-handling defects in the 0.1.0 verifier API:
- a backslash in an ID;
- an impossible date;
- an unpaired surrogate;
- a 5000-digit value;
- an ID equal to its value.

All five are fixed in 0.2.0, with regression tests through both the API and the CLI (`tests/test_phase2.py`, `TestInputRobustness`).

### C6. PySanitize manual verifier, on the main and held-out fixture bytes

Evidence: `external-evidence/pysanitize-manual/` (the owner's write-up, the two result JSON files and the two harness scripts, kept unchanged and not run here).

| | |
|---|---|
| Source | [LyoAI/PySanitize](https://github.com/LyoAI/PySanitize) at commit `3c7d91be0475d4364b7d148a002e475cad6d5239`. The sha256 of the two source files used is recorded in `pysanitize-manual-results.json`. |
| What ran | The documented manual audit function `verify_redaction_xlsx()`, extracted unchanged with its two constants, plus the project's unchanged `ValueMatcher`. **Not** the cleaner, the full package, its LLM path or its UI. |
| Environment | A separate, isolated cloud environment: Python 3.12.16, read-only inputs, cleared environment, output-only writes. The write-up states that network isolation was not asserted. |
| Inputs | LeakBench 0.2.0 fixture bytes, main set and `heldout/`, with their sha256 checked. Both tools got the same known-value lists. |
| Counted | 47 fixtures that are structurally valid and expect a plain LEAK or CLEAN verdict. 11 malformed, unsupported or incomplete cases (L22, M01–M10) are excluded; they are not PySanitize failures. |

| | Expected leaks found (41) | Clean controls negative (6) | Binary agreement (47) |
|---|---|---|---|
| LeakBench 0.2.0 | 41 | 6 | 47 |
| PySanitize manual verifier | 29 | 5 | 34 |

**Read this table with its bias in mind.** These fixtures were written to test LeakBench's own contract, so 47/47 is expected by construction and says nothing about files nobody designed for it. PySanitize returns one part per value, so this compares file decisions, not location coverage.

The 13 disagreements all come from different matching rules, not from defects in either tool. PySanitize's audit is a whitespace-free literal search; LeakBench adds normalization and number, date and binary handling.
- **A different stored form of the value (11):**
  - the number without its leading zero (L03, H02);
  - a date stored as a serial (L04, H03);
  - a value split across rich-text runs (L05, H13);
  - full-width digits (L07);
  - decomposed Unicode (H14);
  - digits separated by spaces (H19);
  - lower case (H20);
  - a numeric pivot cache record (L16).
- **UTF-16 inside an embedded binary (L21, 1).**
- **The C02 decoy (1):** PySanitize reports the marker inside a longer 13-digit number. Under substring rules that is the intended result, not a false alarm in its own terms; LeakBench treats a longer digit run as a different number.

PySanitize's verifier **does** find a plain-text value in a pivot cache shared item (L15). That corrects any blanket reading that it cannot inspect a pivot cache at all (COMPETITORS.md quotes its README: "pivot caches are not checked"). It misses only the numeric record in L16, for the literal-matching reason above.

**The narrower, independent cross-check.** On the 24 files of C1 and C5 (8 originals and 16 tool outputs), with exact ASCII marker presence in the ZIP parts as the oracle, PySanitize agrees on 24/24, and so does LeakBench. Neither has an advantage there.

**Re-run here with 0.3.0.** `python -m leakbench bench` on the same main and held-out bytes gives the same verdicts and locations as 0.2.0 (Part A), so the LeakBench row above still holds for 0.3.0. PySanitize was not run on the development machine.

**Limits:**
- One function of one project at one commit, run once.
- Neither a population estimate nor evidence of general superiority: the 47 cases were chosen to stress LeakBench's contract.
- Timing in the result files is descriptive only.
- Because this compares verifiers, it cannot be read together with the sanitizer trials C2 and C3.

## Not done yet

- Running the Part B sanitizers on the main and held-out sets (owner, isolated environment; plan in COMPETITORS.md). Only PySanitize's manual *verifier* has been run on those sets so far (C6), not its cleaner.
- Scoring the Part C outputs with `python -m leakbench evaluate`. This needs the 8 original inputs and 16 outputs from the owner's private archive, plus a manifest for that set.
- Opening fixtures in LibreOffice, and in other Excel builds.
