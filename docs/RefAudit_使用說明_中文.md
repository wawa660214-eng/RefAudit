# RefAudit 使用說明（v3.0.3）

*給教師、期刊編輯和編輯部使用，不需要會寫程式。*

## 1. RefAudit 能做什麼、不能做什麼

RefAudit 會讀取一份參考文獻清單，把每一筆拿去比對公開的學術資料庫，包括 Crossref、OpenAlex、PubMed、DOI 系統（doi.org）和 DataCite。每一筆會得到下列其中一種結果：

- **真實且正確**：與真實出版品相符。
- **真實但引錯**：文獻存在，但 DOI、作者、期刊或年份有誤。RefAudit 會依資料庫紀錄提供正確資料。
- **疑似捏造**：至少兩個資料庫有回應，卻都查不到這篇文獻。
- **已撤稿**：文獻存在，但已被撤回。
- **無法自動判定**：例如書籍、網頁，或連不上資料庫。這類需要人工查核。

接著它會產生一份**修正後的參考文獻清單**。確認為真的條目，會依資料庫紀錄重寫。無法確認的條目**不會**被「猜」出一筆替代文獻，而是另外列出，標明需要刪除、替換或人工查核。

**它做不到的事：**

- 它檢查的是被引文獻**是否存在、描述是否正確**，**不**檢查該文獻是否真的支持文中那句話。
- 資料庫對書籍、專書章節、報告、學位論文、網頁，以及**中文或區域性期刊**的收錄並不完整。這些條目常會被標為「需人工查核」。如果文章刊登在 Crossref 沒有收錄的期刊，即使是真的，也可能被標為 `NOT_FOUND_ANYWHERE`（見第 6 節）。
- 它負責標記問題、提出修正建議；**每一筆被標記的條目都必須由人確認**。尤其在告訴學生或作者「這筆是捏造的」之前，一定要先確認。

## 2. 安裝（只需一次，約 10 分鐘）

1. **安裝 Python**（3.9 版以上）：到 https://www.python.org/downloads/ 下載。Windows 安裝時請勾選 **「Add Python to PATH」**。
2. **解壓縮** `RefAudit_v3.0.3_code.zip` 到一個資料夾，例如 `文件\RefAudit`。等程式放上 GitHub 之後，也可以從那裡下載。
3. **在該資料夾開啟命令列：**
   - Windows：在檔案總管打開資料夾，點一下網址列，輸入 `cmd` 後按 Enter。
   - Mac：在資料夾上按右鍵，選「在資料夾開啟新的終端機」。
4. **安裝唯一需要的套件：**
   - Windows：`py -m pip install requests`
   - Mac／Linux：`python3 -m pip install requests`
5. **執行自我測試**（不需要網路），最後應顯示「128/128 checks passed」：
   - Windows：`py tests\test_verifier.py`
   - Mac／Linux：`python3 tests/test_verifier.py`

