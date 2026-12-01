# GPT Pro 500 週額度實測：OpenAI 計費修正前後與快取折扣數據包

這份研究記錄一個實際問題：**2026 年 11 月 26 日 OpenAI 人員在 X 上公告 GPT-6.2（Astra、Sol）上線時少算用量並修正計費後，GPT Pro（月費 500 美元）週額度每扣 1%，照 API 牌價還值多少美元？在高度快取命中（約 98%）的工作下，週額度是不是真的照 API 的 1/20 快取折扣在扣？以及 Fast（API 2×）與 UltraFast（API 促銷 3×、清單 6×）速度檔，修正前後每 1% 能做的件數與換算美元怎麼變？**

這個倉庫放的是清洗後的公開研究附件：**實驗方法、凍結 API 牌價、各組跳點與邊界統計表、獨立重算腳本與結論**。你可以用這裡的數據和 `bin/verify_all.py` 逐筆重算每一個金額與倍數。

> 個人實測，不是官方資料，與 OpenAI 無關。公告後（修正後）量測皆在單一 GPT Pro 500 訂閱帳號、同一個週額度週期內完成（週重置時間 2026-11-30 16:18:06 UTC+8）：普通檔冷／熱組 2026-11-27 08:38 至 2026-11-28 06:06；速度檔（Fast／UltraFast）補測 2026-11-29 17:50 至 23:36；Astra 熱快取補測 2026-11-30 00:38 至 01:55（皆台灣時間 UTC+8）。公告前（修正前）`read_short` 五點精測為 2026-11-21 至 11-23 的量測（除 Terra 6.1 Fast 外皆在 11/23 週重置之前的較早週期；Terra 6.1 Fast 在 11/23 週重置後、自 0% 起跳，但仍在 11/26 公告之前），僅供並排看方向。計量規則隨時可能調整。文中的「牌價等值」是 API 定價乘上實際 token 數，不是實際付款；月換算倍數是將每 1% 乘以 100（假設整週同一工作用滿）再乘以 4.3 週並除以月費 500 美元所得之外推值，並非官方倍率。

**English summary.** An independent, reproducible measurement of how an OpenAI GPT Pro ($500/month) weekly usage meter (integer percent) converts to standard API list prices before and after OpenAI's 2026-11-26 billing-fix post (Thibault Sottiaux on X, post ID `2125784147889393806`, 2026-11-26 10:50 UTC+8), plus a post-fix high-cache-hit (~98.3%) test on `gpt-6.2-sol`. Measured on a single Pro 500 account inside one weekly quota window (post-fix cells measured 2026-11-27 08:38 to 2026-11-30 01:55 UTC+8; weekly reset 2026-11-30 16:18:06 UTC+8). Post-fix paired full-point results per 1% of weekly quota:
- **`gpt-6.2-astra` (`ultra`, `default`, short-file cold, 2 full points)**: **~$18.3 / 1%** (0–10s lag: `$17.35–$19.30`; 60s lag: `$15.40–$22.49`; extrapolated ~15.7× monthly fee).
- **`gpt-6.2-sol` (`max`, `default`, short-file cold, 1 full point)**: **~$24.1 / 1%** (0–10s lag: `$23.76–$24.45`; 60s lag: `$23.31–$25.03`; extrapolated ~20.7× monthly fee; vs pre-fix same-workload `$28.08–$28.83` / 2-point mean `$28.16–$28.88`).
- **`gpt-6.2-sol` (`max`, `default`, short-file hot cache, ~98.34% cache hit, 1 full point)**: **~$22.3 / 1%** (0–10s lag: `$22.29–$22.34`; 60s lag: `$22.29–$22.41`; extrapolated ~19.2× monthly fee), completing **1,737–1,749 qualified jobs per 1%** (~8.6× the post-fix cold job count per 1%), compatible with the API 1/20 (`0.05`) cached-input discount.
- **`gpt-6.2-astra` (`ultra`, `default`, short-file hot cache, ~98.6% cache hit, 1 full point, measured 2026-11-30)**: **~$18.8 / 1%** (0–10s lag: `$18.68–$18.97`; 60s lag: `$18.32–$19.24`; extrapolated ~16.2× monthly fee), completing **424–432 qualified jobs per 1%** (0–10s; 414–440 at 60s), about 10–12× the post-fix Astra cold job count per 1% at nearly the same list-price USD (cold `$17.35–$19.30`). The paired-LP cache-weight solve could not be run for this cell (solver unavailable), so only the direct cold-vs-hot comparison is claimed.
- **Speed tiers, post-fix (2026-11-29, `read_short`, 2 full points each; price basis in brackets)**: Sol Fast (API 2×) **55.5–58.5 jobs / 1%**, `$23.18–$24.52` (60s); Sol UltraFast **18.0–23.0 jobs / 1%**, `$10.92–$13.74` (promo 3×) or `$21.83–$27.48` (list 6×); Astra Fast (2×) **11.0–13.0 jobs / 1%**, `$16.70–$22.63`; Astra UltraFast **1.5–3.5 jobs / 1%**, `$5.81–$14.74` (3×) or `$11.62–$29.47` (6×; only 7 jobs in the whole block, long-context questions).
- **Pre-fix `read_short` five-point precision measurements (2026-11-21 to 11-23, 8 cells; not the same question mix as the post-fix cold/hot cells)**: UltraFast roughly halved after the fix (Sol 37.4–39.6 → 18.0–23.0 jobs / 1%; Astra 9.0–11.2 → 1.5–3.5, with a different, longer question mix post-fix), Fast changed little (Sol 62.0–63.4 → 55.5–58.5; Astra 12.2–14.4 → 11.0–13.0, ranges overlap). Direction only; do not subtract across different workloads.

