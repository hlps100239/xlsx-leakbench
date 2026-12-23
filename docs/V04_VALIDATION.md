# v0.4 integrated alpha validation (2026-12-23)

This records the integrated source, not a universal accuracy claim. The core source was independently developed, reviewed and tested on synthetic data in separate environments; public history and [provenance](PROVENANCE.md) preserve the original alpha milestones and the actual date of import. Never treat a scoped absence of a match as a privacy certificate.

## Integrated tests

- Core engine: 138 tests passed on the final revision, including 38 new v0.4 regressions.
- Integrated source: **168 tests passed**, no skips in the local Linux system-Python test run; actual OCR found the planted synthetic text. A separate hash-pinned build/developer-environment `tools/check.py --require-openpyxl` passed all checks (168 collected, one explicitly identified optional Pillow OCR fixture-generation skip). The other OCR sandbox test and all core spreadsheet tests ran in that environment.
- Original three fixture sets reproduce **60/60** expected file verdicts and **45/45** expected leakage locations. Workbook bytes remain unchanged; v0.4 manifest/report versions are updated.
- Packaging: built a wheel and source distribution from hash-pinned tools, installed the wheel in a fresh offline virtual environment, confirmed MIT package metadata, and smoke-tested generated fixtures, known-only sanitization, strict verification, combined preflight and opaque inspection entry points. Desktop GUI controller tests pass without requiring a display; actual visual platform support depends on Tk.
- Original desktop Excel/LibreOffice test evidence remains in [LOCAL_VALIDATION.md](../LOCAL_VALIDATION.md). Post-sanitization native Excel checks are a distinct compatibility test, not a claim that the structural checker proves general fidelity.

## Independent held-out safety acceptance

The [independent QA source and redacted records](../external-evidence/independent-qa-2026-12-23/README.md) freeze ground truth before candidate behavior was evaluated. The raw synthetic workbook archive (including deliberate malformed cases and fabricated key-shaped strings) is kept separately; the public recipes reproduce exact fixture digest evidence. On 40 independently authored workbooks:

| Measured result | Count |
| --- | ---: |
| Input oracle and independent reader checks | 40/40 |
| Known-only sanitized outputs verified to remove all planted targets | 26 |
| Known-only safe refusals (not counted as clean) | 14 |
| Automatic mode produced copies with no expected auto-target residue | 28 |
| Of those automatic outputs, no residual of *any* planted targets | 25 |
| Automatic safe refusals (not counted as clean) | 12 |
| Directly cleanable controls/cases succeeded in both modes | 18/18 |
| Expected automatic positives detected / explicitly incomplete | 32/33 + 1/33 |
| Combined guard/opaque probe invocations | 39 |

Three automatic outputs retain intentionally manual-only unknown markers; supply known values when those values matter. Automatic recognition is not exhaustive. No unsafe output, original-input mutation or raw-target report echo was observed in the scored supported scope. All six separate adversarial cases refused sanitization; strict known-value checks found two leaks, three incomplete inputs and one malformed input (none falsely strict-clean). All ten separate regional/credential-format workbooks had verified safe outputs in both modes after fixing parenthesized phone matching and adding conservative NANP candidates. A separate nine-case filesystem safety set passed. The lossy/ambiguous-column and stale-constant-cache behaviors are explicit opt-ins, not normal successful-cleaning claims.

The independently tested combined `guard` covers compressed nested document text and PNG metadata as well as pixel-only raster text when an isolated OCR engine is available. Incomplete opaque structures remain blocking even if OCR recognizes a value. Root workbooks still require schema-aware detection. No binary or image remediation is silently asserted.

## Same 60-case competitor benchmark

Known-only sanitation with the *same preselected fictional known values* as the prior comparison, including 52 positive leakage cases and eight clean controls:

| Operation | Positive cases with all known residues cleared | Other positive outcomes |
| --- | ---: | ---: |
| LeakBench v0.4, verified safe copy | 38/52 | 14 intentionally no-output/refusal |
| mask-engine 0.2.1 XLSX component, injected exact test detector | 32/52 | 20 retained residuals |
| xlsx-tools-mcp 0.4.0, maximal supported structural cleaning | 11/52 | 41 retained residuals |

