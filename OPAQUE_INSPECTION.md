# Optional offline structural and opaque-content inspection

This module supplements, but does not replace, the workbook-specific detector, cleaner and known-value verifier.
It is read-only and does not try to erase macros, connections or embedded objects. It detects known markers or local detector candidates, inventories potentially sensitive structures, and distinguishes incomplete coverage from a scoped lack of matches.

## Quick start

    python -m leakbench.opaque sample.xlsx --values values.json
    python -m leakbench.opaque sample.xlsx --values values.json --ocr
    python -m leakbench.opaque sample.xlsx --auto --ocr
    python -m leakbench.opaque sample.xlsx --auto --values values.json --ocr

Use the existing LeakBench private values JSON format. For example, a **fictional** test fixture:

    {"values":[{"id":"T01","value":"SYNTHETIC-REDACTION-EXAMPLE"}]}

Keep real values files private. Never place them in a public repository or command-line literal. No filename, ZIP path, relationship target, detector candidate value, OCR text, external URL, original error message, or supplied ID is included in the returned JSON. Locations are ordinal ZIP traversal paths (0.4.2 means member 2 of nested archive member 4 of root package). Use an independent trusted local tool to map ordinals to parts if needed. Reports are intentionally count-/code-only and not reversible.

The Python API:

    from leakbench.opaque import inspect_opaque
    report = inspect_opaque(workbook_path, [("T01", "SYNTHETIC-REDACTION-EXAMPLE")],
                            detector=None, ocr=False)

The optional trusted callback receives one local text unit and must return a truthy value only when a candidate was found (prefer an explicit bool). It cannot be assumed private or offline unless its implementation is controlled by the caller. Exceptions are caught and recorded as incomplete, without echoing the exception. Callback outputs are never persisted or printed. The built-in scanner makes no network requests or model calls, and uses zero LLM tokens. The CLI `--auto` connects the project's local text-pattern recognizer; it is optional and uses zero LLM tokens. Since generic opaque text has no schema context, standalone ambiguous Taiwan business-ID candidates are not reported without an explicit label. The workbook-specific discovery engine separately handles sheet cells; use known values for exact verification. Other pattern candidates can be false positives and arbitrary names/addresses are not reliably discovered.

Exit codes: 0 = NO_MATCHES_IN_SCOPE; 1 = MATCHES_FOUND; 2 = INCOMPLETE / RISKS_PRESENT / invalid input. The release_blocked field is the conservative preflight signal: any recognized risk, gap, or positive match needs review or explicit handling. scope_incomplete, risk_count, gap_count, and matched ordinal locations are separate; a legitimate chart, pivot or custom-XML surface is flagged for review, not asserted to contain personal data. Absence of a finding does not prove safety, and the module deliberately never says CLEAN.

## Coverage semantics

| Surface | What this inspector does | Remaining limits |
|---|---|---|
| Root or nested ZIP | Pre-check central directory bounds, member count, name traversal and ASCII-case duplicate names; no extraction; shared recursion/decompressed/work/time budgets; inspect filenames/comments and raw ZIP extra fields | ZIP64, multidisk, encrypted, malformed/ambiguous layout, unknown extra-field structure => incomplete |
| XML, RELS, VML, SVG | Safe existing XML parser; scan text/attributes/tails/comments/PIs; concatenate only logical text runs in paragraph and rich-text containers; single percent-decoding pass | Not a complete schema-aware OOXML parser; arbitrary encoded or opaque payloads, SVG rendering, XML with DTD or malformed input => incomplete |
| Nested embedded OOXML/ZIP | Inspect every bounded generic member recursively, including DOCX/PPTX and nested spreadsheets | No nested workbook number/date/context semantics or rendering; nested spreadsheet explicitly flagged. Use independent schema-aware verification for those cases. |
| Charts, pivots, connections, custom XML, threaded comments, persons | Recognize names/structures and scan readable text; unknown targets not fetched | Does not assert semantics or erase objects; root workbook-specific verifier remains authoritative for detailed cell/pivot number/date semantics. |
| VBA, macro sheets, OLE, ActiveX, embedded binaries, data models, Power Query / DataMashup | Inventory and scan raw known-value byte forms in UTF-8 / UTF-16 | No disassembly, CFB stream parser, PowerPivot/XLSB decoder or arbitrary encoded-payload expansion. Explicit incomplete; no macro evaluation. |
| External relationships | Inventory and scan attribute text (including one percent decode) | Never resolve/fetch target content; explicitly incomplete. |
| Media | Known raw bytes; bounded PNG tEXt/zTXt/iTXt metadata decode plus optional OCR | EXIF/opaque metadata, animation/multiple pages, vector rendering, visually obscured/small/rotated text not fully inspected. Explicit gap even with successful OCR. |

