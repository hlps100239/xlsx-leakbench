# Release checklist

**Current:** hosted Linux/Windows CI and tagged prerelease publication are active; private vulnerability reporting is enabled. The v0.3/v0.4 entries below are historical snapshots, not current blockers. Current releases require source/installed smoke, published hashes, independent review of refusal versus success, and no real data in evidence. Keep explicit optional skips, rather than claiming zero skips on every platform.



Technical preflight evidence is in [LOCAL_VALIDATION.md](LOCAL_VALIDATION.md). The owner authorized the first public source import under MIT on 2026-12-23; hosted CI and release tagging are separate verification steps.

## Decisions only the owner can make

- [x] **Choose a license.** MIT selected; LICENSE and package metadata added.
- [ ] **Add a private security contact.** Put it in `SECURITY.md` (or GitHub private vulnerability reporting), and update the last section of THREAT_MODEL.md.
- [x] **Repository name and visibility:** hlps100239/xlsx-leakbench, public. PyPI publication remains separate.
- [x] **Include reviewed external evidence.** Synthetic trial outputs, reproducible harnesses and upstream attribution only; private paths and credential-pattern scan reported no matches.

## Before tagging

- [ ] Run `python tools/check.py` on a clean checkout. It must print `all checks passed`.
- [ ] Run `python tools/check.py --require-openpyxl` in a virtual environment with the hash-pinned dependencies in `tools/ci-dev-requirements.txt`. It must pass with no skipped tests.
- [ ] Bump the version. Make `leakbench/__init__.py` and the `CHANGELOG.md` heading agree, and set a date instead of "unreleased".
- [ ] If any fixture or the verifier changed, regenerate `results/` and `results/eval/` and review the diff.
- [ ] Read README, SPEC, COMPARISON and COMPETITORS for claims the evidence does not support. In particular, check that:
  - there is no "general accuracy" claim;
  - there is no "Excel-valid" claim;
  - there is no superiority claim over named tools;
  - preservation is described as value presence only.
- [ ] Confirm that `.gitignore` excludes these paths, and that `git status` shows none of them:
  - `.snapshots/`
  - `.work/`
  - `out/`
  - `_tmp_*/`
- [ ] Excel: 48 files were opened in one Excel build (v0.3, `results/excel/`). Re-run the probe if fixtures change (CONTRIBUTING.md). A four-file LibreOfficeDev alpha round-trip is recorded in LOCAL_VALIDATION.md; stable-release and broader compatibility remain untested.
- [ ] Package smoke test: build the sdist and wheel in a clean virtual environment, install the wheel offline into a fresh one, and run `xlsx-leakbench --version`, `generate`, `bench` and a `verify` for each exit code. CI's `package` job does this. The v0.3 sdist and wheel were independently built and the installed CLI smoke-tested on Linux; see [LOCAL_VALIDATION.md](LOCAL_VALIDATION.md).

## CI

- [ ] The workflow template `docs/ci/ci.yml` (copy to `.github/workflows/ci.yml` with authorized workflow access) pins `actions/checkout` and `actions/setup-python` to commit SHAs, looked up on 2026-12-22. Re-verify them against the tags in the comments before the first push.
- [ ] The first actual GitHub CI run is still pending. Windows 3.11 and Linux 3.12 have independently passed local preflight, as has Linux 3.13 without optional dependencies. The hosted CI matrix itself is still pending. Fix anything CI finds before tagging.
- [ ] Keep `permissions: contents: read` and `persist-credentials: false`.
- [ ] CI install steps pin direct and transitive dependencies to verified official PyPI wheel SHA-256 hashes in `tools/ci-build-requirements.txt` and `tools/ci-dev-requirements.txt`. Re-verify for future changes; the isolated build venv uses `--no-isolation` only after the hash-checked install.

## Known blockers (v0.3)

- **GitHub CI has not run.** The first push was rejected because the current OAuth integration lacks permission to create workflow files. The unchanged CI workflow is provided under docs/ci/ci.yml; only source without an active workflow is being pushed. Do not bypass the required permission. The Windows development machine was not modified to install build dependencies. The Linux cloud build used a separate, hash-pinned virtual environment.
- **Document Inspector's PivotTable check was not automated.** Through COM, this Excel build exposes 5 inspector modules, none for PivotTables or caches. UI automation was not attempted.
- **The origin of the 6-character `refreshedBy` that Excel wrote is undetermined.** It is not the Office user name, the Windows user name or `Application.UserName`. The committed files replace it with a fixed string (`excel/manifest.json`).
- **The `[Repaired]` caption check was never triggered.** Excel refused the broken calibration file outright instead of repairing it, so the check has no positive case yet.

## Publishing

These steps are for the owner to run by hand:

- [ ] Create the repository, push, and confirm that CI is green.
- [ ] Create a tag and a GitHub release, with the notes copied from CHANGELOG.md.
- [ ] Optionally, build with `python -m build` in a clean virtual environment, check the wheel contents (only `leakbench/`), and upload with trusted publishing.

## v0.4 integrated alpha source release

- [x] Public v0.3 source baseline and Windows LF checkout regression fix verified against GitHub.
- [x] Add discovery, conservative sanitizer, strict known verification, combined guard, optional opaque inspection and GUI.
- [x] MIT license, public source provenance, reconstructed logs and curated synthetic competitor evidence.
- [x] Full integrated unit suite and offline package smoke checks (see docs/V04_VALIDATION.md).
- [ ] Hosted CI execution: GitHub OAuth lacks workflow-file access, so docs/ci/ci.yml is a template only. No scope bypass or claim of hosted green CI.
- [ ] More native Excel output checks and unsupported semantic/binary transformation support.
- [ ] Independent external user review and authenticated release attestations.

Remember: refusal counts are not successful sanitization, and scoped no-match is not universal safety.

## Optimized alpha acceptance update

- [x] Final integrated 198-test local run, optional sandboxed OCR observed.
- [x] Independent 162/162 optimized outcomes equivalent and paired memory/time improvements recorded.
- [x] Actual desktop Excel reopen on three full-format synthetic sanitized outputs, pivot total 107 retained.
- [x] Corrected lossy data-only mode, explicit 112-invocation independent evidence with unknown/refusal outcomes separated.
- [ ] Native Excel reopen on the newly added minimal data-only output (the independent openpyxl reader checks already passed).
- [ ] GitHub hosted CI and build attestation remain pending workflow-file authorization.
