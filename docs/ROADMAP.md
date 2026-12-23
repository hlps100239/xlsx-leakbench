# Roadmap

The current v0.3 project is a known-value verifier and benchmark, not a comprehensive sanitization tool. Priorities for future releases:

1. Expand independent, version-pinned competitor adapters and publish precision, recall, wall time, peak memory, input size and coverage on the same fixtures.
2. Add opt-in local discovery of previously unknown PII and credentials. Measure false positives and missed values separately, with region-specific synthetic ground truth.
3. Evaluate safe output generation and independent rescanning without altering the original workbook. Measure semantic and formatting preservation; report unsupported surfaces explicitly.
4. Extend coverage to embedded documents, images/OCR and binary formats with strict resource bounds. Unknown coverage should not silently count as clean.
5. After the owner chooses an open-source license and publishes, run hosted CI and produce verifiable release hashes/build provenance.

These are proposed milestones, not implemented features; security and accuracy claims must follow evidence.
