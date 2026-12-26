/* 台股動能水溫與資金輪動戰情室 — 前端主程式 (v1.1) */
(function () {
  "use strict";

  const APP_VERSION = "1.1";
  const SCREENER_BASE = "https://traderdreamk.github.io/tw-stock-screener/";
  const SCREENER_MACRO_URL = "https://traderdreamk.github.io/tw-stock-screener/data/macro.json";

  const QUAD_META = {
    leading: { label: "領先", en: "Leading", color: "#f43f5e", bg: "rgba(244, 63, 94, 0.14)" },
    improving: { label: "改善", en: "Improving", color: "#0ea5e9", bg: "rgba(14, 165, 233, 0.14)" },
    weakening: { label: "轉弱", en: "Weakening", color: "#f59e0b", bg: "rgba(245, 158, 11, 0.15)" },
    lagging: { label: "落後", en: "Lagging", color: "#10b981", bg: "rgba(16, 185, 129, 0.14)" },
  };

  const STAGE_STYLE = {
    ice: { label: "🧊 冰點", cls: "bg-sky-500/15 text-sky-700 dark:text-sky-300 border border-sky-500/30" },
    startup: { label: "🌱 啟動", cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30" },
    main_rally: { label: "🔥 主升", cls: "bg-rose-500/15 text-rose-700 dark:text-rose-300 border border-rose-500/30" },
    climax: { label: "⚡ 高潮分歧", cls: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-500/30" },
    ebb: { label: "🌊 退潮", cls: "bg-slate-500/20 text-slate-700 dark:text-slate-200 border border-slate-400/40" },
  };

  const EVENT_TYPE_ZH = {
    futures_settlement: "台指期結算",
    revenue: "月營收截止",
    earnings: "財報死線",
    msci: "MSCI 調整",
    fomc: "美國 FOMC",
    us_cpi: "美國 CPI",
    us_nfp: "美國非農",
    us_quad_witching: "美股四巫日",
    holiday: "休市連假",
  };

  const INDEX_SRC_ZH = {
    official_twse_tpex: "TWSE/TPEx 官方日線",
    hybrid_macro_eqw: "官方近期 + 等權銜接",
    synthetic_eqw: "等權合成指數",
    demo: "離線示範資料",
  };

  const CHIP_TAG_CLS = {
    resonance: "tw-down-bg",
    dt_driven: "tw-amber-bg",
    smart_dump: "tw-up-bg",
    neutral: "bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400",
  };

  const state = {
    summary: null,
    summarySource: "demo",
    longRows: null,
    longLoading: false,
    sentimentRange: "60",
    boardTab: "streak",       // streak | first | broken
    filterLiquidStreak: true,
    calibTab: "calib",        // calib | twins
    replayDate: "",           // "" = latest
    breadthMode: "ma20",
    vipMode: "net",           // net | overnight | heavy
    rrgMode: "short5",
    rrgFilter: "top12",       // top12 | leading | improving | all
    showSmallSectors: false,
    sectorSort: "avg_pct",
    macroMode: "inst",
    eventFilter: "all",
    usMacroLive: null,
    usMacroSource: "本地快取",
    premarketOpen: false,
    toastTimer: null,
    charts: {},
  };

  /* ---------------- 安全與格式化工具 ---------------- */
  function escHtml(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeHttpUrl(rawUrl) {
    const s = String(rawUrl ?? "").trim();
    if (!s) return "#";
    try {
      const parsed = new URL(s);
      if (parsed.protocol === "https:" || parsed.protocol === "http:") return parsed.href;
    } catch (_e) {}
    return "#";
  }

  function safeGetStorage(key, fallback = null) {
    try {
      if (typeof localStorage === "undefined") return fallback;
      const v = localStorage.getItem(String(key));
      return v !== null ? v : fallback;
    } catch (_e) { return fallback; }
  }

  function safeGetJsonStorage(key, fallback = null) {
    const raw = safeGetStorage(key, null);
    if (!raw) return fallback;
    try { return JSON.parse(raw); } catch (_e) { return fallback; }
  }

  function safeSetPulseStorage(key, val) {
    const k = String(key ?? "");
    if (!k.startsWith("tw_pulse_")) {
      throw new Error(`Forbidden localStorage write outside tw_pulse_* namespace: ${k}`);
    }
    try {
      if (typeof localStorage !== "undefined") localStorage.setItem(k, String(val));
      return true;
    } catch (_e) { return false; }
  }

  function formatNum(v, digits = 1, plus = false) {
    if (v === null || v === undefined || v === "" || !Number.isFinite(Number(v))) return "—";
    const n = Number(v);
    return `${plus && n > 0 ? "+" : ""}${n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
  }

  function formatPct(v, digits = 2, plus = true) {
    const s = formatNum(v, digits, plus);
    return s === "—" ? "—" : `${s}%`;
  }

  function twColorClass(v) {
    if (v === null || v === undefined || !Number.isFinite(Number(v)) || Number(v) === 0) return "tw-flat";
    return Number(v) > 0 ? "tw-up" : "tw-down";
  }

  function getStageMeta(stageKey) {
    return STAGE_STYLE[stageKey] || STAGE_STYLE.startup;
  }

  function classifyQuadrant(x, y) {
    if (Number(x) >= 100 && Number(y) >= 100) return "leading";
    if (Number(x) < 100 && Number(y) >= 100) return "improving";
    if (Number(x) >= 100 && Number(y) < 100) return "weakening";
    return "lagging";
  }

  function showToast(msg, durationMs = 2400) {
    const el = document.getElementById("pulseToast");
    if (!el) return;
    el.textContent = String(msg || "");
    el.classList.remove("hidden");
    if (state.toastTimer) clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => el.classList.add("hidden"), durationMs);
  }

  function formatCopyCodes(rows) {
    const seen = new Set();
    const codes = [];
    for (const r of (Array.isArray(rows) ? rows : [])) {
      const c = String(r?.code || "").trim();
      if (c && !seen.has(c)) { seen.add(c); codes.push(c); }
    }
    return codes.join(", ");
  }

  async function copyTextSafe(text) {
    if (!text) return false;
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (_e) {}
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = Boolean(document.execCommand?.("copy"));
      document.body.removeChild(ta);
      return ok;
    } catch (_e) { return false; }
  }

  /* ---------------- 盤前快覽 / 覆盤時光機 / RRG 防疊字 / 事件補齊純函式 ---------------- */
  function isTaiwanPremarketWindow(nowDate = new Date()) {
    const tw = new Date(nowDate.getTime() + 8 * 3600000);
    const wd = tw.getUTCDay(); // 1..5 Mon..Fri
    const mins = tw.getUTCHours() * 60 + tw.getUTCMinutes();
    return wd >= 1 && wd <= 5 && mins >= 7 * 60 && mins <= 9 * 60 + 5;
  }

  function buildPremarketBrief(usMarket, openGapStats) {
    const syms = usMarket?.symbols || [];
    const pick = (k) => syms.find((s) => s.short === k);
    const sox = pick("SOX");
    const tsm = pick("TSM");
    const nvda = pick("NVDA");
    const vix = pick("VIX");
    const fx = pick("USDTWD");
    const key5 = [sox, tsm, nvda, vix, fx].filter(Boolean);

    const avgTech = [sox, tsm].filter(Boolean).map((x) => Number(x.changePct || 0));
    const techMove = avgTech.length ? avgTech.reduce((a, b) => a + b, 0) / avgTech.length : 0;
    const g15 = openGapStats?.gap_up_15;
    const g10 = openGapStats?.gap_up_10;
    const gd = openGapStats?.gap_dn_10;
    let caution = "美股隔夜波動溫和，聚焦盤中量價與領先族群延續性。";
    if (techMove >= 1.5 && g15?.black_k_rate != null) {
      caution = `費半/TSM 強彈（均 ${formatPct(techMove, 2)}），歷史台股跳空開高 ≥1.5% 收黑率 ${formatNum(g15.black_k_rate, 1)}%（殺逾1%機率 ${formatNum(g15.fade_1pct_rate, 1)}%），開盤勿情緒追高！`;
    } else if (techMove >= 0.8 && g10?.black_k_rate != null) {
      caution = `科技股偏多（均 ${formatPct(techMove, 2)}），歷史台股開高 ≥1.0% 收黑率 ${formatNum(g10.black_k_rate, 1)}%，確認站穩開盤價與量能再切入。`;
    } else if (techMove <= -1.2 && gd?.red_k_rate != null) {
      caution = `費半/TSM 偏弱（均 ${formatPct(techMove, 2)}），歷史台股開低 ≤-1.0% 收黑率 ${formatNum(gd.black_k_rate, 1)}%（僅 ${formatNum(gd.red_k_rate, 1)}% 收紅），嚴控接刀風險。`;
    }
    return { key5, caution, techMove: +techMove.toFixed(2) };
  }

  function buildReplaySnapshot(summary, dateStr) {
    if (!summary || !dateStr || dateStr === summary.trade_date) return null;
    const row = (summary.recent_series || []).find((r) => r.d === dateStr);
    if (!row) return null;
    const stMeta = getStageMeta(row.stage);
    return {
      isReplay: true,
      date: row.d,
      temperature: row.temp,
      temp_ema3: row.temp_ema3 ?? row.temp,
      temp_ema3_delta_5d: row.temp_ema3_delta_5d ?? 0,
      stage: row.stage,
      stage_label: stMeta.label,
      bear_override: Boolean(row.bear_override),
      action_advice: `【歷史覆盤 ${row.d}】當日即時水溫 ${formatNum(row.temp, 1)} / 3日平滑 ${formatNum(row.temp_ema3 ?? row.temp, 1)}，判定階段「${stMeta.label}」。${row.div_alert ? "出現拉積盤背離警示。" : ""}`,
      latest: {
        ...row,
        otc_idx_ma20: null,
        taiex_ma20: null,
        taiex_pct: null,
        otc_pct: null,
        one_word_ratio: row.lu ? +(row.one_word / row.lu * 100).toFixed(1) : null,
      },
    };
  }

  function resolveRrgLabelPositions(items, minGapPx = 13) {
    const sorted = items.map((it) => ({ ...it, labelY: it.y })).sort((a, b) => a.labelY - b.labelY);
    for (let i = 1; i < sorted.length; i++) {
      if (sorted[i].labelY - sorted[i - 1].labelY < minGapPx) {
        sorted[i].labelY = sorted[i - 1].labelY + minGapPx;
      }
    }
    return sorted;
  }

  function selectUpcomingEvents(eventsWithDays) {
    const future = (Array.isArray(eventsWithDays) ? eventsWithDays : [])
      .filter((e) => e.calDays !== null && e.calDays >= 0)
      .sort((a, b) => a.calDays - b.calDays);
    const in14 = future.filter((e) => e.calDays <= 14);
    if (in14.length >= 4) return in14.slice(0, 8);
    return future.slice(0, 6);
  }

  function vipBadgeHtml(vipTag, vipLabel) {
    if (!vipTag || !vipLabel) return "";
    const cls = vipTag === "swing_buy"
      ? "bg-sky-500/15 text-sky-700 dark:text-sky-300"
      : vipTag === "foreign_buy"
        ? "bg-rose-500/15 text-rose-600 dark:text-rose-300"
        : vipTag === "dt_heavy"
          ? "tw-amber-bg"
          : "tw-down-bg";
    return `<span class="ml-1 text-[10px] px-1 py-0.5 rounded font-semibold ${cls}">${escHtml(vipLabel)}</span>`;
  }

  function isDark() {
    return document.documentElement.classList.contains("dark");
  }

  function chartThemeColors() {
    const dark = isDark();
    return {
      text: dark ? "#cbd5e1" : "#334155",
      muted: dark ? "#94a3b8" : "#64748b",
      grid: dark ? "rgba(148, 163, 184, 0.14)" : "rgba(15, 23, 42, 0.08)",
      up: dark ? "#fb7185" : "#e11d48",
      down: dark ? "#34d399" : "#059669",
      amber: dark ? "#fbbf24" : "#d97706",
      sky: dark ? "#38bdf8" : "#0284c7",
      tooltipBg: dark ? "rgba(15, 23, 42, 0.94)" : "rgba(255, 255, 255, 0.96)",
      tooltipBorder: dark ? "rgba(148, 163, 184, 0.25)" : "rgba(15, 23, 42, 0.12)",
      tooltipText: dark ? "#f8fafc" : "#0f172a",
    };
  }

  function destroyChart(key) {
    if (state.charts[key]) { state.charts[key].destroy(); state.charts[key] = null; }
  }

  function setPillActive(selector, attrName, activeVal) {
    const activeCls = ["bg-rose-600", "text-white", "shadow-sm"];
    const idleCls = ["text-slate-600", "dark:text-slate-300", "hover:bg-slate-300/60", "dark:hover:bg-slate-700/60"];
    document.querySelectorAll(selector).forEach((btn) => {
      const match = btn.getAttribute(attrName) === activeVal;
      btn.setAttribute("aria-pressed", match ? "true" : "false");
      btn.setAttribute("aria-selected", match ? "true" : "false");
      if (match) { btn.classList.add(...activeCls); btn.classList.remove(...idleCls); }
      else { btn.classList.remove(...activeCls); btn.classList.add(...idleCls); }
    });
  }

  /* ---------------- 主題切換 ---------------- */
  function resolveInitialTheme() {
    const own = safeGetStorage("tw_pulse_theme", null);
    if (own === "light" || own === "dark") return own;
    const sis = safeGetStorage("tw_v25_theme", null);
    if (sis === "light" || sis === "dark") return sis;
    return "dark";
  }

  function applyTheme(mode) {
    const m = mode === "light" ? "light" : "dark";
    const root = document.documentElement;
    if (m === "light") root.classList.remove("dark");
    else root.classList.add("dark");
    const meta = document.querySelector?.('meta[name="color-scheme"]');
    if (meta?.setAttribute) meta.setAttribute("content", m);
    const icon = document.getElementById("themeIcon");
    if (icon) icon.textContent = m === "light" ? "🌙" : "☀️";
    safeSetPulseStorage("tw_pulse_theme", m);
    if (state.summary) renderAllCharts();
  }

  /* ---------------- 資料載入 ---------------- */
  async function loadJson(url) {
    try {
      const r = await fetch(`${url}?t=${Date.now()}`, { cache: "no-store" });
      return r.ok ? await r.json() : null;
    } catch (_e) { return null; }
  }

  async function loadPulseData(fetcher = loadJson) {
    const live = await fetcher("data/pulse_summary.json");
    if (live && live.trade_date && live.playbook && Array.isArray(live.recent_series)) {
      return { data: live, source: "live" };
    }
    const demo = (typeof window !== "undefined" && window.DEMO_PULSE_SUMMARY) || globalThis.DEMO_PULSE_SUMMARY;
    return { data: demo, source: "demo" };
  }

  function decodeLongRows(longObj) {
    if (!longObj || !Array.isArray(longObj.cols) || !Array.isArray(longObj.rows)) return [];
    const cols = longObj.cols;
    return longObj.rows.map((arr) => {
      const rec = {};
      for (let i = 0; i < cols.length; i++) rec[cols[i]] = arr[i];
      return rec;
    });
  }

  async function ensureLongSeries() {
    if (state.longRows) return state.longRows;
    if (state.longLoading) return null;
    state.longLoading = true;
    const notice = document.getElementById("longLoadNotice");
    if (notice) { notice.textContent = "正在懶載入 6+ 年完整歷史序列…"; notice.classList.remove("hidden"); }
    const live = await loadJson("data/pulse_history_long.json");
    let decoded = [];
    if (live && Array.isArray(live.rows)) decoded = decodeLongRows(live);
    else if (typeof window !== "undefined" && window.DEMO_PULSE_LONG) decoded = decodeLongRows(window.DEMO_PULSE_LONG);
    state.longRows = decoded;
    state.longLoading = false;
    if (notice) {
      notice.textContent = decoded.length
        ? `已載入 ${decoded.length.toLocaleString()} 個交易日長週期序列（${decoded[0].d} → ${decoded[decoded.length - 1].d}）`
        : "長週期序列載入失敗，維持近 120 日視圖。";
    }
    return state.longRows;
  }

  async function fetchLiveUsMacro(fetchFn = fetch, timeoutMs = 5000) {
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
    try {
      const res = await fetchFn(`${SCREENER_MACRO_URL}?t=${Date.now()}`, { cache: "no-store", signal: ctrl ? ctrl.signal : undefined });
      if (!res?.ok) return null;
      const obj = await res.json();
      if (obj?.us_market?.symbols?.length) return obj.us_market;
    } catch (_e) { return null; }
    finally { if (timer) clearTimeout(timer); }
    return null;
  }

  /* ---------------- ☀️ 盤前 60 秒快覽 ---------------- */
  function setPremarketOpen(open) {
    state.premarketOpen = Boolean(open);
    const el = document.getElementById("premarketBanner");
    const btn = document.getElementById("premarketToggleBtn");
    if (el) el.classList.toggle("hidden", !state.premarketOpen);
    if (btn) btn.setAttribute("aria-expanded", state.premarketOpen ? "true" : "false");
  }

  function renderPremarketBanner() {
    const s = state.summary;
    const us = state.usMacroLive || s?.macro?.us_market;
    const brief = buildPremarketBrief(us, s?.macro?.open_gap_stats);
    const advEl = document.getElementById("premarketAdviceText");
    if (advEl) advEl.textContent = brief.caution;

    const content = document.getElementById("premarketContent");
    if (!content) return;
    const usHtml = brief.key5.length
      ? brief.key5.map((x) => `<span class="px-2 py-1 rounded-lg bg-white/80 dark:bg-slate-900/80 border border-slate-200/70 dark:border-slate-700/80 font-mono">${escHtml(x.short)} <strong class="${twColorClass(x.changePct)}">${formatPct(x.changePct, 2)}</strong></span>`).join("")
      : `<span class="text-slate-500">暫無美股隔夜快照</span>`;

    const evs = selectUpcomingEvents(computeCountdownEvents(s?.events_calendar || [], s?.trade_date || new Date().toISOString().slice(0, 10))).slice(0, 3);
    const evHtml = evs.length
      ? evs.map((e) => `<div class="truncate font-mono">• ${escHtml(e.date.slice(5))} ${escHtml(e.title)}</div>`).join("")
      : `<div>近期無重大事件</div>`;

    const dw = (s?.vip?.dump_watchlist || []).slice(0, 5);
    const dwHtml = dw.length
      ? dw.map((x) => `<span class="px-1.5 py-0.5 rounded bg-rose-500/12 text-rose-700 dark:text-rose-200 font-mono">${escHtml(x.code)} ${escHtml(x.name)} (${formatNum(x.dt_pure_net_yi, 1)}億)</span>`).join("")
      : `<span class="text-slate-500">無顯著隔日沖重押股</span>`;

    content.innerHTML = `
      <div class="rounded-xl p-2.5 bg-white/70 dark:bg-slate-900/60 border border-amber-500/20 space-y-1.5">
        <div class="font-bold text-slate-600 dark:text-slate-300">昨夜美股關鍵 5 指標</div>
        <div class="flex flex-wrap gap-1.5">${usHtml}</div>
      </div>
      <div class="rounded-xl p-2.5 bg-white/70 dark:bg-slate-900/60 border border-amber-500/20 space-y-1">
        <div class="font-bold text-slate-600 dark:text-slate-300">近期避雷事件</div>
        ${evHtml}
      </div>
      <div class="rounded-xl p-2.5 bg-white/70 dark:bg-slate-900/60 border border-amber-500/20 space-y-1.5">
        <div class="font-bold text-rose-600 dark:text-rose-300">早盤隔日沖高危 Top 5</div>
        <div class="flex flex-wrap gap-1">${dwHtml}</div>
      </div>`;
  }

  /* ---------------- 模組 1：作戰劇本卡（含 30 日覆盤時光機） ---------------- */
  function populateReplayDropdown() {
    const sel = document.getElementById("replayDateSelect");
    if (!sel || !state.summary) return;
    const recent30 = (state.summary.recent_series || []).slice(-30).reverse();
    sel.innerHTML = recent30.map((r, i) => `<option value="${escHtml(r.d)}">${escHtml(r.d)}${i === 0 ? " (最新)" : ""}</option>`).join("");
    sel.value = state.replayDate || state.summary.trade_date;
  }

  function renderPlaybook() {
    const s = state.summary;
    const replay = buildReplaySnapshot(s, state.replayDate);
    const pb = s.playbook || {};
    const dq = s.data_quality || {};
    const viewTemp = replay ? replay.temperature : pb.temperature;
    const viewEma = replay ? replay.temp_ema3 : (pb.temp_ema3 ?? pb.temperature);
    const viewDelta = replay ? replay.temp_ema3_delta_5d : (pb.temp_ema3_delta_5d ?? pb.temp_delta_5d);
    const viewStage = replay ? replay.stage : pb.stage;
    const viewBearOv = replay ? replay.bear_override : Boolean(pb.bear_override);
    const stageMeta = getStageMeta(viewStage);

    const replayBanner = document.getElementById("replayBanner");
    if (replayBanner) {
      replayBanner.classList.toggle("hidden", !replay);
      const rTxt = document.getElementById("replayBannerText");
      if (rTxt && replay) rTxt.textContent = `正在檢視 ${replay.date} 歷史覆盤（水溫 / 情緒 / 寬度 KPI 已切換；板塊明細與 VIP 為最新交易日）`;
    }

    const statusBadge = document.getElementById("dataStatusBadge");
    if (statusBadge) {
      statusBadge.textContent = state.summarySource === "live"
        ? `資料日 ${s.trade_date} · ${s.history_days}日`
        : "離線示範資料";
    }
    const headerMeta = document.getElementById("headerMetaText");
    if (headerMeta) {
      headerMeta.textContent = `${s.span_years || 6} 年真實校準（${s.history_range?.[0] || ""} → ${s.trade_date}）· 35 產業 RRG · 27 VIP 留倉`;
    }
    const pbDate = document.getElementById("playbookDateBadge");
    if (pbDate) pbDate.textContent = replay ? `覆盤 ${replay.date}` : `盤後 ${s.trade_date}`;
    const labBadge = document.getElementById("labRegimeBadge");
    if (labBadge) labBadge.textContent = `實驗室狀態：${pb.lab_regime_zh || "—"}`;
    const idxBadge = document.getElementById("indexSourceBadge");
    if (idxBadge) idxBadge.textContent = `指數：${INDEX_SRC_ZH[dq.index_source] || dq.index_source || "—"}`;

    const tempEl = document.getElementById("playbookTempVal");
    if (tempEl) tempEl.textContent = formatNum(viewTemp, 1);
    const stageEl = document.getElementById("playbookStageBadge");
    if (stageEl) {
      stageEl.textContent = stageMeta.label;
      stageEl.className = `px-3 py-1 rounded-full text-sm sm:text-base font-bold ${stageMeta.cls}`;
    }
    const bearEl = document.getElementById("bearOverrideBadge");
    if (bearEl) bearEl.classList.toggle("hidden", !viewBearOv);
    const emaEl = document.getElementById("playbookEmaBadge");
    if (emaEl) emaEl.textContent = `3日平滑 EMA3：${formatNum(viewEma, 1)}`;
    const deltaEl = document.getElementById("playbookDeltaBadge");
    if (deltaEl) {
      deltaEl.textContent = `EMA3 5日變化 ${formatNum(viewDelta, 1, true)}`;
      deltaEl.className = `font-semibold ${twColorClass(viewDelta)}`;
    }
    const marker = document.getElementById("playbookTempMarker");
    if (marker) marker.style.left = `calc(${Math.max(0, Math.min(100, Number(viewEma ?? 0)))}% - 2px)`;
    const advEl = document.getElementById("playbookAdviceText");
    if (advEl) advEl.textContent = replay ? replay.action_advice : (pb.action_advice || pb.stage_desc || "—");

    const top3El = document.getElementById("top3FocusContainer");
    if (top3El) {
      const list = Array.isArray(pb.top3_focus) ? pb.top3_focus : [];
      top3El.innerHTML = list.length ? list.map((it, idx) => {
        const q = QUAD_META[it.quad] || QUAD_META.lagging;
        const ctCls = CHIP_TAG_CLS[it.chip_tag] || CHIP_TAG_CLS.neutral;
        const warnHtml = it.warning ? `<span class="text-[10px] px-1 rounded tw-up-bg">${escHtml(it.warning)}</span>` : "";
        return `
          <button type="button" data-sector-id="${escHtml(it.id)}"
                  class="sector-open-btn w-full text-left rounded-lg px-3 py-2 bg-white dark:bg-slate-800/80 border border-slate-200/80 dark:border-slate-700/80 hover:border-rose-500/50 transition flex items-center justify-between gap-2">
            <div class="min-w-0">
              <div class="text-xs font-bold flex flex-wrap items-center gap-1">
                <span class="text-slate-400 font-mono">#${idx + 1}</span>
                <span class="truncate">${escHtml(it.name)}</span>
                <span class="px-1.5 py-0.5 rounded text-[10px] font-semibold" style="background:${q.bg};color:${q.color}">${escHtml(q.label)}</span>
                <span class="px-1.5 py-0.5 rounded text-[10px] font-semibold ${ctCls}">${escHtml(it.chip_tag_label || "一般")}</span>
                ${warnHtml}
              </div>
              <div class="text-[11px] text-slate-500 dark:text-slate-400 font-mono mt-0.5">
                漲停 ${escHtml(it.lu_cnt)} · 成交 ${formatNum(it.turnover_share_pct, 1)}% (${formatNum(it.turnover_share_delta_5d, 1, true)}pp) · VIP ${formatNum(it.vip_smart_net_yi, 1, true)}億
              </div>
            </div>
            <span class="text-xs font-mono font-bold shrink-0 ${twColorClass(it.avg_pct)}">${formatPct(it.avg_pct, 2)}</span>
          </button>`;
      }).join("") : `<div class="text-xs text-slate-400">尚無符合條件之領先族群</div>`;
    }

    const alertsEl = document.getElementById("playbookAlertsWrap");
    if (alertsEl) {
      const alerts = replay ? [] : (Array.isArray(pb.alerts) ? pb.alerts : []);
      alertsEl.innerHTML = !alerts.length
        ? (replay ? "" : `<div class="rounded-xl px-3.5 py-2 text-xs bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border border-emerald-500/25">✅ 今日無明顯異常排雷紅燈。</div>`)
        : alerts.map((a) => {
            const cls = a.level === "danger"
              ? "bg-rose-500/10 text-rose-700 dark:text-rose-200 border-rose-500/35"
              : a.level === "warning"
                ? "bg-amber-500/12 text-amber-800 dark:text-amber-200 border-amber-500/35"
                : "bg-sky-500/10 text-sky-700 dark:text-sky-200 border-sky-500/30";
            const icon = a.level === "danger" ? "🚨" : a.level === "warning" ? "⚠️" : "📅";
            return `<div class="rounded-xl px-3.5 py-2 text-xs border ${cls}"><strong class="mr-1.5">${icon} ${escHtml(a.title)}：</strong>${escHtml(a.detail)}</div>`;
          }).join("");
    }

    const bdBody = document.getElementById("scoreBreakdownBody");
    if (bdBody) {
      bdBody.innerHTML = (pb.temp_breakdown || []).map((r) => `
        <tr>
          <td class="py-1.5 px-2 font-sans font-semibold">${escHtml(r.label)}</td>
          <td class="py-1.5 px-2 text-right">${escHtml(r.weight_pct)}%</td>
          <td class="py-1.5 px-2 font-sans text-slate-600 dark:text-slate-300">${escHtml(r.raw_display)}</td>
          <td class="py-1.5 px-2 text-right">${formatNum(r.score, 1)}</td>
          <td class="py-1.5 px-2 text-right font-bold tw-up">${formatNum(r.weighted_pts, 2)}</td>
        </tr>`).join("");
    }
  }

  /* ---------------- 板塊復盤 3 頁籤 + 複製代號 ---------------- */
  function getActiveBoardRows() {
    const s = state.summary || {};
    if (state.boardTab === "first") return Array.isArray(s.first_board_top15) ? s.first_board_top15 : [];
    if (state.boardTab === "broken") return Array.isArray(s.broken_board_top15) ? s.broken_board_top15 : [];
    const list = Array.isArray(s.streak_leaders) ? s.streak_leaders : [];
    return state.filterLiquidStreak ? list.filter((x) => x.is_liquid !== false) : list;
  }

  function renderBoardReview() {
    const s = state.summary || {};
    const lt = s.latest || {};
    const head = document.getElementById("boardTableHead");
    const body = document.getElementById("streakLeadersBody");
    const liqWrap = document.getElementById("liquidFilterWrap");
    if (liqWrap) liqWrap.classList.toggle("hidden", state.boardTab !== "streak");

    const stBadge = document.getElementById("streakSummaryBadge");
    if (stBadge) {
      const rawTxt = lt.max_streak_raw > lt.max_streak ? `(名義${lt.max_streak_raw})` : "";
      stBadge.textContent = `有效空間 ${lt.max_streak ?? 0}板${rawTxt} · 1→2 ${formatPct(lt.promo_1to2_rate, 1, false)}`;
    }
    const rows = getActiveBoardRows();
    if (!head || !body) return;

    if (state.boardTab === "broken") {
      head.innerHTML = `<tr class="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
        <th class="sticky-col py-2 px-2">代號 / 名稱</th>
        <th class="py-2 px-2 text-right">收盤漲幅</th>
        <th class="py-2 px-2 text-right">漲停回落</th>
        <th class="py-2 px-2 text-right">成交額(億)</th>
        <th class="py-2 px-2 text-right">VIP淨買(億)</th>
        <th class="py-2 px-2 text-center">承接判讀</th>
      </tr>`;
      body.innerHTML = rows.length ? rows.map((x) => {
        const url = safeHttpUrl(`${SCREENER_BASE}?code=${encodeURIComponent(x.code)}`);
        const aCls = x.absorb_tag === "absorb" ? "tw-down-bg" : x.absorb_tag === "dump" ? "tw-up-bg" : "bg-slate-100 dark:bg-slate-800 text-slate-500";
        return `<tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
          <td class="sticky-col py-2 px-2 whitespace-nowrap">
            <a href="${escHtml(url)}" target="_blank" rel="noopener noreferrer" class="font-semibold hover:text-rose-500"><span class="font-mono">${escHtml(x.code)}</span> ${escHtml(x.name)}</a>${vipBadgeHtml(x.vip_tag, x.vip_label)}
          </td>
          <td class="py-2 px-2 text-right font-mono ${twColorClass(x.pct)}">${formatPct(x.pct, 2)}</td>
          <td class="py-2 px-2 text-right font-mono tw-down">${formatPct(x.drop_from_lu_pct, 2)}</td>
          <td class="py-2 px-2 text-right font-mono">${formatNum(x.turnover_yi, 2)}</td>
          <td class="py-2 px-2 text-right font-mono ${twColorClass(x.smart_net_yi)}">${formatNum(x.smart_net_yi, 2, true)}</td>
          <td class="py-2 px-2 text-center whitespace-nowrap"><span class="px-1.5 py-0.5 rounded text-[10px] font-semibold ${aCls}">${escHtml(x.absorb_label || "觀察")}</span></td>
        </tr>`;
      }).join("") : `<tr><td colspan="6" class="py-4 text-center text-slate-400">今日無炸板個股</td></tr>`;
    } else if (state.boardTab === "first") {
      head.innerHTML = `<tr class="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
        <th class="sticky-col py-2 px-2">代號 / 名稱</th>
        <th class="py-2 px-2">族群</th>
        <th class="py-2 px-2 text-right">成交額(億)</th>
        <th class="py-2 px-2 text-right">當沖比</th>
        <th class="py-2 px-2 text-right">RS</th>
      </tr>`;
      body.innerHTML = rows.length ? rows.map((x) => {
        const url = safeHttpUrl(`${SCREENER_BASE}?code=${encodeURIComponent(x.code)}`);
        return `<tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
          <td class="sticky-col py-2 px-2 whitespace-nowrap">
            <a href="${escHtml(url)}" target="_blank" rel="noopener noreferrer" class="font-semibold hover:text-rose-500"><span class="font-mono">${escHtml(x.code)}</span> ${escHtml(x.name)}</a>
            <span class="ml-1 text-[10px] px-1 rounded bg-slate-100 dark:bg-slate-800">${x.one_word ? "一字" : "換手"}</span>${vipBadgeHtml(x.vip_tag, x.vip_label)}
          </td>
          <td class="py-2 px-2 text-slate-500 dark:text-slate-400 whitespace-nowrap">${escHtml(x.sector)}</td>
          <td class="py-2 px-2 text-right font-mono">${formatNum(x.turnover_yi, 2)}</td>
          <td class="py-2 px-2 text-right font-mono">${formatPct(x.dt_ratio, 1, false)}</td>
          <td class="py-2 px-2 text-right font-mono">${x.rs ?? "—"}</td>
        </tr>`;
      }).join("") : `<tr><td colspan="5" class="py-4 text-center text-slate-400">今日無首板漲停個股</td></tr>`;
    } else {
      head.innerHTML = `<tr class="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
        <th class="sticky-col py-2 px-2">代號 / 名稱</th>
        <th class="py-2 px-2 text-center">連板</th>
        <th class="py-2 px-2">族群</th>
        <th class="py-2 px-2 text-right">成交額(億)</th>
        <th class="py-2 px-2 text-right">RS</th>
      </tr>`;
      body.innerHTML = rows.length ? rows.map((x) => {
        const url = safeHttpUrl(`${SCREENER_BASE}?code=${encodeURIComponent(x.code)}`);
        return `<tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
          <td class="sticky-col py-2 px-2 whitespace-nowrap">
            <a href="${escHtml(url)}" target="_blank" rel="noopener noreferrer" class="font-semibold hover:text-rose-500"><span class="font-mono">${escHtml(x.code)}</span> ${escHtml(x.name)}</a>
            <span class="ml-1 text-[10px] px-1 rounded ${x.one_word ? "bg-rose-500/20 text-rose-500" : "bg-slate-100 dark:bg-slate-800"}">${x.one_word ? "一字" : "換手"}</span>${vipBadgeHtml(x.vip_tag, x.vip_label)}
          </td>
          <td class="py-2 px-2 text-center font-mono font-bold tw-up">${escHtml(x.streak)}板</td>
          <td class="py-2 px-2 text-slate-500 dark:text-slate-400 whitespace-nowrap">${escHtml(x.sector)}</td>
          <td class="py-2 px-2 text-right font-mono">${formatNum(x.turnover_yi, 2)}</td>
          <td class="py-2 px-2 text-right font-mono">${x.rs ?? "—"}</td>
        </tr>`;
      }).join("") : `<tr><td colspan="5" class="py-4 text-center text-slate-400">無符合流動性門檻之連板股（可取消勾選檢視全部）</td></tr>`;
    }
  }

  function renderSentimentSection() {
    const s = state.summary;
    const replay = buildReplaySnapshot(s, state.replayDate);
    const lt = replay ? replay.latest : (s.latest || {});
    const rawNote = (!replay && lt.max_streak_raw > lt.max_streak) ? `名義 ${lt.max_streak_raw} 板(已濾低量)` : `有效空間 ≥0.5億`;
    const kpis = [
      { label: "鎖漲停 / 跌停", value: `${lt.lu ?? "—"} / ${lt.ld ?? "—"}`, sub: `一字鎖 ${lt.one_word ?? 0} (${formatNum(lt.one_word_ratio, 1)}%)`, cls: "tw-up" },
      { label: "封板率 / 炸板", value: formatPct(lt.lock_rate, 1, false), sub: `盤中炸板 ${lt.broken ?? "—"} 檔`, cls: lt.lock_rate >= 65 ? "tw-up" : "tw-down" },
      { label: "有效空間 / 1進2", value: `${lt.max_streak ?? 0} 板`, sub: `${rawNote} · 晉級 ${formatPct(lt.promo_1to2_rate, 1, false)}`, cls: "tw-up" },
      { label: "昨漲停今日開盤溢價", value: formatPct(lt.prev_lu_open_prem, 2), sub: replay ? `歷史覆盤 ${replay.date}` : `樣本 ${lt.prev_lu_n ?? 0} 檔`, cls: twColorClass(lt.prev_lu_open_prem) },
      { label: "昨漲停今日收盤均報", value: formatPct(lt.prev_lu_close_ret, 2), sub: `紅盤勝率 ${formatPct(lt.prev_lu_win_rate, 1, false)}`, cls: twColorClass(lt.prev_lu_close_ret) },
      { label: "開高走低悶殺率", value: formatPct(lt.prev_lu_stifle_rate, 1, false), sub: "收盤較開盤 ≤ -3%", cls: lt.prev_lu_stifle_rate >= 40 ? "tw-down" : "tw-flat" },
    ];
    const grid = document.getElementById("sentimentKpiGrid");
    if (grid) {
      grid.innerHTML = kpis.map((k) => `
        <div class="pulse-card rounded-xl p-3 space-y-1">
          <div class="text-[11px] text-slate-500 dark:text-slate-400">${escHtml(k.label)}</div>
          <div class="text-lg sm:text-xl font-bold font-mono tabular-nums ${k.cls}">${escHtml(k.value)}</div>
          <div class="text-[11px] text-slate-500 dark:text-slate-400 font-mono truncate">${escHtml(k.sub)}</div>
        </div>`).join("");
    }

    renderBoardReview();

    const calBody = document.getElementById("stageCalibBody");
    if (calBody) {
      calBody.innerHTML = (s.stage_calibration || []).map((r) => `
        <tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
          <td class="sticky-col py-2 px-2 font-sans font-semibold whitespace-nowrap">${escHtml(r.label)}</td>
          <td class="py-2 px-2 text-right whitespace-nowrap">${escHtml(r.days)}天 (${formatNum(r.day_share_pct, 1)}%)</td>
          <td class="py-2 px-2 text-right ${twColorClass(r.t1_open_prem)}">${formatPct(r.t1_open_prem, 2)}</td>
          <td class="py-2 px-2 text-right ${twColorClass(r.t1_close_ret)}">${formatPct(r.t1_close_ret, 2)}</td>
          <td class="py-2 px-2 text-right ${r.t1_stifle_rate >= 35 ? "tw-down" : "tw-flat"}">${formatPct(r.t1_stifle_rate, 1, false)}</td>
          <td class="py-2 px-2 text-right whitespace-nowrap"><span class="${twColorClass(r.t3_ret)}">${formatPct(r.t3_ret, 2)}</span><span class="text-slate-400">/${formatPct(r.t3_win_rate, 1, false)}</span></td>
        </tr>`).join("");
    }

    // Historical Twins
    const twObj = s.historical_twins || {};
    const twSum = twObj.summary || {};
    const twBar = document.getElementById("twinsSummaryBar");
    if (twBar) {
      twBar.textContent = twSum.count
        ? `最相似 ${twSum.count} 日平均後續：漲停 T+1 ${formatPct(twSum.avg_t1_lu_ret, 2)} ｜ T+3 ${formatPct(twSum.avg_t3_lu_ret, 2)}（勝率 ${formatPct(twSum.t3_win_rate, 1, false)}）｜ T+5 ${formatPct(twSum.avg_t5_lu_ret, 2)} ｜ 大盤 T+3 ${formatPct(twSum.avg_t3_taiex_pct, 2)}`
        : "尚無足夠歷史相似日資料";
    }
    const twBody = document.getElementById("twinsBody");
    if (twBody) {
      const twins = twObj.twins || [];
      twBody.innerHTML = twins.length ? twins.map((t) => `
        <tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
          <td class="sticky-col py-2 px-2 whitespace-nowrap font-semibold">${escHtml(t.date)}</td>
          <td class="py-2 px-2 text-right">${formatNum(t.sim_pct, 1)}%</td>
          <td class="py-2 px-2 text-center font-sans whitespace-nowrap">${escHtml(t.stage_label || t.stage)}</td>
          <td class="py-2 px-2 text-right ${twColorClass(t.t1_lu_ret)}">${formatPct(t.t1_lu_ret, 2)}</td>
          <td class="py-2 px-2 text-right ${twColorClass(t.t3_lu_ret)}">${formatPct(t.t3_lu_ret, 2)}</td>
          <td class="py-2 px-2 text-right ${twColorClass(t.t5_lu_ret)}">${formatPct(t.t5_lu_ret, 2)}</td>
          <td class="py-2 px-2 text-right ${twColorClass(t.t3_taiex_pct)}">${formatPct(t.t3_taiex_pct, 2)}</td>
        </tr>`).join("") : `<tr><td colspan="7" class="py-4 text-center text-slate-400">尚無歷史相似日</td></tr>`;
    }

    document.getElementById("stageCalibPane")?.classList.toggle("hidden", state.calibTab !== "calib");
    document.getElementById("twinsPane")?.classList.toggle("hidden", state.calibTab !== "twins");
  }

  function getActiveSentimentSeries() {
    if (state.sentimentRange === "long" && state.longRows?.length) return state.longRows;
    const recent = state.summary?.recent_series || [];
    return state.sentimentRange === "60" ? recent.slice(-60) : recent.slice(-120);
  }

  function renderSentimentCharts() {
    if (typeof Chart === "undefined") return;
    const c = chartThemeColors();
    const series = getActiveSentimentSeries();
    const labels = series.map((r) => r.d.slice(state.sentimentRange === "long" ? 0 : 5));
    const isLong = state.sentimentRange === "long";

    destroyChart("sentiment");
    const cv1 = document.getElementById("sentimentChart");
    if (cv1) {
      state.charts.sentiment = new Chart(cv1.getContext("2d"), {
        data: {
          labels,
          datasets: [
            { type: "bar", label: "漲停家數", data: series.map((r) => r.lu), backgroundColor: c.up, yAxisID: "y", order: 2, borderRadius: 2 },
            { type: "bar", label: "盤中炸板", data: series.map((r) => r.broken), backgroundColor: c.amber, yAxisID: "y", order: 2, borderRadius: 2 },
            { type: "bar", label: "跌停家數", data: series.map((r) => -(r.ld || 0)), backgroundColor: c.down, yAxisID: "y", order: 2, borderRadius: 2 },
            { type: "line", label: "封板率 (%)", data: series.map((r) => r.lock_rate), borderColor: c.sky, backgroundColor: "transparent", borderWidth: 1.8, pointRadius: 0, spanGaps: false, yAxisID: "y1", order: 1 },
          ],
        },
        options: {
          responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
          plugins: { legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } }, tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText } },
          scales: {
            x: { stacked: true, ticks: { color: c.muted, maxTicksLimit: 8, font: { size: 10 } }, grid: { display: false } },
            y: { stacked: true, ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } },
            y1: { position: "right", min: 0, max: 100, ticks: { color: c.sky, font: { size: 10 }, callback: (v) => `${v}%` }, grid: { display: false } },
          },
        },
      });
    }

    destroyChart("profit");
    const cv2 = document.getElementById("profitEffectChart");
    if (cv2) {
      const ds = [
        { label: "開盤溢價 (%)", data: series.map((r) => r.prev_lu_open_prem), borderColor: c.amber, borderWidth: 1.2, pointRadius: isLong ? 0 : 1.5, spanGaps: false },
        { label: "收盤均報 (%)", data: series.map((r) => r.prev_lu_close_ret), borderColor: c.up, borderWidth: 1.3, pointRadius: isLong ? 0 : 1.5, spanGaps: false },
      ];
      if (!isLong) ds.push({ label: "收盤 5 日平滑", data: series.map((r) => r.prev_lu_close_ret_ma5), borderColor: c.sky, borderWidth: 2.2, pointRadius: 0, spanGaps: false });
      else ds.push({ label: "3日平滑水溫 EMA3", data: series.map((r) => r.temp_ema3 ?? r.temp), borderColor: c.sky, borderWidth: 1.3, pointRadius: 0, yAxisID: "y1" });
      state.charts.profit = new Chart(cv2.getContext("2d"), {
        type: "line", data: { labels, datasets: ds },
        options: {
          responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
          plugins: { legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } }, tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText } },
          scales: {
            x: { ticks: { color: c.muted, maxTicksLimit: 8, font: { size: 10 } }, grid: { display: false } },
            y: { ticks: { color: c.muted, font: { size: 10 }, callback: (v) => `${v}%` }, grid: { color: c.grid } },
            ...(isLong ? { y1: { position: "right", min: 0, max: 100, ticks: { color: c.sky, font: { size: 10 } }, grid: { display: false } } } : {}),
          },
        },
      });
    }
  }

  /* ---------------- 模組 2：市場寬度・拉積盤背離 & 量能當沖 ---------------- */
  function renderBreadthSection() {
    const replay = buildReplaySnapshot(state.summary, state.replayDate);
    const lt = replay ? replay.latest : (state.summary?.latest || {});
    const banner = document.getElementById("divergenceBanner");
    if (banner) {
      if (lt.div_alert) {
        banner.className = "rounded-2xl border px-4 py-3 text-xs sm:text-sm bg-rose-500/12 border-rose-500/40 text-rose-700 dark:text-rose-200";
        banner.innerHTML = `<strong>🚨 拉積盤／指數失真背離警報：</strong>${escHtml((lt.div_reasons || []).join("；") || "加權指數與中小型寬度出現明顯背離")}`;
      } else {
        banner.className = "rounded-2xl border px-4 py-3 text-xs sm:text-sm bg-emerald-500/10 border-emerald-500/25 text-emerald-700 dark:text-emerald-300";
        banner.innerHTML = `<strong>✅ 無明顯拉積盤背離：</strong>加權 ${formatNum(lt.taiex, 2)}${lt.taiex_ma20 ? `（20MA ${formatNum(lt.taiex_ma20, 2)}）` : ""} · 櫃買 ${formatNum(lt.otc, 2)}${lt.otc_idx_ma20 ? `（20MA ${formatNum(lt.otc_idx_ma20, 2)}）` : ""} · 全市場站上 20MA 比例 ${formatPct(lt.pct_ma20, 1, false)}。`;
      }
    }

    const kpis = [
      { label: "加權 / 櫃買指數", value: `${formatNum(lt.taiex, 0)} / ${formatNum(lt.otc, 1)}`, sub: `${formatPct(lt.taiex_pct, 2)} · ${formatPct(lt.otc_pct, 2)}`, cls: twColorClass(lt.taiex_pct) },
      { label: "站上 20MA（全/市/櫃）", value: formatPct(lt.pct_ma20, 1, false), sub: `上市 ${formatNum(lt.twse_ma20, 1)}% / 上櫃 ${formatNum(lt.otc_ma20, 1)}%`, cls: lt.pct_ma20 >= 50 ? "tw-up" : "tw-down" },
      { label: "站上 5MA / 60MA", value: `${formatNum(lt.pct_ma5, 1)}% / ${formatNum(lt.pct_ma60, 1)}%`, sub: replay ? `覆盤 ${replay.date}` : `漲 ${lt.adv ?? "—"} / 跌 ${lt.dec ?? "—"}`, cls: "tw-flat" },
      { label: "60 日新高 / 新低", value: `${lt.nh60 ?? "—"} / ${lt.nl60 ?? "—"}`, sub: `比值 ${lt.nh_nl_ratio ?? "—"}`, cls: (lt.nh60 || 0) >= (lt.nl60 || 0) ? "tw-up" : "tw-down" },
      { label: "全市場成交額 / 量比", value: `${formatNum(lt.turnover_yi, 0)} 億`, sub: `${lt.vol_label || "—"} (${formatNum(lt.vol_ratio_20d, 2)}x)`, cls: lt.vol_ratio_20d >= 1.2 ? "tw-up" : "tw-flat" },
      { label: "平均當沖比 / 高當沖", value: formatPct(lt.dt_ratio, 1, false), sub: `≥50% 佔比 ${formatPct(lt.dt_high_pct, 1, false)}`, cls: lt.dt_ratio >= 32 ? "text-amber-600 dark:text-amber-300" : "tw-flat" },
    ];
    const grid = document.getElementById("breadthKpiGrid");
    if (grid) {
      grid.innerHTML = kpis.map((k) => `
        <div class="pulse-card rounded-xl p-3 space-y-1">
          <div class="text-[11px] text-slate-500 dark:text-slate-400">${escHtml(k.label)}</div>
          <div class="text-sm sm:text-base font-bold font-mono tabular-nums ${k.cls}">${escHtml(k.value)}</div>
          <div class="text-[11px] text-slate-500 dark:text-slate-400 font-mono">${escHtml(k.sub)}</div>
        </div>`).join("");
    }
    const dtBadge = document.getElementById("dtPctileBadge");
    if (dtBadge) {
      const fullLt = state.summary?.latest || {};
      dtBadge.textContent = fullLt.dt_pctile != null ? `當沖歷史百分位：${formatNum(fullLt.dt_pctile, 1)}%（高當沖 ${formatNum(fullLt.dt_high_pctile, 1)}%）` : "當沖百分位：累積中";
    }
  }

  function renderBreadthCharts() {
    if (typeof Chart === "undefined") return;
    const c = chartThemeColors();
    const series = (state.summary?.recent_series || []).slice(-120);
    const labels = series.map((r) => r.d.slice(5));

    destroyChart("breadth");
    const cv1 = document.getElementById("breadthChart");
    if (cv1) {
      let ds = [];
      let yOpts = { ticks: { color: c.muted, font: { size: 10 }, callback: (v) => `${v}%` }, grid: { color: c.grid }, min: 0, max: 100 };
      if (state.breadthMode === "ma20") {
        ds = [
          { label: "全市場 20MA%", data: series.map((r) => r.pct_ma20), borderColor: c.up, borderWidth: 2, pointRadius: 0 },
          { label: "上市 TWSE 20MA%", data: series.map((r) => r.twse_ma20), borderColor: c.sky, borderWidth: 1.5, pointRadius: 0 },
          { label: "上櫃 OTC 20MA%", data: series.map((r) => r.otc_ma20), borderColor: c.amber, borderWidth: 1.5, pointRadius: 0 },
        ];
      } else if (state.breadthMode === "ma560") {
        ds = [
          { label: "全市場 5MA%", data: series.map((r) => r.pct_ma5), borderColor: c.up, borderWidth: 1.6, pointRadius: 0 },
          { label: "全市場 60MA%", data: series.map((r) => r.pct_ma60), borderColor: c.sky, borderWidth: 1.8, pointRadius: 0 },
        ];
      } else if (state.breadthMode === "adl") {
        ds = [
          { label: "全市場騰落線 ADL", data: series.map((r) => r.adl_all), borderColor: c.up, borderWidth: 2, pointRadius: 0 },
          { label: "上市 ADL", data: series.map((r) => r.adl_twse), borderColor: c.sky, borderWidth: 1.4, pointRadius: 0 },
          { label: "上櫃 ADL", data: series.map((r) => r.adl_otc), borderColor: c.amber, borderWidth: 1.4, pointRadius: 0 },
        ];
        yOpts = { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } };
      } else {
        ds = [
          { type: "bar", label: "60日新高", data: series.map((r) => r.nh60), backgroundColor: c.up },
          { type: "bar", label: "60日新低", data: series.map((r) => -(r.nl60 || 0)), backgroundColor: c.down },
        ];
        yOpts = { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid }, stacked: true };
      }
      state.charts.breadth = new Chart(cv1.getContext("2d"), {
        type: state.breadthMode === "nhnl" ? "bar" : "line", data: { labels, datasets: ds },
        options: {
          responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
          plugins: { legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } }, tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText } },
          scales: { x: { stacked: state.breadthMode === "nhnl", ticks: { color: c.muted, maxTicksLimit: 8, font: { size: 10 } }, grid: { display: false } }, y: yOpts },
        },
      });
    }

    destroyChart("volumeDt");
    const cv2 = document.getElementById("volumeDtChart");
    if (cv2) {
      state.charts.volumeDt = new Chart(cv2.getContext("2d"), {
        data: {
          labels,
          datasets: [
            { type: "bar", label: "全市場成交額(億)", data: series.map((r) => r.turnover_yi), backgroundColor: "rgba(56, 189, 248, 0.35)", borderColor: c.sky, borderWidth: 1, yAxisID: "y" },
            { type: "line", label: "平均當沖比 (%)", data: series.map((r) => r.dt_ratio), borderColor: c.amber, borderWidth: 2, pointRadius: 0, spanGaps: false, yAxisID: "y1" },
          ],
        },
        options: {
          responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
          plugins: { legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } }, tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText } },
          scales: {
            x: { ticks: { color: c.muted, maxTicksLimit: 8, font: { size: 10 } }, grid: { display: false } },
            y: { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } },
            y1: { position: "right", ticks: { color: c.amber, font: { size: 10 }, callback: (v) => `${v}%` }, grid: { display: false } },
          },
        },
      });
    }
  }

  /* ---------------- 模組 3：VIP 27 分點留倉 & 明日倒貨高危 Top 10 ---------------- */
  function renderVipSection() {
    const vip = state.summary?.vip || {};
    const lt = vip.latest || {};
    const cov = document.getElementById("vipCoverageBadge");
    if (cov) cov.textContent = `已累積 ${vip.days_count || 0} 交易日 (${vip.date_range?.[0] || "—"} → ${vip.date_range?.[1] || "—"})`;

    const dump = document.getElementById("vipDumpBanner");
    if (dump) {
      if (vip.dt_dump_alert) {
        dump.className = "rounded-2xl border px-4 py-3 text-xs sm:text-sm bg-rose-500/12 border-rose-500/40 text-rose-700 dark:text-rose-200";
        dump.innerHTML = `<strong>🚨 明日早盤倒貨賣壓警報：</strong>${escHtml(vip.dt_dump_reason)}`;
      } else {
        dump.className = "rounded-2xl border px-4 py-3 text-xs sm:text-sm bg-slate-100/80 dark:bg-slate-900/70 border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300";
        dump.innerHTML = `純隔日沖留倉百分位 <strong>${formatNum(vip.dt_pure_ov_pctile, 0)}%</strong> · 漲停股留倉百分位 <strong>${formatNum(vip.dt_lu_ov_pctile, 0)}%</strong> · 波段＋外資淨額百分位 <strong>${formatNum(vip.smart_net_pctile, 0)}%</strong> — 目前未觸發極端倒貨警告。`;
      }
    }

    const cards = [
      { title: "外資券商（5 家）", desc: "美林 / 大摩 / 小摩 / 高盛 / 瑞銀", net: lt.foreign_net, sub: `買進 ${formatNum(lt.foreign_buy, 1)} 億 · 賣出 ${formatNum(lt.foreign_sell, 1)} 億`, heavy: lt.foreign_heavy },
      { title: "波段主力（3 家）", desc: "凱基信義 / 凱基三多 / 富邦新店", net: lt.swing_net, sub: `買進 ${formatNum(lt.swing_buy, 1)} 億 · 賣出 ${formatNum(lt.swing_sell, 1)} 億`, heavy: lt.swing_heavy },
      { title: "隔日沖留倉（純14 vs 總公司5）", desc: `漲停股留倉 ${formatNum(lt.dt_lu_overnight_yi, 1)} 億`, net: lt.dt_pure_overnight_yi, netSuffix: " 億(純14)", sub: `全19留倉 ${formatNum(lt.dt_overnight_yi, 1)} 億 · 總公司5家 ${formatNum(lt.dt_hq_overnight_yi, 1)} 億`, heavy: lt.daytrade_heavy },
    ];
    const fc = document.getElementById("vipFactionCards");
    if (fc) {
      fc.innerHTML = cards.map((k) => `
        <div class="pulse-card rounded-2xl p-4 space-y-2">
          <div class="flex items-start justify-between gap-2">
            <div><h3 class="text-sm font-bold">${escHtml(k.title)}</h3><p class="text-[11px] text-slate-500 dark:text-slate-400">${escHtml(k.desc)}</p></div>
            <span class="text-xs font-mono px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 whitespace-nowrap">重押 ${escHtml(k.heavy ?? 0)} 檔</span>
          </div>
          <div class="text-2xl font-bold font-mono tabular-nums ${twColorClass(k.net)}">${formatNum(k.net, 2, true)}${escHtml(k.netSuffix || " 億")}</div>
          <div class="text-[11px] font-mono text-slate-500 dark:text-slate-400">${escHtml(k.sub)}</div>
        </div>`).join("");
    }

    // Dump Watchlist Top 10
    const dwBody = document.getElementById("vipDumpWatchlistBody");
    if (dwBody) {
      const dw = vip.dump_watchlist || [];
      dwBody.innerHTML = dw.length ? dw.map((x) => {
        const url = safeHttpUrl(`${SCREENER_BASE}?code=${encodeURIComponent(x.code)}`);
        const rCls = x.risk_tag === "pure_dt" ? "tw-up-bg" : x.risk_tag === "backed" ? "tw-down-bg" : "tw-amber-bg";
        return `<tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
          <td class="sticky-col py-2 px-2 whitespace-nowrap">
            <a href="${escHtml(url)}" target="_blank" rel="noopener noreferrer" class="font-semibold hover:text-rose-500"><span class="font-mono">${escHtml(x.code)}</span> ${escHtml(x.name)}</a>
            ${x.is_lu ? `<span class="ml-1 text-[10px] px-1 rounded bg-rose-500/20 text-rose-500">漲停</span>` : ""}
          </td>
          <td class="py-2 px-2 text-right font-mono ${twColorClass(x.pct)}">${formatPct(x.pct, 2)}</td>
          <td class="py-2 px-2 text-right font-mono">${escHtml(x.dt_pure_cnt)} / ${escHtml(x.dt_cnt)}</td>
          <td class="py-2 px-2 text-right font-mono whitespace-nowrap">${Number(x.dt_net_lots).toLocaleString()}張 / <strong>${formatNum(x.dt_net_yi, 2)}億</strong></td>
          <td class="py-2 px-2 text-right font-mono">${formatPct(x.dt_share_pct, 1, false)}</td>
          <td class="py-2 px-2 text-right font-mono ${twColorClass(x.smart_net_yi)}">${formatNum(x.smart_net_yi, 2, true)}億</td>
          <td class="py-2 px-2 text-center whitespace-nowrap"><span class="px-2 py-0.5 rounded text-[10px] font-semibold ${rCls}">${escHtml(x.risk_label || x.risk_tag)}</span></td>
        </tr>`;
      }).join("") : `<tr><td colspan="7" class="py-4 text-center text-slate-400">今日無符合高危門檻之隔日沖重押個股</td></tr>`;
    }

    function renderSectorBattle(targetId, list, accentCls) {
      const el = document.getElementById(targetId);
      if (!el) return;
      if (!list?.length) { el.innerHTML = `<div class="text-xs text-slate-400 py-2">暫無資料</div>`; return; }
      const sectorMap = new Map((state.summary?.sectors || []).map((x) => [x.name, x.id]));
      el.innerHTML = list.map((it, idx) => {
        const sid = sectorMap.has(it.sector) ? sectorMap.get(it.sector) : "";
        const stocksStr = (it.top_stocks || []).map((st) => `${st.label}(${formatNum(st.net_yi, 1)}億)`).join("、");
        return `<div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800/80 flex items-center justify-between gap-2">
          <div class="min-w-0">
            <button type="button" data-sector-id="${escHtml(sid)}" ${sid === "" ? "disabled" : ""} class="sector-open-btn text-xs font-bold hover:text-rose-500 transition text-left">#${idx + 1} ${escHtml(it.sector)}</button>
            <div class="text-[11px] text-slate-500 dark:text-slate-400 truncate mt-0.5">${escHtml(stocksStr || "—")}</div>
          </div>
          <div class="text-right shrink-0 font-mono"><div class="text-xs font-bold ${accentCls}">${formatNum(it.net_yi, 2, true)}億</div><div class="text-[10px] text-slate-400">重押 ${escHtml(it.heavy_cnt)} 檔</div></div>
        </div>`;
      }).join("");
    }
    const battle = vip.sector_battle || {};
    renderSectorBattle("vipSmartSectorsBody", battle.smart_top5, "tw-up");
    renderSectorBattle("vipDtSectorsBody", battle.daytrade_top5, "text-amber-600 dark:text-amber-300");
  }

  function renderVipChart() {
    if (typeof Chart === "undefined") return;
    const c = chartThemeColors();
    const series = state.summary?.vip?.series || [];
    const labels = series.map((r) => r.d.slice(5));
    destroyChart("vip");
    const cv = document.getElementById("vipFactionChart");
    if (!cv) return;

    let ds = [];
    if (state.vipMode === "overnight") {
      ds = [
        { label: "純隔日沖14家留倉(億)", data: series.map((r) => r.dt_pure_overnight_yi), borderColor: c.up, borderWidth: 2.2, pointRadius: 1.5 },
        { label: "漲停股隔日沖留倉(億)", data: series.map((r) => r.dt_lu_overnight_yi), borderColor: c.amber, borderWidth: 2, pointRadius: 1.5 },
        { label: "券商總公司5家留倉(億)", data: series.map((r) => r.dt_hq_overnight_yi), borderColor: c.sky, borderWidth: 1.5, pointRadius: 1.5 },
      ];
    } else if (state.vipMode === "heavy") {
      ds = [
        { label: "外資重押檔數", data: series.map((r) => r.foreign_heavy), borderColor: c.up, borderWidth: 2, pointRadius: 1.5 },
        { label: "波段重押檔數", data: series.map((r) => r.swing_heavy), borderColor: c.sky, borderWidth: 2, pointRadius: 1.5 },
        { label: "隔日沖重押檔數", data: series.map((r) => r.daytrade_heavy), borderColor: c.amber, borderWidth: 2, pointRadius: 1.5 },
      ];
    } else {
      ds = [
        { label: "外資5家淨額(億)", data: series.map((r) => r.foreign_net), borderColor: c.up, borderWidth: 2, pointRadius: 1.5 },
        { label: "波段3家淨額(億)", data: series.map((r) => r.swing_net), borderColor: c.sky, borderWidth: 2, pointRadius: 1.5 },
        { label: "隔日沖19家淨額(億)", data: series.map((r) => r.daytrade_net), borderColor: c.amber, borderWidth: 2, pointRadius: 1.5 },
      ];
    }
    state.charts.vip = new Chart(cv.getContext("2d"), {
      type: "line", data: { labels, datasets: ds },
      options: {
        responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
        plugins: { legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } }, tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText } },
        scales: { x: { ticks: { color: c.muted, maxTicksLimit: 10, font: { size: 10 } }, grid: { display: false } }, y: { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } } },
      },
    });
  }

  /* ---------------- 模組 4：35 產業 RRG 防疊字 & 同源唯讀生態 ---------------- */
  function buildPersonalEcoSummary(stockLookup, sectors, watchlist, holdings, customGroups) {
    const quadCounts = { leading: 0, improving: 0, weakening: 0, lagging: 0 };
    const holdingLagging = [];
    const seen = new Set();
    const sectorById = new Map((sectors || []).map((s) => [s.id, s]));

    function lookupStock(codeRaw) {
      const code = String(codeRaw || "").trim().toUpperCase();
      if (!code || !stockLookup?.[code]) return null;
      const arr = stockLookup[code];
      const hasName = arr.length >= 4;
      const nm = hasName ? arr[0] : code;
      const pct = hasName ? arr[1] : arr[0];
      const sid = hasName ? arr[2] : arr[1];
      const sec = sectorById.get(sid);
      return { code, name: nm, pct: Number(pct), sector: sec?.name || "—", quad: sec?.short5?.quad || "lagging" };
    }

    for (const c of (Array.isArray(watchlist) ? watchlist : [])) {
      const info = lookupStock(c);
      if (info && !seen.has(info.code)) { seen.add(info.code); quadCounts[info.quad] += 1; }
    }
    for (const h of (Array.isArray(holdings) ? holdings : [])) {
      const info = lookupStock(typeof h === "string" ? h : h?.code);
      if (info) {
        if (!seen.has(info.code)) { seen.add(info.code); quadCounts[info.quad] += 1; }
        if (info.quad === "lagging") holdingLagging.push(info);
      }
    }
    const groupRanks = [];
    for (const g of (Array.isArray(customGroups) ? customGroups : [])) {
      if (!g?.name || !Array.isArray(g.codes)) continue;
      const matched = g.codes.map(lookupStock).filter(Boolean);
      if (!matched.length) continue;
      groupRanks.push({ name: g.name, count: matched.length, avgPct: +(matched.reduce((a, x) => a + x.pct, 0) / matched.length).toFixed(2) });
    }
    groupRanks.sort((a, b) => b.avgPct - a.avgPct);
    return { totalMatched: seen.size, quadCounts, holdingLagging, groupRanks };
  }

  function renderPersonalEcoCard() {
    const el = document.getElementById("personalEcoCard");
    if (!el) return;
    const summary = buildPersonalEcoSummary(
      state.summary?.stock_lookup, state.summary?.sectors,
      safeGetJsonStorage("tw_v25_watchlist", []), safeGetJsonStorage("tw_v37_holdings", []), safeGetJsonStorage("tw_v55_custom_groups", [])
    );
    if (!summary.totalMatched && !summary.groupRanks.length) { el.classList.add("hidden"); return; }
    el.classList.remove("hidden");
    const qc = summary.quadCounts;
    const grpHtml = summary.groupRanks.length
      ? `<div class="pt-2 border-t border-slate-200/70 dark:border-slate-800 space-y-1.5"><div class="text-xs font-semibold text-slate-500 dark:text-slate-400">我的自訂題材今日強弱排行</div><div class="flex flex-wrap gap-2">${summary.groupRanks.map((g) => `<span class="px-2.5 py-1 rounded-lg text-xs font-mono bg-slate-100 dark:bg-slate-800">${escHtml(g.name)} (${g.count}檔) <strong class="${twColorClass(g.avgPct)}">${formatPct(g.avgPct, 2)}</strong></span>`).join("")}</div></div>`
      : "";
    const warnHtml = summary.holdingLagging.length
      ? `<div class="text-xs text-amber-700 dark:text-amber-300">⚠️ 持股落入落後區：${summary.holdingLagging.map((x) => `${escHtml(x.code)} ${escHtml(x.name)}(${escHtml(x.sector)})`).join("、")}</div>`
      : "";
    el.innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="text-sm font-bold text-sky-700 dark:text-sky-300">👤 我的自選／持股輪動象限分佈（同源唯讀）</div>
        <div class="flex flex-wrap gap-1.5 text-xs font-mono">
          <span class="px-2 py-0.5 rounded bg-rose-500/15 text-rose-600 dark:text-rose-300">領先 ${qc.leading}</span>
          <span class="px-2 py-0.5 rounded bg-sky-500/15 text-sky-600 dark:text-sky-300">改善 ${qc.improving}</span>
          <span class="px-2 py-0.5 rounded bg-amber-500/15 text-amber-700 dark:text-amber-300">轉弱 ${qc.weakening}</span>
          <span class="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">落後 ${qc.lagging}</span>
        </div>
      </div>${warnHtml}${grpHtml}`;
  }

  function getFilteredRrgSectors() {
    const mode = state.rrgMode;
    const base = (state.summary?.sectors || []).filter((s) => (state.showSmallSectors || !s.is_small) && s[mode]);
    if (state.rrgFilter === "leading") return base.filter((s) => s[mode].quad === "leading");
    if (state.rrgFilter === "improving") return base.filter((s) => s[mode].quad === "improving");
    if (state.rrgFilter === "top12") {
      return [...base]
        .sort((a, b) => (b.lu_cnt * 4 + b.turnover_share_pct * 1.5 + Math.max(0, b.vip_smart_net_yi) * 0.25) - (a.lu_cnt * 4 + a.turnover_share_pct * 1.5 + Math.max(0, a.vip_smart_net_yi) * 0.25))
        .slice(0, 12);
    }
    return base;
  }

  function renderRrgSection() {
    const ml = state.summary?.mainline || {};
    const bar = document.getElementById("mainlineBar");
    if (bar) {
      const top3 = (ml.top3_sectors || []).map((t) => `${escHtml(t.name)} ${formatNum(t.share_pct, 1)}%`).join(" · ");
      bar.innerHTML = `
        <div class="flex flex-wrap items-center gap-2.5">
          <span class="px-3 py-1 rounded-full text-sm font-bold ${ml.mode === "mainline" ? "tw-up-bg" : ml.mode === "fan" ? "tw-amber-bg" : "bg-sky-500/15 text-sky-700 dark:text-sky-300"}">${escHtml(ml.label || "—")}</span>
          <span class="text-xs font-mono text-slate-600 dark:text-slate-300">前 3 產業佔比 <strong>${formatNum(ml.top3_share_pct, 1)}%</strong> · HHI <strong>${formatNum(ml.hhi, 0)}</strong></span>
        </div>
        <div class="text-xs text-slate-500 dark:text-slate-400">焦點：${top3 || "—"} <span class="opacity-70">（${escHtml(ml.basis || "")}）</span></div>`;
    }

    const sectors = (state.summary?.sectors || []).filter((s) => state.showSmallSectors || !s.is_small);
    const mode = state.rrgMode;
    sectors.sort((a, b) => {
      if (state.sectorSort === "turnover_delta_5d") return (b.turnover_share_delta_5d ?? 0) - (a.turnover_share_delta_5d ?? 0);
      if (state.sectorSort === "lu_cnt") return (b.lu_cnt - a.lu_cnt) || (b.avg_pct - a.avg_pct);
      if (state.sectorSort === "vip_smart") return (b.vip_smart_net_yi - a.vip_smart_net_yi);
      if (state.sectorSort === "turnover_share") return (b.turnover_share_pct - a.turnover_share_pct);
      return b.avg_pct - a.avg_pct;
    });

    const tb = document.getElementById("sectorTableBody");
    if (tb) {
      tb.innerHTML = sectors.map((sp) => {
        const pt = sp[mode] || {};
        const q = QUAD_META[pt.quad] || QUAD_META.lagging;
        const ctCls = CHIP_TAG_CLS[sp.chip_tag] || CHIP_TAG_CLS.neutral;
        return `
          <tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50 cursor-pointer" data-sector-id="${escHtml(sp.id)}">
            <td class="sticky-col py-2 px-2 whitespace-nowrap font-semibold">
              <button type="button" data-sector-id="${escHtml(sp.id)}" class="sector-open-btn text-left hover:text-rose-500 transition">${escHtml(sp.name)} <span class="text-[10px] text-slate-400 font-mono">(${escHtml(sp.stock_count)})</span></button>
            </td>
            <td class="py-2 px-2 text-center"><span class="px-2 py-0.5 rounded text-[11px] font-semibold" style="background:${q.bg};color:${q.color}">${escHtml(q.label)}</span></td>
            <td class="py-2 px-2 text-center whitespace-nowrap"><span class="px-1.5 py-0.5 rounded text-[10px] font-semibold ${ctCls}">${escHtml(sp.chip_tag_label || "一般")}</span></td>
            <td class="py-2 px-2 text-right font-mono font-semibold ${twColorClass(sp.avg_pct)}">${formatPct(sp.avg_pct, 2)}</td>
            <td class="py-2 px-2 text-right font-mono">${escHtml(sp.lu_cnt)} / ${escHtml(sp.broken_cnt)}</td>
            <td class="py-2 px-2 text-right font-mono">${formatNum(sp.turnover_share_pct, 1)}%</td>
            <td class="py-2 px-2 text-right font-mono ${twColorClass(sp.turnover_share_delta_5d)}">${formatNum(sp.turnover_share_delta_5d, 2, true)}</td>
            <td class="py-2 px-2 text-right font-mono ${twColorClass(sp.inst_net_yi)}">${formatNum(sp.inst_net_yi, 1, true)}</td>
            <td class="py-2 px-2 text-right font-mono ${twColorClass(sp.vip_smart_net_yi)}">${formatNum(sp.vip_smart_net_yi, 1, true)}</td>
            <td class="py-2 px-2 text-right font-mono ${twColorClass(sp.vip_dt_net_yi)}">${formatNum(sp.vip_dt_net_yi, 1, true)}</td>
          </tr>`;
      }).join("");
    }
    renderPersonalEcoCard();
  }

  function renderRrgChart() {
    if (typeof Chart === "undefined") return;
    const c = chartThemeColors();
    const mode = state.rrgMode;
    const sectors = getFilteredRrgSectors();
    const topIds = new Set(
      [...(state.summary?.sectors || [])]
        .filter((s) => state.showSmallSectors || !s.is_small)
        .sort((a, b) => (b.lu_cnt * 4 + b.turnover_share_pct * 1.5 + Math.max(0, b.vip_smart_net_yi) * 0.25) - (a.lu_cnt * 4 + a.turnover_share_pct * 1.5 + Math.max(0, a.vip_smart_net_yi) * 0.25))
        .slice(0, 12).map((s) => s.id)
    );

    destroyChart("rrg");
    const cv = document.getElementById("rrgChart");
    if (!cv) return;

    const rrgPlugin = {
      id: "rrgQuadPlugin",
      beforeDatasetsDraw(chart) {
        const { ctx, chartArea, scales } = chart;
        if (!chartArea || !scales.x || !scales.y) return;
        const cx = scales.x.getPixelForValue(100);
        const cy = scales.y.getPixelForValue(100);
        ctx.save();
        ctx.fillStyle = "rgba(244, 63, 94, 0.08)"; ctx.fillRect(cx, chartArea.top, chartArea.right - cx, cy - chartArea.top);
        ctx.fillStyle = "rgba(14, 165, 233, 0.08)"; ctx.fillRect(chartArea.left, chartArea.top, cx - chartArea.left, cy - chartArea.top);
        ctx.fillStyle = "rgba(245, 158, 11, 0.08)"; ctx.fillRect(cx, cy, chartArea.right - cx, chartArea.bottom - cy);
        ctx.fillStyle = "rgba(16, 185, 129, 0.08)"; ctx.fillRect(chartArea.left, cy, cx - chartArea.left, chartArea.bottom - cy);
        ctx.strokeStyle = isDark() ? "rgba(226, 232, 240, 0.3)" : "rgba(15, 23, 42, 0.25)";
        ctx.setLineDash([4, 4]); ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(cx, chartArea.top); ctx.lineTo(cx, chartArea.bottom); ctx.moveTo(chartArea.left, cy); ctx.lineTo(chartArea.right, cy); ctx.stroke();
        ctx.setLineDash([]);
        ctx.font = "600 11px sans-serif";
        ctx.fillStyle = "#f43f5e"; ctx.textAlign = "right"; ctx.fillText("領先 Leading", chartArea.right - 8, chartArea.top + 16);
        ctx.fillStyle = "#0ea5e9"; ctx.textAlign = "left"; ctx.fillText("改善 Improving", chartArea.left + 8, chartArea.top + 16);
        ctx.fillStyle = "#f59e0b"; ctx.textAlign = "right"; ctx.fillText("轉弱 Weakening", chartArea.right - 8, chartArea.bottom - 8);
        ctx.fillStyle = "#10b981"; ctx.textAlign = "left"; ctx.fillText("落後 Lagging", chartArea.left + 8, chartArea.bottom - 8);
        ctx.restore();
      },
      afterDatasetsDraw(chart) {
        const { ctx, scales } = chart;
        if (!scales.x || !scales.y) return;
        ctx.save();
        const labelItems = [];
        for (const sp of sectors) {
          const rrg = sp[mode];
          if (!rrg) continue;
          const q = QUAD_META[rrg.quad] || QUAD_META.lagging;
          const tr = rrg.trail || [];
          if (tr.length >= 2) {
            ctx.strokeStyle = q.color; ctx.globalAlpha = 0.42; ctx.lineWidth = 1.6;
            ctx.beginPath();
            tr.forEach((pt, idx) => {
              const px = scales.x.getPixelForValue(pt[0]); const py = scales.y.getPixelForValue(pt[1]);
              if (idx === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
            });
            ctx.stroke();
          }
          if (state.rrgFilter === "all" && !topIds.has(sp.id)) continue;
          labelItems.push({ x: scales.x.getPixelForValue(rrg.x) + 8, y: scales.y.getPixelForValue(rrg.y) + 3, text: sp.name.replace(/(工業|業)$/, "") });
        }
        const placed = resolveRrgLabelPositions(labelItems, 13);
        ctx.globalAlpha = 0.94; ctx.font = "500 10px 'Noto Sans TC', sans-serif"; ctx.fillStyle = c.text; ctx.textAlign = "left";
        for (const lb of placed) ctx.fillText(lb.text, lb.x, lb.labelY);
        ctx.restore();
      },
    };

    const points = sectors.map((sp) => {
      const rrg = sp[mode];
      return { x: rrg.x, y: rrg.y, r: Math.max(5, Math.min(18, Math.sqrt(Math.max(1, sp.turnover_share_pct)) * 3.1)), sectorId: sp.id, name: sp.name, avg_pct: sp.avg_pct, lu_cnt: sp.lu_cnt, quad: rrg.quad, vip_smart: sp.vip_smart_net_yi, delta5: sp.turnover_share_delta_5d };
    });

    let maxAbsDev = 6.8;
    for (const sp of sectors) {
      const rrg = sp[mode];
      if (!rrg) continue;
      maxAbsDev = Math.max(maxAbsDev, Math.abs(rrg.x - 100), Math.abs(rrg.y - 100));
      for (const pt of (rrg.trail || [])) maxAbsDev = Math.max(maxAbsDev, Math.abs(pt[0] - 100), Math.abs(pt[1] - 100));
    }
    const maxDev = Math.max(8, Math.min(13, Math.ceil(maxAbsDev + 1.2)));

    state.charts.rrg = new Chart(cv.getContext("2d"), {
      type: "bubble",
      data: { datasets: [{ label: mode === "short5" ? "5日短線 RRG" : "20日波段 RRG", data: points, backgroundColor: points.map((p) => (QUAD_META[p.quad]?.color || "#94a3b8") + "aa"), borderColor: points.map((p) => QUAD_META[p.quad]?.color || "#94a3b8"), borderWidth: 1.5 }] },
      options: {
        responsive: true, maintainAspectRatio: false,
        onClick: (_evt, elements) => { if (elements?.length) { const pt = points[elements[0].index]; if (pt) openSectorDrawer(pt.sectorId); } },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText,
            callbacks: { label: (ctx) => { const p = ctx.raw; return [`${p.name} (${QUAD_META[p.quad]?.label || ""})`, `RS-Ratio: ${p.x} / RS-Mom: ${p.y}`, `均漲: ${formatPct(p.avg_pct, 2)} · 漲停: ${p.lu_cnt} · VIP: ${formatNum(p.vip_smart, 1, true)}億 · 5日斜率: ${formatNum(p.delta5, 2, true)}pp`]; } },
          },
        },
        scales: {
          x: { min: 100 - maxDev, max: 100 + maxDev, title: { display: true, text: "RS-Ratio（相對強弱）", color: c.muted, font: { size: 11 } }, ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } },
          y: { min: 100 - maxDev, max: 100 + maxDev, title: { display: true, text: "RS-Momentum（動能變化）", color: c.muted, font: { size: 11 } }, ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } },
        },
      },
      plugins: [rrgPlugin],
    });
  }

  function openSectorDrawer(sectorId) {
    const sp = (state.summary?.sectors || []).find((x) => x.id === Number(sectorId));
    const dlg = document.getElementById("sectorDrawer");
    if (!sp || !dlg) return;
    const q = QUAD_META[(sp[state.rrgMode] || {}).quad] || QUAD_META.lagging;
    document.getElementById("sectorDrawerTitle").textContent = sp.name;
    document.getElementById("sectorDrawerSub").textContent = `${sp.stock_count} 檔 · ${q.label}象限 · ${sp.chip_tag_label || "一般"} · 成交比重 ${formatNum(sp.turnover_share_pct, 2)}% (${formatNum(sp.turnover_share_delta_5d, 2, true)}pp)`;
    const leaders = Array.isArray(sp.leaders) ? sp.leaders : [];
    const rowsHtml = leaders.length ? leaders.map((l) => {
      const url = safeHttpUrl(`${SCREENER_BASE}?code=${encodeURIComponent(l.code)}`);
      return `<tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
        <td class="sticky-col py-2 px-2 whitespace-nowrap"><a href="${escHtml(url)}" target="_blank" rel="noopener noreferrer" class="font-semibold hover:text-rose-500"><span class="font-mono">${escHtml(l.code)}</span> ${escHtml(l.name)} ↗</a>${l.is_lu ? `<span class="ml-1 text-[10px] px-1 rounded bg-rose-500/20 text-rose-500">${l.streak >= 2 ? `${escHtml(l.streak)}連板` : "漲停"}</span>` : ""}${l.is_disposal ? `<span class="ml-1 text-[10px] px-1 rounded tw-amber-bg">處置</span>` : ""}</td>
        <td class="py-2 px-2 text-right font-mono">${formatNum(l.close, 2)}</td>
        <td class="py-2 px-2 text-right font-mono font-semibold ${twColorClass(l.pct)}">${formatPct(l.pct, 2)}</td>
        <td class="py-2 px-2 text-right font-mono">${formatNum(l.turnover_yi, 2)}</td>
        <td class="py-2 px-2 text-right font-mono">${l.rs ?? "—"}</td>
      </tr>`;
    }).join("") : `<tr><td colspan="5" class="py-4 text-center text-slate-400">無領頭羊資料</td></tr>`;
    document.getElementById("sectorDrawerBody").innerHTML = `
      <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs font-mono">
        <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800"><div class="text-slate-400 font-sans">均漲幅</div><div class="text-sm font-bold ${twColorClass(sp.avg_pct)}">${formatPct(sp.avg_pct, 2)}</div></div>
        <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800"><div class="text-slate-400 font-sans">三大法人</div><div class="text-sm font-bold ${twColorClass(sp.inst_net_yi)}">${formatNum(sp.inst_net_yi, 1, true)}億</div></div>
        <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800"><div class="text-slate-400 font-sans">波段+外資VIP</div><div class="text-sm font-bold ${twColorClass(sp.vip_smart_net_yi)}">${formatNum(sp.vip_smart_net_yi, 1, true)}億</div></div>
        <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800"><div class="text-slate-400 font-sans">隔日沖VIP</div><div class="text-sm font-bold ${twColorClass(sp.vip_dt_net_yi)}">${formatNum(sp.vip_dt_net_yi, 1, true)}億</div></div>
      </div>
      <div class="overflow-x-auto scroll-thin" role="region" tabindex="0" aria-label="產業領頭羊明細">
        <table class="table-sticky w-full text-xs text-left min-w-[420px]">
          <thead><tr class="border-b border-slate-200 dark:border-slate-800 text-slate-500"><th class="sticky-col py-1.5 px-2">代號 / 名稱</th><th class="py-1.5 px-2 text-right">收盤</th><th class="py-1.5 px-2 text-right">漲跌幅</th><th class="py-1.5 px-2 text-right">成交額(億)</th><th class="py-1.5 px-2 text-right">RS</th></tr></thead>
          <tbody class="divide-y divide-slate-100 dark:divide-slate-800/70">${rowsHtml}</tbody>
        </table>
      </div>`;
    if (typeof dlg.showModal === "function") { if (!dlg.open) dlg.showModal(); } else dlg.setAttribute("open", "");
  }

  /* ---------------- 模組 5：美股與籌碼水位 ---------------- */
  function renderUsMarket() {
    const us = state.usMacroLive || state.summary?.macro?.us_market;
    const badge = document.getElementById("usMacroUpdateBadge");
    if (badge) badge.textContent = `美股來源：${state.usMacroSource}${us?.updated_at ? ` · ${String(us.updated_at).slice(5, 16).replace("T", " ")}` : ""}`;
    const grid = document.getElementById("usMarketGrid");
    if (grid) {
      const syms = us?.symbols || [];
      grid.innerHTML = syms.length ? syms.map((it) => `
        <div class="pulse-card rounded-xl p-2.5 space-y-0.5">
          <div class="text-[10px] text-slate-500 dark:text-slate-400 truncate">${escHtml(it.short || it.symbol)} · ${escHtml(it.name || "")}</div>
          <div class="text-sm font-bold font-mono tabular-nums">${formatNum(it.price, it.unit === "fx" ? 3 : 2)}</div>
          <div class="text-[11px] font-mono font-semibold ${twColorClass(it.changePct)}">${formatPct(it.changePct, 2)}</div>
        </div>`).join("") : `<div class="col-span-full text-xs text-slate-400 pulse-card rounded-xl p-3">暫無美股隔夜快照</div>`;
    }
    const og = state.summary?.macro?.open_gap_stats || {};
    const ogBox = document.getElementById("openGapStatsBox");
    if (ogBox) {
      const buckets = [{ title: "開高 ≥ +1.0%", d: og.gap_up_10 || {} }, { title: "大跳空開高 ≥ +1.5%", d: og.gap_up_15 || {} }, { title: "開低 ≤ -1.0%", d: og.gap_dn_10 || {} }];
      ogBox.innerHTML = `
        <div class="flex flex-wrap items-center justify-between gap-2"><h3 class="text-sm font-bold">台股歷史跳空統計（防止被美股紅盤誘多追高）</h3><span class="text-[11px] text-slate-400 font-mono">${escHtml(og.source || "")} · ${escHtml(og.span?.[0] || "")} → ${escHtml(og.span?.[1] || "")}</span></div>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">${buckets.map((b) => `<div class="rounded-xl p-3 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800 space-y-1"><div class="font-bold">${escHtml(b.title)} <span class="text-slate-400 font-mono">(${escHtml(b.d.n ?? 0)}次)</span></div><div class="font-mono">收黑率 <strong class="tw-down">${formatPct(b.d.black_k_rate, 1, false)}</strong> · 殺逾1% <strong>${formatPct(b.d.fade_1pct_rate, 1, false)}</strong></div><div class="font-mono text-slate-500 dark:text-slate-400">日內 <span class="${twColorClass(b.d.avg_intraday_ret)}">${formatPct(b.d.avg_intraday_ret, 2)}</span> · 全日 <span class="${twColorClass(b.d.avg_close_ret)}">${formatPct(b.d.avg_close_ret, 2)}</span></div></div>`).join("")}</div>`;
    }
    renderPremarketBanner();
  }

  function renderMacroCoverage() {
    const pills = document.getElementById("macroCoveragePills");
    if (!pills) return;
    const fields = state.summary?.macro?.coverage?.fields || {};
    pills.innerHTML = Object.entries(fields).map(([_k, info]) => {
      const pctTxt = info.pctile_ready && info.pctile !== null ? ` · 百分位 ${formatNum(info.pctile, 0)}%` : " · 不足60日不算百分位";
      return `<span class="px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 font-mono">${escHtml(info.label)}：已累積 <strong>${escHtml(info.valid_days)}</strong> 日${pctTxt}</span>`;
    }).join("");
  }

  function renderChipMacroChart() {
    if (typeof Chart === "undefined") return;
    const c = chartThemeColors();
    destroyChart("macro");
    const cv = document.getElementById("chipMacroChart");
    if (!cv) return;
    if (state.macroMode === "inst") {
      const tail = state.summary?.macro?.long_inst_margin_tail || [];
      state.charts.macro = new Chart(cv.getContext("2d"), {
        data: { labels: tail.map((r) => r.d.slice(5)), datasets: [{ type: "bar", label: "三大法人估計(億)", data: tail.map((r) => r.inst_tot_yi), backgroundColor: tail.map((r) => (r.inst_tot_yi >= 0 ? c.up : c.down)), yAxisID: "y" }, { type: "line", label: "融資單日增減(張)", data: tail.map((r) => r.margin_lots_chg), borderColor: c.amber, borderWidth: 1.5, pointRadius: 0, yAxisID: "y1" }] },
        options: { responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false }, plugins: { legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } }, tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText } }, scales: { x: { ticks: { color: c.muted, maxTicksLimit: 10, font: { size: 10 } }, grid: { display: false } }, y: { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } }, y1: { position: "right", ticks: { color: c.amber, font: { size: 10 } }, grid: { display: false } } } },
      });
    } else if (state.macroMode === "futures") {
      const ms = state.summary?.macro?.series || [];
      state.charts.macro = new Chart(cv.getContext("2d"), {
        type: "line", data: { labels: ms.map((r) => r.d.slice(5)), datasets: [{ label: "外資台指期未平倉(口)", data: ms.map((r) => r.txForeignOiNet), borderColor: c.up, borderWidth: 2, pointRadius: 1.5, spanGaps: false }, { label: "十大特法近月(口)", data: ms.map((r) => r.top10SpecNearNet), borderColor: c.sky, borderWidth: 2, pointRadius: 1.5, spanGaps: false }] },
        options: { responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false }, plugins: { legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } }, tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText } }, scales: { x: { ticks: { color: c.muted, maxTicksLimit: 10, font: { size: 10 } }, grid: { display: false } }, y: { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } } } },
      });
    } else {
      const ms = state.summary?.macro?.series || [];
      state.charts.macro = new Chart(cv.getContext("2d"), {
        type: "line", data: { labels: ms.map((r) => r.d.slice(5)), datasets: [{ label: "小台散戶多空比(%)", data: ms.map((r) => r.mtxRetailRatio), borderColor: c.amber, borderWidth: 2, pointRadius: 1.5, spanGaps: false, yAxisID: "y" }, { label: "微台散戶多空比(%)", data: ms.map((r) => r.tmfRetailRatio), borderColor: c.sky, borderWidth: 2, pointRadius: 1.5, spanGaps: false, yAxisID: "y" }, { label: "外資 Call(億)", data: ms.map((r) => r.txoForeignCallValYi), borderColor: c.up, borderWidth: 1.5, pointRadius: 1.5, spanGaps: false, yAxisID: "y1" }, { label: "外資 Put(億)", data: ms.map((r) => r.txoForeignPutValYi), borderColor: c.down, borderWidth: 1.5, pointRadius: 1.5, spanGaps: false, yAxisID: "y1" }] },
        options: { responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false }, plugins: { legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } }, tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText } }, scales: { x: { ticks: { color: c.muted, maxTicksLimit: 10, font: { size: 10 } }, grid: { display: false } }, y: { ticks: { color: c.muted, font: { size: 10 }, callback: (v) => `${v}%` }, grid: { color: c.grid } }, y1: { position: "right", ticks: { color: c.up, font: { size: 10 } }, grid: { display: false } } } },
      });
    }
  }

  /* ---------------- 模組 6：2026–2027 重大事件避雷日曆 ---------------- */
  function computeCountdownEvents(events, refDateIso) {
    const refMs = Date.parse(`${refDateIso}T00:00:00Z`);
    if (!Number.isFinite(refMs) || !Array.isArray(events)) return [];
    return events.map((ev) => {
      const evMs = Date.parse(`${ev.date}T00:00:00Z`);
      return { ...ev, calDays: Number.isFinite(evMs) ? Math.round((evMs - refMs) / 86400000) : null };
    });
  }

  function renderEventsSection() {
    const allEv = state.summary?.events_calendar || [];
    const todayTw = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10);
    const refDate = state.summary?.trade_date && state.summary.trade_date > todayTw ? state.summary.trade_date : todayTw;
    const withDays = computeCountdownEvents(allEv, refDate);
    const upcoming = selectUpcomingEvents(withDays);

    const upGrid = document.getElementById("upcomingEventsGrid");
    if (upGrid) {
      upGrid.innerHTML = upcoming.length ? upcoming.map((ev) => {
        const badgeCls = ev.severity === "high" ? "tw-up-bg" : ev.severity === "medium" ? "tw-amber-bg" : "bg-slate-200/80 dark:bg-slate-800 text-slate-600 dark:text-slate-300";
        return `<div class="pulse-card rounded-xl p-3 space-y-1">
          <div class="flex items-center justify-between gap-2 text-[11px]"><span class="font-mono text-slate-500 dark:text-slate-400">${escHtml(ev.date)}</span><span class="px-1.5 py-0.5 rounded font-semibold ${badgeCls}">${ev.calDays === 0 ? "今天" : `${ev.calDays} 天後`}</span></div>
          <div class="text-xs font-bold">${escHtml(ev.title)}</div>
          <div class="text-[11px] text-slate-500 dark:text-slate-400">${escHtml(ev.note)}</div>
        </div>`;
      }).join("") : `<div class="col-span-full pulse-card rounded-xl p-3 text-xs text-slate-500">無未來事件。</div>`;
    }

    const tb = document.getElementById("eventsTableBody");
    if (tb) {
      tb.innerHTML = withDays.filter((e) => state.eventFilter === "all" || e.type === state.eventFilter).map((ev) => {
        const dayTxt = ev.calDays === null ? "—" : ev.calDays === 0 ? "今天" : ev.calDays > 0 ? `${ev.calDays} 天後` : `已過 ${Math.abs(ev.calDays)} 天`;
        return `<tr class="${ev.calDays !== null && ev.calDays < 0 ? "opacity-55" : ""} hover:bg-slate-50 dark:hover:bg-slate-800/50">
          <td class="sticky-col py-1.5 px-2 font-mono whitespace-nowrap">${escHtml(ev.date)}</td>
          <td class="py-1.5 px-2 whitespace-nowrap">${escHtml(EVENT_TYPE_ZH[ev.type] || ev.type)}</td>
          <td class="py-1.5 px-2 font-semibold whitespace-nowrap">${escHtml(ev.title)}</td>
          <td class="py-1.5 px-2 text-slate-500 dark:text-slate-400">${escHtml(ev.note)}</td>
          <td class="py-1.5 px-2 text-right font-mono whitespace-nowrap">${escHtml(dayTxt)}</td>
        </tr>`;
      }).join("");
    }
  }

  function renderAllCharts() {
    renderSentimentCharts(); renderBreadthCharts(); renderVipChart(); renderRrgChart(); renderChipMacroChart();
  }

  function renderAll() {
    populateReplayDropdown();
    renderPlaybook(); renderSentimentSection(); renderBreadthSection();
    renderVipSection(); renderRrgSection(); renderUsMarket(); renderMacroCoverage(); renderEventsSection();
    renderAllCharts();
    if (typeof lucide !== "undefined" && lucide.createIcons) lucide.createIcons();
  }

  function bindControls() {
    document.getElementById("themeToggleBtn")?.addEventListener("click", () => applyTheme(isDark() ? "light" : "dark"));
    document.getElementById("premarketToggleBtn")?.addEventListener("click", () => setPremarketOpen(!state.premarketOpen));
    document.getElementById("premarketCloseBtn")?.addEventListener("click", () => {
      setPremarketOpen(false);
      const todayTw = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10);
      safeSetPulseStorage("tw_pulse_premarket_dismissed", todayTw);
    });

    document.getElementById("replayDateSelect")?.addEventListener("change", (e) => {
      state.replayDate = e.target.value === state.summary?.trade_date ? "" : e.target.value;
      renderPlaybook(); renderSentimentSection(); renderBreadthSection();
    });
    document.getElementById("replayResetBtn")?.addEventListener("click", () => {
      state.replayDate = "";
      const sel = document.getElementById("replayDateSelect");
      if (sel && state.summary) sel.value = state.summary.trade_date;
      renderPlaybook(); renderSentimentSection(); renderBreadthSection();
    });

    setPillActive(".range-btn", "data-range", state.sentimentRange);
    document.querySelectorAll(".range-btn").forEach((btn) => btn.addEventListener("click", async () => {
      state.sentimentRange = btn.getAttribute("data-range");
      setPillActive(".range-btn", "data-range", state.sentimentRange);
      if (state.sentimentRange === "long") await ensureLongSeries();
      renderSentimentCharts();
    }));

    setPillActive(".btab-btn", "data-btab", state.boardTab);
    document.querySelectorAll(".btab-btn").forEach((btn) => btn.addEventListener("click", () => {
      state.boardTab = btn.getAttribute("data-btab");
      setPillActive(".btab-btn", "data-btab", state.boardTab);
      renderBoardReview();
    }));
    document.getElementById("filterLiquidStreakChk")?.addEventListener("change", (e) => {
      state.filterLiquidStreak = Boolean(e.target.checked);
      renderBoardReview();
    });
    document.getElementById("copyBoardCodesBtn")?.addEventListener("click", async () => {
      const rows = getActiveBoardRows();
      const txt = formatCopyCodes(rows);
      if (!txt) { showToast("目前清單沒有可複製的代號"); return; }
      const ok = await copyTextSafe(txt);
      showToast(ok ? `已複製 ${rows.length} 檔代號：${txt.slice(0, 28)}${txt.length > 28 ? "…" : ""}` : "瀏覽器拒絕剪貼簿存取");
    });

    setPillActive(".ctab-btn", "data-ctab", state.calibTab);
    document.querySelectorAll(".ctab-btn").forEach((btn) => btn.addEventListener("click", () => {
      state.calibTab = btn.getAttribute("data-ctab");
      setPillActive(".ctab-btn", "data-ctab", state.calibTab);
      document.getElementById("stageCalibPane")?.classList.toggle("hidden", state.calibTab !== "calib");
      document.getElementById("twinsPane")?.classList.toggle("hidden", state.calibTab !== "twins");
    }));

    setPillActive(".bmode-btn", "data-bmode", state.breadthMode);
    document.querySelectorAll(".bmode-btn").forEach((btn) => btn.addEventListener("click", () => {
      state.breadthMode = btn.getAttribute("data-bmode");
      setPillActive(".bmode-btn", "data-bmode", state.breadthMode);
      renderBreadthCharts();
    }));

    setPillActive(".vmode-btn", "data-vmode", state.vipMode);
    document.querySelectorAll(".vmode-btn").forEach((btn) => btn.addEventListener("click", () => {
      state.vipMode = btn.getAttribute("data-vmode");
      setPillActive(".vmode-btn", "data-vmode", state.vipMode);
      renderVipChart();
    }));

    setPillActive(".rmode-btn", "data-rmode", state.rrgMode);
    document.querySelectorAll(".rmode-btn").forEach((btn) => btn.addEventListener("click", () => {
      state.rrgMode = btn.getAttribute("data-rmode");
      setPillActive(".rmode-btn", "data-rmode", state.rrgMode);
      renderRrgSection(); renderRrgChart();
    }));

    setPillActive(".rfilter-btn", "data-rfilter", state.rrgFilter);
    document.querySelectorAll(".rfilter-btn").forEach((btn) => btn.addEventListener("click", () => {
      state.rrgFilter = btn.getAttribute("data-rfilter");
      setPillActive(".rfilter-btn", "data-rfilter", state.rrgFilter);
      renderRrgChart();
    }));

    document.getElementById("showSmallSectorsChk")?.addEventListener("change", (e) => {
      state.showSmallSectors = Boolean(e.target.checked);
      renderRrgSection(); renderRrgChart();
    });
    document.getElementById("sectorSortSelect")?.addEventListener("change", (e) => { state.sectorSort = e.target.value; renderRrgSection(); });

    setPillActive(".mmode-btn", "data-mmode", state.macroMode);
    document.querySelectorAll(".mmode-btn").forEach((btn) => btn.addEventListener("click", () => {
      state.macroMode = btn.getAttribute("data-mmode");
      setPillActive(".mmode-btn", "data-mmode", state.macroMode);
      renderChipMacroChart();
    }));
    document.getElementById("eventTypeFilter")?.addEventListener("change", (e) => { state.eventFilter = e.target.value; renderEventsSection(); });

    document.addEventListener("click", (e) => {
      const target = e.target?.closest?.("[data-sector-id]");
      const sid = target?.getAttribute?.("data-sector-id");
      if (sid !== null && sid !== undefined && sid !== "") openSectorDrawer(sid);
    });

    const dlg = document.getElementById("sectorDrawer");
    if (dlg && typeof HTMLDialogElement !== "undefined" && !("closedBy" in HTMLDialogElement.prototype)) {
      const outside = (ev) => { const r = dlg.getBoundingClientRect(); return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom; };
      let pressedOut = false;
      dlg.addEventListener("pointerdown", (ev) => { pressedOut = outside(ev); });
      dlg.addEventListener("pointerup", (ev) => { if (pressedOut && outside(ev)) dlg.close(); });
    }
  }

  async function init() {
    applyTheme(resolveInitialTheme());
    bindControls();
    const loaded = await loadPulseData();
    state.summary = loaded.data;
    state.summarySource = loaded.source;
    renderAll();

    const todayTw = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10);
    if (isTaiwanPremarketWindow() && safeGetStorage("tw_pulse_premarket_dismissed") !== todayTw) {
      setPremarketOpen(true);
    }

    const liveUs = await fetchLiveUsMacro();
    if (liveUs) { state.usMacroLive = liveUs; state.usMacroSource = "主站即時快照"; renderUsMarket(); }
  }

  if (typeof document !== "undefined" && document.addEventListener) {
    document.addEventListener("DOMContentLoaded", init);
  }

  globalThis.__TW_PULSE_TEST_API__ = {
    APP_VERSION,
    escHtml, safeHttpUrl, safeGetStorage, safeSetPulseStorage,
    classifyQuadrant, computeCountdownEvents, selectUpcomingEvents,
    buildPersonalEcoSummary, formatNum, formatPct, twColorClass, getStageMeta,
    formatCopyCodes, isTaiwanPremarketWindow, buildPremarketBrief,
    buildReplaySnapshot, resolveRrgLabelPositions,
    loadPulseData, decodeLongRows, fetchLiveUsMacro,
    _getState: () => state,
  };
})();
