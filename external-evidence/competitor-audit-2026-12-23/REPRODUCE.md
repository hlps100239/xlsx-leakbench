# Reproduction instructions

Work in a disposable copy of this evidence directory (not in a production checkout). Keep downloaded competitor source separate from the repository. Only fabricated workbooks are used. The historical JSON files remain byte-for-byte identical to the original private full audit. Their SHA-256 values and hashes of source/output workbooks are tracked. Generated output workbooks are intentionally omitted from this public bundle to avoid duplicating 180 files.

## Setup and run comparator trials

1. Obtain the exact v0.3 release candidate archive (SHA-256 `1b755e9fed232ea9086a6845390e8be55c6733fe44d60ad3081e9854f0bf5fcc`) from the project maintainer or verified release artifact. The generator verifies archive and fixture hashes. From this evidence directory:

   ```sh
   python -B scripts/generate.py /path/to/XLSX-LeakBench-0.3.0-release-candidate.zip
   ```

   It restores the 48 original files and baseline Python modules, and checks (does not recreate) the 12 published independent fixture bytes in `inputs/independent`.

2. Clone exactly the three pinned source revisions into the disposable evidence directory, then verify each checkout SHA. Do not run installer hooks or untrusted upstream code on a personal computer.

   ```sh
   mkdir -p competitors
   git clone https://github.com/ruriazz/xlsx-tools-mcp.git competitors/xlsx-tools-mcp
   git -C competitors/xlsx-tools-mcp checkout --detach 31e61e397582e5944447921cf1d6b97e3cba8515
   git clone https://github.com/noirdoc-ai/mask-engine.git competitors/mask-engine
   git -C competitors/mask-engine checkout --detach 880b480cb740d2c71ded813b6ce95636d3798f3d
   git clone https://github.com/TheMoMatthias/Anonymizer.git competitors/Anonymizer
   git -C competitors/Anonymizer checkout --detach bf4ae651446faebb63e4d7170641b5578f63f642
   ```

3. Use a disposable Linux Python 3.12.16 runtime with dependencies shown in `dependency-lock.json`. Download the four pinned public wheel URLs in that lock into a fresh `wheels/` directory, verify each exact SHA-256 from the lock *before* extraction, and extract them into `deps/` (no installer required); preinstalled runtime versions are recorded. Bubblewrap and libseccomp.so.2 must be available; the harness binds only inputs, runtime and source read-only, allows writes only to scratch outputs/temp, clears environment, and independently denies socket/connect before executing upstream code. Do not weaken isolation if this execution guard fails. No network or user files are needed after dependency/source setup.

4. Set `RT` to the absolute runtime root whose `bin/python` is executable (not a path from any specific workstation). Run:

   ```sh
   RT=/path/to/disposable/python-runtime bash run_trials.sh
   ```

   This recreates the 180 output workbooks and JSON. The timing values will differ by machine. Exact source input/output hashes and verdicts in the archived historical JSON permit checking differences; office serializer timestamps may also affect output byte hashes, so compare semantic findings and utility as well.

## Evaluate a later release candidate (e.g. v0.4)

Use the same 60 known-value corpus and test the candidate through its stable CLI, in a disposable environment. Do not alter the historical results. The following command scores original inputs in both default and strict modes and publishes only the resulting verdict counts and per-case pseudonymous IDs, not raw CLI stdout or values.

```sh
python scripts/score_candidate.py /path/to/v04-checkout --report candidate-results.json
```

Then run the candidate's documented discovery + sanitize-copy workflow against *each* input with the same predefined policy and explicit listed values, writing separately to `candidate-outputs/<suite>/<fixture file>`. Include blocked/unverifiable inputs as missing outputs, not claimed clean; record reasons without secret values. Do not let the cleaner inspect known oracle labels beyond the explicitly provided known-value mode. Run discovery-only experiments separately with no known-value list, using an independent PII ground-truth corpus (the original synthetic marker strings are not a representative PII dataset). After sanitizing:

```sh
python scripts/score_candidate.py /path/to/v04-checkout --outputs candidate-outputs --report candidate-results-sanitized.json
```

Report binary verdict accuracy and strict CLEAN count separately from LEAK/INCOMPLETE/UNSUPPORTED/ERROR/NO_OUTPUT. The 48 original fixtures were previously opened in native Excel; post-clean outputs need independent native Excel or LibreOffice validation and semantic checks for formula presence, numeric types, formatting, charts and pivots. For each independent fixture, check B2 benign text and B3 original calculation formula. For I10 verify target formula integrity if supported or explicitly report policy refusal; for I11 verify cached old value no longer survives. Run the separate warmed verifier microbenchmark using equal machine, fixtures, iteration and output scope; do not compare startup CLI milliseconds with in-process historical numbers. Source histories, stars, and raw report details are not evidence that a candidate is universally more complete.

## Evidence lineage

Historical full audit archive: SHA-256 `d4d0a6138a213f387ea3060df9d52fb26eece9aeb5ede71199d61d32102dbc24` (263 members, 1,152,241 bytes). Retained separately by the project owner; no private logs or upstream implementation source were included in either archive. This parent-friendly subset intentionally omits duplicated sanitized outputs and original fixture copies. All fixture values are fabricated; email addresses use reserved .invalid domains.
