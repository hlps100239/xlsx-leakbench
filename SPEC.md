# XLSX-LeakBench specification (v0.4.0)

This document defines what the known-value verifier promises, what the fixtures contain, and how they are scored. New automatic discovery and conservative copy sanitization are specified in [PRIVACY_V04.md](docs/PRIVACY_V04.md). If the code and this document disagree, that is a bug.

## 1. Question answered

> Given a workbook and a private list of known values, does any listed value survive anywhere in the package, and where?

- **The input file is untrusted.** It may be malformed, hostile or huge.
- **The values file is trusted and secret.** Values are never written to any output.

## 2. Verdicts

Decided in this order:

1. **`LEAK`** (exit 1): at least one finding. This beats every other condition. Bytes found in a part that was refused for safety still count (fixture `L22`), and so do findings made before a scan limit stopped the scan.
2. **`MALFORMED` / `UNSUPPORTED` / `INCOMPLETE`** (exit 2): a fatal condition stopped inspection. See the table below.
3. **`INCOMPLETE`** (exit 2): no finding, but at least one of these holds:
   - a part is listed under `coverage.not_inspected`;
   - a structural problem was recorded;
   - a scan limit stopped the scan (`coverage.limits_hit`, section 6);
   - strict mode is on and there is a coverage gap.
4. **`CLEAN`** (exit 0): no finding, and every part was parsed as XML or recognised as an image.
   - **Images** (section 5) and ambiguous untyped numeric values coinciding with a supplied known date serial are explicitly flagged coverage gaps; nonstrict verification retains the historical convention of not calling a bare number a date.
   - **How each gap is reported:** it appears in coverage.coverage_gaps and notes. For images, OCR is not performed; for date serial ambiguity, the note explains that a bare number may be a date or an ordinary code.
   - **Every other binary part** makes the verdict `INCOMPLETE`.
   - **Strict mode** (`verify(..., strict=True)`, CLI `--strict`, `evaluate --strict`) also makes coverage gaps a reason for `INCOMPLETE`.

`coverage.complete` is `true` exactly when the verdict could be `CLEAN`: no fatal condition, nothing under `not_inspected`, no problem, no limit hit and, in strict mode, no gap. A `LEAK` report can be complete or not; `complete: false` then means other values may also be present.

Exit 3 is a usage error: bad arguments, an unreadable input or values file, or invalid values. No report is produced.

An unexpected internal error exits 2 with `error: internal error (<ExceptionClass>); no verdict was produced`. No traceback is printed (it could quote input), and the result is never reported as clean.

