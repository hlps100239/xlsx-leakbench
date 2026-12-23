# Independent third-party trial: data-deidentification

Repository: https://github.com/dean9703111/data-deidentification
Pinned commit: a2b4b82af36a7b04f50ad2ab486e23fe8d7e4f13. Real source module, not a simulation. The exact same independently generated 8 synthetic XLSX inputs used for the Latenspect trial were processed with parseXlsx/generateXlsx. The harness explicitly marks every exact test-marker occurrence in the parser-exposed text, imitating manual selection. This does NOT evaluate automatic PII detection or overall product quality.

8/8 output files opened with openpyxl and preserved both benign cells. 3/7 planted markers (visible cell, hidden row, hidden sheet) were removed; 4/7 (comment, document metadata, formula text, defined name) were out of the exposed text and remained. One clean control remained clean. These are scope observations, not security-bug claims.

Reproduction: create independent fixtures with `generate_inputs.py` using openpyxl 3.1.5. For exact hashes use preserved original evidence archive since openpyxl timestamps can differ. In a disposable isolated environment, clone pinned upstream commit, install npm lockfile dependencies with scripts disabled, add `data-deidentification-trial.ts` to that checkout as `leakbench_trial.ts`, provide read-only generated inputs mounted at /inputs, empty writable /outputs, then run `node --import tsx ./leakbench_trial.ts`. No repo code was run on the owner's laptop. The exact output and inputs, log, harness, upstream lockfile and results were preserved in a private archive. A future public release can include this synthetic corpus and reproducibility instructions after review.

