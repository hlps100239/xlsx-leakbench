# Independent third-party trial: Latenspect 0.14.0

Performed 2026-12-22 on Linux Python 3.12.16 using PyPI wheels and openpyxl 3.1.5. The test process had an isolated filesystem, empty environment, read-only input/runtime mounts and a separate output directory. Only synthetic workbook markers were involved.

Command: `latenspect clean INPUT.xlsx -o OUTPUT.xlsx --strip-metadata --remove-comments --no-config --format json`.

Results: 8/8 generated outputs opened; 8/8 preserved the two benign cells and reported original unchanged and verification complete. Of 7 planted markers, comments and document metadata were removed (2/7); visible cells, hidden cells/rows, defined names, and formula text retained their exact UTF-8 markers (5/7). This is expected for a narrowly scoped structural cleaner, not a general PII sanitizer. Do not imply that the remaining markers are bugs or that LeakBench performs sanitization itself. The synthetic control stayed clean. This exact-match check is separate from the LeakBench verifier and is limited to these simple ASCII markers; it is not a full safety guarantee.

See `latenspect-0.14.0-results.json` for package hashes, input/output hashes, and each result. Exact original/cleaned workbooks, CLI reports and generation code were preserved in the owner's private test archive (not published). The independent results must be explicitly labelled as a different held-out set, not as a run on the main 36 fixture suite.

