# RefAudit 使用說明（v3.3.0）

*給教師、期刊編輯和編輯部使用，不需要會寫程式。*

## 1. RefAudit 能做什麼、不能做什麼

RefAudit 會讀取一份參考文獻清單，把每一筆拿去比對公開的學術資料庫，包括 Crossref、OpenAlex、PubMed、DOI 系統（doi.org）、DataCite，以及收錄無 DOI 會議論文的 OpenReview。每一筆會得到下列其中一種結果：

- **真實且正確**：與真實出版品相符。
- **真實但引錯**：文獻存在，但 DOI、作者、期刊或年份有誤。RefAudit 會依資料庫紀錄提供正確資料。
- **疑似捏造**：Crossref 和 OpenAlex 兩個綜合資料庫都有回應，卻都查不到這篇文獻。
- **已撤稿**：文獻存在，但已被撤回。
- **無法自動判定**：例如書籍、網頁，或連不上資料庫。這類需要人工查核。

接著它會產生一份**修正後的參考文獻清單**。確認為真的條目，會依資料庫紀錄重寫。無法確認的條目**不會**被「猜」出一筆替代文獻，而是另外列出，標明需要刪除、替換或人工查核。

**它做不到的事：**

- 它檢查的是被引文獻**是否存在、描述是否正確**，**不**檢查該文獻是否真的支持文中那句話。
- 資料庫對書籍、專書章節、報告、學位論文、網頁，以及**中文或區域性期刊**的收錄並不完整。這些條目常會被標為「需人工查核」。如果文章刊登在 Crossref 沒有收錄的期刊，即使是真的，也可能被標為 `NOT_FOUND_ANYWHERE`（見第 6 節）。
- 它負責標記問題、提出修正建議；**每一筆被標記的條目都必須由人確認**。尤其在告訴學生或作者「這筆是捏造的」之前，一定要先確認。

## 2. 安裝（只需一次，約 10 分鐘）

1. **安裝 Python**（3.9 版以上）：到 https://www.python.org/downloads/ 下載。Windows 安裝時請勾選 **「Add Python to PATH」**。
2. **下載程式**：到 https://github.com/wawa660214-eng/RefAudit ，按綠色 **Code** 按鈕，再按 **Download ZIP**，解壓縮到一個資料夾，例如 `文件\RefAudit`。
3. **在該資料夾開啟命令列：**
   - Windows：在檔案總管打開資料夾，點一下網址列，輸入 `cmd` 後按 Enter。
   - Mac：在資料夾上按右鍵，選「在資料夾開啟新的終端機」。
4. **安裝兩個必要套件**（`python-docx` 用來讀 Word 檔；沒有它就只能檢查純文字、BibTeX、RIS 和 JSON 檔）：
   - Windows：`py -m pip install requests python-docx`
   - Mac／Linux：`python3 -m pip install requests python-docx`
5. **執行自我測試**（不需要網路），最後應顯示「270/270 checks passed」：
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

- **所需時間：** 11 筆的範例實測兩次，各花約 1 分半到 2 分半（2026 年 12 月）。每筆大約抓 10 到 15 秒；公開資料庫會限制查詢速度。
- 結果會存在輸入檔旁邊的 `.refcheck_cache.json`，同一個檔案再跑一次幾乎立即完成。超過 7 天的紀錄會重新查詢。複查修訂稿、想看資料庫最新狀態時，加上 `--no-cache`；要清除快取，刪掉這個檔案即可。
- 因為資料庫沒有回應而無法判定的條目，程式會在最後自動再查一次。
- **隱私**：只有每筆文獻的 DOI、標題、第一作者姓氏和期刊名會送到資料庫（無法解析或查不到的條目，會送出前 250 個字元）。您的檔案本身不會上傳。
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
   - `lookup`：查到了（`FOUND`）、查完但沒有相符的紀錄（`NOT_FOUND_COMPLETE`），或資料庫沒有回應（`NOT_FOUND_INCOMPLETE`、`UNAVAILABLE`）
   - `sources_answered`、`sources_failed`：有回應和沒有回應的資料庫
   - `alternative_records`：其他同樣相符的真實紀錄
   - `closest_match`：最接近的真實標題。這只是提示，不是修正。
2. **`references_corrected.md`**：已確認文獻的 APA 7 清單，後面附上「無法確認的條目」。
3. **`refs_corrected.json`**：作者原本的條目，填入了資料庫的值。`_original` 保留每個被改欄位的原值，`_source_record` 註明新值的來源，無法確認的條目標為 `REMOVE_OR_REPLACE`。

