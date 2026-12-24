# XLSX-LeakBench

**本機 Excel 隱私檢查、已知值殘留驗證與安全清理副本。** 不需要 API Key、不會上傳檔案，也不呼叫任何 LLM；核心僅使用 Python 標準函式庫。

[English README](README.md) · [安全政策](SECURITY.md) · [技術規格](SPEC.md) · [測試與競品證據](external-evidence/competitor-audit-2026-12-23/README.md)

## 立即開始：三步完成隱私審查

**[Windows x64 可攜版](https://github.com/hlps100239/xlsx-leakbench/releases/download/v0.7.0/XLSX-LeakBench-0.7.0-windows-x64.zip) ｜ [全部版本](https://github.com/hlps100239/xlsx-leakbench/releases) ｜ [圖形介面安裝指南](docs/INSTALL.md) ｜ [技術證據及限制](COMPARISON.md) ｜ [獨立產品審核](docs/AUDIT_2026-12-24.md) ｜ [私密漏洞回報](https://github.com/hlps100239/xlsx-leakbench/security/advisories/new)**

1. 選擇 Excel 工作簿，自動在本機分析。
2. 檢查證據分級、潛在影響與未檢查內容。如果有自動工具不認識的已知值，可直接在介面補充。
3. 按「一鍵遮蔽全部」，獨立重查成功後產生副本。可以選擇已存在的本機輸出資料夾，原檔不動、不自動分享。

可切換繁體中文／英文。若下載頁提供 Windows x64 可攜版本，解壓縮完整資料夾後開啟即可；傳統 wheel 則需 Python 3.11+ 與 Tk。詳細步驟請看 [安裝指南](docs/INSTALL.md)。此工具不會主動上傳檔案，但作業系統的雲端同步資料夾仍可能自行同步；無法識別的個資也可能殘留。

## 30 秒體驗（不用提供真實 Excel）

只需 Python 3.11 以上，無須安裝其他套件或提供 API Key。

```sh
git clone https://github.com/hlps100239/xlsx-leakbench.git
cd xlsx-leakbench
python tools/demo.py
```

這個示範會使用專案附帶的兩個虛構測試檔（隱藏工作表、真正由桌面 Excel 產出的樞紐分析快取），先找出已知殘留值，再建立清理副本，最後重新驗證、核對原檔雜湊並清除暫存副本。預期輸出為兩組 `LEAK -> SANITIZED -> CLEAN`，僅限已知值的嚴格驗證範圍，不代表任意個資都已去除。

## 快速開始

在專案根目錄，用 Python 3.11 以上執行，不需要先安裝其他套件：

```sh
python -m leakbench --version
python -m leakbench.guard sample.xlsx
python -m leakbench discover sample.xlsx
python -m leakbench sanitize sample.xlsx --out sanitized.xlsx
python -m leakbench verify sanitized.xlsx --values private-values.json --strict
python -m leakbench validate sanitized.xlsx
```

`sample.xlsx` 是你的本機檔案；請自行替換路徑。已知值 JSON 格式如下（這是虛構範例）：

```json
{"values":[{"id":"T01","value":"fixture.user@example.invalid"}]}
```

**私有值檔不要放進 GitHub、命令列或 AI 對話。** 本機圖形介面（系統有 Tk 時）：

```sh
python -m leakbench.gui
```

## 保護功能與限制

- **Guard**：一次執行自動候選偵測、選用已知值嚴格驗證及不透明內容檢查；輸出是否應暫停公開、覆蓋限制和各層計數，不輸出原始敏感值。
- **Discover**：掃描常見郵件、台灣身分證／電話／統編及保守格式的北美電話候選、信用卡候選、常見金鑰與密碼標記，及特定欄位表頭；不必先提供所有值。陌生姓名、地址等仍可能漏檢。
- **Sanitize**：建立新的清理副本，不會覆寫原始檔或既有輸出。清理後再次檢查資料殘留及檔案結構；若有不安全的公式、參照、二進位或無法驗證的內容，拒絕輸出，而不是假裝安全。
- **Verify**：輸入私有已知值，依 OOXML 結構與標準化規則尋找殘留；`--strict` 將不可確認的範圍標示為不完整。
- **Opaque review**：額外檢查嵌入式檔案、巢狀 ZIP、圖片中繼資料、巨集、外部連線、樞紐快取、其他結構風險等。這不是任意二進位的完整解碼器。

```sh
python -m leakbench.opaque sample.xlsx --auto --values private-values.json
python -m leakbench.opaque sample.xlsx --auto --ocr
```

OCR 是選用功能，僅支援具備可信任 Tesseract、bubblewrap 與 seccomp 的 Linux 環境；Windows 或未安裝安全沙箱時會明確報告未完成，不會偷偷使用雲端 OCR。

### 明確選擇敏感欄 / 進階選項

```sh
python -m leakbench discover sample.xlsx --sensitive-column 1:B
python -m leakbench sanitize sample.xlsx --out sanitized.xlsx --sensitive-column 1:B
```

對模糊的姓名／帳戶表頭，以及清除已判斷安全的常數公式舊快取，需明確選擇才執行：`--allow-ambiguous-columns`、`--clear-stale-constant-cache`。詳細規則請參考英文 README 與規格。

## 如何判斷結果

- `LEAK`：找到已知值或符合規則的候選；候選不等於確認為真實個資。
- `CLEAN`：只代表指定範圍沒有找到指定值或候選，不是整份檔案保證零個資。
- `INCOMPLETE`、`MALFORMED`、`UNSUPPORTED` 或拒絕產生副本：請檢查覆蓋限制，不應直接公開檔案。
- `SANITIZED`：程式已產生經過目前範圍檢驗的副本；仍應根據具體資料與用途人工確認。

## 可重現驗收

```sh
python tools/check.py
```

測試資料全部為虛構；合成測試、實際 Excel 相容性檢查與第三方競品比較分開記錄。性能、覆蓋或準確度主張只適用於已測試的資料與版本，不宣稱全球或 GitHub 全體專案的絕對第一。

## 效能優化證據

在相同 102,000 儲存格合成資料、相同安全檢查、同一台電腦的三次配對測試中，自動清理中位時間 17.425 秒降至 11.150 秒，峰值記憶體由 385.88 MiB 降至 139.78 MiB。162/162 項獨立比對結果與前一版一致。這是同一工作負載的實測改善，不代表所有競品、所有 Excel 檔案都比較快。詳見 [優化驗證](docs/OPTIMIZATION_V04.md)。

## 清理原格式不安全時的替代方式

如果保留公式、圖表、樞紐或複雜物件的清理被拒絕，可選擇 **有損資料視圖**：

```sh
python -m leakbench.data_only sample.xlsx data-view.xlsx --values private-values.json
```

此模式重建新的最小 XLSX，只保留可確認的可見普通資料；隱藏工作表／列欄、公式和快取、圖表、附件、巨集、中繼資料與無法確認可見性的格子都不複製，工作表名稱重新泛化。這不是完整格式保留，亦不代表所有未知個資已不存在。GUI 提供獨立選項並要求確認有損輸出。詳見 [Data-only 技術說明](DATA_ONLY.md)。

## 個資風險分級（v0.6.0）

`python -m leakbench risk workbook.xlsx --json` 整合已知值、規則候選、隱藏／不透明內容，另可選用本機 OCR 或英文 NER。輸出群組計數、0–100 證據強度（不是機率）、可能影響及獨立覆蓋狀態，不會顯示原始敏感資料。未知或未檢查內容阻擋釋出；弱證據先人工確認，強證據需處理後再分享。加密僅限制存取，不能消除資料。此功能不會自動修改或批准任何檔案。詳見 [分級規則](docs/RISK_GRADING.md)。

## 三步完成個資遮蔽

1. 開啟 `python -m leakbench.gui` 並選取 Excel 檔案，立即在本機分析。
2. 檢查風險分級、類別、影響與部分儲存格位置（不是個資機率）。
3. 按 **Mask ALL detected (including weak)**，一次同意遮蔽所有已偵測項目，包括低分及模糊候選。通過重新驗證後，在原始檔案旁建立中性檔名的副本；不覆蓋、不上傳、不自動分享。可能誤遮蔽符合規則的普通資料，原檔不受影響。

若完整格式副本被拒絕，另有明確的 **Export visible data only (lossy)** 選項，會捨棄公式、版面、隱藏資料及物件。無法檢查或仍有殘留風險時不會產生一個聲稱安全的檔案。進階模式 `python -m leakbench.gui --advanced` 保留個別已知值與欄位控制。

CLI：`python -m leakbench quick workbook.xlsx --mask-all`；不加 `--mask-all` 或 `--visible-data-only` 只分析，不修改資料。
