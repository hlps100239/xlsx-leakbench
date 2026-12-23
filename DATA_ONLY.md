# Explicitly lossy data-only XLSX reconstruction

Use this separate, opt-in fallback when a full-fidelity rewrite must refuse
an unsupported opaque surface or risky formula/identifier/metadata change, but
you only need a limited, ordinary grid for review or AI upload.

    python -m leakbench.data_only original.xlsx new-view.xlsx
    python -m leakbench.data_only original.xlsx new-view.xlsx --values values.json
    python -m leakbench.data_only original.xlsx new-view.xlsx --column 1:B --column 3:D

The values file is the private LeakBench JSON format. Never put real values in
GitHub, commands, screenshots or logs. Column flags use the original workbook's
1-based sheet index and column letters, including hidden sheets in the numbering.

Python API:

    from leakbench.data_only import export_data_only
    report = export_data_only(source_path, output_path, explicit=[("V01","SYNTHETIC-FIXTURE")],
                              columns={1:{2},3:{4}})

The explicit argument is optional; automatic recognition always runs. Use
the ordinary sanitize-copy tool when its full-fidelity policy can safely make
the required edits. This fallback does not rewrite or preserve the source
workbook: it intentionally creates a new minimal package. There is no option
to overwrite the source or an existing file.

## What it includes and intentionally discards

Only canonical mapped visible worksheet grids are considered, keeping source
row/column coordinates and ordinary inline/shared-string text, finite numeric
values and booleans where permitted. Generic output names View1, View2, ...
do not reveal original sheet names. Text is always explicit inline string,
not formula, even when it begins with '='. Styled values and metadata about
formatting are not retained. Original package members copied: zero.

- Hidden/veryHidden sheets, chart sheets, hidden/zero-height rows,
  hidden/zero-width columns: excluded.
- All formula-bearing cells, formula-referenced array/shared/data-table
  ranges, cached-string-type values, error/date types, cells dependent on
  value/cell metadata: excluded. No formula execution or cache copying.
- Cells with nonzero explicit, row, or column style indices: excluded
  conservatively. If the default style is not conventional, block. Merged
  interiors and active filter ranges are excluded. Conditional-formatting,
  table or extension-bearing sheets are emptied rather than guessing visibility;
  default hidden row/column layout also empties the sheet.
- Comments, threaded comments, persons, sheet names, defined names,
  hyperlinks/relationship targets, charts, pivot caches, styles, validation,
  scripts/macros, Power Query, connections, external data, metadata, embedded
  objects and images: no original XML/binary parts or relationships copied.
  Encoded/URI-like visible text cells are excluded instead of attempting to
  retain URL-like content, XML escape semantics or percent encodings.
- This is structural grid visibility, not actual Excel rendering or a
  screenshot; text hidden by unusual default visual styling is not guaranteed
  identifiable. Do not use this as a visual-redaction proof.

## Recognition and conservative loss

Known values and local deterministic PII/credential recognition from v0.4
are applied to visible ordinary cells. Matched cells are omitted wholly,
not partially masked. Sensitive-header inference checks the first ten
populated structurally visible rows (including styled header text, even if
styled values are later omitted), and drops entire detected sensitive columns
(including the headers). Explicit column flags also drop entire columns.
Known and inferred candidate values are matched across other visible ordinary
cells, including normalized/encoded variants; two-character contextual names
are matched as entire normalized cell values. Directly adjacent contiguous structurally admissible source row/column runs
are prechecked **before individual or sensitive-column filtering**: supplied
known-value joins and new automatic candidates on all-text runs can cause the
entire detected run to be omitted. Thus an independently recognized second
fragment cannot hide a supplied whole split marker. Automatic joins do not
treat an equal, extended or truncated complete single-cell candidate alone as
new split evidence (such as a complete email adjacent to a benign text cell).
The individually recognized cell is still omitted, and surviving runs are
rechecked for new joins. To preserve unrelated columns, whole contextual/
selected-column candidate values alone are not treated as joined evidence.
Use explicit whole known values for split cases where a recognized fragment
may otherwise be ambiguous. Arbitrary split encodings and nonadjacent
values are not guaranteed. This intentionally over-removes detected runs
rather than synthesizing confidence.