No generic PII identification claim: known-value checks reuse v0.3 normalization and byte forms but generic XML text locations do not supply date-style context or full OOXML semantics. Root workbook-specific detection still runs separately. No claim of safe sanitization or comprehensive coverage of opaque formats.

## Optional Linux-only OCR

Default performs no subprocess actions. Opt in with --ocr only on trusted installed system executables. Current implementation checks fixed absolute paths for bubblewrap, GNU prlimit and Tesseract, loads system libseccomp, and uses local English-language OCR data. There is no auto-install, package download, PATH executable selection, LLM call, or unsandboxed fallback.

For PNG/JPEG with bounded header dimensions, bytes go through stdin to Tesseract. Output is limited by RLIMIT_FSIZE and held in an anonymous Linux memfd. Stderr is discarded. Bubblewrap uses read-only /usr, fresh PID/IPC/UTS namespaces with dropped capabilities, isolated scratch /tmp, clean environment, no mounted user workspace/home, and a seccomp filter that denies socket creation/connection/send/receive and io_uring. CPU/address space/file size/open-file limits and subprocess timeout apply. It does not rely on network-namespace availability. Security of the preinstalled image parser and system executables remains a trust assumption. OCR is a best-effort candidate detector; even an English OCR match does not establish complete OCR/metadata coverage.

On Windows, macOS, missing trusted executable/library/model, unsupported image type, sandbox failure, or timeout, OCR returns an explicit gap rather than degrading to unsandboxed execution. The core inventory and PNG textual metadata decoder remain standard-library-only and portable.

Defaults are hard ceilings: 64 MiB root file, 16 MiB single member, 64 MiB total decompression, 4000 members, 32 containers, 3 nested depths, compression ratio <= 200 on members above 1 MiB, 250000 XML elements, 500000 text units, 256 MiB weighted text work, 2000 report events, 30 sec cooperative scan wall clock, 8 OCR attempts, 4 MiB and 16 megapixels per OCR image, 8-sec subprocess timeout (6-sec CPU limit). Caller can lower but not raise the maxima. OCR has a hard process timeout; generic parser and compression loops check cooperative budgets, not an OS sandbox for the whole Python process. Extremely resource-constrained deployments should set an outer process watchdog.

## Reproduce independent tests

    python -m unittest discover -s tests -p test_opaque.py -v

The tests generate entirely synthetic inputs in temporary files (no real PII). They exercise malformed/subverted ZIP, duplicate/case collision/traversal, nested depth and total caps, binary OLE, DTD, UTF-16, URI encoding, rich-text splits, macro/connection/PowerQuery and structural surfaces, report redaction from paths/values/errors, mutation checks, and optional OCR plus compressed PNG metadata.
Pillow and DejaVu Sans are optional synthetic fixture-generation dependencies, not runtime dependencies.
The Linux-only socket probe checks the same sandbox command used by OCR and verifies that socket creation fails and user workspace/home are absent.

Integration: add only leakbench/opaque.py, tests/test_opaque.py and OPAQUE_INSPECTION.md to the independent v0.4 review branch. Existing v0.3 verify.py and xlsxpkg.py are required for Value and safe_parse; they are not modified by this patch. Use separate invocation or call inspect_opaque explicitly. Do not blindly make a positive inventory risk a "leak", or clear opaque gap on OCR success.
