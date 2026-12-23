# Local Excel privacy inspection and conservative sanitizer (v0.4)

This release retains the original reproducible benchmark and known-value verifier, and adds local automatic candidate discovery and independently verified copy sanitization. The tool is not a universal data-loss-prevention or compliance certificate. Never treat absence of a recognized pattern as proof that unknown personal data is absent.

## Quick start

    python -m leakbench discover workbook.xlsx
    python -m leakbench sanitize workbook.xlsx --out reviewed.xlsx
    python -m leakbench sanitize workbook.xlsx --out reviewed.xlsx --values private-values.json
    python -m leakbench sanitize workbook.xlsx --out reviewed.xlsx --values private-values.json --known-only
    python -m leakbench discover workbook.xlsx --sensitive-column 1:B
    python -m leakbench sanitize workbook.xlsx --out reviewed.xlsx --sensitive-column 1:B

The output filename must be new; neither the original nor an existing output is overwritten. Supply known values via a private JSON values file (see the existing verify command), not shell arguments. The file and any local temporary data remain on the machine. Do not use a shared/synchronized destination unless you intend sharing the resulting file. Review the output and limitations before distributing it.

Discovery JSON has verdict CLEAN (0, no candidate found), LEAK (1, at least one candidate), or INCOMPLETE/MALFORMED/UNSUPPORTED (2). Usage error is 3. A positive verdict is not proof of someone's identity: checksum matches and contextual fields are candidates. Coverage complete means the supported rules ran without a coverage/resource failure, not guaranteed universal detection. Reports expose category/count/location-kind aggregates, not candidate literals, source-controlled part names, private file paths, or a reversible pseudonym map.

Sanitize outputs SANITIZED (0) only after structural checks and independent readback through known-value verification, and (in automatic mode) a new discovery pass. A blocked/incomplete run exits 2 and never creates the requested output. Usage error is 3. Known-only mode guarantees only the listed-value checks, not absence of other data. Sanitized reports do not print actual values, file names, source paths or keys. No API key, model, token, cloud call or extra runtime dependency is needed.

### Contextual controls

Recognizers include email patterns, Taiwan personal ID (citizen/new ARC/old ARC) checksums, Taiwanese mobile, formatted or explicitly labeled landline numbers, conservatively formatted North American NANP phone candidates, current Taiwan business ID checksum candidates, Luhn payment-card candidates, credential assignment/bearer/URL password candidates, several common vendor token prefixes (AWS, GitHub, OpenAI/Anthropic-style, Google, Slack, Stripe) and bounded JWT patterns. Private-key markers refuse automatic cleanup because a key body may span multiple fields. Unicode NFKC, percent encoding and one layer of SpreadsheetML string escaping are considered. A typed ARGB color in style/theme XML is not mistaken for an eight-digit business ID; the same digits in a data cell remain eligible. Canonically formatted GUIDs in schema-typed threaded-comment/person references are likewise excluded from card heuristics; userId identity fields and ordinary cell data are still checked.

Quoted credential assignments are recognized with a bounded quote-aware scan, including spaces and quoted JSON keys. An incomplete quote or recognized oversized credential blocks safe release; only the exact output sentinel REDACTED is excluded, not arbitrary prefixes. JWT-shaped and bearer values are bounded; excessively long or unfamiliar formats are not universally recognized. Names, addresses, account identifiers, date of birth and password values may be identified by exact first-populated-row header labels or explicit labels in text. This is **not** general named-entity recognition; arbitrary names, transliterations, private strings, unfamiliar headers, transformed content and all vendor token variants cannot be universally recognized. A generic name/account/address header is ambiguous: discovery reports it as a candidate, and automatic cleanup refuses until opted in:

    python -m leakbench sanitize workbook.xlsx --out reviewed.xlsx --allow-ambiguous-columns

To disable inferred header context use --no-inferred-columns (pattern detection and explicitly selected columns still run). The repeatable --sensitive-column SHEET_INDEX:COLUMN option explicitly selects all populated values in that column, including a header if present. Index is 1-based workbook sheet order; column uses Excel letters. A missing selected column or too-short/too-long ambiguous value is incomplete. Two-character contextual names can be recognized but are not globally rewritten as unconstrained substrings. A private --values list is preferable for manually verified identities.