Large ordinary adjacent runs are scanned in 32,768-character overlapping
windows (8,192-character default overlap, raised if needed for the supplied
known folded/normalized value length). Complete-run normalization/decoding
precedes windowing; giant ambiguous non-ASCII/encoded transforms over
1 MiB, transformed variants above 8 MiB, or unsupported match spans/global
work limits fail closed. No hard 65,536-character whole-run rejection
remains for ordinary dense text. The known/automatic match budget is shared
across pre/post passes.

Recognition can miss arbitrary names, addresses, credentials, PII hidden
in unfamiliar formats, or nonadjacent/cross-cell encodings. It may over-remove
benign values. Use private known values and explicit columns as appropriate,
then review the exported grid before sharing. It is not an anonymization
guarantee, screenshot-redaction tool, or prompt-injection defense.

## Independent verification and privacy

Fresh ZIP/OPC is constructed using controlled names/timestamps and only inline
cells. Before output installation, the candidate passes structural validation,
strict v0.4 known-value scan, legacy strict known-value verification (when
values configured), independent automatic discovery with inferred columns,
and exact output ordinary-value/type round-trip comparison using a separate
OOXML read. The input snapshot is SHA-256-compared internally against a fresh
source read. An atomic no-overwrite hardlink installs the verified copy.
No unredacted workbook is written to an intermediate output file. The
candidate and its verified stage are removed if verification or installation
fails; filesystem hardlink failure blocks rather than silently overwriting.
The report omits paths, sheet names, source values, raw OCR/PII,
candidate IDs and original exception messages. It contains only status,
fixed reason codes, counters and disclosed scope.

- Exit 0 DATA_ONLY_EXPORTED: scope-limited verified lossy copy created.
  Check empty_export, retained_visible_cells and omission counts.
- Exit 2 INCOMPLETE: no output installed because input is malformed,
  ambiguous/unsupported, a limit reached, residual verification failed,
  or output could not be installed safely.

The input ZIP envelope and local/central records are checked before
decompression. Duplicate/traversing names, encrypted members, ZIP64,
multidisk, malformed required XML/relationships, suspicious declared
expansion are refused. The module parses only required workbook/sheet/string/
style parts; opaque and unrelated parts are never executed/rendered/fetched,
and are not certified as structurally or semantically valid. All decompression,
XML elements, cells/text, relationship mapping, joined runs and matching work
have hard size/count caps. Defaults: 64 MiB input/output file, 32 MiB
total declared/consumed decompression, 8 MiB required member, 4000 members,
250000 parsed XML elements, 100000 source parsed cells, 128 sheets,
8 MiB decoded cell/shared text each, 1000 candidate values, 128 MiB weighted
match work, 2M range evaluations, 30-sec cooperative extraction deadline.
The API permits lower caps, not raising maxima. Existing independent verifiers
use their own bounded policies; the cooperative timeout is not a wall-clock
sandbox for every parser operation. No internet, external packages at runtime,
LLM calls, tokens or formula execution.

## Tests and benchmark

    python -m unittest discover -s tests -p test_data_only.py -v
    python tools/run_data_only_bench.py .

The benchmark takes repository root as argument and reads the existing synthetic
fixture sets (fixtures, heldout, excel). It creates temporary outputs only,
checks source byte equality, verifies known values and automatic discovery
and reopens every output using independent openpyxl (optional test dependency),
and prints count-only evidence. It does not evaluate source fidelity or
measure general PII precision/recall. All source fixtures and new cases are
fictional, and all test files are generated locally. The two native Excel
PivotTable cases are valid input sources; output reopen was openpyxl, not a
desktop Excel test of the new output.

## Observed synthetic run

20/20 unit tests passed without skips (including D05 joined fragments, D04 adjacent unrelated column, overlap-boundary split, and both 3,000 and 15,000-row dense ordinary columns; every ordinary dense cell was retained). Across the 60 existing fixtures, 48/50 manifest-valid inputs were exported successfully and independently opened using openpyxl; each passed strict known-value and automatic checks. All 10 manifest-invalid inputs were blocked, including the compressed bomb. Two valid clean-decoy controls (C02, HC02) were conservatively blocked by the independent known-value post-check; nothing was installed. Two successful held-out exports were empty due to intentional omissions. Both native Excel pivot input fixtures produced nonempty data-only outputs, with pivot caches discarded, but those new outputs were not opened in desktop Excel. These are scope-specific synthetic results, not a population accuracy or superiority claim.