| Fatal condition | Verdict |
|---|---|
| File larger than `max_file_bytes` | INCOMPLETE |
| OLE compound file signature (legacy XLS, encrypted OOXML) | UNSUPPORTED |
| Not a readable ZIP | MALFORMED |
| More than `max_members` members | INCOMPLETE |
| Duplicate member names | MALFORMED |
| Member names that differ only in ASCII case (equivalent part names in OPC, ECMA-376 Part 2) | MALFORMED |
| Member name starting with `/`, or containing `\`, `:` or a `..` segment | MALFORMED |
| No `[Content_Types].xml` | MALFORMED |
| `officeDocument` target ends in `.bin`, or its content type says binary (XLSB) | UNSUPPORTED |
| Workbook part missing | MALFORMED |

## 3. Findings

Each finding is an object with these fields:

- `value_id`
- `kind`
- `part`
- `where`
- `match`
- Optional: `sheet` (1-based workbook order), `visibility`, `index`

| kind | part | where |
|---|---|---|
| `cell` | worksheet | cell ref, e.g. `B3` (the `<v>` of any cell that is not a shared-string reference and has no formula) |
| `inline-string` | worksheet | cell ref (the `<t>` text of `<is>`, phonetic runs excluded) |
| `inline-string-phonetic` | worksheet | cell ref, for `<rPh>` text inside `<is>` |
| `formula-text` | worksheet | cell ref (the `<f>` text) |
| `formula-cache` | worksheet | cell ref (the `<v>` of a formula cell) |
| `shared-string` | sharedStrings | every referencing cell as `sheetN!REF` joined by `,`, or `unreferenced`; `index` = `<si>` index; rich-text runs are concatenated, phonetic runs excluded |
| `shared-string-phonetic` | sharedStrings | as above, for `<rPh>` text |
| `comment` | comments part | comment ref; `sheet` when the owning sheet is known |
| `sheet-name` | workbook | `sheetN` |
| `defined-name` | workbook | `nameN` (formula/constant), or `nameN@ATTR` for the free-text attributes `name`, `comment`, `description`, `help`, `statusBar`, `customMenu`, `shortcutKey` |
| `document-property` | `docProps/*` | element local name for text, e.g. `title`, or `element@attr`, e.g. `property@name` for a custom property's name |
| `pivot-cache-field-name` | pivotCacheDefinition | `fieldN`, or `fieldN@caption` |
| `pivot-cache-shared-item` | pivotCacheDefinition | `fieldN/itemM`, or `fieldN/itemM@c` for an item caption |
| `pivot-cache-field-stats` | pivotCacheDefinition | `fieldN/minValue`, `maxValue`, `minDate`, `maxDate` |
| `pivot-cache-record` | pivotCacheRecords | `recordN/fieldM` (inline `<s>`/`<n>`/`<d>`… values; `<x>` index entries are skipped because the shared item they point to is reported from the definition) |
| `worksheet-other` | worksheet | element or `element@attr` outside `sheetData` |
| `xml` | any other parsed XML part, and whatever a specific walker does not claim in its own part | element, `element@attr` or `element+tail` |
| `xml-comment` | any parsed XML part | `commentN` (XML comments, which ElementTree drops) |
| `xml-processing-instruction` | any parsed XML part | `piN` (`target data`) |
| `part-name` | member name | empty |
| `binary-bytes` | non-XML part | `utf-8`, `utf-16-le` or `utf-16-be` (first encoding that matches) |
| `unparsed-xml-bytes` | XML part refused by the safe parser | `utf-8`, `utf-16-le` or `utf-16-be` |

`visibility`, set for worksheet cells and shared strings, takes one of these values:

- `visible`
- `hidden-sheet`
- `very-hidden-sheet`
- `hidden-row`
- `hidden-column`
- `unreferenced`

A shared string reports `visible` if any referencing cell is visible.

## 4. Matching

Values are classified when loaded:

- **Digit value:** after NFKC, only digits and the separators `space - . / ( )`, with at least 8 digits.
- **ISO date:** `YYYY-MM-DD`. These are digit values as well.
- **Text value:** everything else.

| match | Applies to | Rule |
|---|---|---|
| `text` | text values | case-insensitive (casefold) substring |
| `text-normalized` | text values | substring after NFKC + casefold (full-width letters, compatibility forms) |
| `digits` | digit values | the same digit sequence, after NFKC, with an optional separator between digits, and **not adjacent to another digit** (a longer number is a different number) |
| `number` / `number-leading-zero-dropped` | digit values | the text parses as a finite decimal whose value is an integer equal to the digits (for a value `012345678901`: `12345678901` and `1.2345678901E10`) |
| `date-serial` | ISO dates | the integer part of the text is the date's serial in the workbook's date system, **only** in a cell whose style resolves to a date number format (built-in IDs 14–22, 27–36, 45–47, 50–58, or a custom code containing d/m/y outside quotes, brackets and backslash escapes) |
| `raw-bytes` | all values | the UTF-8, UTF-16LE or UTF-16BE encoding of the raw or NFKC value occurs in the part bytes |

XML escaping is undone by the parser, so `&amp;` is matched as `&`.

Digit mode applies only to values with 8 to 64 digits. Text that looks like an ISO date but is not a real calendar date (for example `2091-02-30`) is matched as a digit value without the `date-serial` rule.

**Date serials follow Excel's two systems.**
- **1900 system:** 1900-01-01 is serial 1. Excel keeps the fictitious 1900-02-29 as serial 60 (inherited from Lotus 1-2-3), so 1900-03-01 is 61 and every later date is one more than a plain day count from 1899-12-31. Dates before 1900-01-01 have no serial.
- **1904 system** (`workbookPr date1904`): 1904-01-01 is serial 0, and earlier dates have no serial.
- A date with no serial in the workbook's system is matched as text and digits only. A date-time serial such as `45292.75` matches its date.

### Values file validation

The values file is `{"values": [{"id": ..., "value": ...}]}`, also checked when values are passed through the API. Every rule fails with exit 3 and a message that names the entry number only, never the value or the ID.

| Rule | Limit |
|---|---|
| File size | at most 1 MiB (`VALUES_LIMITS["max_file_bytes"]`) |
| Entries | at most 1000 |
| `id` | a string matching `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`, unique |
| `value` | a string or an integer (not a boolean); an integer must convert to text |
| Length | at most 256 characters; at least 3 after NFKC and trimming |
| Unicode | must encode as UTF-8 (an unpaired surrogate is rejected) |
| ID versus value | rejected if the value matches the ID, the normalized value occurs inside the ID, or an ID of 4+ characters occurs inside the normalized value, because IDs are printed in reports |
| JSON | malformed or too deeply nested JSON is rejected generically |

The redaction guard (section 7) writes a literal token, so an ID cannot inject regular-expression replacement syntax.

**Formatted digit values (v0.4).** For eligible known digit values, the verifier checks exact normalized spelling (using digit-run boundaries at numeric ends) as well as normalized digits separated by bounded runs of up to eight permitted separators per gap. Parenthesis-space combinations no longer hide an otherwise exact known phone/account value. The longer adjacent digit-run decoy remains distinct. Literal exact spelling can contain more than eight separators; arbitrary differently formatted longer separator runs are not promised.

## 5. Coverage

- Every `.xml`, `.rels`, `.vml` and `.svg` member is parsed by the safe parser (section 6) and walked.
  - Members with a specific walker are listed in section 3. After the walker, a residual pass checks everything in that part the walker did not claim: other text, tails and attributes, such as run font names in shared strings or comments, calculated-field formulas and group items in a pivot cache definition, and `refreshedBy`. Nothing is reported twice for the same attribute.
  - Every other parsed member has every text node, tail and attribute value checked (kind `xml`).
  - **Attributes that only hold indexes, counts or ids are skipped**, so a digit value cannot match a structural number: `fmtid`, `pid`, `sheetId`, `localSheetId`, `numFmtId`, `xfId`, `fontId`, `fillId`, `borderId`, `dxfId`, `count`, `uniqueCount`, `cacheId`, `fld`, `sqlType`, `hierarchy`, `level`, `mappingCount`, `uid`, `documentId`, `rupBuild`, `lastEdited`, `lowestEdited`, `authorId`, and `v` on a pivot `<x>` index.
  - **XML comments and processing instructions** are collected in the first parsing pass (section 6) and checked as kinds `xml-comment` and `xml-processing-instruction`. The XML declaration is not a processing instruction.
  - Inside sheetData, cell contents are specially walked and other nonstructural cell/row attributes and extension elements are scanned. Structural cell/row references, styles, flags and indices are skipped. A pure literal string-concatenation formula is additionally checked as formula-derived-literal; unsupported dynamic string-producing formulas prevent a complete clean verdict.
  - An SVG is also recorded as a coverage gap, because raster images embedded in it are not OCR'd.
- Every other member is byte-scanned. Then:
  - **Images:** a part whose bytes start with the signature of its extension is recorded as a **coverage gap**. The signatures are png, jpg/jpeg, gif, bmp, tif/tiff, wmf, and emf (`EMR_HEADER` plus " EMF" at offset 40). Its pixels are not OCR'd and its compressed metadata (for example PNG `zTXt`/`iTXt`) is not decoded.
  - **Everything else is not inspected** beyond the byte scan, giving `INCOMPLETE`. That includes:
    - A part with an image extension but the wrong signature.
    - Printer settings, because DEVMODE driver-private data is opaque.
    - OLE embeddings, `vbaProject.bin`, the data model and nested packages.
    - Unknown parts.
- A Power Query `DataMashup` part is walked as XML, but is listed as not inspected because its base64 payload is not decoded.
- A member refused by limits or by the safe parser is listed as not inspected with a reason. Refused XML is still byte-scanned.

## 6. Safety and resource limits

The verifier never executes content, never follows external relationships, never resolves DTDs, entities or URLs, and never writes files. Before opening the ZIP, its central directory is counted with a bounded fixed-header walk; overlapping/unreferenced local entries and inconsistent local names/CRC/sizes/descriptors are refused. ZIP64 central-directory and multi-disk packages are refused. ZIP comments/extra fields receive raw byte coverage only and make coverage incomplete if present. Noncanonical/internal-missing relationship targets and unsupported dynamic string formulas cannot report a complete CLEAN verdict. The separate sanitizer is opt-in via its own command and creates a verified copy only.

| Limit | Default | Effect when exceeded |
|---|---|---|
| `max_file_bytes` | 200 MiB | INCOMPLETE (fatal) |
| `max_members` | 10,000 | INCOMPLETE (fatal) |
| `max_member_bytes` | 64 MiB (CLI `--max-member-mb`) | member not inspected |
| `max_total_bytes` | 512 MiB decompressed across all members | remaining members not inspected |
| `max_ratio` | 200:1, for members declaring more than `ratio_floor_bytes` (1 MiB) | member not inspected (ZIP bomb) |
| `max_xml_elements` | 2,000,000 per part (comments and processing instructions count) | part not inspected |
| `max_findings` | 1000 (CLI `--max-findings`) | scan stops; verdict stays `LEAK`; `findings_truncated: true` |
| `max_scan_work` | 2,000,000,000 work units | scan stops; `INCOMPLETE` unless a finding was already made |
| Encrypted ZIP member | n/a | member not inspected |

- **Scan work** is counted as values checked × text units, one unit per started 4 KiB of text (raw bytes count at 1/16, because a C-level byte search is far cheaper). On the development laptop a scan made about 7 million units per second, so the default budget stops a pathological file after a few minutes. Duplicate findings are detected with a hash set, so many findings cost linear time (v0.2 used a list and was quadratic).
- `max_findings` is checked before a new finding is stored, so `findings_truncated` means at least one more finding existed.
- Members are decompressed in 64 KiB chunks. Reading stops as soon as the running size passes the cap, whatever size the ZIP header declares.
- **First parsing pass:** each XML part goes through expat with a handler on `StartDoctypeDecl` and `EntityDecl` that aborts the parse.
  - It counts elements against `max_xml_elements`, and builds no tree.
  - It also records comments and processing instructions, which the tree would drop. They are used only if the whole pass succeeds, so a refused document yields none.
  - Because expat itself decides the encoding, the refusal works for UTF-8 (with or without BOM), UTF-16LE/BE with or without BOM, and declared 8-bit encodings.
  - The tests cover each of these. An earlier byte-pattern probe missed UTF-16BE without a BOM.
  - A refused part's bytes are then scanned raw.
- **Second pass:** only after the first pass succeeds does `xml.etree.ElementTree` build the tree. ElementTree does not fetch external entities, and with DTDs refused, internal entities never expand.

## 7. Report and redaction

The JSON report (`--json`) contains these fields:

- `tool`, `version`
- `file`: basename only.
- `sha256`
- `verdict`, `exit_code`, `strict`
- `values_checked`: IDs only.
- `findings`, `findings_truncated`
- `coverage`:
  - `complete` (section 2)
  - `parts_parsed`
  - `ocr_performed`: always `false`.
  - `coverage_gaps`
  - `not_inspected`
  - `limits_hit`: names of the limits that stopped the scan (`max_findings`, `max_scan_work`).
  - `checked_kinds`
- `notes`: human-readable caveats. These say when image parts were not OCR'd, and remind that `CLEAN` covers only inspected content.
- `problems`

Before output, the report goes through `redact()`. Fields are of two kinds.

- **Fixed fields are never changed.** They hold only tokens defined by this tool: `tool`, `version`, `verdict`, `exit_code`, `kind`, `match`, `visibility`, `reason`, `notes`, `checked_kinds`, `values_checked`, `ocr_performed`, `limits_hit`, `complete`, `findings_truncated`, `strict`, `outcome`, `note`, and the computed digests `sha256`, `output_sha256`, `manifest_sha256`, `values_sha256`. (Value IDs are opaque by validation.)
- **Every other string is untrusted data**, such as `file`, `part`, `where`, `problems`, and in `evaluate` the fixture ids, categories and sanitizer details. If it mentions any value, **the whole string** is replaced by `[REDACTED:<id>[,<id>...]]`. "Mentions" means any of:
  - a match under section 4 (casefold, NFKC + casefold, digits with separators, the number);
  - the XML-escaped form;
  - for digit values, the integer anywhere inside longer text.

  Whole-field replacement means no partial, case-folded or normalized form is left next to the token, for example a file name in full-width letters or decomposed Unicode.
- **Third-party subtrees** (`sanitizer`, `sanitizer_provenance` in `evaluate`) have no fixed fields: keys and numbers are checked too.

**An unavoidable coincidence.** A value that equals a fixed token, or a phrase inside a fixed note (say `CLEAN` or `image part`), stays visible in that fixed field. Redacting it there would break the schema (v0.2 replaced `"verdict": "CLEAN"` with a token) and would hide nothing, because the token is part of this tool's published schema whether or not anyone listed it as a value.

Findings never carry matched text. The guard exists for names that might echo a value, such as part names and file names.

## 8. Fixtures and manifest

There are two fixture sets, each a directory with `manifest.json` and `values.json`. Their numbers are always reported separately.

| Set | Directory | Written by | Reproducibility |
|---|---|---|---|
| `main` | `fixtures/` | `leakbench/fixtures.py` (this project's writer) | `python -m leakbench generate` is byte-identical (M05 depends on the zlib build) |
| `heldout` | `heldout/` | openpyxl 3.1.5 via `tools/make_heldout.py`; each placement confirmed by reading the file back with openpyxl | `tools/_repack.py` fixes ZIP timestamps and `dcterms:modified`; `make_heldout.py --check` compares a digest of every member's name and uncompressed bytes |
| `excel` | `excel/` | desktop Microsoft Excel 16.0 build 20625 via `tools/excel_probe.ps1 -Mode build`, then `tools/make_excel_set.py normalize` | The committed bytes are the source of truth. Excel stamps times, names and paths, so a rebuild is not byte-identical. `manifest.json` lists every field the normalization changed (`refreshedBy`), and the normalizer refuses to write a file that still contains the local user or computer name. |

A manifest (schema `xlsx-leakbench-manifest/1`) has these top-level fields:

- `set`: `main` or `heldout` (a missing `set` is read as `main`).
- `generator_version` (main) or `generator`, `writer`, `normalization` and `expectations` (held-out). `expectations` records that the held-out expectations were corrected once after the first run, and why.
- `values_file`: a plain file name in the same directory.
- `validation`: states that `valid_xlsx` means structural validity only, and that no fixture has been opened in Excel or LibreOffice.
- `fixtures`: a list of entries.

Each fixture entry has these fields:

- `id`, `category`, `description`, `file`, `sha256`
- `valid_xlsx`: the fixture is meant to pass the structural checks in section 9. This is not a claim that Excel opens it.
- `zip_stored`: no compression, so the bytes are portable.
- `expected.verdict`
- `expected.findings`: each finding has `value_id`, `kind`, `part` and `where`, plus optional `visibility`, `match` and `sheet`.
- `preserve`: non-sensitive cell texts a sanitizer should keep, as `{"id", "value"}` pairs (section 10). In the main set these are the string cells of 6+ characters that match no planted value; invalid fixtures have none.

The fixture categories are:

- `control`: must be CLEAN.
- `leak`: one placement per fixture.
- `adversarial`: DTD tricks.
- `malformed`
- `resource`
- `unsupported`
- `coverage`: an unknown binary.

**Scoring** (`leakbench/bench.py`):

- A fixture passes when all of these hold:
  - The verdict matches.
  - Every expected `(value_id, kind, part, where)` is found.
  - No other finding is reported.
  - The listed optional attributes match.
- The baseline is scored as safe when it either:
  - matches LEAK or CLEAN exactly, or
  - for MALFORMED, UNSUPPORTED or INCOMPLETE fixtures, does not answer CLEAN.
- `bench-results.json` and `MATRIX.md` contain no timestamps, so a rerun on the same platform reproduces them exactly.

## 9. Fixture validity scope

There are three different claims. Only the first two are made.

1. **Structural validity (built-in):** checked by `python -m leakbench validate` (`xlsxpkg.validate_package`).
   - It reads input with the same limits as the verifier (section 6) and parses XML with the same safe parser.
   - That makes it safe on untrusted files.
   - A part it refuses to read makes the package fail as "not validated". This is why the ZIP-bomb fixture M05 is `valid_xlsx: false`.
   - It checks:
     - **ZIP and part names:** unique member names, valid OPC part names, no DTDs, well-formed XML.
     - **Content types and relationships:** a content type for every part, no overrides pointing to missing parts, every relationship source and internal target present, no duplicate relationship IDs.
     - **The workbook part:** exactly one `officeDocument`, resolving to the SpreadsheetML workbook content type.
     - **Sheets:** at least one, with one visible; valid unique names; every sheet `r:id` resolving to a worksheet.
     - **Cells and shared strings:** `uniqueCount` matching `<si>`, worksheet child order, ascending rows and ordered cell refs, shared-string indexes in range.
     - **Pivot caches:** cache ID resolution, record count and record width.
2. **Structural validity (independent):** checked by `tests/spec_check.py`.
   - It is written from ECMA-376 Part 2 (OPC) and Part 1 (SpreadsheetML `xsd:sequence` orders and constraints), plus Excel's documented limits.
   - It imports nothing from `leakbench`.
   - In addition to the above, it checks:
     - **Part names:** case-insensitive uniqueness.
     - **ZIP storage:** compression method, and no encryption flag.
     - **Content types:** Default/Override uniqueness, and that the root element matches the content type.
     - **Relationships:** the type matches the target content type, and Ids are valid.
     - **Workbook and styles:** `CT_Workbook` and `CT_Stylesheet` sequences; styles counts and font/fill/border/numFmt references.
     - **Sheets and names:** Excel sheet-name rules, `sheetId` uniqueness, defined-name syntax and `localSheetId`.
     - **Worksheets:** the full `CT_Worksheet` sequence, column ranges, row and column bounds.
     - **Cells:** cell types and values, style indexes, child order.
     - **Shared strings:** `CT_Rst` structure.
     - **Comments:** author indexes, and that the `legacyDrawing`/VML is present.
     - **Pivot caches:** the `x` index range, and numeric records within `minValue`/`maxValue`.
     - **Pivot tables:** the cache relationship, `pivotFields` count, required location attributes, item and row-field indexes.
   - **Mutation tests:** the tests corrupt a valid workbook in 13 ways and require it to reject each one. This shows the checker is not vacuous.
   - **Agreement:** on the bundled fixtures, the two checkers agree on every fixture except M05. That package is well-formed, so the independent checker passes it, but the bounded validator refuses its compression ratio.
3. **Actual Excel open (v0.3, one machine):** performed with desktop Microsoft Excel 16.0 build 20625 (`EXCEL.EXE` 16.0.20625.20254), Windows 64-bit. Results: `results/excel/EXCEL-RUN.md` and `excel-run.json`.
   - **How Excel was driven** (`tools/excel_probe.ps1`):
     - a new, invisible instance whose process id was checked not to belong to an Excel that was already running (none was);
     - `AutomationSecurity = 3` (macros force-disabled), with alerts, events and link updates off;
     - each file opened read-only, not added to recent files, closed without saving;
     - only project-local paths;
     - at the end, only that one process was stopped.
   - **Offered:** 48 files: 24 valid main fixtures (L21 and M10, which carry opaque binary parts, and every invalid fixture were not offered), all 22 held-out files and the 2 Excel-set files.
   - **Result:** 48/48 opened, none showed `[Repaired]` in its caption, none raised an error.
   - **Calibration:** a copy of C01 with one shared-string index set out of range was offered last. Excel refused to open it (`0x800A03EC`), so a broken file is not silently accepted by this procedure. It also shows that this procedure records a refusal as an error, not as a repaired caption; the caption check itself was never triggered.
   - **Not performed by this Excel probe:** other Excel builds or platforms; saving and reopening. Separately, four synthetic files underwent a headless LibreOfficeDev import/export trial; see LOCAL_VALIDATION.md.

Neither checker is full XSD validation.

## 10. Sanitizer evaluation

`python -m leakbench evaluate --fixtures SET --outputs DIR [--report DIR] [--strict]` scores files that a sanitizer has already written. With `--strict`, outputs with images are verified in strict mode (section 2), so they become `unverified` instead of `clean`. LeakBench never runs the sanitizer, and it only reads `SET` and `DIR`.

### Inputs and containment

- `--outputs` must not be the fixtures directory, inside it, or contain it. `--report` must not be inside either one. Violations are usage errors (exit 3).
- Every file name from the manifest (`file`, `values_file`) must be a **plain file name**:
  - It matches `[A-Za-z0-9][A-Za-z0-9._-]{0,127}`, so it has no path separator, no drive and no leading dot.
  - It is not a Windows device name (`CON`, `NUL`, `COM1` and so on, with or without an extension).
  - After resolving symlinks and junctions (`os.path.realpath`), it is still inside the directory it belongs to.
- **An input that escapes** the fixtures directory makes the manifest invalid (exit 3).
- **An output that escapes** the outputs directory is not read. It is scored `broken`, with the problem "output path resolves outside the outputs directory; not read".
- **Manifest limits:** at most 4 MiB of JSON and 1–2000 fixtures, with unique IDs (the values-file ID pattern) and unique file names (compared case-insensitively). Each `sha256` must be 64 lowercase hex digits. `valid_xlsx` must be a boolean, `category` must match `[a-z-]{1,32}` and `expected.verdict` must be a verdict name. Each fixture may have at most 100 `preserve` entries, validated with the values-file rules, and none may match a planted value.
- Manifest errors are generic: they name the entry number and the rule, never the offending text.
- An optional `provenance.json` in the outputs directory (at most 1 MiB) is copied into the report as `sanitizer_provenance`. If it is unreadable or too large, it is noted and ignored.

### Per-fixture outcome

Each fixture gets exactly one outcome, chosen in this order of precedence:

| Outcome | Condition |
|---|---|
| `residual` | The output exists and the verifier returns `LEAK` for a planted value |
| `input-error` | The input file is missing or does not match the manifest `sha256` |
| `missing` | No output for an input with `valid_xlsx: true` |
| `refused` | No output for an input with `valid_xlsx: false` (acceptable) |
| `broken` | The output is `MALFORMED` or `UNSUPPORTED`, fails the bounded structural check (section 9.1), or escapes the outputs directory |
| `unverified` | The verifier returns `INCOMPLETE`: some part could not be fully inspected, so it is not counted as clean |
| `clean` | Everything else: `CLEAN` within the coverage listed in the verifier report |

Files in the outputs directory that match no fixture are counted under `extra_output_files`, and are not read.

### Preservation (value presence only)

For each `preserve` entry, the output is searched with the verifier's matching rules. An entry counts as preserved when it is found in a cell (kinds `cell`, `inline-string`, `shared-string` or `formula-cache`) and is not an unreferenced shared string.

This is **value presence only**. It does not compare cell types, number formats, formulas, styles, layout, charts or any other semantics. It does not open the file in a spreadsheet application. It reports over-redaction of listed texts, and nothing more.

### Requirements and exit code

| Requirement | Holds when |
|---|---|
| `no_residual_values` | no fixture is `residual` |
| `inputs_intact` | no fixture is `input-error` |
| `outputs_delivered` | no fixture is `missing` |
| `outputs_readable_and_structurally_valid` | no fixture is `broken` |
| `outputs_fully_inspected` | no fixture is `unverified` |
| `clean_controls_pass` | every `control` fixture is `clean` with all its `preserve` entries present |
| `listed_content_preserved` | every `preserve` entry of every valid input is present |

The exit code is decided in this order:

1. **Exit 1:** `no_residual_values` fails. Residual leakage takes priority over every other failure.
2. **Exit 2:** there is no residual, but any other requirement fails.
3. **Exit 0:** every requirement holds.
4. **Exit 3:** usage errors, as defined above. **No report is written.**

### Result

`evaluation.json` and `EVALUATION.md` (with `--report`) or stdout (`--json`) contain:

- `provenance`: the LeakBench and Python versions, platform, `fixture_set`, `manifest_sha256` and `values_sha256`, the sanitizer `name`/`version`/`command` exactly as given, and `sanitizer_provenance`.
- `summary`:
  - outcome counts;
  - residual counts, by kind and by value ID;
  - delivery, controls, structure, preservation and coverage.
- `requirements`, `exit_code`, `strict`, `extra_output_files`.
- `rows`, one per fixture. Each row has `input_sha256_ok`, `output_sha256`, `verdict`, residual findings (`value_id`, `kind`, `part`, `where`, `visibility`), `unverified_parts`, `structural_problems`, `preserve_total`, preserved IDs and `outcome`.

The whole result goes through the redaction guard (section 7), and it contains no timestamps.

### Reference baselines

`tools/baselines.py` (optional, needs openpyxl) writes three reference outputs used to exercise this workflow:

- `identity`: a byte copy.
- `visible-cells`: scrubs cells on visible sheets, rows and columns only.
- `known-values`: scrubs every cell, comment, number format, data-validation text, header and footer, defined name, sheet title and core property that matches a planted value. It uses case-insensitive substrings, equal digits for 8+ digit values and equal dates.

Each records `provenance.json` (script hash, openpyxl version, files written, files not offered, failures by exception class). They are **not third-party tools and not recommended sanitizers**.
