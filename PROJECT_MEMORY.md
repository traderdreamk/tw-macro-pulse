# PROJECT_MEMORY.md — 台股動能水溫與資金輪動戰情室（tw-macro-pulse）

## 專案概述
- **站名**：台股動能水溫與資金輪動戰情室（`tw-macro-pulse`）
- **目前版本**：`v1.1`
- **生態位置**：個人台股生態鏈第 3 站（接力 `tw-stock-screener` 21:30 與 `tw-backtest-lab` 22:00，於週一至五 **22:25 TW** 自動更新）。
- **網址**：`https://traderdreamk.github.io/tw-macro-pulse/`
- **架構**：`$0/月` 純靜態（Python 3.11+ + GitHub Actions + GitHub Pages + Tailwind 3.4.17 + Chart.js 4.4.1 + Lucide 0.460.0）。

## 核心演算法與關鍵設計
1. **精準漲跌停與炸板**：依台股 6 級距升降單位（`<10: 0.01`, `<50: 0.05`, `<100: 0.1`, `<500: 0.5`, `<1000: 1.0`, `>=1000: 5.0`），漲停無條件捨去、跌停無條件進位；遇 `corp_actions.json` 事件採官方 `ref_price`，缺 `ref_price` 則跳過判定；排除 `00*` ETF、停牌零價股、新股前 5 日與 `|pct| > 10.5%`。
2. **白箱動能水溫（0–100）與有效空間板**：
   - 漲停動能 `20%`（跌停家數 ≥ 漲停且 ≥ 5 扣 15）
   - 封板成功率 `20%`（`35%→0`, `85%+→100`）
   - 昨日漲停賺錢效應 `25%`（均報 55% + 紅盤勝率 45% - 悶殺率 >35% 懲罰）
   - 均線寬度 `20%`（`0.55×20MA% + 0.45×5MA%`）
   - 空間高度與量能 `15%`（**有效流動性最高連板 `max_streak` 60%（成交額 ≥ 0.5 億且非低量一字僵屍股）** + 20日量比 40%）；同步保留名義最高連板 `max_streak_raw`。
3. **5 階段狀態燈（v1.1 EMA3 + 硬性退潮閘門）**：
   - 同步計算 `temp` 與 `temp_ema3`（`alpha=0.5`）及 `temp_ema3_delta_5d`。
   - 強制優先閘門：`ice`（`temp < 28` 或 `temp_ema3 < 30`）→ 跌停潮／大炸板集體悶殺／動能急殺 `ebb` → `climax` → `main_rally`（須同時滿足 `temp_ema3 >= 60`、`pct_ma20 >= 42`、`prev_lu_close_ret >= 0.5` 或缺樣本）→ 其餘 `startup`。
   - **空頭大環境降階保護（`bear_override`）**：當 `pct_ma20 < 38%` 或（雙指數 `< 20MA` 且 `lab_regime == 'bear'`）時，短線若在 `main_rally`/`climax` 自動加註降階反彈警示。
4. **27 家 VIP 分點權威三派系與隔日沖留倉口徑**：
   - 以 `normalize_broker_name()` 強制優先對應權威表（外資 5、波段 3：`凱基信義`/`凱基三多`/`富邦新店`、隔日沖 19），並區分**純隔日沖經典分點 14 家**與**券商總公司 5 家**（凱基／元大／富邦／統一／群益金鼎）。
   - 追蹤 `dt_overnight_yi`、`dt_pure_overnight_yi`、`dt_hq_overnight_yi`、`dt_lu_overnight_yi`、`dt_pure_lu_overnight_yi`，並產出「💣 明日 09:00 隔日沖重押倒貨高危 Top 10 名單」（`dump_watchlist`）。
5. **官方 35 產業 RRG 四象限、雙向 VIP Top 3 與 5 日資金斜率**：
   - JdK 風格截面正規化 RS-Ratio / RS-Momentum（`100 + 2.5*z`，夾限 `[88, 112]`），支援焦點 Top 12 / 領先 / 改善 / 全部產業篩選與畫布防疊字微調。
   - Top 3 主流採雙向評分 `clamp(vip_smart_net_yi * 0.5, -20, 20)`，且硬性排除 `vip_smart_net_yi <= -5.0` 億產業；新增產業 `chip_tag`（籌碼共振／隔日沖主導／主力逢高倒貨）與成交比重 5 日資金斜率 `turnover_share_delta_5d`。
6. **歷史相似盤勢鏡像（Historical Twins）與近 30 日覆盤時光機**：
   - 標準化歐氏距離比對 `[temp_ema3, lock_rate, prev_lu_close_ret, pct_ma20, vol_ratio_20d]`，排除近 20 交易日防洩漏，列出 Top 5 相似日（間隔 ≥ 5 日）後續 T+1 / T+3 / T+5 漲停股報酬與大盤漲跌。
   - 首頁內建 30 日覆盤時光機下拉切換（直接重用 `recent_series`，零 JSON 膨脹）與盤前 60 秒快覽條（平日 07:00–09:05 TW 自動展開）。
7. **總經期權永久累積與缺值誠實揭露**：增量合併至 `data/macro_archive.json.gz`，永不刪除舊資料；`taiex`/`otc` 覆蓋日數整合 `index_history.json`（1,938 日官方日線）；事件日曆含美國 CPI、非農就業與四巫日。

## 輸出資料結構
- `data/index_history.json`：TWSE `FMTQIK`、`MI_5MINS_HIST` 與 TPEx `indexInfo/inx` 官方日線增量快取。
- `data/macro_archive.json.gz`：永久累積之總經期權與大小微台散戶歷史檔。
- `data/pulse_summary.json`（`< 400 KB` raw）：首頁 6 大模組所需全部摘要、近 120 日序列、3 頁籤復盤清單、VIP 留倉與高危名單、Historical Twins 與 RRG。
- `data/pulse_history_long.json`：6+ 年壓縮欄位式長週期序列（前端按需懶載入）。
- `data/api/market_pulse_api.json`（v1.1，`< 50 KB` raw）：供姊妹站跨站唯讀 `fetch` 整合（100% 向下相容 v1.0）。

## 版本變更紀錄
- **v1.1（2026-12-26）**：實戰量化校準與動能盤後復盤旗艦升級——導入 EMA3 與硬性退潮閘門／空頭降階保護、雙向 VIP Top 3 與 `chip_tag`、有效流動性連板空間高度、純隔日沖留倉口徑與明日 09:00 倒貨高危 Top 10、今日板塊復盤 3 頁籤與一鍵複製代號、盤前 60 秒快覽模式、6 年歷史相似盤勢鏡像與 30 日覆盤時光機、RRG 防疊字篩選與 5 日成交比重斜率、事件日曆補齊美股 CPI/非農/四巫日、API v1.1 升級。
- **v1.0（2026-12-26）**：初版上線，完整實作 6 大核心模組、官方 2019–2026 指數回補、6 年真實歷史校準、27 VIP 三派系溫度計、35 產業 RRG 與領頭羊抽屜、盤前 60 秒美股對照、2026–2027 避雷日曆、GitHub Actions 自動排程與前後端測試套件。
