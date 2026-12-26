# PROJECT_MEMORY.md — 台股動能水溫與資金輪動戰情室（tw-macro-pulse）

## 專案概述
- **站名**：台股動能水溫與資金輪動戰情室（`tw-macro-pulse`）
- **目前版本**：`v2.0`
- **生態位置**：個人台股生態鏈第 3 站（接力 `tw-stock-screener` 21:30 與 `tw-backtest-lab` 22:00，於週一至五 **22:25 TW** 自動更新；唯讀串接第 4 站 `tw-fundamental-lab` 基本面 API）。
- **網址**：`https://traderdreamk.github.io/tw-macro-pulse/`
- **架構**：`$0/月` 純靜態（Python 3.11+ + GitHub Actions + GitHub Pages + Tailwind 3.4.17 + Chart.js 4.4.1 + Lucide 0.460.0）。

## 核心演算法與關鍵設計（v2.0）
1. **VIP 純 14 家隔日沖徹底去雜訊**：
   - `dump_watchlist` 硬性閘門：`dt_pure_buy_cnt >= 1`、`dt_pure_net_yi >= 0.15`、`turnover_yi >= 0.5`、追價/鎖單結構，並排除非漲停單點法人對敲異常（`dt_pure_cnt == 1` 且 `dt_pure_sell_cnt >= 4`）。
   - 純淨對數排序公式：`score = (2.2*ln(1+2.5*dt_pure_net_yi) + 0.22*min(dt_pure_share, 25) + B_status + 0.65*min(dt_pure_cnt-1, 4)) * M_smart`。
   - 早盤倒貨警報 `dt_dump_alert`、`sector_battle.daytrade_top5` 與產業 `chip_tag` 全面改採純 14 家口徑（5 家總公司僅放輔助欄）。
2. **動能水溫與 5 階段週期 v2.0 精修**：
   - 崩盤零樣本修正：`lu == 0 && ld >= 20` 時 `s_lock = 0`；無昨日漲停且 `ld >= 20` 時 `s_profit = 0`。
   - 硬性退潮急殺閘門：`temp - prev_temp <= -12` 或 `taiex_pct <= -2.5` 或 `(ld > lu && pct_ma20 < 25)` → `ebb`；`climax` 檢核 `pct_ma20 >= 30`；微幅遲滯降低單日 A→B→A 跳燈。
   - 每日等權 `stage_calibration`（納入 `lu==0` 冰點日、排除冷啟動前 20 日）並拆分 `stage_calibration_bear_split`（正常 vs `bear_override`）。
   - 統一 `bear_override`（`pct_ma20 < 38` 或雙指數破月線）並寫入 `pulse_history_long.json`。
   - `historical_twins` 擴充為 7 維向量（新增 `temp_ema3_delta_5d` 與 `taiex_vs_ma20_pct`），動態非空子集距離確保冰點日不回傳空陣列。
3. **4 年期權散戶 ＋ 精準融資維持率 ＋ 6.3 年美股條件矩陣**：
   - `scripts/backfill_macro.py`：FinMind 免 Key 一次回補 `2023-01-03 → 至今`（TX/MTX/TMF、TXO、三大法人、融資；微台起日誠實標註 `2024-07-29`）；Yahoo Finance `query1/query2` 雙節點回補 7 標的 `2020-09-01 → 至今` 至 `data/us_history.json.gz`。
   - 官方 `TWSE MI_MARGN (ALL)` + `TPEx margin/balance` 配對 `tw-backtest-lab` 收盤價計算精準維持率（誤差 ~0.01%）；獨立排程 `.github/workflows/backfill_macro.yml` 分批補齊 2023–2025 歷史並自動煞車。
   - 日常更新 100% 走官方 API（`TWSE MI_MARGN`、`TPEx margin/balance`、`openapi.taifex.com.tw`、Yahoo 近 10 日），零依賴 FinMind。
   - 註記 `2026/11/24` 起法定整戶融資維持率追繳門檻已自 `130%` 調降至 `120%`。
4. **25 條動能細分次題材 RRG 與 3 軌切換**：
   - 官方 35 產業 ⇄ 25 動能次題材（標註編輯參考分類）⇄ 我的自訂題材；2D 邊界盒防疊字與右緣自動翻轉。
5. **動能微結構 2.0 ＋ 第 4 站基本面微標籤（零新爬蟲）**：
   - 高標股（≥3 板且成交額 ≥0.5 億）隔日核按鈕預警、完整連板晉級漏斗（`1→2`/`2→3`/`3→4+`）、純隔日沖孤軍 vs 波段外資鎖漲實盤溢價對照、資金風格偏好（股價/成交額級距）、外資借券空軍總體水位（唯讀彙總 `sbl_history.json.gz`）。
   - 唯讀接入 `tw-fundamental-lab/data/api/fundamental_api.json`，掛載 `fv`/`frm`/`fry` 微標籤與 `📊` 跳轉連結。
6. **2026–2027 事件日曆官方勘誤 18 處**：修正 2027 春節（`2/11` 開紅盤）、移除錯誤的 `2027-02-26` 休市、補齊台灣新國定假日（教師節/光復節/行憲紀念日）、NFP 官方表列、撞六月節四巫日提前至週四、Fed 2026/11 修訂版 FOMC（`2027-11-18`）。
7. **真手機 RWD 與前端體驗**：4 站生態導覽列、`#sectorDrawer` 手機 `100dvh` Flex 全螢幕抽屜、Chart.js 極端值軟截斷與「展開完整尺度」切換鈕（Tooltip 保留真實原值）、URL 深連結（`?sector=`、`?date=`、`?premarket=1`）、多頭標籤改用天藍色票避免紅綠打架。

## 輸出資料結構
- `data/index_history.json`：官方 2019–至今雙指數增量快取。
- `data/macro_archive.json.gz`：4 年期權散戶、融資維持率與借券總量永久增量檔。
- `data/us_history.json.gz`：6.3 年 7 標的 Yahoo 美股日線快取。
- `data/pulse_summary.json`（`< 400 KB` raw，已移除重複的 `long_inst_margin_tail`）。
- `data/pulse_history_long.json`：6.3 年壓縮欄位式長週期序列（含 `bear_override`）。
- `data/api/market_pulse_api.json`（v2.0，`< 50 KB` raw，100% 向下相容 v1.0/v1.1）。

## 版本變更紀錄
- **v2.0（2026-12-26）**：大成級旗艦升級——純 14 家隔日沖徹底去雜訊、崩盤冰點與急殺退潮精修、每日等權校準與空頭拆解、18 處官方事件日曆勘誤、4 年期權散戶與 TWSE/TPEx 精準維持率回補、6.3 年美股隔夜條件勝率矩陣、25 條動能細分次題材 3 軌 RRG、微結構 2.0（高標核按鈕/連板漏斗/派系鎖漲實盤溢價/資金風格/借券空軍）、串接第 4 站基本面微標籤、雙視口手機抽屜與 Chart.js 軟截斷、URL 深連結與雙軌道排程。
- **v1.1（2026-12-26）**：實戰量化校準與動能盤後復盤升級。
- **v1.0（2026-12-26）**：初版上線。