Not affiliated with OpenAI. Verification script (`bin/verify_all.py`) uses Python 3 stdlib only.

---

## 一、核心結果總表（每 1% 週額度＝多少 API 美元）

基準只有一個：**週額度條每跳 1 個整數百分點，期間完成的工作改用同檔短上下文 API 標準牌價計費要花多少美元。** 數字越大，代表該工作在訂閱裡換到的 API 牌價越多。

| 模型與工作型態 | 公告前（修正前） | 公告後（修正後實測，段內完整點） | 公告後每 1% 合格件數 | 公告後換算月倍數（×100×4.3÷500） |
|---|---|---|---|---|
| **Astra** `ultra`／普通速度檔（短文件冷組，每題新對話） | `read_short` 五點精測：US$31.05～32.68（60s）※不同題型，僅供並排 | **約 US$18.3**（2 個完整點：34%、35%）；0～10s：**US$17.35～19.30**；60s：US$15.40～22.49 | 36～42 件（0～10s）；32～46 件（60s） | **約 15.7 倍**（0～10s：14.9～16.6；60s：13.2～19.3） |
| **Sol** `max`／普通速度檔（短文件冷組，每題新對話） | 同題型短冷 11/24 第一點：US$28.08～28.83；兩點平均：US$28.16～28.88（60s） | **約 US$24.1**（1 個完整點：37%）；0～10s：**US$23.76～24.45**；60s：US$23.31～25.03 | 199～205 件（0～10s）；195～209 件（60s） | **約 20.7 倍**（0～10s：20.4～21.0；60s：20.0～21.5） |
| **Sol** `max`／普通速度檔（短文件熱快取，命中率約 98.3%） | 跨段趨勢（非完整點）：US$20.30～28.78 | **約 US$22.3**（1 個完整點：40%→41%）；0～10s：**US$22.29～22.34**；60s：US$22.29～22.41 | 1,737～1,742 件（0～10s）；1,737～1,749 件（60s） | **約 19.2 倍**（0～10s：19.17～19.21；60s：19.17～19.27） |
| **Astra** `ultra`／普通速度檔（短文件熱快取，命中率約 98.6%，2026-11-30 補測） | 無（公告前沒有 Astra 熱快取量測） | **約 US$18.8**（1 個完整點：57%→58%）；0～10s：**US$18.68～18.97**；60s：US$18.32～19.24 | 424～432 件（0～10s）；414～440 件（60s） | **約 16.2 倍**（0～10s：16.07～16.31；60s：15.76～16.55） |

### 關鍵觀察

1. **公告後確實比公告前明顯下降，且兩型號降幅方向與貼文一致**：
   - 同為短文件冷組，Sol 由 11/24 的每 1% 約 US$28.08～28.88 降至 11/27 的約 US$24.1（降約 14%～16%）。
   - Astra 公告前只有 `read_short` 五點精測（US$31.05～32.68），公告後改測短文件冷組為約 US$18.3；兩組工作與邊界不同，**只能並排看方向，不能直接相減當成同一工作的精確跌幅**。