Taiwan checksum references:
- Government data schema: https://schema.gov.tw/lists/167
- National Health Insurance ID check illustration: https://www.nhi.gov.tw/ch/dl-25338-5b69c4e93b6548c491915c101b617867-1.pdf
- Taiwan Ministry of Finance business ID checksum change (divisible by five): https://www.fia.gov.tw/singlehtml/3?cntId=c4d9cff38c8642ef8872774ee9987283

## Surface and safety matrix

| Surface | Recognition / verification | Conservative cleanup |
| --- | --- | --- |
| Normal, hidden or very-hidden sheets; hidden rows/columns | All parsed workbook cell text/values, not sampled rows; shared and orphan strings, inline/rich text concatenation, explicit selection | Exact supported spans masked; ambiguous normalization masks the entire logical string; original style/run markup preserved |
| Numeric and date cells | Known-value numeric spelling (including exact parenthesized formats), bounded multiple separators, dropped zero, date-style serial matching; rule/context candidates | Clear matching non-formula value element, retain cell/style; a known date matching an untyped numeric serial blocks due ambiguity |
| Legacy comments and authors, threaded comment text/person display name/external userId | Parsed text/attributes | Text/name mask; external userId gets opaque replacement; internal person id GUID not rewritten |
| Document properties | Text, attributes including custom property name, UTF-8/UTF-16 parsed | Recognized free-text core/extended properties and custom string values; preserve original UTF-16 declaration, byte order; typed custom property or structural names block |
| XML comments; XML processing instructions | Scan both | Remove matching XML comment; PI requiring changes blocks |
| Headers/footers, validation message/prompt/error text | Text and attributes | Mask supported text; validation formulas/lists and filter criteria are not blindly rewritten |
| Chart/drawing rich text; chart string caches | Joined drawing paragraphs, text/cache values | Supported text runs and string cache values; chart source references/other unsafe objects block |
| External hyperlink targets/display/tooltips | Decoded URL/pattern and known-value comparisons | Replace matching external hyperlink target with reserved nonlive placeholder, mask labels; never follow links. Other external connections/references are not rewritten. |
| Pivot shared strings and direct string cache records; refreshedBy | Parsed cache strings, numeric/date records, fields/captions/stats | Matched string categories receive unique opaque placeholders preserving entry indices; matching refreshedBy masked. Numeric pivot records, relationship-dependent names and other unsafe pivot data block. |
| Sheet titles, defined names, number formats, table headers, arbitrary parsed attributes/extensions | Recognized candidate or known value; noncanonical/missing sheet references fail closed | Refuse if residual remains; no silent identifier or formula reference rewrite |
| Formula text and cached results | Raw formula/cache and safe pure string-literal concatenation, including literal CONCAT/CONCATENATE | Default refuse matching formula/cache. Dynamic string formulas that cannot be evaluated flag incomplete; no formula execution or recalculation. |
| OPC/ZIP names, comments, extras and layout | Known value/raw metadata and pattern scan; bound and validate central/local records before trusting | Rebuild new archive without original comments, extras, arbitrary times or envelope data; any sensitive actual part name/ambiguous layout blocks |
| Embedded images/binaries/OLE, Power Query, nested packages, macros, XLSB/legacy/encrypted formats | Raw byte checks/explicit gaps only in these default commands | Refuse; no output presented as clean. The separately scoped [opaque inspector](../OPAQUE_INSPECTION.md) inventories and checks readable material; no implicit OCR dependency or automatic opaque cleaning. |

### Conservative formula option

    python -m leakbench sanitize workbook.xlsx --out reviewed.xlsx --clear-stale-constant-cache

This opt-in removes only a matching cached value for a statically understood non-sensitive numeric/string literal or pure literal concatenation. It does not alter formula bytes, run Excel or recalculate. The cached value will remain absent until the workbook is recalculated; inspect the result in your normal spreadsheet workflow. Dynamic formulas, references, formulas that themselves disclose values, and arbitrary expressions still block. General formula-derived content cannot be guaranteed by static analysis (the original verify command distinguishes date-style serials from bare numbers by design, but v0.4 explicitly reports an ambiguity gap for an untyped coincident serial, and strict verification refuses that ambiguity).