LeakBench produced 43/60 strict-clean copies, including five controls; three clean controls were refused under strict safety policy. All 43 outputs opened in an independent openpyxl reader; all 60 inputs were unchanged. Eight generated independent-suite outputs preserved their benign B2 cell and B3 formula. The original known-value verifier correctly classified all 60 inputs in this separate comparison (Anonymizer's exact literal helper = 50/60). The current comparison source and output hashes are in [candidate results](../external-evidence/competitor-audit-2026-12-23/outputs/v04-known-copy-results.json). This is a selected same-corpus comparison, not a complete comparison of a competing UI, automatic neural detector or every possible workbook; refusal is explicitly not successful cleanup.

Reproduce the candidate with `python tools/compare_v04.py <pinned-v0.3-archive-or-clean-baseline-checkout> --report candidate-results.json` in an environment with the pinned optional openpyxl dependency. Pinned source, known-value comparator, and warm-latency methods are detailed in [the comparison evidence](../external-evidence/competitor-audit-2026-12-23/README.md). Timings include different scopes and natural run-to-run noise; no blanket statement that every operation is faster is supported.

## Genuine automatic-detector evidence

[A separate pinned comparison](../external-evidence/automatic-detector-audit-2026-12-23/README.md) ran the actual Taiwan pii-guard regex-only engine and actual Presidio small English model on the independent synthetic test cases. These are differently scoped configurations, not full default NLP stacks or full native XLSX sanitization systems. Extraction omissions were measured separately from detector misses. The results document exact known differences in recognition, XML extraction, semantic labels, performance and supported formats. On the independently authored nine-positive-format suite, LeakBench recognized all nine candidate files and correctly left the separate clean control unflagged. The evaluated Taiwan pii-guard regex-only configuration and Presidio English small-model configuration each recognized four of nine complete target spans at threshold 0.5; one Presidio GitHub-pattern match was a different semantic class. On the separately scoped QA workbook suite, LeakBench reported 32/33 expected auto-positive files and explicitly incomplete for one opaque file. pii-guard reported 9/32 non-hostile target occurrences using its official cell extractor; only ten target occurrences were extracted (9/10 recognized). Presidio with the common cell adapter reported 6/31 (6/9 exposed). With an independent diagnostic lexical XML adapter—not those projects' native XLSX feature sets—pii-guard and Presidio recognized 23/25 and 21/25 exposed targets respectively. No raw known target was supplied to their recognizers. These results should not be generalized to untested model configurations or languages. The larger Presidio bounded run excludes a case that hit the 300-second timeout; this observed limitation is not proof of a generally slower detector.

Local LeakBench consumes zero LLM tokens, as do many local competitors. No private data or cloud LLM inference was used.

## Equivalent known-value verifier performance

Independent sequential three-run wall-time medians and maximum sampled RSS on the same host and same fixture bytes (not startup-free classifier benchmarks):

| Corpus | v0.3 time | v0.4 final time | v0.3 RSS | v0.4 final RSS |
| --- | ---: | ---: | ---: | ---: |
| 100 rows | 171.09 ms | 138.42 ms | 19.71 MiB | 21.99 MiB |
| 3,000 rows | 231.97 ms | 255.26 ms | 28.23 MiB | 30.79 MiB |
| 15,000 rows | 734.11 ms | 854.93 ms | 63.45 MiB | 64.61 MiB |
| 102,000 cells | 2,009.62 ms | 1,763.77 ms | 117.24 MiB | 117.36 MiB |

The early v0.4 prototype used 213.39 MiB on the 102,000-cell fixture. The final v0.4 reduced that peak by roughly 45%, and the final known verifier was about 12% faster than v0.3 on that one larger fixture, with essentially the same memory. Other workloads are mixed. A 300,000-member hostile archive was explicitly refused at preflight in about 148 ms and 23 MiB in the regression trial, compared with about 1.9 seconds and 194 MiB in an early v0.4 snapshot. Safety refusal performance and ordinary workbook throughput are different metrics. On a separate final3 new-function run with 15,000 rows, median discovery was 1.762 seconds and auto sanitization 7.528 seconds, with 65.06 MiB and 187.73 MiB sampled peak RSS respectively. At 102,000 cells, one successful auto-sanitize trial took 17.353 seconds and 385.88 MiB; known sanitize took 16.966 seconds and 385.90 MiB. This substantial cleanup-memory cost is an explicit optimization target, not a best-performance claim. See [paired performance and exact commands](../external-evidence/independent-qa-2026-12-23/PERFORMANCE.md).

## Outstanding limitations

Some supported-workbook transformations must refuse input instead of changing links, formulas, referenced names, opaque data, or numerical semantics. Name/address recognition is contextual or selected-column based, not universal. OCR remains best-effort, English-oriented, and only supported in an appropriately isolated Linux environment. Hosted GitHub Actions remain inactive because the publishing credential lacks workflow-file permission; the exact CI template is in `docs/ci/ci.yml`. Local test reports are not hosted CI attestations.

All public evaluation evidence packages were scanned for private workstation identifiers and credential-like literals before integration; the source-only QA recipes generate key-shaped fixtures locally. Historical evidence remains byte-identical to the curated archives; the independent new candidate results are recorded separately. Recreate the comparator inputs directly from the public pinned source commit with `python tools/prepare_comparator_from_public.py <clean-v0.3-checkout> --out <new-disposable-directory>` if the original sealed archive is unavailable.

## Actual native Excel reopen of sanitized v0.4 outputs

Independent Claude review on desktop Microsoft Excel 16.0.20625.20254 opened three sanitized synthetic files (Excel-authored pivot cache, shared string, data-validation prompt) read-only in two isolated new Excel instances, with macros, events and external updates disabled. All three opened without observed repair label, open error or newly created repair log. The native pivot total remained 107 before refresh, after refresh, and after clearing missing cache items; the planted marker never reappeared in pivot items or cells. The original sanitized output SHA-256 values were unchanged; no workbooks were saved. The table-header case was refused by sanitization and is not counted as an opened file. See [pre-open strict verification](../results/native-v04-preopen.json) and [native reopen report](../results/native-v04-reopen.json). This is three specific outputs on one desktop Excel build, not universal compatibility.

## Profile-guided v0.4 optimization follow-up

The first successful v0.4 cleaner retained too many lexical nodes and repeatedly applied every recognizer to benign text. The optimized revision streams bounded per-cell/rich-string patch nodes, releases processed references and skips a regex only when a necessary literal or ASCII-digit precondition for that **unchanged** regex is absent. It still scans every cell and retains all independent post-verification and output checks.

Paired exact synthetic 102,000-cell P04 benchmark, three repetitions on the same host, workbooks and policy:

| Operation | Before | Optimized | Time reduction |
| --- | ---: | ---: | ---: |
| Discovery | 3.562 s | 2.031 s | 43.0% |
| Known-value sanitize | 19.237 s | 10.849 s | 43.6% |
| Automatic sanitize | 17.425 s | 11.150 s | 36.0% |

Peak sampled RSS for known sanitize was 385.67 → 141.63 MiB (63.3% lower); automatic sanitize 385.88 → 139.78 MiB (63.8% lower). These measurements compare the prior implementation and the same task, not every competitor. Source and test details are in [optimization report](OPTIMIZATION_V04.md) and [independent QA](../external-evidence/optimization-qa-2026-12-23/README.md). The independent rerun reproduced identical 162/162 outcomes (verdicts, exits, residuals, preservation and report/input safety), plus 10,192 exact ordered synthetic recognition comparisons matched. The standalone optimized core passed 147 tests. A separate independent P04 run confirmed 10.575 s and 139.77 MiB for automatic sanitation. Unsupported and ambiguous cases still refuse output.

## Final integrated optimization and explicit lossy data view

The combined optimized core, guard, opaque scanner, desktop controller and corrected data-only export collected **198 tests**; the local system-Python run passed all 198, including an actual OCR match. The separate hash-pinned developer checker also passed (198 collected, one clearly identified optional Pillow test-generation skip). After optimization the same 60-case known-only comparator was rerun: 60/60 input verdicts correct, 38/52 positive strict-clean copies, 14 refused positives, five strict-clean controls and three refused controls; all 43 outputs readable, all 60 source files unchanged. See [optimized candidate results](../external-evidence/competitor-audit-2026-12-23/outputs/v04-optimized-known-copy-results.json).

The optional [data-only fallback](../DATA_ONLY.md) explicitly discards source parts, formulas, hidden cells, charts, styling and ambiguous values instead of pretending that an unsupported full-format cleanup succeeded. The corrected agent unit suite passed 20/20 (including a split sensitive string crossing a bounded window and dense 3,000/15,000-row probes). On the original 60 fixture set, 48/50 valid inputs produced independently verified outputs and all 10 invalid inputs refused. Two valid decoys conservatively refused; two exports were intentionally empty, so successful delivery and utility are not equivalent. Separate independent data-only QA confirms the 40 frozen cases: known+auto produced 37 nonempty all-target-clean copies with three hostile inputs refused; auto mode produced 36 nonempty all-target-clean copies with one arbitrary manual-only unknown still present, and three hostile inputs refused. The independent supplemental 13/13 checks specifically verified that both fragments of a known adjacent split candidate were omitted while an unrelated control remained. These are **lossy views**, not 37 full-format sanitized originals.

The corrected data-only mode was further independently verified over 56 frozen synthetic workbooks across 112 known+auto and automatic-only invocations: 95 nonempty outputs with zero of all planted target values, two auto-only arbitrary unknown/ambiguous manually-known marker cases retained (not a success), and 15 safe refusals. All 13 supplemental checks passed, and the dense 3,000-row and 15,000-row workbooks retained their independently checked permitted visible data with zero target residue. The [initial findings](../external-evidence/data-only-qa-initial-2026-12-23/README.md) and [corrected final independent rerun](../external-evidence/data-only-qa-final-2026-12-23/README.md) are both preserved rather than deleting unfavorable results. No unsupported object is silently copied.
