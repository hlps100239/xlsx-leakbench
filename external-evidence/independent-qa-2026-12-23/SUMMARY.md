# Independent acceptance evidence (v0.4 final3)

This is not an assertion of universal privacy or that the project is the best on GitHub. It is a continuous independent QA record against documented contracts and synthetic inputs, separate from the developer unit suite.

## Final functional outcomes

| Independent suite | Result |
|---|---|
| 40 frozen workbook case truths | 40/40 manifest + independent reader/placement checks |
| Auto discovery | 32/33 expected-positive files flagged; one compressed embedded document returned INCOMPLETE, not CLEAN; clean decoy CLEAN |
| Known-value sanitize | 26 copies independently verified zero all-oracle markers; 14 safe refusals |
| Auto sanitize | 28 outputs with zero automatic-scope target residues; 25/28 also zero *all* markers; 3 manual-only unknown name/identifier cases retain arbitrary markers; 12 safe refusals |
| Positive direct-cleanable files | 18/18 succeeded in both sanitizer modes |
| Additional format suite (10) | 9/9 expected-positive files detected + clean control CLEAN; 10/10 outputs had zero all-target residues in each mode |
| Separate regression suite (6) | 2 strict LEAK, 3 INCOMPLETE, 1 MALFORMED; zero known-positive false CLEAN; all six sanitize runs refused safely |
| Collision / privacy-safe error probes | 9/9 invariants passed; no overwrite, mutation or report echo |
| Ambiguous column opt-in | Both personal-looking and benign-context Name/Account/Address headers default-refused; explicit opt-in cleans both, so do not enable blindly |
| Constant stale formula cache opt-in | Removed planted cache-only marker, formula/control preserved |
| Integrated guard/opaque (39 invocations) | Nested compressed workbook and PNG metadata known/auto found; pixel-only OCR known/auto found; no-OCR INCOMPLETE+blocked; malformed/opaque risk/gaps block; clean decoy unblocked |
| Runtime local-only audit | Discovery and successful sanitize made zero Python audit-observed socket, URL, or subprocess attempts with credentials/proxies removed. OS-level ptrace unavailable, not bypassed. |

No unsafe produced output, raw marker echo or input mutation occurred in the final scored core 40/6/10 suites, under the documented oracle and recognition scope. A safe refusal does not count as successful remediation. An unknown arbitrary name needs explicit configuration or values list; a detected risk may need manual remediation. Opaque nested documents and image metadata/OCR are inspected by the integrated guard; automatic safe cleanup of those unsupported binary surfaces is not asserted. Only known-value fixture comparisons are comparable with earlier known-value versions.

The independent iteration caught actual faults: ubiquitous structural numeric style false positives, a schema GUID falsely classified as a card, false CLEAN from date/relationship/style ambiguity and constant-formula concatenation, high memory on huge central directories, and missed exact parenthesized phone strings. The intermediate reports retain those failures. The final-patched reports rerun the same frozen cases; additional format test inputs remain separate from the original holdout.

Detailed timing evidence is recorded separately. Resource limits, error paths, unsupported files, and true release readiness remain explicit.
