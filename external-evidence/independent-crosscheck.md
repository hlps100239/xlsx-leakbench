# Independent cross-check of LeakBench 0.1.0

Applied the existing verifier to 8 original openpyxl fixtures and 16 actual outputs from two public tools. All 24 matched an independent exact-UTF8 ZIP marker check (16 LEAK, 8 CLEAN, no coverage gaps), under the stated synthetic scope. This is separate from the 36 curated fixture tests and independent of their generator. These simple markers do not exercise numeric/date normalization or coverage gaps.

Additional robustness observations from direct verifier API synthetic tests (21:17): backslash in value ID caused regex replacement error; invalid ISO date-like text caused ValueError; unpaired surrogate caused UnicodeEncodeError; 5000-digit marker caused ValueError; a value ID identical to the value leaked it in report output. These are local defects for review before release. Remediation should validate IDs and inputs, cap values count and length and input size, use literal regex replacement, reject ID/value overlap, and ensure no traceback or sensitive echo. No real secrets used.

