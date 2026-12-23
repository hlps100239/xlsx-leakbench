# v0.4 engine local validation and provenance

Date: 2026-12-23. This report records the local engine development and validation; independent held-out, wider competitor and native Excel compatibility checks are separate.

## Decisions and evidence

- **Problem:** an Excel workbook may retain a value in hidden cells, comments, caches, metadata, XML extensions or ZIP structures. A known-value benchmark alone is not an everyday privacy tool.
- **Attempted direction:** preserve the known-value verifier while adding deterministic local candidate recognition and conservative lexical XML changes; refuse transformations that cannot be independently verified. This avoids rewriting all XML through a generic workbook library.
- **Corrections made in testing:** typed color and internal GUID false candidates, source-controlled CLI error echo, untyped date serial ambiguity, case-mismatched relationships, literal formula concatenation, ZIP member-count allocation and local-offset ambiguity, per-cell memory allocation, formatted-digit exact matching and multi-separator normalization, and metadata/encoding handling. See tests/test_v04.py.
- **Outcome:** all 138 local unit tests passed with optional openpyxl/lxml checks enabled (38 v0.4 tests, 100 inherited tests). The original three benches reproduce 60/60 verdicts and 45/45 seeded locations, no unexpected findings or attribute mismatches. Original workbook/values bytes match regeneration; only the generated manifest version was updated. Existing v0.3 results remain in the historical source archive/commit.
- **Security/utility:** automated output never overwrites the original, or publishes an incomplete candidate. Exact surrounding text and unchanged OOXML member bytes are tested. Unsupported structures and ambiguous automatic candidates are safe refusals, not successful cleanup. The new commands do not claim exhaustive PII detection.

## Reproducibility

    python tools/check.py --require-openpyxl
    python tools/privacy_bench.py --rows 1000 10000 --repeats 3 --out results/v04-privacy-bench.json

Observed in isolated Linux Python 3.12.16 (process wall time including startup; median of three runs, one fictional candidate, synthetic workbook):

| Cells | Known-value verify | Auto discover | Safe sanitize-copy |
| ---: | ---: | ---: | ---: |
| 3,001 | 205.89 ms | 256.73 ms | 679.75 ms |
| 30,001 | 656.15 ms | 1,219.99 ms | 5,820.59 ms |

These measurements do not establish relative speed against competing tools or real confidential workbooks.

An offline, no-dependency wheel build and fresh virtual-environment installation succeeded; the installed CLI (outside source tree) independently verified a synthetic parenthesized phone format as LEAK, sanitized a known-only copy, then verified the copy as CLEAN in strict mode. Wheel SHA-256: 1978e35d9215f3906f96bf6d1f0964d53ccd350947b514c53eba63d575c29c05, 68,512 bytes. This standalone engine wheel predates the integrated public repository packaging and is not an assertion of the eventual release artifact's digest.

No real user workbook, actual credential, raw conversation or machine-private configuration was used in any test, benchmark or public report. Relevant commands, implementation and exact surface/refusal matrix are in [PRIVACY_V04.md](PRIVACY_V04.md), [tests](../tests/test_v04.py) and [timing evidence](../results/v04-privacy-bench.json).
