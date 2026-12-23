# Corrected data-only fallback: independent QA addendum

This is additive evidence; preserve the initial data-only QA report that documented a joined-fragment omission failure and dense-run refusals. The corrected module SHA256 is 038e99a77a2e606ae07c9892ec2b56ac68801a72b26b10b154af777433bd5463. It was tested over the independently tested optimized core; per-file candidate SHA256 and source fixture manifest hash are in each report. The original 40, 6, and 10 source fixtures and target ground truth were not changed. Source XML row and column lookups were indexed in a separate oracle copy to avoid quadratic traversals on dense outputs; criteria remain the same. Timing in the case reports is diagnostic only, not a controlled performance comparison (concurrent QA ran).

| Frozen suite | Automatic mode | Known + automatic mode |
|---|---|---|
| 40 main cases | 36 nonempty all-target-zero, 1 arbitrary unknown retained, 3 safe refusals | 37 nonempty all-target-zero, 3 safe refusals |
| 6 adversarial regressions | 1 nonempty all-target-zero, 1 ambiguous date serial retained, 4 safe refusals | 1 nonempty all-target-zero, 5 safe refusals |
| 10 formats | 10 nonempty all-target-zero | 10 nonempty all-target-zero |

Across 112 mode invocations: 95 nonempty verified all-target-zero outputs, two explicitly unknown-marker-retaining automatic outputs (not scored as successful), and 15 safe refusals. Every produced output was a fresh minimal package, independently reopened, ordinary retained values were a subset of the original visible structurally admissible grid, and standard controls were preserved. No unsupported/residual leak among documented supported cases, input mutation, or marker echo. Unknown PII cannot generally be ruled out.

The 3k and 15k dense cases now both succeed: respectively 9,003/9,000 and 45,003/45,000 retained ordinary cells in automatic/known+automatic modes. Each has zero target residue. D05 now omits both adjacent original fragments and the full merged target, retaining the one ordinary control. D04 retains the unrelated neighboring cell. All 13 supplemental invariants pass, including the intentionally empty conditional-format case, hidden and veryHidden grid, required malformed source refusal, and destination collisions. The scope is intentionally lossy ordinary grid only: no claim of preserving presentation, metadata, formulas/caches, images, comments, or opaque objects. Omission and refusal are not interchangeable with a safe full-fidelity sanitized file.

## Reproduce

Use the original independently frozen fixture generators and pinned baseline XLSX source fixture. The earlier QA evidence archive has provenance and generation instructions. Set QA_ORACLE_DIR to its directory containing run.py. From this addendum directory use fresh result folders:

```sh
export QA_ORACLE_DIR=/path/to/independent-qa-source
python run_data_only_qa.py --candidate /path/to/corrected-checkout --manifest /path/to/generated/manifest.json --out main
python run_data_only_qa.py --candidate /path/to/corrected-checkout --manifest /path/to/generated/regression/manifest.json --out regressions
python run_data_only_qa.py --candidate /path/to/corrected-checkout --manifest /path/to/generated/types/manifest.json --out formats
python supplemental.py --candidate /path/to/corrected-checkout --out extra
```

Synthetic fixtures only. This source/report addendum contains no raw workbook bytes or raw marker output. It is not proof of real Excel UI compatibility, complete unknown PII detection, or superiority to all GitHub repositories.