2. **熱快取確實有大幅扣額折扣，與 API 的 1/20（0.05）相容（Sol、Astra 兩型號皆然）**：
   - 同為修正後 Sol `max` 普通速度檔，熱快取每 1% 完成 **1,737～1,749 件**，約為短冷組（195～209 件）的 **8.6 倍**；但換算成 API 牌價美元卻非常接近（**US$22.3 vs US$24.1**）。
   - 自由非負線性規劃（LP，對照 11/24 修正前短冷兩點）給出的快取相對權重 `wC/wU` 可行區間為 **0～0.0729（0 秒）**、**0～0.0737（60 秒）**，涵蓋 API 的 `0.05`（`cannot_distinguish_0.05`）。
   - Astra 熱快取（2026-11-30 補測）：每 1% 完成 **424～432 件**（0～10s），約為同為修正後 Astra 短冷組（36～42 件）的 **10～12 倍**，換算 API 美元卻幾乎相同（**US$18.68～18.97 vs 冷組 US$17.35～19.30，區間重疊**）。這一格的 LP 當時因執行環境缺少求解器而未能解出（`indeterminate`），所以本包只主張這個直接冷熱對照，不宣稱 LP 結果。
3. **固定牌價（凍結於 `prices-frozen.json`，≤272K 短上下文標準價，每百萬 token）**：
   - `gpt-6.2-astra`：未快取輸入 US$8.00／快取輸入 US$0.40／輸出（含推理）US$40.00
   - `gpt-6.2-sol`：未快取輸入 US$2.00／快取輸入 US$0.10／輸出（含推理）US$10.00
   - `gpt-6.1-terra`（僅修正前 `read_short` 對照用）：未快取輸入 US$1.00／快取輸入 US$0.05／輸出（含推理）US$5.00
   - 速度檔 API 倍率（同樣乘在上列牌價上，已在 `prices-frozen.json` 的 `api_multiplier`，來源列於該檔 `sources.speed`、`sources.api`）：Fast＝2×（Terra 6.1 也是 API 2×，但訂閱內扣量為 2.5×）；UltraFast 在 2027-02-28（美西時間）前為促銷 3×，之後為清單 6×。本倉庫 UltraFast 一律同時列促銷 3× 與清單 6× 兩個基準。

---

## 一之二、速度檔（Fast／UltraFast）修正前後並排（`read_short` 題型）

題型為匿名清冊短答 `read_short`（單輪、原生單路執行）。**修正後**＝2026-11-29 補測，各檔 2 個完整點；**修正前**＝2026-11-21 至 11-23 的五點精測，各檔 5 個完整點。數字皆為每 1% 週額度，60 秒入帳邊界下的確定下界～可能上界；API 美元已乘上該檔倍率。換算月倍數＝每 1% API 美元 ×100×4.3÷500。

| 模型／速度檔 | 價格基準 | 修正前件數／1% | 修正後件數／1% | 修正前 API 美元／1% | 修正後 API 美元／1% | 修正後月倍數（60s） |
|---|---|---|---|---|---|---|
| Sol `max` 普通 | 1× | 151.4～152.8 | （本次未重測；普通檔改測短冷，見上表） | 31.67～31.93 | — | — |
| Sol `max` Fast | 2× | 62.0～63.4 | **55.5～58.5**（0～10s：57～58） | 25.25～25.79 | **23.18～24.52**（0～10s：23.77～24.35） | 19.94～21.09 倍 |
| Sol `max` UltraFast | 促銷 3× | 37.4～39.6 | **18.0～23.0**（0～10s：20～21） | 23.30～25.01 | **10.92～13.74** | 9.39～11.82 倍 |
| Sol `max` UltraFast | 清單 6× | 同上 | 同上 | 46.61～50.03 | **21.83～27.48** | 18.77～23.63 倍 |
| Astra `ultra` 普通 | 1× | 38.8～40.6 | （本次未重測） | 31.05～32.68 | — | — |
| Astra `ultra` Fast | 2× | 12.2～14.4 | **11.0～13.0**（0～10s：11.5～12.5） | 18.77～22.90 | **16.70～22.63**（0～10s：17.97～20.93） | 14.37～19.46 倍 |
| Astra `ultra` UltraFast | 促銷 3× | 9.0～11.2 | **1.5～3.5**（0～10s：2～3） | 20.51～27.54 | **5.81～14.74** | 5.00～12.67 倍 |
| Astra `ultra` UltraFast | 清單 6× | 同上 | 同上 | 41.02～55.07 | **11.62～29.47** | 9.99～25.35 倍 |
| Terra 6.1 `max` 普通 | 1× | 146.2～147.8 | （未重測） | 16.64～16.80 | — | — |
| Terra 6.1 `max` Fast | 2× | 64.0～65.8 | （未重測） | 13.24～13.62 | — | — |

觀察（方向性，不是同一組工作的精確差值）：

