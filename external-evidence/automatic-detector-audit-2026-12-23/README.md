# Actual automatic PII detectors: supplementary evidence (2026-12-23)

This audit measures genuinely automatic detectors, not injected known-value detection. No target values are passed to detector APIs; only actual extracted source text. Held-out target labels are used solely after detection to score coverage. Separate scope from the previously published known-value verifier tests.

## Datasets, model choices, reproducibility

* Frozen 40-case independent synthetic QA corpus, manifest SHA256 d3407c8427b6462066956feb124557dabf82a28b0aa6597c149425357c7edcd3. 35 non-hostile/non-malformed cases, 32 automatically expected targets; five deliberately hostile or malformed workbooks excluded from upstream parser experiments. Manual-known-only values not scored as misses. Presidio full run hit the 300-second process timeout (exit 124), after completing all cases through P02 and while P03 was still processing. Separate bounded repeat excludes P03; denominator is 31, not 32. This is a measured timeout, not proof P03 cannot be processed under other settings.
* Separate ten-case independent structured-format probes, manifest SHA256 9fd0b596c0a587edadc38f9940191f3bea0ed867be6f9a95550dc765f70a841e. Nine positive targets and one benign control; not the original holdout.
* [pii-guard @ 988d75cc1fdcde987453e9ad015b18cc63f1d1c8](https://github.com/danyuchn/pii-guard/tree/988d75cc1fdcde987453e9ad015b18cc63f1d1c8), pyproject version 0.2.0, exact [official regex-only factory](https://github.com/danyuchn/pii-guard/blob/988d75cc1fdcde987453e9ad015b18cc63f1d1c8/src/pii_guard/hook_engine.py), official zh_core_web_sm 3.8.0, Presidio 2.2.363 and default threshold .5. No CKIP large NER model: not the full default pipeline. 57 pinned official dependency wheels verified SHA256 against upstream uv.lock (dependency-lock.json). XLSX parser [file_handlers.py 287–313](https://github.com/danyuchn/pii-guard/blob/988d75cc1fdcde987453e9ad015b18cc63f1d1c8/src/pii_guard/file_handlers.py#L287-L313) loads cell values via openpyxl read_only/data_only and all sheets. Actual unmodified parsing component called directly inside filesystem/network sandbox, not entire GUI/CLI/file worker. The upstream [README](https://github.com/danyuchn/pii-guard/blob/988d75cc1fdcde987453e9ad015b18cc63f1d1c8/README.md#L303) documents excluded XLSX metadata/comments/sheet names/headers.
* [Presidio AnalyzerEngine](https://microsoft.github.io/presidio/analyzer/) actual official PyPI 2.2.363, default English recognizer registry, explicit local en_core_web_sm 3.8.0 small model (NOT default larger model), fixed threshold .5; sensitivity run uses upstream default threshold 0 on format probes. Official [model release](https://github.com/explosion/spacy-models/releases/tag/en_core_web_sm-3.8.0) wheel SHA pinned to independently corroborated public release hash (english-model-lock.json). This is NOT official Presidio XLSX handling: it receives the exact same pii-guard-extracted cells as a common text input adapter.
* Linux Python 3.12.16, openpyxl 3.1.5, OMP/OpenBLAS threads limited to 1; actual pinned models and source, not a stub recognizer. Read-only selected source/inputs/runtime mounts, output/temp only writable; no user home or actual data; cleared environment and HF offline flags; libseccomp denied socket/connect before upstream import and tested socket creation denial. No external model/API/LLM tokens. No third-party source/models or raw logs vendored.

## Results and limitations

Full-target hit means at least one actual recognizer span contains the entire marker, with NFKC and casefold used only after detection to score coverage. A wrong entity type still counts as a full-span hit but is identified separately. This measures target presence anywhere in exposed text, not accurate part-location matching. Exposure means source text contains the complete marker. Partial coverage does not count, and only target labels were scored. Non-labeled structural NER findings are not valid precision denominator. Two modes:
1. Common XLSX cell parser (actual pii-guard component; a common adapter for Presidio).
2. Independent lexical OOXML text unit adapter that reads XML texts, attributes, joined rich runs, percent-decoded URL attributes. This is NOT a feature of either upstream product; it deliberately excludes embedded files, opaque binary, image OCR and large performance rows P01–P03, to expose detector-only performance conditional on surfaced text.

### Original frozen holdout

| Tool | Common cell-parser full hits | Independent lexical adapter full hits |
|---|---|---|
| pii-guard regex-only .5 | 9/32 (exposed 10/32) | 23/29 (exposed 25/29) |
| Presidio English small-model .5 | 6/31 (exposed 9/31) | 21/29 (exposed 25/29) |

pii-guard caught 9/10 actually exposed targets, including Taiwan ID, test PAN, labeled password, emails. The upstream XLSX parser skipped the majority of embedded/hidden structures; these are known scope omissions rather than unsupported claims. The exported diagnostic lexical adapter exposed 25/29 smaller-case targets and detected 23/25 using actual pii-guard; missed fullwidth email and dummy vendor key. Q37 benign invalid-ID-like checksum control yielded an unwanted TW_NATIONAL_ID finding, consistent with [pattern-only ID implementation](https://github.com/danyuchn/pii-guard/blob/988d75cc1fdcde987453e9ad015b18cc63f1d1c8/src/pii_guard/recognizers/tw_id_recognizer.py#L16-L39). Presidio English model Q37 common cell parser entity counts: {'LOCATION': 1, 'DATE_TIME': 1}. Don't interpret this limited configuration as proving performance of all recognizer languages, custom detectors, large models or full CKIP.

### Separate format suite

| Tool | Common cell-parser full hits | Lexical adapter full hits |
|---|---|---|
| pii-guard (regex-only, threshold .5) | 4/9 (exposed 9/9) | 4/9 (exposed 9/9) |
| Presidio small English, threshold .5 | 4/9 (exposed 9/9) | 4/9 (exposed 9/9) |
| Presidio small English, default threshold 0 | 5/9 (exposed 9/9) | 5/9 (exposed 9/9) |

| Independently labeled type | pii-guard .5 detected type | Presidio .5 detected type | Presidio default 0 detected type |
|---|---|---|---|
| TW mobile | TW_MOBILE | PHONE_NUMBER | PHONE_NUMBER |
| TW landline | TW_LANDLINE | PHONE_NUMBER | PHONE_NUMBER |
| TW business ID | TW_BUSINESS_ID | miss | US_BANK_NUMBER, US_DRIVER_LICENSE |
| international reserved example phone | miss | PHONE_NUMBER | PHONE_NUMBER |
| JWT-shaped dummy | miss | miss | miss |
| AWS-shaped dummy | miss | miss | miss |
| GitHub-shaped dummy | miss | NRP | NRP |
| OpenAI-shaped dummy | miss | miss | miss |
| labeled dummy password | TW_PASSWORD | miss | miss |

The GitHub dummy-shaped target was incidentally fully covered by Presidio NRP rather than a dedicated credential classifier. Default threshold 0 added full-span coverage to TW business ID but incorrectly labeled it US_BANK_NUMBER / US_DRIVER_LICENSE. Correct semantic type was supported for three phone examples, not those wrong classes. pii-guard recognized TW mobile/landline/business ID and labeled password, not the international reserved phone or tested JWT/AWS/GitHub/OpenAI dummy formats. The one benign code control gave zero common cell-adapter findings for pii-guard and a LOCATION for Presidio. This is not population-specific precision/recall.

### Local resource observations

Cold-start from actual instrumented constructors: pii-guard 1704.9 ms; Presidio small 653.7 ms. Whole trial peak process RSS (models, extraction, repeated fixtures and diagnostic lexical pass combined): pii-guard 2.95 GiB; Presidio small 0.71 GiB.

| Case | Extracted chars (pii-guard) | pii-guard parse/detect ms | Presidio parse/detect ms |
|---|---:|---:|---:|
| P01 | 4986 | 9.283 / 276.795 | 8.362 / 315.582 |
| P02 | 149737 | 108.425 / 7907.61 | 104.024 / 30891.297 |
| P03 | 748381 | 644.906 / 39665.651 | None / None |

These serial whole-text NLP timings are not comparable to a streaming Excel parser's end-to-end privacy coverage. Both run local inference consuming zero remote LLM tokens; not a unique advantage. Avoid "most complete" claims from these small fixtures. Future direct comparisons must score unknown discovery, safe output creation/refusal, residual proof, per-type correct labels, false positives, opaque coverage and runtime separately.

## Reproduce

Work only in a disposable copy of this directory. Obtain the separately retained synthetic QA corpus root (including types/ subdirectory) from maintainers; verify the two hashes above. Inputs are not duplicated in this evidence archive; no raw markers/values are recorded. Clone official pii-guard into competitors/pii-guard and checkout pinned commit 988d75cc1fdcde987453e9ad015b18cc63f1d1c8; compare source-hashes.json.

Use a disposable Linux Python 3.12.16 runtime with openpyxl 3.1.5; libseccomp and bubblewrap required. Run scripts/prepare.py to hash-check and download the locked dependency subset (locks verified against commit), then scripts/prepare_english.py to download the verified official model. These dependency steps run separately from offline trial. Execute bash run_trials.sh /path/to/disposable/runtime /path/to/synthetic/qa. All roots explicit placeholders, no personal paths. The harness enforces manifest hashes, same detector inputs/scoring, read-only source/inputs/runtime, no socket/connect, and no plaintext output. If sandbox setup fails, abort rather than dropping its controls. Format variants differ only manifest hash/output basename; default-threshold variant omits explicit .5. Compare case labels/exposure/hits and selected entity types rather than assuming identical timings.

Historical results recorded in results/*.json and integrity hashes in SHA256_MANIFEST.json. No upstream model weights/detector code distributed.
