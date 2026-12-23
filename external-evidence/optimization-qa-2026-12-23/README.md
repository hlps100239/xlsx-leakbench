# Independent optimization follow-up

Exact optimized source `candidate_source_manifest_sha256` 84edbd65abfb4cd53525e57dbccf81a7be41d2a93c8525d63b04d96eab326b98; original final3 8ffb7a533d931c58b61a147fa21d68b5cb23f3689231260ccdd7273e0e2683d0. Per-source-file SHA values are included in the reports.

The previously sealed, unchanged 40 + 6 + 10 independent QA fixtures were re-run. **162/162 exact case invocations had identical outcomes** (same verdict, exit, scope classification, independent known and automatic target counts, formula/control preservation, reader reopen, changed-part counts, report echo and source mutation status). This is verified by `reports/exact-outcome-comparison.json`; 120 + 6 + 6 + 30 CLI calls, not 162 distinct files. All 9 collision/privacy-safety invariants, 5 opt-in policy invocations and Python audit observations reproduced. No new false CLEAN, unsafe output, report marker echo, source mutation, or independently observed preservation failure in the tested scope.

## Independent 102,000-cell stress observation

One additional run on the identical source workbook (not a repeated paired performance benchmark; no claim of hardware isolation). Each sanitize output independently had zero markers and control/formula preservation; discovery LEAK.

| Mode | Prior final3 single run | Optimized single run |
|---|---:|---:|
| discovery | 3,574.93 ms / 117.55 MiB | 1,944.63 ms / 115.49 MiB |
| known sanitize | 16,966.16 ms / 385.90 MiB | 10,231.40 ms / 141.63 MiB |
| auto sanitize | 17,352.86 ms / 385.88 MiB | 10,575.49 ms / 139.77 MiB |

The reduction in sampled peak RSS on automatic cleanup (~64%) and runtime (~39%) agrees in scale/direction with the separately measured developer paired three-repeat result. Do not extrapolate to all workbook sizes, all competitors, or unsupported binary/image remediation.

Reproduce with the original public QA generator/runner (same exact 40 sealed fixtures and 6+10 additional probes). All marker values are locally constructed fictional fixtures; no raw values or credentials are in this evidence bundle. Run with new directories:

```sh
python run.py --candidate /path/to/optimized --manifest /path/to/frozen/manifest.json --out optimized-main --mode all --repeat-performance 1
python run.py --candidate /path/to/optimized --manifest /path/to/frozen/regression/manifest.json --out optimized-reg-verify --mode baseline --repeat-performance 1
python run.py --candidate /path/to/optimized --manifest /path/to/frozen/regression/manifest.json --out optimized-reg-sanitize --mode known --repeat-performance 1
python run.py --candidate /path/to/optimized --manifest /path/to/frozen/types/manifest.json --out optimized-types --mode all --repeat-performance 1
python run.py --candidate /path/to/optimized --manifest /path/to/frozen/extra-perf/manifest.json --out optimized-extra --mode all --repeat-performance 1 --timeout 90
python safety_probe.py --candidate /path/to/optimized --out optimized-safety
python opt_in_probe.py --candidate /path/to/optimized --out optimized-opt-in
python audit_probe.py --candidate /path/to/optimized --out optimized-audit
```
