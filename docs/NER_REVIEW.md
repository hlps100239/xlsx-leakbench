# Optional local English NER review (advisory, never clearance)

The optional adapter adds a separately requested English person/location/facility candidate review. It uses the same English small model as the previously documented Presidio comparison, but directly invokes only spaCy's NER pipeline, not Presidio's recognizer registry/default model loader. No implicit download, no remote model, no mandatory dependency, no workbook writing, and no raw text or source-controlled location in the aggregate report. It always returns release_blocked=true; even zero candidates cannot clear a workbook. Model code/dependencies are third-party code; install only from trusted pinned sources and use an OS-enforced network-denied environment with no actual account credentials.

## Optional installation

Pinned direct dependencies: spaCy 3.8.13 and en_core_web_sm 3.8.0. For Linux x86-64 CPython 3.12, see the exact platform wheel hashes in NER_REVIEW_linux_cp312_requirements.txt, derived from the previous published automatic-detector audit's locked wheel set and independently corroborated model hash. Download explicitly in a disposable dependency-preparation environment, before reviewing any workbooks:

    python -m pip download --require-hashes --no-deps --dest wheels -r docs/NER_REVIEW_linux_cp312_requirements.txt
    python -m pip install --no-index --no-deps wheels/*.whl

For other platforms resolve and verify compatible transitive wheels separately; this lock is NOT portable to Windows/macOS. Run in a disposable virtual environment; don't replace your base packages. The runtime fails closed if either exact model/package version is absent. Use your operating system's network isolation (e.g. a disposable container with network disabled and read-only selected input mount), not a promise about all third-party dependency behavior.

## Command line

    python -m leakbench.ner_review workbook.xlsx

The command prints aggregate JSON only; exit 2 means human review is required or incomplete, even if no candidates were found. Exit 0 is only for help.

## API

    from leakbench.ner_review import review_workbook, review_text
    report = review_workbook("synthetic.xlsx")
    report = review_text(["Example review text"])

Selected decoded workbook text fields include ordinary/shared/inline strings, comments, sheet/defined names, formula cached/derived literals and pivot text cache values. Raw XML attributes elsewhere, generic metadata, binary parts, charts/opaque content and non-English detection are not covered by this optional review. Use the regular guard/verify/discover pipeline separately. Units are bounded (5,000 examined, 1 MiB selected text, 8,192 characters per unit), model inference batched single-process. Report class counts are occurrence hints, not unique people or exact address counts. No user-facing coordinates are exported because arbitrary source names could contain PII. Never feed aggregate counts back into the sanitizer for automatic decisions.

## Synthetic evidence

Run separately after installing optional model: python tools/ner_review_smoke.py (with the repository root on PYTHONPATH). On deliberately unlabelled English synthetic text, deterministic recognition is 0/5 for person examples while small NER recognizes 3/5. Two of three location-context examples yield location labels; the full street-address example is misclassified as person, not a complete address. One non-English synthetic name missed, three benign controls yielded no person/location/facility findings. These tiny samples prove a limited added capability, not recall/precision on real datasets. A Python audit denied one socket creation during dependency startup (urllib3 IPv6 support probe); zero network or process events during actual inference. Python audit is a diagnostic only, not a security boundary; use OS network denial for real private reviews.

## Attribution and licenses

spaCy: https://github.com/explosion/spaCy (MIT, Copyright (C) 2016-2024 ExplosionAI GmbH, 2016 spaCy GmbH, 2015 Matthew Honnibal). English model release: https://github.com/explosion/spacy-models/releases/tag/en_core_web_sm-3.8.0 (MIT, copyright 2021 ExplosionAI GmbH; upstream wheel includes LICENSE and LICENSES_SOURCES). Both upstream packages, model weights and notices are installed separately, never vendored by this project. Preserve their original notices on any redistribution. The comparative prior Presidio audit is independent; Microsoft Presidio is MIT but not a runtime dependency of this adapter. No third-party code copied into this adapter.
