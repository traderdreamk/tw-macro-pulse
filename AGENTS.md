# AGENTS.md — tw-macro-pulse 最高開發規範與紅線

本文件為所有 AI 代理修改 `traderdreamk/tw-macro-pulse`（台股動能水溫與資金輪動戰情室）時必須嚴格遵守的最高準則。

## 1. 專案定位與不可違背鐵律
- **零成本純靜態架構**：永久維持 `$0/月`（Python + GitHub Actions + GitHub Pages），禁止引入付費 API、後端資料庫或需金鑰的外部服務。
- **單一真實來源（唯讀複用姊妹站）**：
  - 透過 `--lab-dir` / `--screener-dir` 讀取 `traderdreamk/tw-backtest-lab` 與 `traderdreamk/tw-stock-screener`；禁止將 `_ext/`、姊妹站檔案或 `__pycache__/` 提交進本專案。
  - 禁止修改、刪除姊妹站任何檔案或瀏覽器 `localStorage` 鍵。
- **嚴禁動到 `data/` 資料夾**：功能開發或修補 PR 不得手動竄改或偽造 `data/` 下之歷史與產出檔；所有數據一律由腳本實跑與排程維護。
- **誠實量化原則**：
  - 嚴格排除 `00*` ETF、停牌零價股與新上市櫃前 5 日無漲跌幅股；套用台灣官方 6 級距升降單位與官方除權息／減資 `ref_price`（無 `ref_price` 則跳過當日漲跌停計算）。
  - 均線（5/20/60MA）與 60 日新高/新低一律做除權息減資前向還原。
  - 缺值嚴禁補零（當沖比缺失日留空、`macro_archive` 依實際累積日顯示，樣本不足 60 日絕不算多年度百分位）。
  - 情緒水溫（0–100）採全白箱 5 因子拆解，權重合計 100%；空間高度採有效流動性連板（成交額 ≥ 0.5 億）。
  - 情緒階段採 `temp_ema3`（`alpha=0.5`）＋硬性退潮閘門（跌停潮／大炸板集體悶殺）＋空頭大環境降階警示（`bear_override`）；Top 3 主流採 VIP 雙向評分並排除主力大賣 ≤ `-5 億` 產業。
- **台灣視覺、隱私與資安規範**：
  - 嚴格遵守台股色票（**紅漲／賺／買超、綠跌／賠／賣超**），預設深色自營交易室主題並支援淺色切換。
  - `localStorage` **僅允許寫入 `tw_pulse_*` 前綴鍵**（讀姊妹站 `tw_v25_theme`、`tw_v25_watchlist`、`tw_v37_holdings`、`tw_v55_custom_groups` 僅限 `try/catch` 唯讀）。
  - 保留 `noindex, nofollow, noarchive, nosnippet`、`googlebot`、`referrer="no-referrer"` 與 `robots.txt`。
  - 嚴禁 `alert()`、`confirm()`、`prompt()`、行內 `onclick=` 與暴露 GitHub Repo / Actions 按鈕。
  - 所有動態文字必經 `escHtml()`、外部連結必經 `safeHttpUrl()`，且 `target="_blank"` 必帶 `rel="noopener noreferrer"`。

## 2. 輸出體積與 Schema 紅線
- `data/pulse_summary.json`：嚴格 `< 400 KB` raw，禁含 `NaN` / `Infinity`。
- `data/api/market_pulse_api.json`：跨站唯讀生態系 API（v1.1，100% 向下相容 v1.0），嚴格 `< 50 KB` raw。
- `data/macro_archive.json.gz`：增量合併、永不覆寫流失 90 天前之期權與散戶資料。

## 3. 改版必跑驗證清單
1. `python3 -m py_compile scripts/*.py tests/*.py`
2. `python3 -m unittest discover -s tests -v`（v1.1 基準 ≥ 35 項）
3. `node --check assets/app.js && node --check assets/demo_bundle.js`
4. `node --test tests/test_frontend.mjs`（v1.1 基準 ≥ 28 項）