### 採用修正之前，先這樣複核

1. 打開 `refs_corrected.json`，找到該條目；`_fix_note` 會列出每項更動的舊值和新值。
2. 對照 `_original` 和新值。如果標題**和**作者都變了，程式找到的很可能是另一篇文獻，請先問作者，不要直接採用。
3. 用瀏覽器打開 `_source_record` 裡的 DOI，確認這就是文中那句話要引的文獻。
4. 如果有 `_alternative_records`，表示不只一筆紀錄相符，例如預印本和正式出版版，或同一篇的兩個版本。請選作者實際使用的那一筆。
5. 確認無誤的條目，從 `references_corrected.md` 複製；其餘維持原樣，請作者說明。

### 主要判定的意思與建議處理

| 判定 | 意思 | 建議處理 |
|---|---|---|
| `VERIFIED` | 與真實紀錄相符 | 不需處理 |
| `VERIFIED_WARN`、`NO_DOI_SUGGESTED` | 真實；有小問題或缺 DOI（已補上） | 採用修正 |
| `LIKELY_FABRICATED` | 期刊存在，Crossref 和 OpenAlex 都有回應，但沒有任何資料庫收錄這篇 | 請作者提供原文（PDF 或連結） |
| `NOT_FOUND_ANYWHERE` | 查無文章，期刊也不在 Crossref 名錄中 | 人工查核。常是捏造，但區域性或非英文期刊也會落在這裡 |
| `DOI_NOT_FOUND` | DOI 根本不存在（捏造的） | 有建議的真實 DOI 就採用，否則視為無法確認 |
| `DOI_MISMATCH` | DOI 屬於另一篇論文 | 請作者說明原本要引用哪一篇 |
| `AUTHOR_MISMATCH` | 標題是真的，但作者不是原作者（拼湊文獻） | 先確認這就是作者要引的那篇，再修正作者 |
| `JOURNAL_MISMATCH` | 論文是真的，期刊寫錯 | 採用修正 |
| `RETRACTED` | 已撤稿 | 請作者說明引用理由或刪除 |
| `IMPLAUSIBLE_YEAR` | 引用年份在未來 | 更正年份 |
| `PLACEHOLDER_AUTHORS` | 作者欄是範本文字，例如「Jane Doe」 | 請作者提供真正的作者姓名 |
| `UNVERIFIABLE_TYPE`、`UNPARSED`、`NOT_FOUND_IN_CROSSREF`、`PARTIAL_MATCH` | 無法自動判定 | 人工查核 |
| `LOOKUP_INCOMPLETE`、`NETWORK_ERROR` | 連不上資料庫 | 稍後重跑。程式絕不會把連線失敗當成捏造的證據 |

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

以下數據來自 v3.3.0 在測試前從未見過的文獻。程式先凍結，再測一次。

| 測試內容 | 結果 |
|---|---|
| 捏造的文獻（資料庫紀錄） | 42 筆標出 40 筆（95%） |
| 真實的資料庫紀錄 | 120 筆誤判 4 筆（3.3%） |
| 期刊上實際印出的真實文獻，含書籍、報告、網頁和其他語言 | 240 筆誤判 12 筆（5.0%） |
| 真實文獻，但有一處資料寫錯 | 78 筆標出 39 筆（50%） |

實際使用時請注意：

- **格式雜亂的真實文獻，大約每 20 筆會誤判 1 筆。** 看到 ERROR，先查證再處理。
- **印刷文獻約有一半無法自動確認**，尤其是書籍、報告、學位論文和網頁。這些只會得到警告，不會被指為捏造。
- **小幅竄改常會漏掉。** 標題小改或漏列作者，最多只有警告，有時連警告也沒有。
- 資料庫沒有回應時，會標為「未能判定」，不會當成捏造。

隨軟體附上的 320 筆開發測試集，數字比較漂亮（v3.3.0：130 筆真實文獻無誤判，190 筆問題抓到 188 筆），因為軟體就是參照它改進的。v3.0.3 當時抓到 187 筆，另外 3 筆未能判定：2 筆是 Crossref 回覆「請求過多」，1 筆是期刊名錄查詢沒有回應。第二次執行時 190 筆全部抓到；兩次執行有 317 筆結果相同。

## 8. 需要協助時

- `python3 src/verify_references.py --help` 會列出所有選項。
- 程式資料夾裡的 `README.md`（英文）有技術細節。
- 如果出現很多 `LOOKUP_INCOMPLETE` 或 `NETWORK_ERROR`，代表資料庫忙碌或連不上。稍等再跑即可，有快取，已經查過的不會遺失。
