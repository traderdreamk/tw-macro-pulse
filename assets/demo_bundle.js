/* tw-macro-pulse v2.2 — 離線示範資料包 */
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
    d, lu: 22 + (i % 9) * 3, ld: 3 + (i % 4), broken: 8 + (i % 5) * 2, one_word: 3 + (i % 3),
    lock_rate: +(64 + (i % 15)).toFixed(1), max_streak: 2 + (i % 3), max_streak_raw: 3 + (i % 3),
    promo_1to2_rate: +(18 + (i % 12)).toFixed(1),
    prev_lu_open_prem: +(1.2 + ((i % 7) - 3) * 0.45).toFixed(2),
    prev_lu_close_ret: +(0.8 + ((i % 9) - 4) * 0.55).toFixed(2),
    prev_lu_win_rate: +(52 + (i % 18)).toFixed(1), prev_lu_stifle_rate: +(22 + (i % 16)).toFixed(1),
    prev_lu_open_prem_ma5: 1.35, prev_lu_close_ret_ma5: 0.92,
    br_rep: +(38 + (i % 10) * 2.5).toFixed(1), ld_anti: +(30 + (i % 8) * 3.0).toFixed(1),
    temp: +(48 + Math.sin(i / 4) * 18).toFixed(1),
    temp_ema3: +(50 + Math.sin(i / 4) * 14).toFixed(1),
    temp_ema3_delta_5d: +(2.1).toFixed(1),
    stage: i % 4 === 0 ? "main_rally" : "startup",
    bear_override: 0,
    pct_ma5: +(50 + Math.sin(i / 3) * 14).toFixed(1), pct_ma20: +(52 + Math.cos(i / 5) * 12).toFixed(1), pct_ma60: +(49 + Math.sin(i / 7) * 8).toFixed(1),
    twse_ma20: +(54 + Math.cos(i / 5) * 10).toFixed(1), otc_ma20: +(50 + Math.sin(i / 4) * 12).toFixed(1),
    adl_all: 1200 + i * 25, adl_twse: 700 + i * 14, adl_otc: 500 + i * 11,
    nh60: 45 + (i % 20), nl60: 18 + (i % 12), turnover_yi: 4800 + i * 15, vol_ratio_20d: +(0.95 + (i % 5) * 0.08).toFixed(2),
    dt_ratio: +(31 + (i % 7) * 0.8).toFixed(1), dt_high_pct: +(18 + (i % 5) * 1.2).toFixed(1),
    taiex: +(28000 + i * 35).toFixed(2), otc: +(265 + i * 0.4).toFixed(2), div_alert: 0,
    inst_f_yi: +((i % 5 - 2) * 40).toFixed(1), inst_t_yi: +(15 + (i % 4) * 8).toFixed(1), inst_d_yi: +((i % 3 - 1) * 12).toFixed(1),
    inst_tot_yi: +((i % 5 - 1.5) * 50).toFixed(1), margin_lots_chg: (i % 6 - 2) * 3200,
  }));
  const latest = recent[recent.length - 1];
  root.DEMO_PULSE_SUMMARY = {
    version: "2.2", schema_version: "2.2", is_demo: true, generated_at: "2026-12-29T22:25:00+08:00",
    trade_date: latest.d, span_years: 6.3, history_days: recent.length, history_range: [recent[0].d, latest.d],
    position_guide: {
      tier: "full",
      label: "🟢 全速進攻",
      pct_label: "100%",
      max_slots: 5,
      reason: "示範資料：大盤站上季線、20MA 寬度 ≥ 45% 且非冰點/退潮，可滿倉順勢進攻（最多 5 檔）。",
      taiex_vs_ma20: 1.01,
      taiex_vs_ma60: 2.35,
      br_5d: 50.0,
      capitulation_override: false,
      override_note: "",
    },
    playbook: {
      temperature: 61.5, temp_ema3: 59.8, temp_delta_5d: 4.8, temp_ema3_delta_5d: 3.2,
      stage: "startup", stage_label: "🌱 啟動", stage_short: "啟動", bear_override: false,
      stage_desc: "示範資料模式：正式部署後自動讀取每日真實數據",
      action_advice: "目前為離線示範資料；部署並完成資料建置後，這裡會自動顯示真實 30 秒作戰劇本。",
      temp_breakdown: [
        { key: "limit_up_momentum", label: "漲停動能", weight_pct: 20, raw_display: "漲停 31 / 跌停 4", score: 67.5, weighted_pts: 13.5 },
        { key: "lock_rate_quality", label: "封板成功率", weight_pct: 20, raw_display: "72.1%", score: 74.2, weighted_pts: 14.84 },
        { key: "profit_effect", label: "昨漲停賺錢效應", weight_pct: 25, raw_display: "均報 +1.35% / 勝率 61.0% / 悶殺 24.0%", score: 60.2, weighted_pts: 15.05 },
        { key: "market_breadth", label: "均線寬度", weight_pct: 20, raw_display: "20MA 53.0% / 5MA 56.0%", score: 56.2, weighted_pts: 11.24 },
        { key: "space_and_volume", label: "空間高度與量能", weight_pct: 15, raw_display: "有效 3 板(名義 4 板) / 量比 1.05x", score: 45.8, weighted_pts: 6.87 },
      ],
      top3_focus: [
        { id: 0, name: "半導體業", quad: "leading", avg_pct: 2.3, lu_cnt: 7, vip_smart_net_yi: 18.4, turnover_share_pct: 32.1, turnover_share_delta_5d: 1.5, chip_tag: "resonance", chip_tag_label: "🔹 籌碼共振" },
        { id: 1, name: "電子零組件業", quad: "improving", avg_pct: 1.9, lu_cnt: 6, vip_smart_net_yi: 9.2, turnover_share_pct: 14.6, turnover_share_delta_5d: 0.8, chip_tag: "resonance", chip_tag_label: "🔹 籌碼共振" },
        { id: 2, name: "通信網路業", quad: "improving", avg_pct: 1.4, lu_cnt: 4, vip_smart_net_yi: 4.5, turnover_share_pct: 6.8, turnover_share_delta_5d: 0.4, chip_tag: "resonance", chip_tag_label: "🔹 籌碼共振" },
      ],
      alerts: [], vol_label: "健康量能", lab_regime: "bull", lab_regime_zh: "多頭", lab_span_years: 6.3,
    },
    latest: {
      ...latest, taiex_pct: 0.85, taiex_ma20: latest.taiex - 300, taiex_ma60: latest.taiex - 680, taiex_vs_ma20_pct: 1.01, taiex_vs_ma60_pct: 2.35, otc_pct: 0.62, otc_idx_ma20: +(latest.otc - 2.1).toFixed(2),
      twse_turnover_yi: 4250, one_word_ratio: 12.5, promo_1to2_hit: 4, promo_1to2_base: 16, promo_2to3_rate: 25.0, promo_3plus_rate: 33.3, prev_lu_n: 26,
      prev_broken_n: 12, broken_repair_rate: 50.0, broken_repair_ret: 0.85, prev_ld_n: 4, ld_antinuke_rate: 50.0, ld_antinuke_ret: -0.4,
      pct_ma5: 56.0, pct_ma60: 51.0, twse_ma5: 57.0, twse_ma60: 52.0, otc_ma5: 54.0, otc_ma60: 49.0,
      adv: 980, dec: 720, nh_nl_ratio: 2.5, div_alert: false, div_reasons: [], vol_label: "健康量能",
      dt_pctile: 58.0, dt_high_pctile: 52.0, bear_override: false,
    },
    streak_leaders: [
      { code: "2330", name: "示範權值", sector: "半導體業", close: 1000, pct: 9.9, streak: 3, one_word: false, turnover_yi: 45.2, vol: 4500, is_liquid: true, rs: 92, dt_ratio: 32.1, vip_tag: "foreign_buy", vip_label: "外資買", smart_net_yi: 5.2, dt_pure_net_yi: 1.1, nt: 1, dp: "release", dp_end: "12/28", fv: 1, frm: 0, fry: 28.5 },
    ],
    first_board_top15: [
      { code: "2454", name: "示範IC", sector: "半導體業", close: 1200, pct: 9.9, streak: 1, one_word: false, turnover_yi: 30.5, rs: 88, dt_ratio: 35.0, vip_tag: "swing_buy", vip_label: "波段買", smart_net_yi: 3.1, dt_pure_net_yi: 0.5, fv: 2, frm: 0, fry: 15.2 },
    ],
    broken_board_top15: [
      { code: "3008", name: "示範光學", sector: "光電業", close: 210, pct: 4.5, drop_from_lu_pct: -4.9, turnover_yi: 12.1, rs: 79, dt_ratio: 41.2, vip_tag: "", vip_label: "", smart_net_yi: 0.8, absorb_tag: "absorb", absorb_label: "🛡️ 承接洗盤", fv: 3, frm: 0, fry: 4.1 },
    ],
    microstructure: {
      high_board_nuke: {
        today_base: 3, today_cont_cnt: 1, today_mild_cnt: 2, today_nuke_cnt: 0, today_nuke_codes: [], today_nuke_items: [],
        today_high_board_watch: [{ code: "2330", name: "示範權值", streak: 3, turnover_yi: 45.2, one_word: false, is_liquid: true, nt: 1, dp: "release", dp_end: "12/28" }],
        alert: false, avg20_base: 42, avg20_nuke_rate: 16.7, avg20_survival_rate: 83.3, avg20_cont_rate: 31.0,
      },
      promotion_funnel: {
        today: { p12: { hit: 4, base: 16, rate: 25.0 }, p23: { hit: 1, base: 4, rate: 25.0 }, p3p: { hit: 1, base: 3, rate: 33.3 } },
        avg20: { p12: { hit: 60, base: 300, rate: 20.0 }, p23: { hit: 18, base: 65, rate: 27.7 }, p3p: { hit: 10, base: 30, rate: 33.3 } },
      },
      capital_style: {
        d5: { lu_by_price: { lt50: 38.0, mid50_200: 44.0, gt200: 18.0 }, tv_by_price: { lt50: 20.0, mid50_200: 40.0, gt200: 40.0 }, lu_by_tv: { lt2: 50.0, mid2_20: 40.0, ge20: 10.0 }, tv_by_tv: { lt2: 10.0, mid2_20: 35.0, ge20: 55.0 } },
        d20: { lu_by_price: { lt50: 35.0, mid50_200: 45.0, gt200: 20.0 }, tv_by_price: { lt50: 18.0, mid50_200: 42.0, gt200: 40.0 }, lu_by_tv: { lt2: 48.0, mid2_20: 41.0, ge20: 11.0 }, tv_by_tv: { lt2: 9.0, mid2_20: 36.0, ge20: 55.0 } },
      },
      loss_bleed_turnaround: {
        today: { d: latest.d, prev_broken_n: 12, broken_repair_cnt: 6, broken_repair_rate: 50.0, broken_repair_ret: 0.85, prev_ld_n: 4, ld_antinuke_cnt: 2, ld_antinuke_rate: 50.0, ld_antinuke_ret: -0.4 },
        ma5: { broken_repair_rate: 52.0, ld_antinuke_rate: 48.0, broken_n: 60, ld_n: 18 },
        avg20: { broken_repair_rate: 46.0, ld_antinuke_rate: 38.0, broken_n: 240, ld_n: 72 },
        hist_baseline: { broken_repair_rate: 39.3, ld_antinuke_rate: 29.1 },
        ice_to_startup_avg: { n: 21, low_sample: false, broken_repair_rate: 63.6, ld_antinuke_rate: 56.3 },
        bleed_state: "stopped", bleed_label: "🩹 虧錢止血・轉折浮現",
        hint: "示範資料：近 5 日炸板修復率 52.0% 高於 6 年均值，短線虧錢效應顯著止血。",
      },
    },
    stage_calibration: [
      { stage: "ice", label: "🧊 冰點", days: 120, day_share_pct: 10.0, sample_stocks: 1200, sample_days_t1: 110, t1_open_prem: 0.9, t1_close_ret: -0.2, t1_win_rate: 44.0, t1_stifle_rate: 31.0, t3_ret: -0.5, t3_win_rate: 42.0 },
      { stage: "startup", label: "🌱 啟動", days: 380, day_share_pct: 31.7, sample_stocks: 6400, sample_days_t1: 380, t1_open_prem: 2.1, t1_close_ret: 0.9, t1_win_rate: 52.0, t1_stifle_rate: 25.0, t3_ret: 1.2, t3_win_rate: 49.0 },
      { stage: "main_rally", label: "🔥 主升", days: 390, day_share_pct: 32.5, sample_stocks: 11800, sample_days_t1: 390, t1_open_prem: 3.2, t1_close_ret: 1.9, t1_win_rate: 59.0, t1_stifle_rate: 21.0, t3_ret: 2.5, t3_win_rate: 54.0 },
      { stage: "climax", label: "⚡ 高潮分歧", days: 90, day_share_pct: 7.5, sample_stocks: 4100, sample_days_t1: 90, t1_open_prem: 2.5, t1_close_ret: -0.4, t1_win_rate: 43.0, t1_stifle_rate: 41.0, t3_ret: -1.1, t3_win_rate: 38.0 },
      { stage: "ebb", label: "🌊 退潮", days: 220, day_share_pct: 18.3, sample_stocks: 3500, sample_days_t1: 220, t1_open_prem: 1.1, t1_close_ret: -0.9, t1_win_rate: 39.0, t1_stifle_rate: 36.0, t3_ret: -1.8, t3_win_rate: 35.0 },
    ],
    stage_calibration_bear_split: {
      main_rally: {
        normal: { days: 340, t1_close_ret: 2.0, t1_win_rate: 60.1 },
        bear: { days: 50, t1_close_ret: 0.7, t1_win_rate: 48.2 },
      },
    },
    historical_twins: {
      twins: [{ date: "2024-05-15", sim_pct: 84.2, stage: "startup", stage_label: "🌱 啟動", temp_ema3: 58.1, lock_rate: 71.0, pct_ma20: 51.2, t1_lu_ret: 2.1, t3_lu_ret: 3.2, t5_lu_ret: 4.1, t3_taiex_pct: 1.1, t5_taiex_pct: 1.8 }],
      summary: { count: 1, avg_t1_lu_ret: 2.1, avg_t3_lu_ret: 3.2, avg_t5_lu_ret: 4.1, t3_win_rate: 100.0, avg_t3_taiex_pct: 1.1 },
    },
    recent_series: recent,
    vip: {
      days_count: 15, date_range: [dates[dates.length - 15], latest.d],
      latest: { d: latest.d, foreign_buy: 45, foreign_sell: 28, foreign_net: 17, foreign_heavy: 6, swing_buy: 12, swing_sell: 5, swing_net: 7, swing_heavy: 3, daytrade_buy: 38, daytrade_sell: 31, daytrade_net: 7, daytrade_heavy: 5, daytrade_pure_heavy: 3, smart_net: 24, dt_overnight_yi: 28.5, dt_pure_overnight_yi: 14.2, dt_hq_overnight_yi: 14.3, dt_lu_overnight_yi: 8.6, dt_pure_lu_overnight_yi: 5.1 },
      dt_buy_pctile: 55, dt_heavy_pctile: 50, dt_pure_heavy_pctile: 52, dt_pure_ov_pctile: 58, dt_lu_ov_pctile: 52, dt_pure_lu_ov_pctile: 54, smart_net_pctile: 78,
      dt_dump_alert: false, dt_dump_reason: "",
      dump_watchlist: [{ code: "3000", name: "示範熱門", sector: "電子零組件業", close: 88, pct: 9.9, is_lu: true, is_broken: false, turnover_yi: 10.2, dt_cnt: 4, dt_pure_cnt: 3, dt_pure_sell_cnt: 0, dt_net_lots: 1200, dt_pure_net_lots: 1000, dt_net_yi: 1.06, dt_pure_net_yi: 0.88, dt_hq_net_yi: 0.18, dt_share_pct: 8.6, dt_pure_share_pct: 8.6, dt_pure_vol_share_pct: 9.2, amplitude_pct: 8.4, smart_net_yi: -0.2, risk_tag: "pure_dt", risk_label: "💣 純隔日沖孤軍", risk_tier: "red", risk_tier_label: "🔴 紅燈：孤軍高危", tier_reason: "純14家孤軍且籌碼佔總量 9.2%・無波段/外資護航", nt: 1, fv: 5, frm: 13, fry: -8.2, top_pure_branches: ["凱基台北(+0.50億)"] }],
      lu_premium_compare: [
        { key: "pure_dt_orphan", label: "💣 純隔日沖孤軍", n: 120, low_sample: false, open_prem: 2.1, close_ret: 0.8, win_rate: 48.0, stifle_rate: 38.0, cont_lu_rate: 16.0 },
        { key: "smart_led", label: "🏦 波段／外資主導", n: 85, low_sample: false, open_prem: 2.6, close_ret: 2.4, win_rate: 62.0, stifle_rate: 22.0, cont_lu_rate: 29.0 },
      ],
      sector_battle: {
        smart_top5: [{ sector: "半導體業", net_yi: 18.4, buy_yi: 32.0, heavy_cnt: 4, top_stocks: [{ label: "2330 示範權值", net_yi: 12.1 }] }],
        daytrade_top5: [{ sector: "電子零組件業", net_yi: 6.2, buy_yi: 12.2, heavy_cnt: 2, top_stocks: [{ label: "3000 示範零組件", net_yi: 2.5 }] }],
      },
      series: dates.slice(-15).map((d, i) => ({ d, foreign_net: 10 + (i % 5) * 3, swing_net: 4 + (i % 3) * 2, daytrade_net: 5 + (i % 4) * 3, foreign_heavy: 4 + (i % 3), swing_heavy: 2 + (i % 2), daytrade_heavy: 4 + (i % 4), daytrade_pure_heavy: 2 + (i % 3), dt_pure_overnight_yi: 10 + (i % 5) * 2, dt_pure_lu_overnight_yi: 4 + (i % 3), dt_lu_overnight_yi: 5 + (i % 4), dt_hq_overnight_yi: 12 + (i % 4) })),
    },
    mainline: { mode: "mainline", label: "🔥 主線明確", hhi: 1620, top3_share_pct: 58.2, top3_sectors: [{ name: "半導體業", share_pct: 28.1 }, { name: "電子零組件業", share_pct: 17.5 }, { name: "通信網路業", share_pct: 12.6 }], basis: "示範資料" },
    rrg_improving_top3: [],
    sectors: [
      { id: 0, name: "半導體業", stock_count: 180, is_small: false, turnover_yi: 1500, turnover_share_pct: 32.1, turnover_share_delta_5d: 1.5, avg_pct: 2.3, lu_cnt: 7, broken_cnt: 2, inst_net_yi: 65, vip_smart_net_yi: 18.4, vip_dt_net_yi: 5.2, chip_tag: "resonance", chip_tag_label: "🔹 籌碼共振", short5: { x: 104.2, y: 102.8, quad: "leading", trail: [[100.5, 100.2], [101.4, 101.1], [102.6, 101.8], [103.5, 102.4], [104.2, 102.8]] }, swing20: { x: 103.5, y: 101.9, quad: "leading", trail: [[100.2, 99.8], [101.1, 100.4], [102.0, 101.0], [102.9, 101.5], [103.5, 101.9]] }, leaders: [] },
      { id: 1, name: "電子零組件業", stock_count: 195, is_small: false, turnover_yi: 680, turnover_share_pct: 14.6, turnover_share_delta_5d: 0.8, avg_pct: 1.9, lu_cnt: 6, broken_cnt: 1, inst_net_yi: 22, vip_smart_net_yi: 9.2, vip_dt_net_yi: 6.2, chip_tag: "resonance", chip_tag_label: "🔹 籌碼共振", short5: { x: 98.4, y: 103.1, quad: "improving", trail: [[95.2, 99.1], [96.0, 100.2], [96.8, 101.5], [97.7, 102.4], [98.4, 103.1]] }, swing20: { x: 98.9, y: 102.0, quad: "improving", trail: [[96.2, 99.4], [97.0, 100.1], [97.5, 100.8], [98.2, 101.5], [98.9, 102.0]] }, leaders: [] },
      { id: 2, name: "通信網路業", stock_count: 88, is_small: false, turnover_yi: 320, turnover_share_pct: 6.8, turnover_share_delta_5d: 0.4, avg_pct: 1.4, lu_cnt: 4, broken_cnt: 1, inst_net_yi: 9, vip_smart_net_yi: 4.5, vip_dt_net_yi: 1.1, chip_tag: "resonance", chip_tag_label: "🔹 籌碼共振", short5: { x: 99.1, y: 101.6, quad: "improving", trail: [[97.1, 98.5], [97.8, 99.4], [98.2, 100.1], [98.7, 100.9], [99.1, 101.6]] }, swing20: { x: 100.8, y: 98.9, quad: "weakening", trail: [[102.2, 101.0], [101.9, 100.4], [101.5, 99.9], [101.1, 99.3], [100.8, 98.9]] }, leaders: [] },
    ],
    subthemes_meta: { count: 2, editorial_note: "編輯參考分類（非交易所官方分類）", top3_focus: [] },
    subthemes: [
      { id: "th_cpo", name: "CPO 矽光子／光通訊", desc: "示範題材", stock_count: 19, is_small: false, turnover_yi: 420, turnover_share_pct: 8.5, turnover_share_delta_5d: 0.9, avg_pct: 2.8, lu_cnt: 3, broken_cnt: 1, inst_net_yi: 12.1, vip_smart_net_yi: 6.4, vip_dt_net_yi: 2.2, chip_tag: "resonance", chip_tag_label: "🔹 籌碼共振", short5: { x: 103.1, y: 102.2, quad: "leading", trail: [[99.8, 100.1], [103.1, 102.2]] }, swing20: { x: 101.9, y: 101.5, quad: "leading", trail: [[100.0, 99.9], [101.9, 101.5]] }, leaders: [] },
      { id: "th_thermal", name: "AI 散熱／液冷", desc: "示範題材", stock_count: 6, is_small: false, turnover_yi: 210, turnover_share_pct: 4.2, turnover_share_delta_5d: 0.5, avg_pct: 2.1, lu_cnt: 1, broken_cnt: 0, inst_net_yi: 5.5, vip_smart_net_yi: 3.1, vip_dt_net_yi: 0.8, chip_tag: "resonance", chip_tag_label: "🔹 籌碼共振", short5: { x: 99.2, y: 101.8, quad: "improving", trail: [[97.4, 99.5], [99.2, 101.8]] }, swing20: { x: 100.4, y: 100.8, quad: "leading", trail: [[99.1, 99.8], [100.4, 100.8]] }, leaders: [] },
    ],
    stock_lookup: { "2330": ["示範權值", 9.9, 0, 1] },
    macro: {
      coverage: { total_days: 15, date_range: [dates[dates.length - 15], latest.d], fields: { taiex: { label: "加權指數", valid_days: 1500, latest: 29000, pctile_ready: true, pctile: 90.0 }, otc: { label: "櫃買指數", valid_days: 1500, latest: 270, pctile_ready: true, pctile: 85.0 }, retailEqRatio: { label: "大小微台綜合散戶比", valid_days: 580, latest: 21.5, pctile_ready: true, pctile: 62.0 }, twseMaintRatio: { label: "上市融資維持率", valid_days: 120, latest: 154.5, pctile_ready: true, pctile: 42.0 } } },
      series: dates.slice(-15).map((d, i) => ({ d, taiex: 29000 + i * 30, otc: 270 + i * 0.3, txForeignOiNet: -20000 + i * 400, top10SpecNearNet: null, txoForeignCallValYi: null, txoForeignPutValYi: null, mtxRetailRatio: 18 + i * 0.2, tmfRetailRatio: 22 + i * 0.3, retailEqRatio: 19.5 + i * 0.24, marginBalYi: 3200 + i * 8, twseMaintRatio: 150 + i * 0.3, otcMaintRatio: 147 + i * 0.25, ...(i === 10 ? { is_settlement: 1 } : {}) })),
      futures_slopes: { latest_date: latest.d, latest_is_settlement: false, crosses_settlement: false, settlement_dates_in_win: [], tmf_eq_share_pct: 37.5, metrics: { txForeignOiNet: { latest: -14400, raw_5d_chg: 2000, clean_post_settle_chg: 2000, clean_base_date: dates[dates.length - 6] }, retailEqRatio: { latest: 22.86, raw_5d_chg: 1.2, clean_post_settle_chg: 1.2, clean_base_date: dates[dates.length - 6] } } },
      maint_regime: { change_date: "2026-11-24", old_call_pct: 130.0, new_call_pct: 120.0, current_call_pct: 120.0, latest_twse: 154.5, latest_otc: 150.5, latest_all: 153.2, buffer_to_call_pp: 34.5, pre_change_days: 100, post_change_days: 20, anomaly_count: 0 },
      us_market: { updated_at: "示範快取", symbols: [{ short: "SOX", name: "費城半導體", price: 5200, changePct: 1.1 }, { short: "TSM", name: "台積電 ADR", price: 210, changePct: 0.9 }, { short: "NVDA", name: "輝達", price: 140, changePct: 0.8 }, { short: "IXIC", name: "那斯達克", price: 20100, changePct: 0.5 }, { short: "VIX", name: "恐慌指數", price: 14.5, changePct: -2.1 }, { short: "USDTWD", name: "美元/台幣", price: 32.9, changePct: -0.1, unit: "fx" }] },
      us_cond_matrix: { available: false, alignment_mode: "cumulative_holiday_window", us_span: [], us_days: 0, matched_tw_days: 0, multi_bar_holiday_days: 0, skipped_us_holiday_days: 0, buckets: [], temp_x_us_matrix: null, overnight_hint: null },
      open_gap_stats: { source: "示範資料", span: [recent[0].d, latest.d], gap_up_10: { n: 20, black_k_rate: 45.0, red_k_rate: 55.0, fade_1pct_rate: 15.0, avg_intraday_ret: 0.15, avg_close_ret: 1.05 }, gap_up_15: { n: 10, black_k_rate: 35.0, red_k_rate: 65.0, fade_1pct_rate: 12.0, avg_intraday_ret: 0.3, avg_close_ret: 1.5 }, gap_dn_10: { n: 18, black_k_rate: 44.4, red_k_rate: 55.6, fade_1pct_rate: 16.7, avg_intraday_ret: 0.3, avg_close_ret: -0.9 } },
      sbl_summary: { valid_days: 0, latest_date: null, latest_balance_lots: null, latest_chg_lots: null, streak_dir: "flat", streak_days: 0, pctile_ready: false, pctile: null, tail: [] },
    },
    events_upcoming: [],
    events_calendar: [{ date: "2027-01-13", type: "us_cpi", title: "美國CPI物價指數", note: "示範事件", severity: "high" }],
    data_quality: { index_source: "demo", corp_actions_events: 0, vip_days: 15, macro_days: 15, sectors_count: 3, subthemes_count: 2, maint_ratio_days: 120, tmf_launch_date: "2024-07-29" },
  };
  root.DEMO_PULSE_LONG = {
    version: "2.2", days_count: recent.length, date_range: [recent[0].d, latest.d],
    cols: ["d", "taiex", "otc", "temp", "temp_ema3", "stage", "bear_override", "lu", "ld", "broken", "lock_rate", "prev_lu_open_prem", "prev_lu_close_ret", "prev_lu_win_rate", "prev_lu_stifle_rate", "max_streak", "max_streak_raw", "pct_ma20", "pct_ma5", "twse_ma20", "otc_ma20", "adl_all", "nh60", "nl60", "turnover_yi", "vol_ratio_20d", "dt_ratio", "div_alert", "inst_tot_yi", "inst_f_yi", "inst_t_yi", "margin_lots_chg", "broken_repair_rate", "ld_antinuke_rate"],
    rows: recent.map((r) => [r.d, r.taiex, r.otc, r.temp, r.temp_ema3, r.stage, r.bear_override, r.lu, r.ld, r.broken, r.lock_rate, r.prev_lu_open_prem, r.prev_lu_close_ret, r.prev_lu_win_rate, r.prev_lu_stifle_rate, r.max_streak, r.max_streak_raw, r.pct_ma20, r.pct_ma5, r.twse_ma20, r.otc_ma20, r.adl_all, r.nh60, r.nl60, r.turnover_yi, r.vol_ratio_20d, r.dt_ratio, r.div_alert, r.inst_tot_yi, r.inst_f_yi, r.inst_t_yi, r.margin_lots_chg, r.br_rep, r.ld_anti]),
  };
})(typeof window !== "undefined" ? window : globalThis);
