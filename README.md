# tw-macro-pulse — 台股動能水溫與資金輪動戰情室 v2.3

個人台股生態鏈第 3 站（`$0/月` 純靜態架構：Python + GitHub Actions + GitHub Pages），定位為動能鎖漲交易者的「**每日盤後作戰水溫計 ＋ 族群資金輪動雷達 ＋ 盤前美股勝率矩陣中心**」。

- 姊妹站 1：[`tw-stock-screener`](https://traderdreamk.github.io/tw-stock-screener/)（盤後選股、27 VIP 分點、35 官方產業、90 日總經與美股隔夜）
- 姊妹站 2：[`tw-backtest-lab`](https://traderdreamk.github.io/tw-backtest-lab/)（6.3 年全市場歷史日 K、官方除權息減資、19 策略評分卡、借券歷史）
- 本站：[`tw-macro-pulse`](https://traderdreamk.github.io/tw-macro-pulse/)
- 姊妹站 4：[`tw-fundamental-lab`](https://traderdreamk.github.io/tw-fundamental-lab/)（白話基本面健檢與財報排雷 API）

## v2.3 投資長晨會報告 Prompt ＋ Quiet Luxury 深淺雙主題
- **一鍵複製「📑 晨會報告 Prompt」**：頂部 `#copyBriefingPromptBtn` 打包已驗證官方硬數據，要求 AI 以《台股盤前晨會／每週策略備忘錄》輸出 **7 大章節 ＋ 4 張視覺化圖表 ＋ 跨 AI 環境自適應成檔協議**（Claude Artifacts / Gemini Canvas 單檔 Quiet Luxury 淺色可印 PDF HTML、ChatGPT Python 下載、純文字 Markdown + HTML）。
- **Quiet Luxury `v8.0` 靜奢雙主題**：同步主站深淺色票變數（`--ql-bg`、`--ql-surface`、`--ql-border`、`--ql-up`、`--ql-down`）與 `10px～12px` 俐落微圓角、`1px` 細實線卡片。
- **經典介面備份還原**：改版前已建立永久 tag `v2.2-classic-ui-backup`，可隨時以 `git checkout v2.2-classic-ui-backup -- index.html assets/app.js` 還原。

## v2.2 2027 四階倉位紅綠燈 ＋ 120% 新制斷頭區校準
- **2027 四階倉位紅綠燈（首屏＋跨站 API）**：依 8 年實證校準大盤季線／月線、20MA 寬度與水溫階段輸出 `🟢 全速進攻（100% / 5 檔，高潮控倉 80% / 4 檔）`、`🟡 先鋒試探（40%～60% / 2～3 檔）`、`🟠 慢熊假反彈警戒（0%～20% / 0～1 檔）`、`🔴 強制煞車（0% / 0 檔）`。
- **120% 新制斷頭極端區校準**：配合 `2026/11/24` 法定整戶追繳線自 `130%` 調降至 `120%`，將 2027 實盤斷頭極端區對應下移至 **`130%～138%`**（舊制 `140%～148%`），達極端條件且啟動／反核時觸發破格解鎖提示。

## v2.1 自營級重度檢修與實戰訊號升級
1. **08:30 盤前 60 秒「水溫 3 態 × 美股情境」二維劇本 ＋ 拉積盤抽血預警**：修正美股連假為台股休市期間多日幾何累計報酬並剔除美股休市零 K 棒雜訊；凡 `n < 15` 灰字降級標註「低樣本參考」；高檔遇美股強攻（尤以 TSM ADR 強於那指）首屏亮起拉積盤抽血警報。
2. **22:30 官方「注意股／處置股」微標籤 ＋ 炸板修復／跌停反核領先指標**：串接 TWSE/TPEx 免費官方端點（具自動降級防呆），於連板梯隊與 ≥3 板高標監控顯示 `[注意]`、`[處置中]`、`[明日出關]`；6.3 年回算「昨日炸板修復率／昨日跌停反核率」判讀虧錢效應止血與冰點轉啟動轉折。
3. **純 14 家隔日沖雙級分層 ＋ 期貨結算換約標記與維持率階梯線**：以「純買超÷當日總量%」× 波段/外資護航與振幅區分 `🔴 紅燈：孤軍高危` vs `🟡 黃燈：接力換手`；期貨圖表標記每月第三週三結算日並新增 `MTX + 0.2×TMF` 綜合散戶當量；維持率圖表繪製 `2026/11/24` 法定追繳 `130% → 120%` 切換線。
4. **375×620 手機鮮度防呆 ＋ CI 守門員**：頂部常駐資料基準交易日＋更新鮮度燈，維持滿版 `100dvh` 抽屜零切頂；CI 自動檢查 `pulse_summary.json < 370 KB`、`market_pulse_api.json < 50 KB` 與所有 `.json.gz` `mtime=0`。
5. **承襲 v2.0 完整架構**：白箱 5 因子水溫與空頭降階校準、3 軌 RRG（35 產業 ⇄ 25 次題材 ⇄ 自訂題材）、第 4 站基本面微標籤、18 處事件日曆官方勘誤、Chart.js 極端值軟截斷與 URL 深連結。

## 本機執行與驗證
```bash
pip install -r requirements.txt

# 增量更新官方 TWSE/TPEx 指數歷史
python3 scripts/fetch_index_history.py --start-year 2019 --incremental

# 歷史回補（FinMind 4 年期權散戶 + Yahoo 6.3 年美股 + 融資維持率種子）
python3 scripts/backfill_macro.py --finmind-4y --us-history
python3 scripts/backfill_macro.py --maint-ratio --lab-dir _ext/lab --max-days 180 --max-minutes 5

# 計算全站靜態資料
python3 scripts/build_pulse.py --lab-dir _ext/lab --screener-dir _ext/screener --fund-dir _ext/fund

# 執行全部自動化驗證
python3 -m py_compile scripts/*.py tests/*.py
python3 -m unittest discover -s tests -v
node --check assets/app.js && node --check assets/demo_bundle.js
node --test tests/test_frontend.mjs
```

> 自動排程：平日 `22:25 TW` 透過 `.github/workflows/daily_pulse.yml`（100% 官方 API 增量，休市自動跳過）；`.github/workflows/backfill_macro.yml` 每 6 小時自動分批補齊 2023–2025 融資維持率並在補滿後自動煞車。
