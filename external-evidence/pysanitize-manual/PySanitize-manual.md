# PySanitize manual verifier comparison

Pinned upstream: [LyoAI/PySanitize, commit 3c7d91be0475d4364b7d148a002e475cad6d5239](https://github.com/LyoAI/PySanitize/tree/3c7d91be0475d4364b7d148a002e475cad6d5239). The documented `verify_redaction_xlsx()` is a manual, whitespace-free literal-value audit, not the cleaner or a detector of unknown PII. We isolated the exact upstream function (AST extraction, unchanged implementation and its two constants) and imported its unchanged `ValueMatcher`. This avoids unrelated LLM/MinerU dependencies. No package-wide or UI test is implied.

## Same LeakBench 0.2 fixture bytes and known values

| Tool | Expected leaks found | Expected controls negative | Total binary agreement |
|---|---:|---:|---:|
| LeakBench 0.2 (previously independently reproduced) | 41/41 | 6/6 | 47/47 |
| PySanitize manual verifier | 29/41 | 5/6 | 34/47 |

Only structurally valid fixtures with a binary expected LEAK/CLEAN verdict are counted. Eleven malformed, unsupported, or incomplete cases are excluded, not counted as PySanitize failures. Both tools receive the same known-value lists. PySanitize returns the first part for each value, so this table compares file decisions, not complete location coverage. The two tools intentionally have different matching semantics. LeakBench includes normalization, split rich text, date/number semantics and binary search; these are not guarantees of PySanitize's literal manual audit. The one positive reported on a control is the longer-number decoy; under raw substring semantics this is not a software bug.

PySanitize does detect the plain-text pivot shared-item fixture. It does not match the differently serialized numeric pivot record in this suite. This corrects any blanket claim that it cannot inspect any pivot cache.

## Independent, narrower cross-check

On the same 24 synthetic files (8 independently generated openpyxl originals, 8 Latenspect outputs, 8 data-deidentification outputs), exact ASCII marker membership in the ZIP parts was used as the oracle. PySanitize agrees on 24/24, as does LeakBench. Neither tool has an advantage on that narrow case.

Results are not a population estimate or proof of overall superiority. The 47 cases are intentionally selected to stress LeakBench's contract, and the independent trial covers simple ASCII markers only. No real PII or credentials were used. The source was reviewed before execution, run with filesystem-isolated read-only inputs, a clear environment, and output-only write access; network namespace isolation was not asserted. Original fixture SHA-256 values were checked. Timing is descriptive only, not a comparative performance benchmark.

Reproduction: fetch the two source files from the pinned revision above into a local source directory, preserving exact bytes; see the SHA-256 checks in the result JSON. Run `run.py SOURCE RC_ROOT OUTPUT_DIR` (the directory contains the v0.2 fixtures and heldout manifests) with Python. The independent harness uses the same three input/output groups as the archived prior trials; its fixed mount paths are listed in the script. Full results are in the paired JSON files.
