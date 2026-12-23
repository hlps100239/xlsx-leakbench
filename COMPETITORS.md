# Related tools: pinned versions and a fair test plan

Read-only review on 2026-12-22. Each README was read at the pinned commit through the GitHub API.
**No code from these projects was downloaded, installed or run on the development machine.**
The project owner ran parts of three of them in disposable, isolated environments: Latenspect and
data-deidentification as sanitizers, and PySanitize's manual verifier function. Those results are in
[COMPARISON.md, Part C](COMPARISON.md#part-c-independent-third-party-trials-run-in-isolation-by-the-owner).

"Scope" below is what each project's own documentation claims. It is not a measured result.

## Pinned versions and documented commands

| Project | Pin | Kind | Documented command (not run here) |
|---|---|---|---|
| [philterd/PhilterDesktop](https://github.com/philterd/PhilterDesktop) | commit `440eb14d4d63` (2026-12-21) | PII redactor, Windows desktop (.NET 10); free for personal/evaluation use, paid for work use | `PhilterDesktop.exe /p <policy> /c <context> file.xlsx` |
| [LyoAI/PySanitize](https://github.com/LyoAI/PySanitize) | commit `3c7d91be0475` (2026-11-13), README version 0.2.0 | Multi-format desensitizer (rules + optional LLM); Python ≥ 3.12, macOS/Linux | `uv run pysanitize input.xlsx --fields <list>` → `output/<stem>/redacted.xlsx` |
| [dean9703111/data-deidentification](https://github.com/dean9703111/data-deidentification) | commit `a2b4b82af36a` (2026-12-20) | Browser de-identification app (TypeScript) | Web UI; the owner's trial called `parseXlsx`/`generateXlsx` directly (see Part C) |
| [xvorki/latenspect](https://github.com/xvorki/latenspect) | PyPI `latenspect==0.14.0` (wheel sha256 in `external-evidence/`); repo HEAD `cf1c95f4054b` (2026-08-09, docs only) | Structural document cleaner/inspector | `latenspect clean IN.xlsx -o OUT.xlsx --strip-metadata --remove-comments --no-config --format json` |
| [WernerGo/excel-anonymizer](https://github.com/WernerGo/excel-anonymizer) | commit `e76e26ea7d33` (2026-11-10) | Config-driven column anonymizer (openpyxl) | `uv run src/anonymize.py input.xlsx --config <config.yaml>` |
| [YusufBeratZengin/xlsx-audit](https://github.com/YusufBeratZengin/xlsx-audit) | commit `1a87eeb07451` (2026-11-04) | Workbook linter / detector (not a sanitizer) | `xlsx-audit check file.xlsx --format json -v` |
| [pdffields/xlsx-metadata-audit](https://github.com/pdffields/xlsx-metadata-audit) | commit `d1371113eba0` (2026-12-21, "v1.0.0") | Metadata / hidden-content detector (Node ≥ 18, no dependencies) | `node ./bin/xlsx-metadata-audit.js file.xlsx --json --strict` |
| [mysociety/alaveteli `gems/excel_analyzer`](https://github.com/mysociety/alaveteli/tree/develop/gems/excel_analyzer) | last commit touching the gem on `develop`: `db6fb0d07c7d` (2026-04-28) | Hidden-data analyzer for ActiveStorage blobs (Ruby/Rails) | No CLI; analyzer run inside Rails (`rake spec` for its tests) |

## Documented scope versus fixture locations

Each cell names the fixtures (main set `L..`, held-out set `H..`) that test the claim. "claimed" means the documentation says the tool handles that location. "detects" means the tool reports presence but does not change the file. "—" means the documentation says nothing.

| Location | PhilterDesktop | PySanitize | data-deid. | Latenspect | excel-anonymizer | xlsx-audit | xlsx-metadata-audit | excel_analyzer |
|---|---|---|---|---|---|---|---|---|
| Visible cells (L01–L06, H01–H03) | claimed (PII filters) | claimed (field detectors) | claimed (text cells) | — | claimed (configured columns) | — | — | — |
| Hidden sheets (L08–L09, H04–H05) | — | claimed ("hidden sheets included") | — | detects | configured sheets only; `unlisted_sheets: fail` | detects | detects | detects |
| Hidden rows/columns (L10–L11, H06–H07) | — | — | — | detects | configured columns | — | — | detects |
| Comments (L12, H08) | — | only when echoing a detected value | — | removes (`--remove-comments`) | removes | — | detects | — |
| Formula text / cache (L13–L14, H09) | — | formula literals echoing a detected value | — | — | `values` mode drops formulas | — | — | — |
| Pivot caches (L15–L16) | items claimed; numeric items open issue [#19](https://github.com/philterd/PhilterDesktop/issues/19) | README: "pivot caches are not checked"; its manual verifier found the text item (L15), not the numeric record (L16), in C6 | — | — | pivot tables removed | — | — | detects |
| Orphan shared strings (L17) | — | — | — | — | — | — | — | — |
| Defined names (L18, H10) | — | — | — | detects | removed in `values` mode | detects hidden names | — | detects |
| Document properties (L19, H11) | — | claimed (docProps) | — | removes (`--strip-metadata`) | removes | detects | detects | — |
| Sheet names (L20, H12) | — | echoing a detected value | — | — | — | — | — | — |
| Embedded binaries (L21) | — | — | — | — | — | — | — | — |
| Validation prompts, headers, number formats, tables (H15–H18) | — | — | — | — | — | — | — | — |

## Fair synthetic test plan

The rules below apply to every tool. Each is a reason a comparison could be unfair if skipped.

1. **Isolation.** The owner runs each tool on a disposable machine or container. Pin the version as above and record lockfile and wheel hashes. Use no network after install, mount inputs read-only, and write to an empty output directory. Nothing runs on the development laptop.
2. **Tell the tool what to look for.** The planted values are invented markers, not real PII types, so a detector-based tool will rightly ignore them unless configured. Each run states the configuration it used:
   - PhilterDesktop: a custom dictionary or identifier filter for the markers.
   - PySanitize: a custom regex field in `config/fields.yaml`, run with `--detector rules`.
   - excel-anonymizer: a config naming the marker columns, with `formulas: values` and `unlisted_sheets: fail`.
   - data-deidentification: explicit edits of the exposed marker text, the same approach as the owner's trial.

   A tool that cannot be told about the markers is scored as a detector only.
3. **Score only claimed scope as pass/fail.** Locations the documentation does not claim are reported as "not claimed", not as failures. Residual values in unclaimed locations are still listed, because a user needs to know where they remain, but they are not called bugs.
4. **Sanitizers.** Name the outputs like the inputs, then run:
   ```
   python -m leakbench evaluate --fixtures <set> --outputs <dir> --report <dir> \
       --sanitizer-name <tool> --sanitizer-version <pin> --sanitizer-command "<exact command>"
   ```
   Report residual, missing, controls, structure and preservation separately (see [SPEC.md §10](SPEC.md)). Run the main set and the held-out set separately and never merge their numbers.
5. **Detectors** (xlsx-audit, xlsx-metadata-audit, excel_analyzer). Run them on the *inputs*. Record for each fixture whether the tool flagged the location class it claims, and compare against the manifest. LeakBench's own verdict is not used as their ground truth.
6. **Invalid inputs.** Offer the fixtures marked `valid_xlsx: false` (L22, M01–M09) separately. Refusing them is the correct behavior and is not counted as a missing output.
7. **Report honestly.** Give tool, pin, command, configuration, environment, date and per-fixture results. Make no broad superiority claims, because the fixture sets are small and synthetic.

## Not done

- No sanitizer has been run against the main or held-out fixture sets. The two owner-run sanitizer trials used their own 8-file input set. PySanitize's manual verifier (a function, not its cleaner) was run on the main and held-out bytes (COMPARISON.md C6).
- PhilterDesktop needs Windows and .NET, and work use requires a paid licence. excel_analyzer needs a Rails environment.
- Star counts and activity change daily. The pins above are what the API returned on 2026-12-22.
