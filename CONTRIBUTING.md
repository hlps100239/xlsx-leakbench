# Contributing

Thank you for helping. This project depends on trust, so contributions follow a few strict rules.

## Ground rules

- **Synthetic data only.** Never add a real workbook, a real identifier or any value tied to a real person. Known-value corpora use invented markers. Detection tests may generate clearly fictitious reserved-domain emails, documented test numbers/checksum illustrations and nonfunctional vendor-shaped examples at runtime; do not commit live-looking credential literals or real identity data. Dates in the legacy fixtures are in the 2080s and 2090s. Keep any private input/value file and raw development transcripts out of source control.
- **No runtime dependencies.** The core package stays standard-library only. openpyxl and other third-party comparator dependencies belong only to optional isolated development/benchmark tooling. Optional OCR must use the supported local sandbox and never silently fall back to an unisolated executable.
- **Never print a value.** Reports, errors and test failure messages must not contain a planted value. Use IDs. `tools/check.py` scans docs and results for values.
- **No accuracy claims beyond the evidence.** Report numbers per fixture set (main and held-out separately). Say what was not tested.

## Development

```sh
python tools/check.py            # unit tests + bench reproducibility + value scan + packaging
python -m unittest discover -s tests
python -m leakbench bench --fixtures fixtures --out results
```

Python 3.11 or newer is required. Nothing needs installing for the core checks. To run the openpyxl-based tests (held-out rebuild, reference baselines), use `python -m pip install --only-binary=:all: --require-hashes -r tools/ci-dev-requirements.txt` in a virtual environment. This pins openpyxl and its lxml XML writer; byte-exact held-out reconstruction requires the same writer.

## Adding a fixture

**Main set:**
1. Add a case to `leakbench/fixtures.py`, with exactly one placement and its expected findings.
2. Run `python -m leakbench generate --out fixtures`.
3. Check that the new file passes `python -m leakbench validate` and `tests/spec_check.py`.
4. Rerun the bench and commit the updated `results/`.

**Held-out set:**
1. Add the case to `tools/make_heldout.py`, with an oracle that reads the file back with openpyxl.
2. Write the expected findings **before** running the verifier on the new file.
3. If the first run disagrees, keep that run and explain the correction, as was done for `results/heldout-first-run/`.

A fixture that covers a new location also needs a row in the scope table in `COMPETITORS.md`.

## Changing the verifier

- **Verdict and exit-code rules are in SPEC.md.** If code and SPEC disagree, that is a bug, so update both in the same change.
- **New logic needs a test.** Every new branch, parser path or limit needs one, and a test through the CLI where users would see the behaviour.
- **Never add a path that could turn an unread or unparsed part into CLEAN.** When unsure, return INCOMPLETE.
- **A new walker claims what it reports.** Pass the attributes it handled to `_generic(..., claimed)`, so the residual pass checks the rest without duplicate findings. Add an attribute to `STRUCTURAL_ATTRS` only if it can hold nothing but an index, count or id.
- **Report fields:** a new field that only ever holds a fixed token goes in `STATIC_FIELDS`. Anything that can carry input text must not, so `redact()` checks it.

## Re-running the Excel checks (Windows with desktop Excel only)

`tools/excel_probe.ps1` drives Excel. It enforces these rules itself; do not weaken them:
- it starts a new, invisible instance and never attaches to a running one;
- macros are force-disabled, and alerts and events are off;
- files open read-only and are closed without saving;
- only paths inside the project are accepted;
- it stops only the process it started (its id is written to `out/excel/excel.pid`).

Offer it only this project's own valid files, never untrusted workbooks or the opaque-binary fixtures (L21, M10). Run it from an already-open PowerShell session; do not change the machine's execution policy.

```powershell
python tools/make_excel_set.py checklist                 # writes out/excel/check-list.txt
.\tools\excel_probe.ps1 -Mode check -ListFile out/excel/check-list.txt -OutJson out/excel/check.json -CopyDir out/excel/refresh
python tools/make_excel_set.py report                    # writes results/excel/excel-run.json and EXCEL-RUN.md
```

## Comparing other tools

Follow the fair test plan in `COMPETITORS.md`:
- Run third-party tools only in an isolated, disposable environment.
- Pin their versions.
- Configure them for the markers.
- Score only their claimed scope as pass/fail.

Do not add third-party code to this repository.
