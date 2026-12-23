# v0.4 optimization evidence

The goal is to reduce resource use without deleting safety checks. This is a comparison to the preceding v0.4 engine, not a claim about all workbooks or all competitors.

## Diagnosis and implementation

On a synthetic 102,000-cell workbook, an instrumented cProfile run took 42.302 s (profiling overhead included). The five ZIP scan calls consumed 29.709 s cumulatively; the lexical patch pass consumed 9.841 s, including 5.253 s in start-tag processing. The large worksheet created hundreds of thousands of lexical node objects retained until the entire part was parsed.

- Preserve the source file, XML lexical bytes outside intended edits, and the same rewrite visitor. On ordinary worksheet cells/rows and shared-string items, release completed lexical units promptly rather than retaining the full lexical tree. Exact hierarchy checks gate this optimization; other parts retain the full-tree fallback.
- Use compact nodes, lazy attribute offsets and quote-aware tag boundary recognition. Malformed/ambiguous input still fails closed.
- Avoid unnecessary pattern regex work only when a required digit/prefix/label is absent. Fast-path simple ASCII when there are no escape markers. Skip additional contextual-header traversal when no applicable fields are selected; primary scans still inspect every supported cell without sampling.
- Continue independent post-write package and residual checks and auto-discovery recheck. No reliance on skipping verification or on suppressing findings. Strengthen decoded joined drawing text handling.

## Paired local measurements

Sealed synthetic fixture P04: 34,000 rows, 102,000 populated cells, one planted target, 6,582,936-byte worksheet XML. File SHA-256 `fde6bc84e5fe9dc7f7c2d73560d2808c1abf95735d2294f4fc3ecaefd468c2a3`. The independent runner used the same Linux environment and identical input; three repeats per mode, baseline then optimized. Median end-to-end CLI wall time and maximum sampled process-tree RSS (10 ms samples, across the three repeats).

| Mode | Baseline time | Optimized time | Time reduction | Baseline peak RSS | Optimized peak RSS | RSS reduction |
|---|---:|---:|---:|---:|---:|---:|
| Discovery | 3.562 s | 2.031 s | 43.0% | 117.56 MiB | 115.59 MiB | 1.7% |
| Known-value sanitize | 19.237 s | 10.849 s | 43.6% | 385.67 MiB | 141.63 MiB | 63.3% |
| Automatic sanitize | 17.425 s | 11.150 s | 36.0% | 385.88 MiB | 139.78 MiB | 63.8% |

Both sanitizer modes produced independently readable ZIP workbooks with zero planted target residue, unchanged unrelated parts, preserved control cells/formulas, unchanged input and no target echo in reports. Discovery reported LEAK for the planted target. Exact results and source digests: [optimization benchmark](../results/v04-optimization-bench.json).

147 core tests passed. Nine new optimization-focused tests include bounded live lexical nodes, quote handling, malformed input, an intentionally faulty mutation caught by postchecking, mixed surface detection and encoded joined texts. A separate deterministic 10,192-case differential run compared all ordered recognition/variant outputs against the preceding engine; all were identical. This verifies preservation of recognition behavior for those cases, not the absence of bugs in the baseline. Reproduce with `python tools/recognition_equivalence.py --baseline <local-preoptimization-checkout> --out <new-report.json>`.

This workload does not establish speedups for every workbook. Fully parsed scan trees remain bounded by existing archive/XML limits; repeated verification is retained deliberately. Results are hardware- and input-dependent, and memory sampling is approximate. Real Excel compatibility, arbitrary unknown-name detection, encrypted/unsupported content and other threat-model limits are unchanged by optimization.

Only synthetic data was used; no user files, private identifiers, accounts, credentials, remote model calls or cloud processing dependencies are required by the engine.
