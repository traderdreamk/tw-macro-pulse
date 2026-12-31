# AGENTS.md — tw-macro-pulse 最高開發規範與紅線

本文件為所有 AI 代理修改 `traderdreamk/tw-macro-pulse`（台股動能水溫與資金輪動戰情室）時必須嚴格遵守的最高準則。

## 1. 專案定位與不可違背鐵律
- **零成本純靜態架構**：永久維持 `$0/月`（Python + GitHub Actions + GitHub Pages），禁止引入付費 API、後端資料庫或需金鑰的外部服務。
- **單一真實來源（唯讀複用姊妹站）**：
  - 透過 `--lab-dir` / `--screener-dir` / `--fund-dir` 唯讀讀取 `tw-backtest-lab`、`tw-stock-screener` 與 `tw-fundamental-lab`；禁止將 `_ext/`、姊妹站檔案或 `__pycache__/` 提交進本專案。
  - 禁止修改、刪除姊妹站任何檔案或瀏覽器 `localStorage` 鍵。
- **嚴禁手動竄改偽造 `data/`**：所有 `data/` 歷史與產出檔一律由腳本實跑（`fetch_index_history.py`、`backfill_macro.py`、`build_pulse.py`）與排程維護，嚴禁手工造假。
- **誠實量化原則**：
  - 嚴格排除 `00*` ETF、停牌零價股與新上市櫃前 5 日無漲跌幅股；套用台灣官方 6 級距升降單位與官方除權息／減資 `ref_price`（無 `ref_price` 則跳過當日漲跌停計算）。
  - 均線（5/20/60MA）與 60 日新高/新低一律做除權息減資前向還原。
  - 缺值嚴禁補零（當沖比缺失日留空、崩盤無漲停日 `s_lock`/`s_profit` 計 `0` 而非 `50`、`macro_archive` 依實際累積日顯示，樣本不足 60 日絕不算多年度百分位；任何條件勝率桶樣本數 `n < 15` 須灰字降級並標註「低樣本參考」；微台誠實標註起日 `2024-07-29`）。
  - **純 14 家隔日沖口徑**：`dump_watchlist`（v2.1 雙級分層：`純買超÷當日總量%` × 波段/外資同買與振幅）、`dt_dump_alert`、`sector_battle.daytrade_top5` 與產業 `chip_tag` 全面排除 5 家券商總公司避險單；並排除單點法人異常對敲。
  - 情緒階段採 `temp_ema3`（`alpha=0.5`）＋急殺／跌停潮／大炸板硬性退潮閘門＋高潮寬度檢核＋微幅遲滯緩衝＋統一 `bear_override`（`pct_ma20 < 38%` 或雙指數破月線）；6 年校準採每日等權平均並拆分正常與空頭環境。
  - 美股連假對齊採台股休市期間美股多日幾何累計報酬並剔除美股休市零 K 棒雜訊；期貨 5 日斜率標記每月第三個週三結算換約日（`is_settlement`）並提供 `MTX + 0.2×TMF` 散戶綜合當量。
  - 25 條細分次題材透明標註為「編輯參考分類（非交易所官方分類）」。
  - 2026/11/24 起法定整戶融資維持率追繳門檻已自 `130%` 調降至 `120%`（2027 實盤斷頭極端區對應下移至 `130%～138%`，舊制為 `140%～148%`），UI 與圖表須誠實註記並繪製階梯切換線。
- **台灣視覺、隱私與資安規範**：
  - 嚴格遵守台股色票（**紅漲／賺／買超、綠跌／賠／賣超**）；多頭籌碼訊號（如 `籌碼共振`／`承接洗盤`／`[明日出關]`／`虧錢止血`）採天藍色票，避免與台股跌勢綠色混淆。
  - 預設深色靜奢（Quiet Luxury `v8.0`）主題並支援淺色切換（舊版經典介面永久備份於 tag `v2.2-classic-ui-backup`）。
  - `localStorage` **僅允許寫入 `tw_pulse_*` 前綴鍵**（讀姊妹站 `tw_v25_theme`、`tw_v25_watchlist`、`tw_v37_holdings`、`tw_v55_custom_groups` 僅限 `try/catch` 唯讀）。
  - 保留 `noindex, nofollow, noarchive, nosnippet`、`googlebot`、`referrer="no-referrer"` 與 `robots.txt`。
  - 嚴禁 `alert()`、`confirm()`、`prompt()`、行內 `onclick=` 與暴露 GitHub Repo / Actions 按鈕。
  - 所有動態文字必經 `escHtml()`、外部連結必經 `safeHttpUrl()`，且 `target="_blank"` 必帶 `rel="noopener noreferrer"`；URL 深連結（`?sector=`、`?date=`、`?premarket=1`）必經白名單驗證。

## 2. 輸出體積與 Schema 紅線
- `data/pulse_summary.json`：嚴格 `< 370 KB` raw（硬上限 400 KB），禁含 `NaN` / `Infinity`（v2.0 已移除重複的 `macro.long_inst_margin_tail`；v2.2 新增 `position_guide`）。
- `data/api/market_pulse_api.json`：跨站唯讀生態系 API（v2.2，100% 向下相容 v1.0/v1.1/v2.0/v2.1），嚴格 `< 50 KB` raw。
- `data/macro_archive.json.gz`：增量合併、強制 `mtime=0`、永不覆寫流失既有期權、散戶、維持率與借券歷史。
- `data/us_history.json.gz`：Yahoo Finance 7 標的日線增量快取、強制 `mtime=0`。

## 3. 改版必跑驗證清單
1. `python3 -m py_compile scripts/*.py tests/*.py`
2. `python3 -m unittest discover -s tests -v`（v2.2 基準 ≥ 73 項）
3. `node --check assets/app.js && node --check assets/demo_bundle.js`
4. `node --test tests/test_frontend.mjs`（v2.3 基準 ≥ 54 項）
5. Playwright 雙視口（`1280×800` 與 `375×620`）真實幾何與 0 錯誤驗收。
