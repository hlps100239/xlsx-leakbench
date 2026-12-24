# Roadmap

The v0.4 alpha expanded the original independent benchmark into a local discovery, conservative safe-copy redaction, strict verification, and structural/opaque preflight suite. Current coverage and limits are specified in [PRIVACY_V04.md](PRIVACY_V04.md) and [OPAQUE_INSPECTION.md](../OPAQUE_INSPECTION.md).

Current priorities after v0.6:

1. Extend type-specific, statistically powered independent accuracy datasets and competitor adapters; keep runtime, memory, refusal and false-positive metrics separate.
2. Improve optional local name/address/organization recognition across languages without cloud-model dependence; compare against strong offline recognizable baselines.
3. Expand safe formula/reference-aware transformations, typed pivot records and complex chart/data-model preservation. Continue to refuse unsafe output instead of silently changing workbook logic.
4. Extend platform-appropriate local OCR and opaque-format decoders under explicit resource/security bounds; never present OCR or raw byte scanning as complete semantic coverage.
5. Hosted GitHub Actions and checksummed tagged releases are active. Next: authenticated release attestations/signing, broader real Excel/LibreOffice validation, and independent novice usability tests.

These are proposed milestones, not claims of already implemented features.
