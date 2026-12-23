# Independent performance observations

All benchmark inputs are the same SHA-pinned synthetic files. Each known-value verifier result below is the median of three sequential subprocess invocations, with max sampled process-tree RSS (10 ms sampling). Timings include process start; host load and interpreter variation are uncontrolled, so do not overstate small differences.

| Case (rows / data cells) | v0.3 verify ms | v0.4 final3 verify ms | v0.3 peak MiB | v0.4 final3 peak MiB |
|---|---:|---:|---:|---:|
| P01 (100 / 300) | 171.09 | 138.42 | 19.71 | 21.99 |
| P02 (3,000 / 9,000) | 231.97 | 255.26 | 28.23 | 30.79 |
| P03 (15,000 / 45,000) | 734.11 | 854.93 | 63.45 | 64.61 |
| P04 (34,000 / 102,000, extra probe) | 2009.62 | 1763.77 | 117.24 | 117.36 |

All strictly detected the known seeded value; no report echoed it. The release has mixed speed results, not a universal speed improvement. P04 was approximately 12.2% faster with essentially unchanged RSS in this paired sample. P02/P03 were slower. New initial v0.4 had 213.39 MiB on P04, then optimized final3 used 117.36 MiB (about 45% less than that initial implementation). The 300,000-member hostile ZIP rejected safely in one final3 strict verify run in 172.58 ms and 23.24 MiB, whereas the earlier snapshot took ~1.90 s and 194.16 MiB. This reflects early ZIP envelope admission control, not broad scanner throughput.

Raw row-level metrics and source hashes: [reports/paired-v03-verify.json](reports/paired-v03-verify.json), [reports/paired-final3-verify.json](reports/paired-final3-verify.json), [reports/paired-v03-extra-verify.json](reports/paired-v03-extra-verify.json), [reports/paired-final3-extra-verify.json](reports/paired-final3-extra-verify.json).

## Distinct new capabilities: discovery and sanitization

These are not compared to v0.3 (which lacks these features). Three-run median/max sampled RSS for P01-P03; P04 is an explicitly single extra run.

| Case | Discover ms / MiB | Known sanitize ms / MiB | Auto sanitize ms / MiB |
|---|---:|---:|---:|
| P01 100 rows | 158.40 / 22.02 | 188.36 / 22.93 | 237.12 / 22.92 |
| P02 3,000 rows | 388.27 / 30.02 | 1423.69 / 55.13 | 1574.31 / 55.35 |
| P03 15,000 rows | 1761.97 / 65.06 | 7420.66 / 187.73 | 7528.21 / 187.73 |
| P04 102,000 cells (one run) | 3574.93 / 117.55 | 16966.16 / 385.90 | 17352.86 / 385.88 |

All four workbooks detected their planted target; each sanitization produced a valid copy, with zero independent target residue and control formula/style preservation. The 102k-cell cleanup's memory remains substantial; this is a performance improvement target. See [reports/final3-discover-sanitize-perf.json](reports/final3-discover-sanitize-perf.json) and [reports/final3-102k-extra-discover-sanitize.json](reports/final3-102k-extra-discover-sanitize.json).
