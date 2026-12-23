# Development provenance

This document was prepared on 2026-12-23 from preserved project artifacts and development records. It is a retrospective, not a claim that Git history already existed on those dates. The GitHub repository was created before the first source import; subsequent commit timestamps should reflect the actual commit date.

## Authorship and attribution

XLSX-LeakBench is an independently developed personal side project directed by the repository owner. The owner commissioned the work, selected the problem and quality criteria, and directed the iterative development. Implementation and testing were AI-assisted using Claude Code and ChatGPT; do not represent every line as manually written by the owner. The source tree contains the verifier, synthetic fixtures, test harnesses and benchmark documentation developed for this project. The comparison harnesses query or run pinned upstream implementations for evaluation; those projects are not claimed as original work and their implementations are not vendored into the source tree. See [COMPETITORS.md](../COMPETITORS.md) and [external-evidence](../external-evidence/).

## Evidence of iteration

The original archived bytes are preserved locally. Their SHA-256 fingerprints were measured on 2026-12-23:

| Preserved artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| v1-2026-12-22.zip | 120759 | 3a7dca9b1491888a38d08d1d34c4b7c99838e7e86bbc753576d6ef8887828011 |
| v0.2.0-before-v0.3.zip | 1249061 | fa8a9ffbeedb1489910a027075a786e81020742062adac74f943010a3447d283 |
| XLSX-LeakBench-0.2.0-release-candidate.zip | 316207 | 2787642bf8529789c131f0b0c7895fd1bd16cc922f2e13457c2ed208c3a1dfbd |
| XLSX-LeakBench-0.3.0-preflight.zip | 386846 | 2a6795e2f46bea593b2cce53e024011146ef73a5885533bafd17356ef8b29fc7 |
| XLSX-LeakBench-0.3.0-release-candidate.zip | 393561 | 1b755e9fed232ea9086a6845390e8be55c6733fe44d60ad3081e9854f0bf5fcc |

The last archive has 136 source/evidence members. All 136 matched the local files byte-for-byte before this documentation pass. These fingerprints support integrity and historical review; without an independently timestamped publication or signature they cannot independently prove a creation date, legal ownership, or the absence of all copied code.

### Timeline

- **2026-12-22:** Define a narrow known-value residual verifier rather than another generic anonymizer. Initial synthetic corpus and parser baseline; v0.2 adds independent openpyxl fixtures, evaluator and reproducible results. See the original first-run evidence retained in `results/heldout-first-run/`.
- **2026-12-23:** Extend the independent corpus with desktop Excel-authored PivotTables; diagnose and fix blind spots, report safety, matching semantics and scan limits. Preserve the initial Excel oracle correction, independent comparisons, and verification results. The final v0.3 candidate includes 100 tests, 60 fixture verdicts and 45 expected locations.
- **2026-12-23:** Prepare public repository materials and verify the prior candidate archive against the checkout; the owner subsequently authorized MIT licensing and public source import on 2026-12-23. The first commit is an honest import of existing work, not a retroactively manufactured history.

See [development log](log/), [CHANGELOG](../CHANGELOG.md), [LOCAL_VALIDATION](../LOCAL_VALIDATION.md), [COMPARISON](../COMPARISON.md) and [SPEC](../SPEC.md).

## Reproducibility and privacy

Run `python tools/check.py` from a clean checkout; use pinned optional dependencies to regenerate the held-out corpus and run all tests. The public repository is to contain synthetic workbooks and sanitized reports only. Private raw development conversations, local settings, API keys, account identifiers and backup bundles must stay private. Historical commit imports, if made, must be labeled honestly with their actual import dates. Signed commits can later authenticate their signer, and GitHub build attestations can bind a build to a commit; neither proves who manually wrote the source.

The [source evolution manifest](provenance-manifest.json) records per-file source SHA-256 digests for each archived milestone and the added, modified and removed code files. It permits an independent reviewer with the original archives to verify the exact revisions.

## Public commit history and v0.4 integration

The actual first public source import is [`bc31c2f`](https://github.com/hlps100239/xlsx-leakbench/commit/bc31c2fb99b86653e9c8268e70226c3a24d1fa54) (2026-12-23), explicitly labeled AI-assisted. The independent fresh Windows checkout exposed line-ending normalization that broke fixture byte regeneration; the real remediation is [`9d43719`](https://github.com/hlps100239/xlsx-leakbench/commit/9d43719ed02af44eb52ce2d71735de655b65fad7), verified after a new remote download. The hosted CI workflow permission was not granted; the exact CI file is preserved as a template, rather than claiming a run that did not happen.

The next milestone integrated a preserved engine final3 delta (`593b8257def91665241fec09fa2db7134128df3f0cdfc73c691a2129a8165400`), an independently tested opaque-inspection delta (`7f5fb0b7b82fcdedfa141b6d14aa9f729d30af6d84dd0427ef3345710c5c8b60`), and independently authored project guard/UI/driver code and benchmark harnesses. The source evolution manifest records hashes of the integrated code and tests. The [independent validation report](V04_VALIDATION.md), curated competitor evidence and preserved intermediate failure reports document actual changes and testing, not backdated history. Contributors should credit upstream libraries and comparison implementations under their own licenses; no upstream implementation was imported into the product code.

The integrated v0.4 engine and test evidence were published as actual source commit [`59599b2`](https://github.com/hlps100239/xlsx-leakbench/commit/59599b2fdfd15c022f6c5b4a3a7c054a49e08fbc); independently observed native Excel reopen was committed as [`c8ad55b`](https://github.com/hlps100239/xlsx-leakbench/commit/c8ad55b0232b4f4bc02fe29df92a57b7d1be5ad6). The performance follow-up is based on a separately sealed seven-file optimization delta (SHA-256 `ec8af24a7dbeca4a2203302c54eea5a08003aa990f7ef13e226cfa110ed23de3`) and independent redacted acceptance archive (SHA-256 `961dfa5a2010919db24a6aac59a3b1f31ee866d301656bf5d955019585798084`). These are measured artifacts, not fabricated author timestamps.

The final explicitly lossy data-only patch was sealed separately (SHA-256 `4b764409a1b32dcc4b6e71d13f1d2a8a5bdae924675192517b02ab7e8c639114`). The independent initial addendum (`fd0ef2e6c0bc0508f52b5b0edd0292f183799fd13be1becf31c09602f2c3331a`) records the split-fragment and dense-run limitations; the corrected final rerun (`65a7ba4f6f7b4522afd8ca8e7e1115fe5225aa2c1659c983cb094528c005cd76`) preserves 112 invocation results, including explicit unknown and refusal cases. This chronology demonstrates observed tests and their actual corrections rather than inventing past Git commits or concealing initial failures.
