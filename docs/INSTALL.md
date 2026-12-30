# Install and first protected copy / 安裝與第一次遮蔽

This is an alpha privacy helper, not an anonymity certificate. Download only from the project's [GitHub Releases](https://github.com/hlps100239/xlsx-leakbench/releases). There is no PyPI package publication; do not install by a lookalike package name.

> **Before sharing / 分享前：** Keep the original and independently inspect every output that may contain sensitive information. A successful verification result alone is not a guarantee of anonymization. If you cannot independently verify the output is safe to share, do not share it. 保留原始檔，並獨立檢查可能含敏感資訊的每份輸出；驗證通過不代表完全匿名化，若無法獨立確認可安全分享，請勿分享。 Development QA does not establish the status of a published package.

## Windows x64 portable ZIP (experimental)

[Find the published portable ZIP, wheel and SHA-256 checksums in Releases](https://github.com/hlps100239/xlsx-leakbench/releases). Select the exact version published; the following examples describe v0.8.0.

1. Download the release's `XLSX-LeakBench-0.8.0-windows-x64.zip` and `SHA256SUMS.txt`.
2. In PowerShell, compare `Get-FileHash .\XLSX-LeakBench-0.8.0-windows-x64.zip -Algorithm SHA256` with the matching line in `SHA256SUMS.txt`. Extract the **whole** ZIP to a local folder.
3. Double-click `XLSX-LeakBench.exe`. No Python or admin installation on tested Windows hosts. If Microsoft's runtime is missing, obtain the [official x64 Visual C++ runtime](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).

The portable build is **experimental and unsigned**. Checksums verify transfer integrity, not a signed publisher identity or antivirus safety. Do not bypass operating-system security warnings; use the source/wheel route if blocked. There is no macOS/ARM64 portable build. No automatic update or telemetry.

## Windows with Python (supported developer route)

Install [official Python](https://www.python.org/downloads/) 3.11 or newer with Tcl/Tk and pip. Download the matching wheel and checksum from the release. Open a PowerShell window in your download folder:

```powershell
Get-FileHash .\xlsx_leakbench-0.8.0-py3-none-any.whl -Algorithm SHA256
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --no-index --no-deps .\xlsx_leakbench-0.8.0-py3-none-any.whl
& .\.venv\Scripts\python.exe -m leakbench.gui --lang zh-TW
```

For a newer release, replace the version with the exact downloaded version and compare the matching checksum. If `py` is unavailable, use your installed `python`. Optional Tk check: `& .\.venv\Scripts\python.exe -m tkinter`. An isolated environment avoids global PATH and execution-policy changes.

## macOS/Linux with Python

Use Python 3.11+, a graphical session with Tk for GUI, and the downloaded wheel. Some distributions supply Tk separately; `python3 -m tkinter` verifies it. macOS GUI is not yet verified in CI.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps ./xlsx_leakbench-0.8.0-py3-none-any.whl
.venv/bin/python -m leakbench.gui
```

Terminal-only option: `python -m leakbench quick workbook.xlsx` (read-only); `python -m leakbench quick workbook.xlsx --mask-all --output-dir /existing/local/folder` explicitly masks all detected candidates. The advanced GUI is available with `--advanced`.

## Full privacy mode / PDF 與加密代碼

The dependency-free install still supports Excel/Office masking. For PDF and encrypted reversible mappings, download `ci-privacy-requirements.txt` from the **same release** as your verified wheel (or extract it from the published, checksum-verified sdist asset). Compare both files with published checksums. Install into the same isolated venv (downloads only from the public package registry; hashes pin permitted wheels):

~~~sh
python -m pip install --only-binary=:all: --require-hashes -r ci-privacy-requirements.txt
~~~

Run via the venv Python (Windows `.venv\Scripts\python.exe`, macOS/Linux `.venv/bin/python`). The experimental Windows portable bundle includes the optional runtimes. If unavailable, the tool refuses the operation rather than exporting unchecked content.

New CLI: `python -m leakbench documents sample.docx` scans only; `--mask-all` creates a separate verified copy. PDF requires `--allow-lossy`; optional printer preset deletion requires `--allow-printer-removal`. Reversible mode uses `--tokenize --vault /private/local/session.lbvault`, prompts for a password, and never uploads. See [prompt/vault guide](token_vault.md).

### Windows 完整功能

先從同版本 Releases 下載 wheel、`ci-privacy-requirements.txt`、`SHA256SUMS.txt`，逐一比對 SHA256，再在下載資料夾開啟 PowerShell：

~~~powershell
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --no-index --no-deps .\xlsx_leakbench-0.8.0-py3-none-any.whl
& .\.venv\Scripts\python.exe -m pip install --only-binary=:all: --require-hashes -r .\ci-privacy-requirements.txt
& .\.venv\Scripts\python.exe -m leakbench.gui --lang zh-TW
~~~

## First use / 第一次使用

- Select a supported .xlsx/.docx/.pptx/.pdf. A local scan starts automatically. 選取檔案後自動掃描。
- Review evidence, impact, coverage. Add exact known sensitive values if automatic recognition misses them; these are kept only for the session. 檢查分級，可補充已知值；不需輸入 API Key。
- Click Mask ALL detected, including weak candidates. A separately checked copy is generated in the chosen local folder. 點擊一鍵遮蔽，副本另存；原檔不改。The action may mask legitimate matching data in the copy.
- If blocked, there is no verified output. Explicit lossy Excel data-only export removes layout, formulas, hidden data and objects; PDF text-only export removes layout and graphical material. Both ask for consent. 遇到無法檢查的內容不會假裝安全；有損匯出需另行確認。
- Use a non-synced folder if you need local-only storage. OS OneDrive/Dropbox/network sync is outside app control.

For a synthetic demo, download the **source tag archive**, or run `python -m leakbench generate --out synthetic` and try a generated workbook. Never send a real workbook or credential in an issue report.
