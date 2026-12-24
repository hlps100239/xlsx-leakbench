# Security policy

XLSX-LeakBench is an early-stage, local-only privacy candidate detector, known-value residual verifier, benchmark and conservative safe-copy sanitizer. Report issues affecting the latest supported development version; older versions may not receive fixes.

Use this repository's **Security** tab and [private vulnerability reporting](https://github.com/hlps100239/xlsx-leakbench/security/advisories/new) (enabled). If it is unavailable, open a public issue containing only a request for a private reporting channel—no exploit payload, real workbook, secrets, or personal information.

Include the affected version, a minimal synthetic reproduction, expected and actual verdict, and impact. Please allow time for assessment and coordinated disclosure.

The verifier does not execute macros or resolve external references. Its documented candidate detection and sanitation scope is intentionally bounded; it is not an antivirus, general guarantee of safe sharing, exhaustive PII detector, or secure-erasure utility. See [THREAT_MODEL.md](THREAT_MODEL.md) and [SPEC.md](SPEC.md). Never run untrusted spreadsheet files through desktop Excel merely to investigate a finding.
