/* tw-macro-pulse v1.0 — 離線示範資料包（當本地或遠端 JSON 暫不可用時優雅降級） */
(function (root) {
  "use strict";
  const dates = [];
  const base = new Date("2026-10-01T00:00:00Z");
  for (let i = 0; i < 60; i++) {
    const d = new Date(base.getTime() + i * 86400000);
    if (d.getUTCDay() === 0 || d.getUTCDay() === 6) continue;
    dates.push(d.toISOString().slice(0, 10));
  }
  const recent = dates.map((d, i) => ({
    d,
    lu: 22 + (i % 9) * 3,
    ld: 3 + (i % 4),
    broken: 8 + (i % 5) * 2,
    one_word: 3 + (i % 3),
    lock_rate: +(64 + (i % 15)).toFixed(1),
    max_streak: 2 + (i % 3),
    promo_1to2_rate: +(18 + (i % 12)).toFixed(1),
    prev_lu_open_prem: +(1.2 + ((i % 7) - 3) * 0.45).toFixed(2),
    prev_lu_close_ret: +(0.8 + ((i % 9) - 4) * 0.55).toFixed(2),
    prev_lu_win_rate: +(52 + (i % 18)).toFixed(1),
    prev_lu_stifle_rate: +(22 + (i % 16)).toFixed(1),
    prev_lu_open_prem_ma5: 1.35,
    prev_lu_close_ret_ma5: 0.92,
    temp: +(48 + Math.sin(i / 4) * 18).toFixed(1),
    stage: i % 4 === 0 ? "main_rally" : "startup",
    pct_ma5: +(50 + Math.sin(i / 3) * 14).toFixed(1),
    pct_ma20: +(52 + Math.cos(i / 5) * 12).toFixed(1),
    pct_ma60: +(49 + Math.sin(i / 7) * 8).toFixed(1),
    twse_ma20: +(54 + Math.cos(i / 5) * 10).toFixed(1),
    otc_ma20: +(50 + Math.sin(i / 4) * 12).toFixed(1),
    adl_all: 1200 + i * 25,
    adl_twse: 700 + i * 14,
    adl_otc: 500 + i * 11,
    nh60: 45 + (i % 20),
    nl60: 18 + (i % 12),
    turnover_yi: 4800 + i * 15,
    vol_ratio_20d: +(0.95 + (i % 5) * 0.08).toFixed(2),
    dt_ratio: +(36 + (i % 7) * 1.1).toFixed(1),
    dt_high_pct: +(20 + (i % 5) * 1.5).toFixed(1),
    taiex: +(28000 + i * 35).toFixed(2),
    otc: +(265 + i * 0.4).toFixed(2),
    div_alert: 0,
    inst_f_yi: +((i % 5 - 2) * 40).toFixed(1),
    inst_t_yi: +(15 + (i % 4) * 8).toFixed(1),
    inst_d_yi: +((i % 3 - 1) * 12).toFixed(1),
    inst_tot_yi: +((i % 5 - 1.5) * 50).toFixed(1),
    margin_lots_chg: (i % 6 - 2) * 3200,
  }));
  const latest = recent[recent.length - 1];
  root.DEMO_PULSE_SUMMARY = {
    version: "1.0",
    schema_version: "1.0",
    is_demo: true,
    generated_at: "2026-12-26T00:00:00+08:00",
    trade_date: latest.d,
    span_years: 6.1,
    history_days: recent.length,
    history_range: [recent[0].d, latest.d],
    playbook: {
      temperature: 61.5,
      temp_delta_5d: 4.8,
      stage: "main_rally",
      stage_label: "🔥 主升",
      stage_short: "主升",
      stage_desc: "示範資料模式：正式部署後自動讀取每日真實數據",
      action_advice: "目前為離線示範資料；部署並完成資料建置後，這裡會自動顯示真實 30 秒作戰劇本。",
      temp_breakdown: [
        { key: "limit_up_momentum", label: "漲停動能", weight_pct: 20, raw_display: "漲停 31 / 跌停 4", score: 67.5, weighted_pts: 13.5 },
        { key: "lock_rate_quality", label: "封板成功率", weight_pct: 20, raw_display: "72.1%", score: 74.2, weighted_pts: 14.84 },
        { key: "profit_effect", label: "昨漲停賺錢效應", weight_pct: 25, raw_display: "均報 +1.35% / 勝率 61.0% / 悶殺 24.0%", score: 60.2, weighted_pts: 15.05 },
        { key: "market_breadth", label: "均線寬度", weight_pct: 20, raw_display: "20MA 53.0% / 5MA 56.0%", score: 56.2, weighted_pts: 11.24 },
        { key: "space_and_volume", label: "空間高度與量能", weight_pct: 15, raw_display: "最高 3 板 / 量比 1.05x", score: 45.8, weighted_pts: 6.87 },
      ],
      top3_focus: [
        { id: 0, name: "半導體業", quad: "leading", avg_pct: 2.3, lu_cnt: 7, vip_smart_net_yi: 18.4, turnover_share_pct: 32.1 },
        { id: 1, name: "電子零組件業", quad: "improving", avg_pct: 1.9, lu_cnt: 6, vip_smart_net_yi: 9.2, turnover_share_pct: 14.6 },
        { id: 2, name: "通信網路業", quad: "improving", avg_pct: 1.4, lu_cnt: 4, vip_smart_net_yi: 4.5, turnover_share_pct: 6.8 },
      ],
      alerts: [],
      vol_label: "健康量能",
      lab_regime: "bull",
      lab_regime_zh: "多頭",
      lab_span_years: 6.1,
    },
    latest: {
      ...latest,
      taiex_pct: 0.85, taiex_ma20: latest.taiex - 300, otc_pct: 0.62, otc_idx_ma20: +(latest.otc - 2.1).toFixed(2),
      twse_turnover_yi: 4250, one_word_ratio: 12.5, promo_1to2_hit: 4, promo_1to2_base: 16,
      prev_lu_n: 26, pct_ma5: 56.0, pct_ma60: 51.0, twse_ma5: 57.0, twse_ma60: 52.0,
      otc_ma5: 54.0, otc_ma60: 49.0, adv: 980, dec: 720, nh_nl_ratio: 2.5,
      div_alert: false, div_reasons: [], vol_label: "健康量能", dt_pctile: 58.0, dt_high_pctile: 52.0,
    },
    streak_leaders: [
      { code: "2330", name: "示範權值", sector: "半導體業", close: 1000, pct: 9.9, streak: 2, one_word: false, turnover_yi: 45.2, rs: 92 },
    ],
    stage_calibration: [
      { stage: "ice", label: "🧊 冰點", days: 120, day_share_pct: 10.0, sample_stocks: 1200, t1_open_prem: 0.9, t1_close_ret: -0.2, t1_win_rate: 44.0, t1_stifle_rate: 31.0, t3_ret: -0.5, t3_win_rate: 42.0 },
      { stage: "startup", label: "🌱 啟動", days: 320, day_share_pct: 26.7, sample_stocks: 5400, t1_open_prem: 2.1, t1_close_ret: 0.9, t1_win_rate: 52.0, t1_stifle_rate: 25.0, t3_ret: 1.2, t3_win_rate: 49.0 },
      { stage: "main_rally", label: "🔥 主升", days: 460, day_share_pct: 38.3, sample_stocks: 13800, t1_open_prem: 3.2, t1_close_ret: 1.9, t1_win_rate: 59.0, t1_stifle_rate: 21.0, t3_ret: 2.5, t3_win_rate: 54.0 },
      { stage: "climax", label: "⚡ 高潮分歧", days: 110, day_share_pct: 9.2, sample_stocks: 4800, t1_open_prem: 2.5, t1_close_ret: -0.4, t1_win_rate: 43.0, t1_stifle_rate: 41.0, t3_ret: -1.1, t3_win_rate: 38.0 },
      { stage: "ebb", label: "🌊 退潮", days: 190, day_share_pct: 15.8, sample_stocks: 2900, t1_open_prem: 1.1, t1_close_ret: -0.9, t1_win_rate: 39.0, t1_stifle_rate: 36.0, t3_ret: -1.8, t3_win_rate: 35.0 },
    ],
    recent_series: recent,
    vip: {
      days_count: 15,
      date_range: [dates[dates.length - 15], latest.d],
      latest: { d: latest.d, foreign_buy: 45, foreign_sell: 28, foreign_net: 17, foreign_heavy: 6, swing_buy: 12, swing_sell: 5, swing_net: 7, swing_heavy: 3, daytrade_buy: 38, daytrade_sell: 31, daytrade_net: 7, daytrade_heavy: 5, smart_net: 24 },
      dt_buy_pctile: 55, dt_heavy_pctile: 50, smart_net_pctile: 78,
      dt_dump_alert: false, dt_dump_reason: "",
      sector_battle: {
        smart_top5: [{ sector: "半導體業", net_yi: 18.4, buy_yi: 32.0, heavy_cnt: 4, top_stocks: [{ label: "2330 示範權值", net_yi: 12.1 }] }],
        daytrade_top5: [{ sector: "電子零組件業", net_yi: 9.8, buy_yi: 18.2, heavy_cnt: 3, top_stocks: [{ label: "3000 示範零組件", net_yi: 4.5 }] }],
      },
      series: dates.slice(-15).map((d, i) => ({
        d, foreign_net: 10 + (i % 5) * 3, swing_net: 4 + (i % 3) * 2, daytrade_net: 5 + (i % 4) * 3,
        foreign_heavy: 4 + (i % 3), swing_heavy: 2 + (i % 2), daytrade_heavy: 4 + (i % 4),
      })),
    },
    mainline: { mode: "mainline", label: "🔥 主線明確", hhi: 1620, top3_share_pct: 58.2, top3_sectors: [{ name: "半導體業", share_pct: 28.1 }, { name: "電子零組件業", share_pct: 17.5 }, { name: "通信網路業", share_pct: 12.6 }], basis: "示範資料" },
    sectors: [
      { id: 0, name: "半導體業", stock_count: 180, is_small: false, turnover_yi: 1500, turnover_share_pct: 32.1, avg_pct: 2.3, lu_cnt: 7, broken_cnt: 2, inst_net_yi: 65, vip_smart_net_yi: 18.4, vip_dt_net_yi: 5.2, short5: { x: 104.2, y: 102.8, quad: "leading", trail: [[100.5, 100.2], [101.4, 101.1], [102.6, 101.8], [103.5, 102.4], [104.2, 102.8]] }, swing20: { x: 103.5, y: 101.9, quad: "leading", trail: [[100.2, 99.8], [101.1, 100.4], [102.0, 101.0], [102.9, 101.5], [103.5, 101.9]] }, leaders: [{ code: "2330", name: "示範權值", close: 1000, pct: 9.9, turnover_yi: 45.2, vol: 4500, is_lu: true, is_broken: false, streak: 2, rs: 92, is_disposal: false, is_notice: false }] },
      { id: 1, name: "電子零組件業", stock_count: 195, is_small: false, turnover_yi: 680, turnover_share_pct: 14.6, avg_pct: 1.9, lu_cnt: 6, broken_cnt: 1, inst_net_yi: 22, vip_smart_net_yi: 9.2, vip_dt_net_yi: 9.8, short5: { x: 98.4, y: 103.1, quad: "improving", trail: [[95.2, 99.1], [96.0, 100.2], [96.8, 101.5], [97.7, 102.4], [98.4, 103.1]] }, swing20: { x: 98.9, y: 102.0, quad: "improving", trail: [[96.2, 99.4], [97.0, 100.1], [97.5, 100.8], [98.2, 101.5], [98.9, 102.0]] }, leaders: [] },
      { id: 2, name: "通信網路業", stock_count: 88, is_small: false, turnover_yi: 320, turnover_share_pct: 6.8, avg_pct: 1.4, lu_cnt: 4, broken_cnt: 1, inst_net_yi: 9, vip_smart_net_yi: 4.5, vip_dt_net_yi: 1.1, short5: { x: 99.1, y: 101.6, quad: "improving", trail: [[97.1, 98.5], [97.8, 99.4], [98.2, 100.1], [98.7, 100.9], [99.1, 101.6]] }, swing20: { x: 100.8, y: 98.9, quad: "weakening", trail: [[102.2, 101.0], [101.9, 100.4], [101.5, 99.9], [101.1, 99.3], [100.8, 98.9]] }, leaders: [] },
    ],
    stock_lookup: { "2330": ["示範權值", 9.9, 0, 1] },
    macro: {
      coverage: { total_days: 15, date_range: [dates[dates.length - 15], latest.d], fields: { txForeignOiNet: { label: "外資台指期未平倉", valid_days: 15, latest: -18000, pctile_ready: false, pctile: null } } },
      series: dates.slice(-15).map((d, i) => ({ d, taiex: 29000 + i * 30, otc: 270 + i * 0.3, txForeignOiNet: -20000 + i * 400, top10SpecNearNet: null, txoForeignCallValYi: null, txoForeignPutValYi: null, mtxRetailRatio: null, tmfRetailRatio: null, marginBalYi: 3200 + i * 8 })),
      us_market: { updated_at: "示範快取", symbols: [{ short: "SOX", name: "費城半導體", price: 5200, changePct: 1.1 }, { short: "TSM", name: "台積電 ADR", price: 210, changePct: 0.9 }] },
      open_gap_stats: { source: "示範資料", span: [recent[0].d, latest.d], gap_up_10: { n: 20, black_k_rate: 55.0, red_k_rate: 45.0, fade_1pct_rate: 25.0, avg_intraday_ret: -0.25, avg_close_ret: 1.05 }, gap_up_15: { n: 10, black_k_rate: 60.0, red_k_rate: 40.0, fade_1pct_rate: 30.0, avg_intraday_ret: -0.4, avg_close_ret: 1.2 }, gap_dn_10: { n: 18, black_k_rate: 44.4, red_k_rate: 55.6, fade_1pct_rate: 16.7, avg_intraday_ret: 0.3, avg_close_ret: -0.9 } },
      long_inst_margin_tail: recent.map((r) => ({ d: r.d, inst_tot_yi: r.inst_tot_yi, inst_f_yi: r.inst_f_yi, inst_t_yi: r.inst_t_yi, margin_lots_chg: r.margin_lots_chg })),
    },
    events_upcoming: [],
    events_calendar: [{ date: "2026-12-16", type: "futures_settlement", title: "12 月台指期結算日", note: "示範事件", severity: "high" }],
    data_quality: { index_source: "demo", corp_actions_events: 0, vip_days: 15, macro_days: 15, sectors_count: 3 },
  };
  root.DEMO_PULSE_LONG = {
    version: "1.0",
    days_count: recent.length,
    date_range: [recent[0].d, latest.d],
    cols: ["d", "taiex", "otc", "temp", "stage", "lu", "ld", "broken", "lock_rate", "prev_lu_open_prem", "prev_lu_close_ret", "prev_lu_win_rate", "prev_lu_stifle_rate", "max_streak", "pct_ma20", "pct_ma5", "twse_ma20", "otc_ma20", "adl_all", "nh60", "nl60", "turnover_yi", "vol_ratio_20d", "dt_ratio", "div_alert", "inst_tot_yi", "inst_f_yi", "inst_t_yi", "margin_lots_chg"],
    rows: recent.map((r) => [r.d, r.taiex, r.otc, r.temp, r.stage, r.lu, r.ld, r.broken, r.lock_rate, r.prev_lu_open_prem, r.prev_lu_close_ret, r.prev_lu_win_rate, r.prev_lu_stifle_rate, r.max_streak, r.pct_ma20, r.pct_ma5, r.twse_ma20, r.otc_ma20, r.adl_all, r.nh60, r.nl60, r.turnover_yi, r.vol_ratio_20d, r.dt_ratio, r.div_alert, r.inst_tot_yi, r.inst_f_yi, r.inst_t_yi, r.margin_lots_chg]),
  };
})(typeof window !== "undefined" ? window : globalThis);
