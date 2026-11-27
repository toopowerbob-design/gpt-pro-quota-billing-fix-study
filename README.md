# GPT Pro 500 週額度實測：OpenAI 計費修正前後與快取折扣數據包

這份研究記錄一個實際問題：**2026 年 11 月 26 日 OpenAI 人員在 X 上公告 GPT-6.2（Astra、Sol）上線時少算用量並修正計費後，GPT Pro（月費 500 美元）週額度每扣 1%，照 API 牌價還值多少美元？以及在高度快取命中（約 98.3%）的工作下，週額度是不是真的照 API 的 1/20 快取折扣在扣？**

這個倉庫放的是清洗後的公開研究附件：**實驗方法、凍結 API 牌價、各組跳點與邊界統計表、獨立重算腳本與結論**。你可以用這裡的數據和 `bin/verify_all.py` 逐筆重算每一個金額與倍數。

> 個人實測，不是官方資料，與 OpenAI 無關。量測皆在單一 GPT Pro 500 訂閱帳號、單一週額度週期內完成（主要重測期間：2026-11-27 08:38 至 2026-11-28 06:06，台灣時間 UTC+8）。計量規則隨時可能調整。文中的「牌價等值」是 API 定價乘上實際 token 數，不是實際付款；月換算倍數是將每 1% 乘以 100（假設整週同一工作用滿）再乘以 4.3 週並除以月費 500 美元所得之外推值，並非官方倍率。

**English summary.** An independent, reproducible measurement of how an OpenAI GPT Pro ($500/month) weekly usage meter (integer percent) converts to standard API list prices before and after OpenAI's 2026-11-26 billing-fix post (Thibault Sottiaux on X, post ID `2125784147889393806`, 2026-11-26 10:50 UTC+8), plus a post-fix high-cache-hit (~98.3%) test on `gpt-6.2-sol`. Measured on a single Pro 500 account inside one weekly quota window (post-fix cells measured 2026-11-27 08:38 to 2026-11-28 06:06 UTC+8). Post-fix paired full-point results per 1% of weekly quota:
- **`gpt-6.2-astra` (`ultra`, `default`, short-file cold, 2 full points)**: **~$18.3 / 1%** (0–10s lag: `$17.35–$19.30`; 60s lag: `$15.40–$22.49`; extrapolated ~15.7× monthly fee).
- **`gpt-6.2-sol` (`max`, `default`, short-file cold, 1 full point)**: **~$24.1 / 1%** (0–10s lag: `$23.76–$24.45`; 60s lag: `$23.31–$25.03`; extrapolated ~20.7× monthly fee; vs pre-fix same-workload `$28.08–$28.83` / 2-point mean `$28.16–$28.88`).
- **`gpt-6.2-sol` (`max`, `default`, short-file hot cache, ~98.34% cache hit, 1 full point)**: **~$22.3 / 1%** (0–10s lag: `$22.29–$22.34`; 60s lag: `$22.29–$22.41`; extrapolated ~19.2× monthly fee), completing **1,737–1,749 qualified jobs per 1%** (~8.6× the post-fix cold job count per 1%), compatible with the API 1/20 (`0.05`) cached-input discount.

Not affiliated with OpenAI. Verification script (`bin/verify_all.py`) uses Python 3 stdlib only.

---

## 一、核心結果總表（每 1% 週額度＝多少 API 美元）

基準只有一個：**週額度條每跳 1 個整數百分點，期間完成的工作改用同檔短上下文 API 標準牌價計費要花多少美元。** 數字越大，代表該工作在訂閱裡換到的 API 牌價越多。

| 模型與工作型態 | 公告前（修正前） | 公告後（修正後實測，段內完整點） | 公告後每 1% 合格件數 | 公告後換算月倍數（×100×4.3÷500） |
|---|---|---|---|---|
| **Astra** `ultra`／普通速度檔（短文件冷組，每題新對話） | `read_short` 五點精測：US$31.05～32.68（60s）※不同題型，僅供並排 | **約 US$18.3**（2 個完整點：34%、35%）；0～10s：**US$17.35～19.30**；60s：US$15.40～22.49 | 36～42 件（0～10s）；32～46 件（60s） | **約 15.7 倍**（0～10s：14.9～16.6；60s：13.2～19.3） |
| **Sol** `max`／普通速度檔（短文件冷組，每題新對話） | 同題型短冷 11/24 第一點：US$28.08～28.83；兩點平均：US$28.16～28.88（60s） | **約 US$24.1**（1 個完整點：37%）；0～10s：**US$23.76～24.45**；60s：US$23.31～25.03 | 199～205 件（0～10s）；195～209 件（60s） | **約 20.7 倍**（0～10s：20.4～21.0；60s：20.0～21.5） |
| **Sol** `max`／普通速度檔（短文件熱快取，命中率約 98.3%） | 跨段趨勢（非完整點）：US$20.30～28.78 | **約 US$22.3**（1 個完整點：40%→41%）；0～10s：**US$22.29～22.34**；60s：US$22.29～22.41 | 1,737～1,742 件（0～10s）；1,737～1,749 件（60s） | **約 19.2 倍**（0～10s：19.17～19.21；60s：19.17～19.27） |

