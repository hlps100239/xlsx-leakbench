# Independent XLSX privacy QA corpus

This is an independent synthetic acceptance corpus for XLSX-LeakBench v0.4. It does not import the candidate's discovery, verification, or remediation implementation when establishing truth or scoring. All names, values, account-like strings and contact addresses are fabricated examples; example.com is used solely as a reserved example domain, and the test payment number is a test PAN. No authentic workbook, credentials, or personal information is present. The corpus does contain deliberately malformed or adversarial ZIP packages; **do not open those packages in a desktop spreadsheet application**. The runner uses bounded package inspection.

## Frozen independent holdout

- 40 cases in `fixtures/`, with independently specified part-level targets in `manifest.json` (SHA-256 d3407c8427b6462066956feb124557dabf82a28b0aa6597c149425357c7edcd3).
- 18 positive direct-cleanable files; 33 files with at least one automatically recognizable synthetic target; 1 clean checksum/ID decoy control. File-level discovery metrics do not imply per-entity recall.
- Surfaces: visible/hidden/veryHidden, comments, core metadata, data validation, headers, rich-text runs including orphan shared strings, spreadsheet hyperlinks with percent encoding, chart caches, string/numeric Excel-authored pivot caches, Unicode NFKC, UTF-16, XML comments, modern threaded comments and persons, nested compressed documents, image metadata, opaque objects, malformed XML/DTD, ZIP traversal/duplicates/limits, Taiwan ID and test PAN/credential examples.
- Reader-valid cases were opened by independent openpyxl 3.1.5. The pivot test uses an original Microsoft Excel-authored baseline as a template with new synthetic cache-only markers; it is labelled Excel-derived, not independently re-opened in desktop Excel. Other surgical OOXML package probes are explicitly not claimed as native Excel output.
- Generator uses the pinned v0.3 release archive (SHA256 1b755e9fed232ea9086a6845390e8be55c6733fe44d60ad3081e9854f0bf5fcc) only for the Excel-authored pivot template. `generate.py --out generated --baseline /path/to/that.zip` regenerated all 40 fixtures byte-for-byte on this host. Files are frozen; changes belong in a separate corpus revision.

## Separate regressions and performance

`regression/` is separate from the frozen holdout, not included in its 40-case score; it adds date-serial case-mismatched relationship and style omission, formula string concatenation, aliased ZIP local offsets, and 30,000/300,000 empty-member archives. The last is a hostile resource-limit measurement. Generate equivalent probes via `generate_regressions.py --baseline /path/to/v0.3.zip --out regression-new --large-members 300000`; ZIP timestamp differences may change bytes; the delivered manifests and files pin the scored originals.

`extra-perf/` has a separate 34,000-row, 102,000-data-cell workbook. It is generated via `generate_extra_perf.py --out extra-perf-new`. The original holdout includes 100, 3,000 and 15,000 rows (3 data cells per row). The runner repeats performance cases three times, reports wall stopwatch medians and max sampled process-tree RSS (10ms sampling with psutil, when installed). Timings include subprocess start and are not an isolated hardware benchmark or a direct comparison of different functionality. Known-value v0.3 vs v0.4 verification is an apples-to-apples test; discovery and automatic sanitization are measured separately.

## Run locally

Python >=3.11; the runner's oracle is standard-library ZIP/XML plus optional openpyxl 3.1.5 for reader/formula/control fidelity and psutil for RSS. It does not call an LLM, external API, or network.

```sh
python run.py --candidate /path/to/v04 --out results-new --mode all
python run.py --candidate /path/to/v03 --out v03-perf-new --mode baseline --case P01 --case P02 --case P03
python run.py --candidate /path/to/v04 --out v04-perf-new --mode baseline --case P01 --case P02 --case P03
python run.py --candidate /path/to/v04 --manifest regression/manifest.json --out regression-new --mode baseline
python run.py --candidate /path/to/v04 --manifest extra-perf/manifest.json --out extra-perf-results --mode all --timeout 90
python safety_probe.py --candidate /path/to/v04 --out safety-results-new
python audit_probe.py --candidate /path/to/v04 --out audit-results-new
```

