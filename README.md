# tw-macro-pulse — 台股動能水溫與資金輪動戰情室 v1.1

個人台股生態鏈第 3 站（`$0/月` 純靜態架構：Python + GitHub Actions + GitHub Pages），定位為動能鎖漲交易者的「**每日盤後作戰水溫計 ＋ 族群資金輪動雷達 ＋ 盤前 60 秒美股對照中心**」。

- 姊妹站 1：[`tw-stock-screener`](https://traderdreamk.github.io/tw-stock-screener/)（盤後選股、27 VIP 分點、35 官方產業、90 日總經與美股隔夜）
- 姊妹站 2：[`tw-backtest-lab`](https://traderdreamk.github.io/tw-backtest-lab/)（6～8 年全市場歷史日 K、官方除權息減資、19 策略多空評分卡）
- 本站：[`tw-macro-pulse`](https://traderdreamk.github.io/tw-macro-pulse/)

## 6 大核心功能模組（v1.1 旗艦校準版）
1. **30 秒明日作戰劇本卡 ＋ 盤後復盤 3 頁籤**：白箱 5 因子水溫＋3 日 EMA 平滑與空頭降階保護、連板空間梯隊（預設濾除 `< 0.5 億` 僵屍股）、首板強勢 Top 15、炸板殘骸與承接榜、一鍵複製看盤代號、近 30 日覆盤時光機與 6 年歷史相似盤勢鏡像（Historical Twins）。
2. **市場寬度・拉積盤背離 ＆ 量能當沖溫度**：TWSE vs OTC 前向還原 5/20/60MA、ADL、60 日新高新低、拉積盤失真背離警報、量比與當沖過熱百分位。
3. **27 家 VIP 分點總體溫度計**：區分純隔日沖 14 家與總公司 5 家之留倉鎖碼口徑、明日早盤倒貨賣壓警報、**明日 09:00 隔日沖重押倒貨高危 Top 10 名單**與產業砲火對照。
4. **35 官方產業 RRG 四象限 ＋ 5 日資金斜率**：焦點／領先／改善／全部篩選與手機防疊字標籤、雙向 VIP Top 3 主流推薦與籌碼標籤（`chip_tag`）、成交比重 5 日流入斜率排序、領頭羊抽屜與主站唯讀自選／持股連動。
5. **☀️ 08:30 盤前 60 秒快覽 ＋ 多年度籌碼水位**：平日 `07:00–09:05` 自動展開隔夜美股快照（SOX/TSM/NVDA/VIX/USDTWD）、歷史跳空收黑率與倒貨高危提醒；永久累積 `macro_archive.json.gz`（含 1,938 日官方雙指數覆蓋）。
6. **2026–2027 台股與總經避雷日曆**：台指期結算（遇假日順延）、10 日營收、季報死線、MSCI 季度調整、FOMC、**美國 CPI、非農就業、美股四巫日**與國定休市日倒數。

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