- **UltraFast 修正後大約腰斬**：Sol 由 37.4～39.6 件降到 18.0～23.0 件，換算促銷 3× 美元由約 US$23～25 降到約 US$11～14；Astra 由 9.0～11.2 件降到 1.5～3.5 件。一個符合這個結果的推測是「修正前 UltraFast 實際只被扣到約 3 倍、修正後回到官方標示的 6 倍」，但這只是對數據的推測；本包只提供件數與美元，不證明扣量機制，也沒有官方說明可佐證。
- **Fast 變化小**：Sol 件數約降 6%～12%（62.0～63.4 → 55.5～58.5，區間不重疊，中點約降 9%）；Astra Fast 兩段區間重疊，無法分辨有沒有變化。
- **Astra UltraFast 修正後只有 7 題完成 2 個完整點**，且題目偏長（平均每件約 191K 輸入 token，修正前同檔約 117K），所以件數落差有一部分來自題目體積；USD 欄不受件數影響，但區間很寬（US$5.81～14.74，促銷 3×）。
- Terra 6.1 沒有 UltraFast 檔，且本包沒有 Terra 修正後重測，只列修正前作參照。

逐邊界（0／10／30／60 秒）與每個完整點的 token 合計見 `RESULTS.md` 第 4～6 節與 `data/postfix_1129_speed_tiers_windows.tsv`、`data/prefix_read_short_5pt_windows.tsv`。

---

## 二、目錄結構與獨立重算

| 路徑 | 內容 |
|---|---|
| `README.md` | 本頁總覽與核心結果 |
| `RESULTS.md` | 各組完整點逐邊界（0／10／30／60 秒）數據、分段算式與限制 |
| `METHODOLOGY.md` | 實驗設計、官方讀表驗證規則、中斷處理與口徑界線 |
| `prices-frozen.json` | 實驗凍結之 OpenAI API 標準牌價表 |
| `data/summary_table.csv` | 各組彙整摘要表（機器可讀；`price_basis` 欄標示價格基準：`standard_1x`、`fast_2x`、`ultrafast_promo_3x`、`ultrafast_list_6x`；`verify_all.py` 會從 data 逐列重算比對） |
| `data/prefix_1124_sol_cold_pooled_replay.tsv` | 公告前 11/24 Sol 短冷兩點各邊界複算 |
| `data/postfix_astra_cold_windows.tsv`、`postfix_astra_cold_jumps.tsv` | 公告後 Astra 短冷（2 個完整點）逐邊界與跳點表 |
| `data/postfix_sol_cold_windows.tsv`、`postfix_sol_cold_jumps.tsv` | 公告後 Sol 短冷（1 個完整點）逐邊界與跳點表 |
| `data/postfix_sol_hot_windows.tsv`、`postfix_sol_hot_jumps.tsv`、`postfix_sol_hot_lp.tsv` | 公告後 Sol 熱快取（1 個完整點）逐邊界、跳點與 LP 權重表 |
| `data/sol_hot_adjacent_trends.tsv` | Sol 熱快取跨段相鄰跳點趨勢（僅供趨勢參考，非完整點） |
| `data/postfix_astra_hot_windows.tsv`、`postfix_astra_hot_jumps.tsv` | 公告後 Astra 熱快取（2026-11-30 補測，1 個完整點）逐邊界與跳點表 |
| `data/postfix_1129_speed_tiers_windows.tsv`、`postfix_1129_speed_tiers_jumps.tsv` | 公告後 2026-11-29 速度檔四組（Sol Fast／UltraFast、Astra Fast／UltraFast，`read_short`，各 2 個完整點）：外窗（兩點合計）與逐點 token 合計、跳點時間戳 |
| `data/prefix_read_short_5pt_windows.tsv`、`prefix_read_short_5pt_jumps.tsv` | 公告前 2026-11-21 至 11-23 `read_short` 五點精測八組（Sol、Astra、Terra 6.1 的普通／Fast，及 Sol、Astra 的 UltraFast；各 5 個完整點） |
| `bin/verify_all.py` | 零外部套件依賴的 Python 3 獨立重算與一致性檢查腳本（含逐筆金額重算、跳點鏈檢查、`summary_table.csv` 每一列的件數／美元／倍數重算） |

執行獨立驗證：

```bash
python3 bin/verify_all.py
```

---

## 三、隱私清洗與排除說明

- 本公開倉庫已移除所有帳號識別碼、加購點數餘額、本機路徑、憑證金鑰與原始本機執行庫（`*.sqlite*`）。
- 實驗題目使用之匿名數字壓縮包（`archive-tables.zip`）不收錄於本公開倉庫；本倉庫完整提供所有窗口的 token 合計、官方跳點時間戳、凍結牌價與獨立重算腳本，可供第三方完整重驗每筆金額與倍數。
