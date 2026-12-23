# Independent lossy data-only fallback QA

This evidence is separate from the full-fidelity XLSX-LeakBench acceptance. It tests the optional data-only patch (SHA256 0d6a2f6e0c5f8ae5ca61dee4e51fe9d39eb9da68f125a2e8325923a16c6af1ac) over the exact final3 core code. Candidate per-file digests and source fixture manifest hashes are in the redacted reports.

## Independent criteria

No input mutation, no report marker echo, no original package elements carried into a fresh minimal ZIP except allowed generic workbook/relationship/content type/sheet structures, no original sheet names, only structurally visible ordinary cells of allowed types, no formula/caches, no styled/hidden data, no original comments/links/media/embedded data. Independently reopen the new package using openpyxl; compare output cells as a subset of raw source visible ordinary values, not full-fidelity preservation. The standard control source sheets have three expected retained cells and two intentionally omitted formula/style cells. Inspect all output ZIP members to find known and supported auto markers. Count empty, refused, and arbitrary-unknown retained outputs separately; never count those as nonempty verified all-target zero exports.

The 40 source fixtures and 6+10 separate adversarial/format probes are the earlier frozen independent QA corpus, not reproduced or changed for this fallback. For native Excel pivot cases, a preliminary oracle wrongly rejected style_id 3/4 assigned by openpyxl to default styles; the actual source XML has no explicit style attrs. Recomputed those identical output cells using raw source OOXML style/visibility attributes. The preliminary report is retained and corrected report is authoritative.

## Observed results

| Suite | Auto | Known values + auto |
|---|---|---|
| Frozen 40 | 34 nonempty all-target-zero exports, 1 unknown marker retained, 5 safe refusals | 35 nonempty all-target-zero exports, 5 safe refusals |
| Separate 6 adversarial regressions | 1 nonempty all-target-zero, 1 unknown ambiguous date serial retained, 4 safe refusals | 1 nonempty all-target-zero, 5 safe refusals |
| Separate 10 formats | 10 nonempty all-target-zero | 10 nonempty all-target-zero |

Across 93 produced outputs all were minimal ZIPs, independently opened, and each visible ordinary value was a subset of source (no input mutation, report echo, or standard control loss). Auto-mode unknown-marker outputs are not claimed safe. The five frozen refusals include ZIP ratio, traversal, duplicate member, plus two normally readable 3k/15k row files hitting joined-text-run limit: an honest functional limitation. Unrelated malformed optional XML/DTD components were never parsed and were omitted; required malformed worksheet XML was safely blocked.

Supplemental 13 tests: hidden and veryHidden, zero-width/height, boolean/numerics, literal formula-shaped string not executed, styled value omission, no links/comments, intentional empty conditional-format output, explicit column omission, atomic no-overwrite/same-path/hardlink/symlink/dangling link, marker-bearing output filename refusal and input filename no echo, required malformed XML, missing file. **12/13 invariants passed.** In D05 a known sensitive value split across adjacent cells was eliminated as an exact full value but its first benign-looking fragment remained after the individually recognized second fragment was dropped. The documented whole joined-run-removal guarantee is too strong for this ordering. Do not treat that as a successful whole-run omission. This independent evidence explicitly preserves the finding for follow-up.

The feature only makes a reduced view of documented ordinary grid scope, never a full-fidelity sanitized workbook or proof of arbitrary unknown PII absence. All synthetic fixtures only. No real user files, credentials or any network use. Comparative timing, actual desktop Excel reopening, and visual rendering completeness are not asserted by this test.

## Re-run

Obtain the independent QA source generator and make its frozen fixture directory locally (read its README; use the pinned baseline workbook bytes). Set `QA_ORACLE_DIR` to the directory containing its `run.py`. The manifest arguments point to the generated fixture directories. Use a new result directory each time.

```sh
export QA_ORACLE_DIR=/path/to/independent-qa-source
python run_data_only_qa.py --candidate /path/to/data-only-checkout --manifest /path/to/generated/manifest.json --out data-only-main
python run_data_only_qa.py --candidate /path/to/data-only-checkout --manifest /path/to/generated/regression/manifest.json --out data-only-regression
python run_data_only_qa.py --candidate /path/to/generated-data-only --manifest /path/to/generated/types/manifest.json --out data-only-formats
python supplemental.py --candidate /path/to/data-only-checkout --out data-only-supplemental
```

Only generators and redacted reports are retained in this public source package; raw synthetic marker fixtures are separately saved in the user's QA archive.