## Implementation and limits

Automatic and known-value copy operations use the existing independent OOXML reader plus bounded local lexical XML patching (no general library reserialization). The patcher preserves unchanged member bytes, namespace prefixes, rich style markup and relationship structure. The output ZIP envelope is freshly generated: original metadata, comments, extra fields and timestamps are intentionally not preserved. In-context exact ranges are masked, including across rich-text runs; if a transformed value cannot be mapped safely to exact source offsets, the entire logical text unit can be masked. Matching numeric cells are blanked instead of inserting a nonnumeric value into a typed cell.

The internal candidate package is built in a private OS temporary directory, not the intended sharing folder; only verified bytes are copied to the destination directory. Installation uses a no-overwrite hard link and fails closed on filesystems without support. The original is re-hashed before installation. An interrupted process or compromised machine could retain private temp files or memory; the tool is not a secure-erasure utility. The output can still contain unknown/unrecognized personal data; human review is mandatory.

Before allocating ZIP member objects, the reader walks bounded central-directory records and verifies declared versus actual count/size. ZIP64 central-directory and multi-disk archives are refused, local offsets/names/descriptor/CRC boundaries are checked, and overlapping/unreferenced ZIP layout is malformed. ZIP metadata is explicitly a known-verifier coverage gap beyond raw byte matching. Discovery/sanitizer defaults are deliberately stricter than legacy verify: 200 MiB input, 10,000 members, 32 MiB per member, 128 MiB decompressed total, max ratio 200 (above 1 MiB), 500,000 XML elements per member, 1 MiB per detection text unit, 32 MiB text budget, 1,000,000 text units, 1,000 candidate values/findings, 20 million known/sanitize work units. Exceeding limits refuses or marks incomplete, not clean.

Parsing, formula handling and structural validation do not prove native Excel fidelity. The pre-existing native Excel-authored pivot-cache fixture is additionally sanitized and independently byte/structure verified; re-opening the sanitized candidate in desktop Excel is a separate validation step, not implied by the unit tests.

## Competing tools and meaningful differences

Local PII sanitation, including some pivot/cache surfaces, already exists. For example, see original docs: https://github.com/noirdoc-ai/mask-engine/blob/main/CHANGELOG.md, https://github.com/LyoAI/PySanitize, https://github.com/data-privacy-stack/presidio. This project emphasizes an independent exact/normalized known-value residual verification stage, safe atomic output gate, explicit opaque/unsafe refusals, local Taiwan-oriented deterministic checks, and reproducible benchmark artifacts. It does not claim broad relative superiority in arbitrary PII recognition, every Excel structure, or runtime until independent measurements demonstrate it. A refusal is safer than an unverified export, but is not a successful sanitation.

## Development evidence

Run the original tests and all v0.4 tests with:

    python tools/check.py
    python tools/check.py --require-openpyxl
    python tools/privacy_bench.py --out results/v04-privacy-bench.json

All tests use invented markers, publicly documented checksum illustrations and reserved .invalid test addresses. No user workbook or actual credentials were used. The independent holdout, native Excel reopen and additional competitor results belong to their own measured reports; do not inflate local test counts or merge refusals with successful exports.

## Combined pre-share command and desktop UI

Run `python -m leakbench.guard workbook.xlsx --values private-values.json` for a count-only combined local preflight. `--ocr` attempts supported isolated Linux OCR; an OCR success is not proof that all pixels or metadata were inspected. Structural findings (including legitimate chart/pivot/embedded data) remain independent review flags.

Run `python -m leakbench.gui` in a graphical environment with Python Tk support. The UI uses the same local API and strict known-value verification, with source and destination pickers and an optional private values file. Its screen shows safe counts/status rather than source values, paths in the report, or exception text.

### Explicitly lossy data-only sharing view

When the full-fidelity `sanitize` gate refuses an unsupported surface, users may explicitly choose [data-only export](../DATA_ONLY.md). It reconstructs a fresh minimal workbook without copying source parts; ordinary structurally visible values alone are retained after local matching/omission and independent output checks. It does not preserve formulas, styling, caches, comments, links, embedded objects or original metadata and must never be silently substituted for full-fidelity sanitization. Complex or visually ambiguous source data is omitted or refused.
