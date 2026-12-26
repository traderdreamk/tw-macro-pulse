# tw-macro-pulse — 台股動能水溫與資金輪動戰情室 v1.0

個人台股生態鏈第 3 站（`$0/月` 純靜態架構：Python + GitHub Actions + GitHub Pages），定位為動能鎖漲交易者的「**每日盤後作戰水溫計 ＋ 族群資金輪動雷達 ＋ 盤前 60 秒美股對照中心**」。

- 姊妹站 1：[`tw-stock-screener`](https://traderdreamk.github.io/tw-stock-screener/)（盤後選股、27 VIP 分點、35 官方產業、90 日總經與美股隔夜）
- 姊妹站 2：[`tw-backtest-lab`](https://traderdreamk.github.io/tw-backtest-lab/)（6～8 年全市場歷史日 K、官方除權息減資、19 策略多空評分卡）
- 本站：[`tw-macro-pulse`](https://traderdreamk.github.io/tw-macro-pulse/)

## 6 大核心功能模組
1. **30 秒明日作戰劇本卡 ＋ 短線情緒週期**：白箱 5 因子 0–100 動能水溫、5 階段狀態燈（冰點／啟動／主升／高潮分歧／退潮）、漲跌停／炸板／封板率、昨日漲停今日開盤溢價與悶殺率、連板梯隊與 6 年歷史階段校準表。
2. **市場寬度・拉積盤背離 ＆ 量能當沖溫度**：TWSE vs OTC 前向還原 5/20/60MA、ADL、60 日新高新低、拉積盤失真背離警報、量比與當沖過熱百分位。
3. **27 家 VIP 分點總體溫度計**：權威三派系（外資 5、波段 3、隔日沖 19）逐日金額與重押檔數（≥500 張）、明日早盤倒貨賣壓警報、產業砲火對照。
4. **35 官方產業 RRG 四象限 ＋ 主線 vs 電風扇指數**：5 日／20 日互動 RRG 與近 5 期軌跡、HHI 集中度、領頭羊 Top 8 展開抽屜，並支援同網域唯讀讀取主站自選／持股／自訂題材象限分佈。
5. **盤前 60 秒美股對照 ＋ 多年度籌碼水位**：非同步唯讀主站隔夜美股快照（5 秒逾時自動降級）、台股跳空開高歷史收黑統計、永久累積 `macro_archive.json.gz`。
6. **2026–2027 台股重大事件避雷日曆**：台指期結算（遇假日順延）、10 日營收、季報死線、MSCI 季度調整、FOMC 與國定休市日倒數。

## 本機執行與驗證
```bash
pip install -r requirements.txt

# 增量更新官方 TWSE/TPEx 指數歷史
python3 scripts/fetch_index_history.py --start-year 2019 --incremental

# 計算全站靜態資料（傳入姊妹站淺複製目錄）
python3 scripts/build_pulse.py --lab-dir _ext/lab --screener-dir _ext/screener

# 執行全部自動化驗證
python3 -m py_compile scripts/*.py tests/*.py
python3 -m unittest discover -s tests -v
node --check assets/app.js && node --check assets/demo_bundle.js
node --test tests/test_frontend.mjs
```

> 自動排程：週一至週五台灣時間 `22:25`（UTC `14:25`）透過 `.github/workflows/daily_pulse.yml` 自動接力更新。
