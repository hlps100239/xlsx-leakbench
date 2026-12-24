# Install and first protected copy / 安裝與第一次遮蔽

This is an alpha privacy helper, not an anonymity certificate. Download only from the project's [GitHub Releases](https://github.com/hlps100239/xlsx-leakbench/releases). There is no PyPI package publication; do not install by a lookalike package name.

## Windows x64 portable ZIP (experimental)

[v0.7.0 portable ZIP](https://github.com/hlps100239/xlsx-leakbench/releases/download/v0.7.0/XLSX-LeakBench-0.7.0-windows-x64.zip) · [SHA-256 checksums](https://github.com/hlps100239/xlsx-leakbench/releases/download/v0.7.0/SHA256SUMS.txt) · [Python wheel](https://github.com/hlps100239/xlsx-leakbench/releases/download/v0.7.0/xlsx_leakbench-0.7.0-py3-none-any.whl)

1. Download the release's `XLSX-LeakBench-0.7.0-windows-x64.zip` and `SHA256SUMS.txt`.
2. In PowerShell, compare `Get-FileHash .\XLSX-LeakBench-0.7.0-windows-x64.zip -Algorithm SHA256` with the matching line in `SHA256SUMS.txt`. Extract the **whole** ZIP to a local folder.
3. Double-click `XLSX-LeakBench.exe`. No Python or admin installation on tested Windows hosts. If Microsoft's runtime is missing, obtain the [official x64 Visual C++ runtime](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).

The portable build is **experimental and unsigned**. Checksums verify transfer integrity, not a signed publisher identity or antivirus safety. Do not bypass operating-system security warnings; use the source/wheel route if blocked. There is no macOS/ARM64 portable build. No automatic update or telemetry.

## Windows with Python (supported developer route)

Install [official Python](https://www.python.org/downloads/) 3.11 or newer with Tcl/Tk and pip. Download the matching wheel and checksum from the release. Open a PowerShell window in your download folder:

```powershell
Get-FileHash .\xlsx_leakbench-0.7.0-py3-none-any.whl -Algorithm SHA256
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --no-index --no-deps .\xlsx_leakbench-0.7.0-py3-none-any.whl
& .\.venv\Scripts\python.exe -m leakbench.gui --lang zh-TW
```

For a newer release, replace the version with the exact downloaded version and compare the matching checksum. If `py` is unavailable, use your installed `python`. Optional Tk check: `& .\.venv\Scripts\python.exe -m tkinter`. An isolated environment avoids global PATH and execution-policy changes.

## macOS/Linux with Python

Use Python 3.11+, a graphical session with Tk for GUI, and the downloaded wheel. Some distributions supply Tk separately; `python3 -m tkinter` verifies it. macOS GUI is not yet verified in CI.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps ./xlsx_leakbench-0.7.0-py3-none-any.whl
.venv/bin/python -m leakbench.gui
```

Terminal-only option: `python -m leakbench quick workbook.xlsx` (read-only); `python -m leakbench quick workbook.xlsx --mask-all --output-dir /existing/local/folder` explicitly masks all detected candidates. The advanced GUI is available with `--advanced`.

## First use / 第一次使用

- Select an .xlsx. A local scan starts automatically. 選取檔案後自動掃描。
- Review evidence, impact, coverage. Add exact known sensitive values if automatic recognition misses them; these are kept only for the session. 檢查分級，可補充已知值；不需輸入 API Key。
- Click Mask ALL detected, including weak candidates. A separately checked copy is generated in the chosen local folder. 點擊一鍵遮蔽，副本另存；原檔不改。The action may mask legitimate matching data in the copy.
- If blocked, there is no verified output. Explicit lossy export removes layout, formulas, hidden data and objects and asks for consent. 遇到無法檢查的內容不會假裝安全；有損匯出需另行確認。
- Use a non-synced folder if you need local-only storage. OS OneDrive/Dropbox/network sync is outside app control.

For a synthetic demo, download the **source tag archive**, or run `python -m leakbench generate --out synthetic` and try a generated workbook. Never send a real workbook or credential in an issue report.