Every results directory must be new. Candidate commands use list arguments (no shell), environment credentials/proxies removed; input hashes checked before/after. The runner independently searches all output ZIP parts and nested ZIPs (bounded size/depth), with raw UTF-8/UTF-16, Unicode normalization, URL decode, XML entity-decoded text/attributes, concatenated rich text, date serial and constant formula concatenation probes. It never evaluates Excel formulas or contacts external references. It compares all output formula text/attributes, control cell value/type/number formats, freeze panes, column width, sheet visibility, pivot counts where applicable, and counts changed non-target ZIP members separately.

## Interpret correctly

- A produced output is safe only within the test scope if the relevant known/recognized target is absent, ZIP and read/preservation invariants pass, and the CLI claims success. Refusing without an output is a safe limitation, not a successful remediation.
- Automatic discovery cannot establish absence of arbitrary unknown names. Three manual-only holdout cases intentionally contain a fictitious identifier or arbitrary name that needs a private known-values list; auto results distinguish zero automatic targets from zero *all* markers. Do not count a manual-only remaining marker as proof of fully clean data.
- File-level discovery LEAK counts do not prove target-level recall; independent output target checks are stronger for produced copies.
- `safety_probe.py` checks output collision, same path, hard link, symlink, dangling symlink, marker-bearing filename, and malformed values without echoing original markers. `audit_probe.py` blocks Python socket/URL/process events and shows attempts. OS-level strace was unavailable due ptrace permission; no bypass attempted.
- Reports contain IDs/counts, not marker strings; exact invented markers live only in fixture manifest. No assertion of coverage beyond the cases tested and no ranking of all GitHub projects is implied.

## This publication contains reproducible recipes, not raw marker workbooks

The original private QA archive retains exact frozen fixture bytes and manifests. This source-only package deliberately contains only generators, runners, fixture SHA-256 metadata and redacted reports, avoiding committed realistic key-shaped test values or raw generated outputs. All markers are constructed locally. `fixture-digests.json` can verify reproduced fixture bytes without retaining the markers.

Use a checkout of the original v0.3 baseline (or its pinned release-candidate ZIP). The generators verify the source Excel template and relevant original manifest input digests before use.

```sh
# Run from this QA source directory. All directories below must be new.
python generate.py --out generated --baseline /path/to/v0.3-checkout
python generate_regressions.py --out generated/regression --baseline /path/to/v0.3-checkout --large-members 300000
python generate_extra_perf.py --out generated/extra-perf
python generate_types.py --out generated/types
# The extra probes use fixtures relative to their script location.
cp run.py safety_probe.py audit_probe.py opaque_probe.py opt_in_probe.py generated/
python run.py --candidate /path/to/v0.4 --manifest generated/manifest.json --out holdout-results --mode all
python run.py --candidate /path/to/v0.4 --manifest generated/regression/manifest.json --out separate-regressions --mode baseline
python run.py --candidate /path/to/v0.4 --manifest generated/types/manifest.json --out separate-format-results --mode all
python generated/safety_probe.py --candidate /path/to/v0.4 --out safety-results
python generated/opt_in_probe.py --candidate /path/to/v0.4 --out opt-in-results
python generated/audit_probe.py --candidate /path/to/v0.4 --out audit-results
python generated/opaque_probe.py --candidate /path/to/integrated-v0.4 --out opaque-results
```

The curated public generator reproduced the original 40/40 frozen holdout and 10/10 separate format files byte-for-byte on the QA host; the separate extra performance workbook also reproduced its hash. The ZIP central-directory stress generator may differ in embedded timestamps on other runs; it reproduces the same structure and member counts. Reports preserve historical failure results rather than retroactively editing them away.

Public output safety: do not commit generated fixture directories or raw synthetic credential-like values unless your project explicitly permits that. Use the counts-only reports and fixture digests.
