# tw-macro-pulse — 台股動能水溫與資金輪動戰情室 v2.0

個人台股生態鏈第 3 站（`$0/月` 純靜態架構：Python + GitHub Actions + GitHub Pages），定位為動能鎖漲交易者的「**每日盤後作戰水溫計 ＋ 族群資金輪動雷達 ＋ 盤前美股勝率矩陣中心**」。

- 姊妹站 1：[`tw-stock-screener`](https://traderdreamk.github.io/tw-stock-screener/)（盤後選股、27 VIP 分點、35 官方產業、90 日總經與美股隔夜）
- 姊妹站 2：[`tw-backtest-lab`](https://traderdreamk.github.io/tw-backtest-lab/)（6.3 年全市場歷史日 K、官方除權息減資、19 策略評分卡、借券歷史）
- 本站：[`tw-macro-pulse`](https://traderdreamk.github.io/tw-macro-pulse/)
- 姊妹站 4：[`tw-fundamental-lab`](https://traderdreamk.github.io/tw-fundamental-lab/)（白話基本面健檢與財報排雷 API）

## v2.0 大成級核心升級
1. **30 秒明日作戰劇本卡 ＋ 動能微結構 2.0**：白箱 5 因子水溫（修正崩盤零樣本計分）、急殺硬性退潮閘門、統一 `bear_override` 與每日等權 6 年校準拆分；新增 **高標股（≥3 板）核按鈕預警、完整連板晉級漏斗（`1→2 / 2→3 / 3→4+`）、資金風格偏好（股價/成交額級距）**，並於復盤清單掛載第 4 站基本面微標籤與 `📊` 直跳連結。
2. **純 14 家隔日沖徹底去雜訊**：全面切割 5 家券商總公司避險單與 14 家純隔日沖經典分點；倒貨高危 Top 10、早盤倒貨警報與產業砲火 100% 採純 14 家口徑，並新增 **「純隔日沖孤軍 vs 波段外資主導」鎖漲實盤溢價對照表**。
3. **3 軌 RRG 資金輪動（官方 35 產業 ⇄ 25 動能次題材 ⇄ 自訂題材）**：2D 邊界盒防疊字與右緣翻轉，點選任一泡泡皆可開啟手機全螢幕 `100dvh` 領頭羊抽屜。
4. **4 年期權散戶 ＋ TWSE/TPEx 精準融資維持率 ＋ 6.3 年美股條件勝率矩陣**：透過 `scripts/backfill_macro.py` 補滿 `2023–2026` 外資期權、大小微台散戶（微台起日 `2024-07-29`）與 `2020–2026` 7 檔美股日線；官方個股張數配對收盤價計算精準維持率並註記 `2026/11/24` 法定追繳門檻調整為 `120%`；唯讀整合外資借券空軍總體水位。
5. **官方勘誤事件日曆與前端體驗**：依官方公告修正 18 處 2026–2027 事件日期（含 2027 春節 `2/11` 開紅盤、台灣新國定假日、Fed 2026/11 FOMC、非農與四巫日）；Chart.js 極端值軟截斷防壓扁（支援「展開完整尺度」與真實 Tooltip）與 URL 深連結（`?sector=`、`?date=`、`?premarket=1`）。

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