以下指令以 `python3` 示範。Windows 請改打 `py`，路徑的 `/` 改成 `\`。

## 3. 準備輸入檔

RefAudit 接受下列格式：

| 您手上有 | 交給 RefAudit 的檔案 |
|---|---|
| Word 稿件（.docx） | 直接用該 .docx 檔，程式會自動找到 References 段落 |
| 從論文複製的文獻清單 | 純文字檔（.txt），一筆一段；APA、Harvard、Vancouver、編號格式都可以 |
| 書目管理軟體匯出檔 | BibTeX（.bib）或 RIS（.ris） |

小提醒：

- 純文字檔請存成 UTF-8（記事本：另存新檔，編碼選 UTF-8）。
- 每筆文獻保持一段，筆與筆之間空一行最保險。
- 作者有寫 DOI 就保留。程式會把 DOI 和標題分開檢查，借用或捏造的 DOI 就是這樣抓出來的。

## 4. 執行檢查

單一檔案的基本指令：

```
python3 src/verify_references.py paper.docx --csv report.csv --apa references_corrected.md --fix refs_corrected.json
```

- 每筆大約需要 2 到 3 秒，因為程式會刻意在查詢之間停頓，以尊重免費的公共服務。50 筆的論文大約 2 到 3 分鐘。
- 結果會被快取，同一個檔案再跑一次幾乎立即完成。
- **選用**：`--mailto 您的信箱` 會把聯絡信箱提供給 Crossref，讓查詢走較快的「polite pool」。要不要提供由您決定，不填也能用。
- `--manuscript paper.docx`：另外列出文中引用了但清單沒有的條目，以及清單有但文中沒引用的條目。
- `--offline`：只做不需要網路的快速檢查，包括 DOI 格式、佔位用的假 DOI、重複條目，以及資料太少無法查證的條目。

## 5. 看懂結果

螢幕上每一筆會顯示 `[ ok ]`、`[WARN]` 或 `[FAIL]`，後面接著摘要和需要修正的清單。

程式會產生三個檔案：

1. **`report.csv`**（可用 Excel 開啟）：一列一筆文獻。建議先看這幾欄：
   - `verdict`：判定結果
   - `severity`：OK／WARN／ERROR
   - `issues`：發現了什麼、為什麼這樣判定
   - `suggested_doi`：建議的 DOI
   - `corrected_apa`：修正後的引用格式
   - `sources_answered`：實際有回應的資料庫
   - `closest_match`：最接近的真實標題。這只是提示，不是修正。
2. **`references_corrected.md`**：已確認文獻的 APA 7 清單，後面附上「無法確認的條目」。
3. **`refs_corrected.json`**：作者原本的條目，填入了資料庫的正確值。每項更動都有註記，無法確認的條目標為 `REMOVE_OR_REPLACE`。

### 主要判定的意思與建議處理

| 判定 | 意思 | 建議處理 |
|---|---|---|
| `VERIFIED` | 與真實紀錄相符 | 不需處理 |
| `VERIFIED_WARN`、`NO_DOI_SUGGESTED` | 真實；有小問題或缺 DOI（已補上） | 採用修正 |
| `LIKELY_FABRICATED` | 期刊存在，但有回應的資料庫（至少 2 個）都沒有這篇 | 請作者提供原文（PDF 或連結） |
| `NOT_FOUND_ANYWHERE` | 查無文章，期刊也不在 Crossref 名錄中 | 人工查核。常是捏造，但區域性或非英文期刊也會落在這裡 |
| `DOI_NOT_FOUND` | DOI 根本不存在（捏造的） | 有建議的真實 DOI 就採用，否則視為無法確認 |
| `DOI_MISMATCH` | DOI 屬於另一篇論文 | 請作者說明原本要引用哪一篇 |
| `AUTHOR_MISMATCH` | 標題是真的，但作者不是原作者（拼湊文獻） | 先確認這就是作者要引的那篇，再修正作者 |
| `JOURNAL_MISMATCH` | 論文是真的，期刊寫錯 | 採用修正 |
| `RETRACTED` | 已撤稿 | 請作者說明引用理由或刪除 |
| `UNVERIFIABLE_TYPE`、`NOT_FOUND_IN_CROSSREF`、`PARTIAL_MATCH` | 無法自動判定 | 人工查核 |
| `NETWORK_ERROR` | 連不上資料庫 | 稍後重跑。程式絕不會把連線失敗當成捏造的證據 |

**重要**：程式修正引錯的文獻時，會換成它找到的那篇真實文獻。請由人確認那確實是作者原本想引用的文獻。

## 6. 編輯部的日常作業流程

**建議流程：**

1. **收件**：把每篇新投稿的 .docx 放進一個資料夾，例如 `incoming`。
2. **批次檢查**：一次跑完全部檔案，報告存到 `reports` 資料夾。下面每個指令都是單行：
   - Windows（命令提示字元）：
     `for %f in (incoming\*.docx) do py src\verify_references.py "%f" --csv "reports\%~nf.csv" --apa "reports\%~nf_refs.md"`
   - Mac／Linux：
     `for f in incoming/*.docx; do n=$(basename "$f" .docx); python3 src/verify_references.py "$f" --csv "reports/$n.csv" --apa "reports/${n}_refs.md"; done`
3. **分流**：打開每份 `report.csv`，依 `severity` 排序。OK 不用處理，WARN 快速看一下，ERROR 進入第 4 步。
4. **人工複核每一筆 ERROR**：看 `issues` 欄的證據。需要的話，自己到 Google Scholar 或出版社網站搜尋標題，並記錄結果。
5. **回覆作者**：把確認的問題和修正後清單（`*_refs.md`）寄給作者，並請作者為無法確認的條目提供來源。用「請協助查證」的語氣，不要直接指控。
6. **修訂稿再檢查**：接受刊登前，再用 RefAudit 檢查一次修訂稿。

**良好做法：**

- 把 ERROR 當作**應該詢問的強烈理由**，不是違規的證據。
- 把 CSV 和稿件紀錄一起保存，每個決定都能追溯。
- 量大時，可設定免費的 API 金鑰作為環境變數：`OPENALEX_API_KEY`（向 openalex.org 申請）和 `NCBI_API_KEY`（從 NCBI 帳號取得）。沒有金鑰也能用，只是每日額度較低。
- 中文文獻、書籍和灰色文獻需要較多人工查核。

## 7. 準確度如何？

以下數據來自隨軟體附上的 320 筆測試集：130 筆從 Crossref 隨機抽出的真實文章，以及 190 筆捏造或有錯的文獻。

- 最終版本（v3.0.3）的結果：130 筆真實文獻**沒有任何一筆被誤判**，190 筆捏造或有錯的文獻**抓到 187 筆**。另外 3 筆因為當時 Crossref 太忙（回覆「請求過多」）而暫不判定；第二次執行時 190 筆全部抓到。
- 第一輪測試時（修正兩個錯誤之前），130 筆真實文獻中有 2 筆被誤判。因為這兩個修正是看過這份測試集之後才做的，比較保守的數字是精確率 0.990、特異度 0.985；信賴區間下限約 0.97 至 0.98。
- 間隔約 1 小時的兩次測試，320 筆中有 317 筆結果相同；不同的 3 筆就是上面暫不判定的那 3 筆。
- 如果只查 Crossref，190 筆問題只能抓到 135 筆。這就是 RefAudit 要查多個資料庫的原因。

這些結果適用於與測試集類似的英文期刊論文。其他文獻類型、學科或語言尚未實測，因此務必保留人工複核這一步。

## 8. 需要協助時

- `python3 src/verify_references.py --help` 會列出所有選項。
- 程式資料夾裡的 `README.md`（英文）有技術細節。
- 如果出現很多 `NETWORK_ERROR`，代表資料庫忙碌或連不上。稍等再跑即可，有快取，已經查過的不會遺失。