### 關鍵觀察

1. **公告後確實比公告前明顯下降，且兩型號降幅方向與貼文一致**：
   - 同為短文件冷組，Sol 由 11/24 的每 1% 約 US$28.08～28.88 降至 11/27 的約 US$24.1（降約 14%～16%）。
   - Astra 公告前只有 `read_short` 五點精測（US$31.05～32.68），公告後改測短文件冷組為約 US$18.3；兩組工作與邊界不同，**只能並排看方向，不能直接相減當成同一工作的精確跌幅**。
2. **熱快取確實有大幅扣額折扣，與 API 的 1/20（0.05）相容**：
   - 同為修正後 Sol `max` 普通速度檔，熱快取每 1% 完成 **1,737～1,749 件**，約為短冷組（195～209 件）的 **8.6 倍**；但換算成 API 牌價美元卻非常接近（**US$22.3 vs US$24.1**）。
   - 自由非負線性規劃（LP，對照 11/24 修正前短冷兩點）給出的快取相對權重 `wC/wU` 可行區間為 **0～0.0729（0 秒）**、**0～0.0737（60 秒）**，涵蓋 API 的 `0.05`（`cannot_distinguish_0.05`）。
3. **固定牌價（凍結於 `prices-frozen.json`，≤272K 短上下文標準價，每百萬 token）**：
   - `gpt-6.2-astra`：未快取輸入 US$8.00／快取輸入 US$0.40／輸出（含推理）US$40.00
   - `gpt-6.2-sol`：未快取輸入 US$2.00／快取輸入 US$0.10／輸出（含推理）US$10.00

---

## 二、目錄結構與獨立重算

| 路徑 | 內容 |
|---|---|
| `README.md` | 本頁總覽與核心結果 |
| `RESULTS.md` | 各組完整點逐邊界（0／10／30／60 秒）數據、分段算式與限制 |
| `METHODOLOGY.md` | 實驗設計、官方讀表驗證規則、中斷處理與口徑界線 |
| `prices-frozen.json` | 實驗凍結之 OpenAI API 標準牌價表 |
| `data/summary_table.csv` | 各組彙整摘要表（機器可讀） |
| `data/prefix_1124_sol_cold_pooled_replay.tsv` | 公告前 11/24 Sol 短冷兩點各邊界複算 |
| `data/postfix_astra_cold_windows.tsv`、`postfix_astra_cold_jumps.tsv` | 公告後 Astra 短冷（2 個完整點）逐邊界與跳點表 |
| `data/postfix_sol_cold_windows.tsv`、`postfix_sol_cold_jumps.tsv` | 公告後 Sol 短冷（1 個完整點）逐邊界與跳點表 |
| `data/postfix_sol_hot_windows.tsv`、`postfix_sol_hot_jumps.tsv`、`postfix_sol_hot_lp.tsv` | 公告後 Sol 熱快取（1 個完整點）逐邊界、跳點與 LP 權重表 |
| `data/sol_hot_adjacent_trends.tsv` | Sol 熱快取跨段相鄰跳點趨勢（僅供趨勢參考，非完整點） |
| `bin/verify_all.py` | 零外部套件依賴的 Python 3 獨立重算與一致性檢查腳本 |

執行獨立驗證：

```bash
python3 bin/verify_all.py
```

---

## 三、隱私清洗與排除說明

- 本公開倉庫已移除所有帳號識別碼、加購點數餘額、本機路徑、憑證金鑰與原始本機執行庫（`*.sqlite*`）。
- 實驗題目使用之匿名數字壓縮包（`archive-tables.zip`）不收錄於本公開倉庫；本倉庫完整提供所有窗口的 token 合計、官方跳點時間戳、凍結牌價與獨立重算腳本，可供第三方完整重驗每筆金額與倍數。
