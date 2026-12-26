/* 台股動能水溫與資金輪動戰情室 — 前端主程式 (v1.0) */
(function () {
  "use strict";

  const SCREENER_BASE = "https://traderdreamk.github.io/tw-stock-screener/";
  const SCREENER_MACRO_URL = "https://traderdreamk.github.io/tw-stock-screener/data/macro.json";

  const QUAD_META = {
    leading: { label: "領先", en: "Leading", color: "#f43f5e", bg: "rgba(244, 63, 94, 0.14)", textCls: "text-rose-600 dark:text-rose-300" },
    improving: { label: "改善", en: "Improving", color: "#0ea5e9", bg: "rgba(14, 165, 233, 0.14)", textCls: "text-sky-600 dark:text-sky-300" },
    weakening: { label: "轉弱", en: "Weakening", color: "#f59e0b", bg: "rgba(245, 158, 11, 0.15)", textCls: "text-amber-600 dark:text-amber-300" },
    lagging: { label: "落後", en: "Lagging", color: "#10b981", bg: "rgba(16, 185, 129, 0.14)", textCls: "text-emerald-600 dark:text-emerald-300" },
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
    holiday: "休市連假",
  };

  const INDEX_SRC_ZH = {
    official_twse_tpex: "TWSE/TPEx 官方日線",
    hybrid_macro_eqw: "官方近期 + 等權銜接",
    synthetic_eqw: "等權合成指數",
    demo: "離線示範資料",
  };

  const state = {
    summary: null,
    summarySource: "demo",
    longRows: null,
    longLoading: false,
    sentimentRange: "60", // 60 | 120 | long
    breadthMode: "ma20",  // ma20 | ma560 | adl | nhnl
    vipMode: "net",       // net | heavy
    rrgMode: "short5",    // short5 | swing20
    showSmallSectors: false,
    sectorSort: "avg_pct",
    macroMode: "inst",    // inst | futures | retail
    eventFilter: "all",
    usMacroLive: null,
    usMacroSource: "本地快取",
    charts: {},
  };

  /* ---------------- 安全與格式化工具函式 ---------------- */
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
    } catch (_e) {
      return fallback;
    }
  }

  function safeGetJsonStorage(key, fallback = null) {
    const raw = safeGetStorage(key, null);
    if (!raw) return fallback;
    try {
      return JSON.parse(raw);
    } catch (_e) {
      return fallback;
    }
  }

  function safeSetPulseStorage(key, val) {
    const k = String(key ?? "");
    if (!k.startsWith("tw_pulse_")) {
      throw new Error(`Forbidden localStorage write outside tw_pulse_* namespace: ${k}`);
    }
    try {
      if (typeof localStorage !== "undefined") localStorage.setItem(k, String(val));
      return true;
    } catch (_e) {
      return false;
    }
  }

  function formatNum(v, digits = 1, plus = false) {
    if (v === null || v === undefined || v === "" || !Number.isFinite(Number(v))) return "—";
    const n = Number(v);
    const sign = plus && n > 0 ? "+" : "";
    return `${sign}${n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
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
      slate: dark ? "#94a3b8" : "#64748b",
      tooltipBg: dark ? "rgba(15, 23, 42, 0.94)" : "rgba(255, 255, 255, 0.96)",
      tooltipBorder: dark ? "rgba(148, 163, 184, 0.25)" : "rgba(15, 23, 42, 0.12)",
      tooltipText: dark ? "#f8fafc" : "#0f172a",
    };
  }

  function destroyChart(key) {
    if (state.charts[key]) {
      state.charts[key].destroy();
      state.charts[key] = null;
    }
  }

  function setPillActive(selector, attrName, activeVal) {
    const activeCls = ["bg-rose-600", "text-white", "shadow-sm"];
    const idleCls = ["text-slate-600", "dark:text-slate-300", "hover:bg-slate-300/60", "dark:hover:bg-slate-700/60"];
    document.querySelectorAll(selector).forEach((btn) => {
      const match = btn.getAttribute(attrName) === activeVal;
      btn.setAttribute("aria-pressed", match ? "true" : "false");
      if (match) {
        btn.classList.add(...activeCls);
        btn.classList.remove(...idleCls);
      } else {
        btn.classList.remove(...activeCls);
        btn.classList.add(...idleCls);
      }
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
    if (meta && meta.setAttribute) meta.setAttribute("content", m);
    const icon = document.getElementById("themeIcon");
    if (icon) icon.textContent = m === "light" ? "🌙 深色" : "☀️ 淺色";
    safeSetPulseStorage("tw_pulse_theme", m);
    if (state.summary) renderAllCharts();
  }

  /* ---------------- 資料載入 ---------------- */
  async function loadJson(url) {
    try {
      const r = await fetch(`${url}?t=${Date.now()}`, { cache: "no-store" });
      return r.ok ? await r.json() : null;
    } catch (_e) {
      return null;
    }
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
    if (notice) {
      notice.textContent = "正在懶載入 6+ 年完整歷史序列…";
      notice.classList.remove("hidden");
    }
    const live = await loadJson("data/pulse_history_long.json");
    let decoded = [];
    if (live && Array.isArray(live.rows)) {
      decoded = decodeLongRows(live);
    } else if (typeof window !== "undefined" && window.DEMO_PULSE_LONG) {
      decoded = decodeLongRows(window.DEMO_PULSE_LONG);
    }
    state.longRows = decoded;
    state.longLoading = false;
    if (notice) {
      if (decoded.length) {
        notice.textContent = `已載入 ${decoded.length.toLocaleString()} 個交易日長週期序列（${decoded[0].d} → ${decoded[decoded.length - 1].d}）`;
      } else {
        notice.textContent = "長週期序列載入失敗，維持近 120 日視圖。";
      }
    }
    return state.longRows;
  }

  async function fetchLiveUsMacro(fetchFn = fetch, timeoutMs = 5000) {
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
    try {
      const res = await fetchFn(`${SCREENER_MACRO_URL}?t=${Date.now()}`, {
        cache: "no-store",
        signal: ctrl ? ctrl.signal : undefined,
      });
      if (!res || !res.ok) return null;
      const obj = await res.json();
      if (obj && obj.us_market && Array.isArray(obj.us_market.symbols) && obj.us_market.symbols.length) {
        return obj.us_market;
      }
    } catch (_e) {
      return null;
    } finally {
      if (timer) clearTimeout(timer);
    }
    return null;
  }

  /* ---------------- 模組 1：作戰劇本卡 & 短線情緒 ---------------- */
  function renderPlaybook() {
    const s = state.summary;
    const pb = s.playbook || {};
    const dq = s.data_quality || {};
    const stageMeta = getStageMeta(pb.stage);

    const statusBadge = document.getElementById("dataStatusBadge");
    if (statusBadge) {
      statusBadge.textContent = state.summarySource === "live"
        ? `資料日 ${s.trade_date} · ${s.history_days}日`
        : "離線示範資料";
    }
    const headerMeta = document.getElementById("headerMetaText");
    if (headerMeta) {
      headerMeta.textContent = `${s.span_years || 6} 年真實歷史校準（${s.history_range?.[0] || ""} → ${s.trade_date}）· 35 產業 RRG · 27 VIP 分點`;
    }
    const pbDate = document.getElementById("playbookDateBadge");
    if (pbDate) pbDate.textContent = `盤後資料 ${s.trade_date}`;
    const labBadge = document.getElementById("labRegimeBadge");
    if (labBadge) labBadge.textContent = `實驗室狀態：${pb.lab_regime_zh || "—"}`;
    const idxBadge = document.getElementById("indexSourceBadge");
    if (idxBadge) idxBadge.textContent = `指數來源：${INDEX_SRC_ZH[dq.index_source] || dq.index_source || "—"}`;

    const tempVal = Number(pb.temperature ?? 0);
    const tempEl = document.getElementById("playbookTempVal");
    if (tempEl) tempEl.textContent = formatNum(tempVal, 1);
    const stageEl = document.getElementById("playbookStageBadge");
    if (stageEl) {
      stageEl.textContent = pb.stage_label || stageMeta.label;
      stageEl.className = `px-3 py-1 rounded-full text-sm sm:text-base font-bold ${stageMeta.cls}`;
    }
    const deltaEl = document.getElementById("playbookDeltaBadge");
    if (deltaEl) {
      const d5 = pb.temp_delta_5d;
      deltaEl.textContent = `較 5 日前 ${formatNum(d5, 1, true)}`;
      deltaEl.className = `text-xs font-mono font-semibold ${twColorClass(d5)}`;
    }
    const marker = document.getElementById("playbookTempMarker");
    if (marker) {
      const pct = Math.max(0, Math.min(100, tempVal));
      marker.style.left = `calc(${pct}% - 2px)`;
    }
    const advEl = document.getElementById("playbookAdviceText");
    if (advEl) advEl.textContent = pb.action_advice || pb.stage_desc || "—";

    // Top 3 Mainline Sectors
    const top3El = document.getElementById("top3FocusContainer");
    if (top3El) {
      const list = Array.isArray(pb.top3_focus) ? pb.top3_focus : [];
      if (!list.length) {
        top3El.innerHTML = `<div class="text-xs text-slate-400">尚無符合條件之領先族群</div>`;
      } else {
        top3El.innerHTML = list.map((it, idx) => {
          const q = QUAD_META[it.quad] || QUAD_META.lagging;
          return `
            <button type="button" data-sector-id="${escHtml(it.id)}"
                    class="sector-open-btn w-full text-left rounded-lg px-3 py-2 bg-white dark:bg-slate-800/80 border border-slate-200/80 dark:border-slate-700/80 hover:border-rose-500/50 transition flex items-center justify-between gap-2">
              <div class="min-w-0">
                <div class="text-xs font-bold truncate flex items-center gap-1.5">
                  <span class="text-slate-400 font-mono">#${idx + 1}</span>
                  <span>${escHtml(it.name)}</span>
                  <span class="px-1.5 py-0.5 rounded text-[10px] font-semibold" style="background:${q.bg};color:${q.color}">${escHtml(q.label)}</span>
                </div>
                <div class="text-[11px] text-slate-500 dark:text-slate-400 font-mono mt-0.5">
                  漲停 ${escHtml(it.lu_cnt)} · 成交 ${formatNum(it.turnover_share_pct, 1)}% · VIP ${formatNum(it.vip_smart_net_yi, 1, true)}億
                </div>
              </div>
              <span class="text-xs font-mono font-bold shrink-0 ${twColorClass(it.avg_pct)}">${formatPct(it.avg_pct, 2)}</span>
            </button>`;
        }).join("");
      }
    }

    // Consolidated alerts
    const alertsEl = document.getElementById("playbookAlertsWrap");
    if (alertsEl) {
      const alerts = Array.isArray(pb.alerts) ? pb.alerts : [];
      if (!alerts.length) {
        alertsEl.innerHTML = `<div class="rounded-xl px-3.5 py-2 text-xs bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border border-emerald-500/25">✅ 今日無拉積盤背離、隔日沖倒貨或重大臨近排雷紅燈。</div>`;
      } else {
        alertsEl.innerHTML = alerts.map((a) => {
          const cls = a.level === "danger"
            ? "bg-rose-500/10 text-rose-700 dark:text-rose-200 border-rose-500/35"
            : a.level === "warning"
              ? "bg-amber-500/12 text-amber-800 dark:text-amber-200 border-amber-500/35"
              : "bg-sky-500/10 text-sky-700 dark:text-sky-200 border-sky-500/30";
          const icon = a.level === "danger" ? "🚨" : a.level === "warning" ? "⚠️" : "📅";
          return `<div class="rounded-xl px-3.5 py-2 text-xs border ${cls}"><strong class="mr-1.5">${icon} ${escHtml(a.title)}：</strong>${escHtml(a.detail)}</div>`;
        }).join("");
      }
    }

    // White-box score breakdown
    const bdBody = document.getElementById("scoreBreakdownBody");
    if (bdBody) {
      const rows = Array.isArray(pb.temp_breakdown) ? pb.temp_breakdown : [];
      bdBody.innerHTML = rows.map((r) => `
        <tr>
          <td class="py-1.5 px-2 font-sans font-semibold">${escHtml(r.label)}</td>
          <td class="py-1.5 px-2 text-right">${escHtml(r.weight_pct)}%</td>
          <td class="py-1.5 px-2 font-sans text-slate-600 dark:text-slate-300">${escHtml(r.raw_display)}</td>
          <td class="py-1.5 px-2 text-right">${formatNum(r.score, 1)}</td>
          <td class="py-1.5 px-2 text-right font-bold tw-up">${formatNum(r.weighted_pts, 2)}</td>
        </tr>`).join("");
    }
  }

  function renderSentimentSection() {
    const s = state.summary;
    const lt = s.latest || {};
    const kpis = [
      { label: "鎖漲停 / 跌停", value: `${lt.lu ?? "—"} / ${lt.ld ?? "—"}`, sub: `一字鎖 ${lt.one_word ?? 0} (${formatNum(lt.one_word_ratio, 1)}%)`, cls: "tw-up" },
      { label: "封板率 / 炸板", value: formatPct(lt.lock_rate, 1, false), sub: `盤中炸板 ${lt.broken ?? "—"} 檔`, cls: lt.lock_rate >= 65 ? "tw-up" : "tw-down" },
      { label: "連板高度 / 1進2", value: `${lt.max_streak ?? 0} 板`, sub: `晉級 ${formatPct(lt.promo_1to2_rate, 1, false)} (${lt.promo_1to2_hit ?? 0}/${lt.promo_1to2_base ?? 0})`, cls: "tw-up" },
      { label: "昨漲停今日開盤溢價", value: formatPct(lt.prev_lu_open_prem, 2), sub: `樣本 ${lt.prev_lu_n ?? 0} 檔`, cls: twColorClass(lt.prev_lu_open_prem) },
      { label: "昨漲停今日收盤均報", value: formatPct(lt.prev_lu_close_ret, 2), sub: `紅盤勝率 ${formatPct(lt.prev_lu_win_rate, 1, false)}`, cls: twColorClass(lt.prev_lu_close_ret) },
      { label: "開高走低悶殺率", value: formatPct(lt.prev_lu_stifle_rate, 1, false), sub: "收盤較開盤 ≤ -3%", cls: lt.prev_lu_stifle_rate >= 40 ? "tw-down" : "tw-flat" },
    ];
    const grid = document.getElementById("sentimentKpiGrid");
    if (grid) {
      grid.innerHTML = kpis.map((k) => `
        <div class="pulse-card rounded-xl p-3 space-y-1">
          <div class="text-[11px] text-slate-500 dark:text-slate-400">${escHtml(k.label)}</div>
          <div class="text-lg sm:text-xl font-bold font-mono tabular-nums ${k.cls}">${escHtml(k.value)}</div>
          <div class="text-[11px] text-slate-500 dark:text-slate-400 font-mono">${escHtml(k.sub)}</div>
        </div>`).join("");
    }

    const stBadge = document.getElementById("streakSummaryBadge");
    if (stBadge) stBadge.textContent = `最高 ${lt.max_streak ?? 0} 板 · 1→2 晉級 ${formatPct(lt.promo_1to2_rate, 1, false)}`;

    const stBody = document.getElementById("streakLeadersBody");
    if (stBody) {
      const leaders = Array.isArray(s.streak_leaders) ? s.streak_leaders : [];
      if (!leaders.length) {
        stBody.innerHTML = `<tr><td colspan="6" class="py-4 text-center text-slate-400">今日無鎖漲停個股</td></tr>`;
      } else {
        stBody.innerHTML = leaders.map((x) => {
          const url = safeHttpUrl(`${SCREENER_BASE}?code=${encodeURIComponent(x.code)}`);
          return `
            <tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
              <td class="sticky-col py-2 px-2 whitespace-nowrap">
                <a href="${escHtml(url)}" target="_blank" rel="noopener noreferrer" class="font-semibold hover:text-rose-500 transition">
                  <span class="font-mono">${escHtml(x.code)}</span> ${escHtml(x.name)}
                </a>
                ${x.one_word ? `<span class="ml-1 text-[10px] px-1 rounded bg-rose-500/20 text-rose-500">一字</span>` : ""}
              </td>
              <td class="py-2 px-2 text-center font-mono font-bold tw-up">${escHtml(x.streak)}板</td>
              <td class="py-2 px-2 text-slate-500 dark:text-slate-400 whitespace-nowrap">${escHtml(x.sector)}</td>
              <td class="py-2 px-2 text-right font-mono">${formatNum(x.close, 2)}</td>
              <td class="py-2 px-2 text-right font-mono">${formatNum(x.turnover_yi, 2)}</td>
              <td class="py-2 px-2 text-right font-mono">${x.rs ?? "—"}</td>
            </tr>`;
        }).join("");
      }
    }

    const calBody = document.getElementById("stageCalibBody");
    if (calBody) {
      const rows = Array.isArray(s.stage_calibration) ? s.stage_calibration : [];
      calBody.innerHTML = rows.map((r) => `
        <tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
          <td class="sticky-col py-2 px-2 font-sans font-semibold whitespace-nowrap">${escHtml(r.label)}</td>
          <td class="py-2 px-2 text-right whitespace-nowrap">${escHtml(r.days)}天 (${formatNum(r.day_share_pct, 1)}%)</td>
          <td class="py-2 px-2 text-right ${twColorClass(r.t1_open_prem)}">${formatPct(r.t1_open_prem, 2)}</td>
          <td class="py-2 px-2 text-right ${twColorClass(r.t1_close_ret)}">${formatPct(r.t1_close_ret, 2)}</td>
          <td class="py-2 px-2 text-right ${r.t1_stifle_rate >= 35 ? "tw-down" : "tw-flat"}">${formatPct(r.t1_stifle_rate, 1, false)}</td>
          <td class="py-2 px-2 text-right whitespace-nowrap">
            <span class="${twColorClass(r.t3_ret)}">${formatPct(r.t3_ret, 2)}</span>
            <span class="text-slate-400"> / ${formatPct(r.t3_win_rate, 1, false)}</span>
          </td>
        </tr>`).join("");
    }
  }

  function getActiveSentimentSeries() {
    if (state.sentimentRange === "long" && state.longRows && state.longRows.length) {
      return state.longRows;
    }
    const recent = state.summary?.recent_series || [];
    if (state.sentimentRange === "60") return recent.slice(-60);
    return recent.slice(-120);
  }

  function renderSentimentCharts() {
    if (typeof Chart === "undefined") return;
    const c = chartThemeColors();
    const series = getActiveSentimentSeries();
    const labels = series.map((r) => r.d.slice(state.sentimentRange === "long" ? 0 : 5));
    const maxPts = state.sentimentRange === "long" ? 3 : 0;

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
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } },
            tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText },
          },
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
      const showMa5 = state.sentimentRange !== "long";
      const ds = [
        { label: "開盤溢價 (%)", data: series.map((r) => r.prev_lu_open_prem), borderColor: c.amber, borderWidth: 1.2, pointRadius: maxPts ? 0 : 1.5, spanGaps: false },
        { label: "收盤均報 (%)", data: series.map((r) => r.prev_lu_close_ret), borderColor: c.up, borderWidth: 1.3, pointRadius: maxPts ? 0 : 1.5, spanGaps: false },
      ];
      if (showMa5) {
        ds.push({ label: "收盤 5 日平滑", data: series.map((r) => r.prev_lu_close_ret_ma5), borderColor: c.sky, borderWidth: 2.2, pointRadius: 0, spanGaps: false });
      } else {
        ds.push({ label: "動能水溫 (0-100)", data: series.map((r) => r.temp), borderColor: c.sky, borderWidth: 1.3, pointRadius: 0, yAxisID: "y1" });
      }
      state.charts.profit = new Chart(cv2.getContext("2d"), {
        type: "line",
        data: { labels, datasets: ds },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } },
            tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText },
          },
          scales: {
            x: { ticks: { color: c.muted, maxTicksLimit: 8, font: { size: 10 } }, grid: { display: false } },
            y: { ticks: { color: c.muted, font: { size: 10 }, callback: (v) => `${v}%` }, grid: { color: c.grid } },
            ...(showMa5 ? {} : { y1: { position: "right", min: 0, max: 100, ticks: { color: c.sky, font: { size: 10 } }, grid: { display: false } } }),
          },
        },
      });
    }
  }

  /* ---------------- 模組 2：市場寬度・拉積盤背離 & 量能當沖 ---------------- */
  function renderBreadthSection() {
    const lt = state.summary?.latest || {};
    const banner = document.getElementById("divergenceBanner");
    if (banner) {
      if (lt.div_alert) {
        banner.className = "rounded-2xl border px-4 py-3 text-xs sm:text-sm bg-rose-500/12 border-rose-500/40 text-rose-700 dark:text-rose-200";
        banner.innerHTML = `<strong>🚨 拉積盤／指數失真背離警報：</strong>${escHtml((lt.div_reasons || []).join("；"))} — 指數表象與中小型體感脫鉤，請嚴防追價失真！`;
      } else {
        banner.className = "rounded-2xl border px-4 py-3 text-xs sm:text-sm bg-emerald-500/10 border-emerald-500/25 text-emerald-700 dark:text-emerald-300";
        banner.innerHTML = `<strong>✅ 無明顯拉積盤背離：</strong>加權 ${formatNum(lt.taiex, 2)}（20MA ${formatNum(lt.taiex_ma20, 2)}）· 櫃買 ${formatNum(lt.otc, 2)}（20MA ${formatNum(lt.otc_idx_ma20 ?? lt.otc_ma20, 2)}）· 全市場站上 20MA 比例 ${formatPct(lt.pct_ma20, 1, false)}。`;
      }
    }

    const kpis = [
      { label: "加權 / 櫃買漲跌", value: `${formatPct(lt.taiex_pct, 2)} / ${formatPct(lt.otc_pct, 2)}`, sub: `${formatNum(lt.taiex, 0)} · ${formatNum(lt.otc, 1)}`, cls: twColorClass(lt.taiex_pct) },
      { label: "站上 20MA（全/市/櫃）", value: formatPct(lt.pct_ma20, 1, false), sub: `上市 ${formatNum(lt.twse_ma20, 1)}% / 上櫃 ${formatNum(lt.otc_ma20, 1)}%`, cls: lt.pct_ma20 >= 50 ? "tw-up" : "tw-down" },
      { label: "站上 5MA / 60MA", value: `${formatNum(lt.pct_ma5, 1)}% / ${formatNum(lt.pct_ma60, 1)}%`, sub: `漲 ${lt.adv ?? "—"} / 跌 ${lt.dec ?? "—"} 家`, cls: "tw-flat" },
      { label: "60 日新高 / 新低", value: `${lt.nh60 ?? "—"} / ${lt.nl60 ?? "—"}`, sub: `比值 ${lt.nh_nl_ratio ?? "—"}`, cls: (lt.nh60 || 0) >= (lt.nl60 || 0) ? "tw-up" : "tw-down" },
      { label: "全市場成交額 / 量比", value: `${formatNum(lt.turnover_yi, 0)} 億`, sub: `${lt.vol_label || "—"} (${formatNum(lt.vol_ratio_20d, 2)}x)`, cls: lt.vol_ratio_20d >= 1.2 ? "tw-up" : "tw-flat" },
      { label: "平均當沖比 / 高當沖", value: formatPct(lt.dt_ratio, 1, false), sub: `≥50% 佔比 ${formatPct(lt.dt_high_pct, 1, false)}`, cls: lt.dt_ratio >= 45 ? "text-amber-600 dark:text-amber-300" : "tw-flat" },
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
      dtBadge.textContent = lt.dt_pctile !== null && lt.dt_pctile !== undefined
        ? `當沖比歷史百分位：${formatNum(lt.dt_pctile, 1)}%`
        : "當沖百分位：累積中";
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
        type: state.breadthMode === "nhnl" ? "bar" : "line",
        data: { labels, datasets: ds },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } },
            tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText },
          },
          scales: {
            x: { stacked: state.breadthMode === "nhnl", ticks: { color: c.muted, maxTicksLimit: 8, font: { size: 10 } }, grid: { display: false } },
            y: yOpts,
          },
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
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } },
            tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText },
          },
          scales: {
            x: { ticks: { color: c.muted, maxTicksLimit: 8, font: { size: 10 } }, grid: { display: false } },
            y: { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } },
            y1: { position: "right", ticks: { color: c.amber, font: { size: 10 }, callback: (v) => `${v}%` }, grid: { display: false } },
          },
        },
      });
    }
  }

  /* ---------------- 模組 3：27 VIP 分點三派系 ---------------- */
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
        dump.innerHTML = `隔日沖買進百分位 <strong>${formatNum(vip.dt_buy_pctile, 0)}%</strong> · 重押百分位 <strong>${formatNum(vip.dt_heavy_pctile, 0)}%</strong> · 波段＋外資淨額百分位 <strong>${formatNum(vip.smart_net_pctile, 0)}%</strong> — 目前未觸發極端早盤倒貨警告。`;
      }
    }

    const cards = [
      { title: "外資券商（5 家）", desc: "美林 / 大摩 / 小摩 / 高盛 / 瑞銀", net: lt.foreign_net, buy: lt.foreign_buy, sell: lt.foreign_sell, heavy: lt.foreign_heavy },
      { title: "波段主力（3 家）", desc: "凱基信義 / 凱基三多 / 富邦新店", net: lt.swing_net, buy: lt.swing_buy, sell: lt.swing_sell, heavy: lt.swing_heavy },
      { title: "隔日沖大軍（19 家）", desc: "凱基台北 / 富邦建國 / 統一城中等", net: lt.daytrade_net, buy: lt.daytrade_buy, sell: lt.daytrade_sell, heavy: lt.daytrade_heavy },
    ];
    const fc = document.getElementById("vipFactionCards");
    if (fc) {
      fc.innerHTML = cards.map((k) => `
        <div class="pulse-card rounded-2xl p-4 space-y-2">
          <div class="flex items-start justify-between gap-2">
            <div>
              <h3 class="text-sm font-bold">${escHtml(k.title)}</h3>
              <p class="text-[11px] text-slate-500 dark:text-slate-400">${escHtml(k.desc)}</p>
            </div>
            <span class="text-xs font-mono px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800">重押 ${escHtml(k.heavy ?? 0)} 檔</span>
          </div>
          <div class="text-2xl font-bold font-mono tabular-nums ${twColorClass(k.net)}">${formatNum(k.net, 2, true)} 億</div>
          <div class="text-[11px] font-mono text-slate-500 dark:text-slate-400">買進 ${formatNum(k.buy, 2)} 億 · 賣出 ${formatNum(k.sell, 2)} 億</div>
        </div>`).join("");
    }

    function renderSectorBattle(targetId, list, accentCls) {
      const el = document.getElementById(targetId);
      if (!el) return;
      if (!list || !list.length) {
        el.innerHTML = `<div class="text-xs text-slate-400 py-2">暫無資料</div>`;
        return;
      }
      const sectorMap = new Map((state.summary?.sectors || []).map((x) => [x.name, x.id]));
      el.innerHTML = list.map((it, idx) => {
        const sid = sectorMap.has(it.sector) ? sectorMap.get(it.sector) : "";
        const stocksStr = (it.top_stocks || []).map((st) => `${st.label}(${formatNum(st.net_yi, 1)}億)`).join("、");
        return `
          <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800/80 flex items-center justify-between gap-2">
            <div class="min-w-0">
              <button type="button" data-sector-id="${escHtml(sid)}" ${sid === "" ? "disabled" : ""}
                      class="sector-open-btn text-xs font-bold hover:text-rose-500 transition text-left">
                #${idx + 1} ${escHtml(it.sector)}
              </button>
              <div class="text-[11px] text-slate-500 dark:text-slate-400 truncate mt-0.5">${escHtml(stocksStr || "—")}</div>
            </div>
            <div class="text-right shrink-0 font-mono">
              <div class="text-xs font-bold ${accentCls}">${formatNum(it.net_yi, 2, true)}億</div>
              <div class="text-[10px] text-slate-400">重押 ${escHtml(it.heavy_cnt)} 檔</div>
            </div>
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
    const isHeavy = state.vipMode === "heavy";

    destroyChart("vip");
    const cv = document.getElementById("vipFactionChart");
    if (!cv) return;
    state.charts.vip = new Chart(cv.getContext("2d"), {
      type: "line",
      data: {
        labels,
        datasets: [
          { label: isHeavy ? "外資重押檔數" : "外資5家淨額(億)", data: series.map((r) => isHeavy ? r.foreign_heavy : r.foreign_net), borderColor: c.up, borderWidth: 2, pointRadius: 1.5 },
          { label: isHeavy ? "波段重押檔數" : "波段3家淨額(億)", data: series.map((r) => isHeavy ? r.swing_heavy : r.swing_net), borderColor: c.sky, borderWidth: 2, pointRadius: 1.5 },
          { label: isHeavy ? "隔日沖重押檔數" : "隔日沖19家淨額(億)", data: series.map((r) => isHeavy ? r.daytrade_heavy : r.daytrade_net), borderColor: c.amber, borderWidth: 2, pointRadius: 1.5 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } },
          tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText },
        },
        scales: {
          x: { ticks: { color: c.muted, maxTicksLimit: 10, font: { size: 10 } }, grid: { display: false } },
          y: { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } },
        },
      },
    });
  }

  /* ---------------- 模組 4：35 官方產業 RRG & 同源唯讀生態聯動 ---------------- */
  function buildPersonalEcoSummary(stockLookup, sectors, watchlist, holdings, customGroups) {
    const quadCounts = { leading: 0, improving: 0, weakening: 0, lagging: 0 };
    const holdingLagging = [];
    const seen = new Set();
    const sectorById = new Map((sectors || []).map((s) => [s.id, s]));

    function lookupStock(codeRaw) {
      const code = String(codeRaw || "").trim().toUpperCase();
      if (!code || !stockLookup || !stockLookup[code]) return null;
      const arr = stockLookup[code];
      // 支援 [name, pct, sec_id, is_lu] 或壓縮版 [pct, sec_id, is_lu]
      const hasName = arr.length >= 4;
      const nm = hasName ? arr[0] : code;
      const pct = hasName ? arr[1] : arr[0];
      const sid = hasName ? arr[2] : arr[1];
      const sec = sectorById.get(sid);
      const q = sec?.short5?.quad || "lagging";
      return { code, name: nm, pct: Number(pct), sector: sec?.name || "—", quad: q };
    }

    for (const c of (Array.isArray(watchlist) ? watchlist : [])) {
      const info = lookupStock(c);
      if (info && !seen.has(info.code)) {
        seen.add(info.code);
        quadCounts[info.quad] += 1;
      }
    }
    for (const h of (Array.isArray(holdings) ? holdings : [])) {
      const code = typeof h === "string" ? h : h?.code;
      const info = lookupStock(code);
      if (info) {
        if (!seen.has(info.code)) {
          seen.add(info.code);
          quadCounts[info.quad] += 1;
        }
        if (info.quad === "lagging") holdingLagging.push(info);
      }
    }

    const groupRanks = [];
    for (const g of (Array.isArray(customGroups) ? customGroups : [])) {
      if (!g || !g.name || !Array.isArray(g.codes)) continue;
      const matched = g.codes.map(lookupStock).filter(Boolean);
      if (!matched.length) continue;
      const avgPct = matched.reduce((acc, x) => acc + x.pct, 0) / matched.length;
      groupRanks.push({ name: g.name, count: matched.length, avgPct: +avgPct.toFixed(2) });
    }
    groupRanks.sort((a, b) => b.avgPct - a.avgPct);

    return {
      totalMatched: seen.size,
      quadCounts,
      holdingLagging,
      groupRanks,
    };
  }

  function renderPersonalEcoCard() {
    const el = document.getElementById("personalEcoCard");
    if (!el) return;
    const wl = safeGetJsonStorage("tw_v25_watchlist", []);
    const hl = safeGetJsonStorage("tw_v37_holdings", []);
    const cg = safeGetJsonStorage("tw_v55_custom_groups", []);
    const summary = buildPersonalEcoSummary(state.summary?.stock_lookup, state.summary?.sectors, wl, hl, cg);
    if (!summary.totalMatched && !summary.groupRanks.length) {
      el.classList.add("hidden");
      return;
    }
    el.classList.remove("hidden");
    const qc = summary.quadCounts;
    const grpHtml = summary.groupRanks.length
      ? `<div class="pt-2 border-t border-slate-200/70 dark:border-slate-800 space-y-1.5">
           <div class="text-xs font-semibold text-slate-500 dark:text-slate-400">我的自訂題材今日強弱排行</div>
           <div class="flex flex-wrap gap-2">${summary.groupRanks.map((g) => `<span class="px-2.5 py-1 rounded-lg text-xs font-mono bg-slate-100 dark:bg-slate-800">${escHtml(g.name)} (${g.count}檔) <strong class="${twColorClass(g.avgPct)}">${formatPct(g.avgPct, 2)}</strong></span>`).join("")}</div>
         </div>`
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
      </div>
      ${warnHtml}
      ${grpHtml}`;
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
        return `
          <tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50 cursor-pointer" data-sector-id="${escHtml(sp.id)}">
            <td class="sticky-col py-2 px-2 whitespace-nowrap font-semibold">
              <button type="button" data-sector-id="${escHtml(sp.id)}" class="sector-open-btn text-left hover:text-rose-500 transition">
                ${escHtml(sp.name)} <span class="text-[10px] text-slate-400 font-mono">(${escHtml(sp.stock_count)})</span>
              </button>
            </td>
            <td class="py-2 px-2 text-center"><span class="px-2 py-0.5 rounded text-[11px] font-semibold" style="background:${q.bg};color:${q.color}">${escHtml(q.label)}</span></td>
            <td class="py-2 px-2 text-right font-mono font-semibold ${twColorClass(sp.avg_pct)}">${formatPct(sp.avg_pct, 2)}</td>
            <td class="py-2 px-2 text-right font-mono">${escHtml(sp.lu_cnt)} / ${escHtml(sp.broken_cnt)}</td>
            <td class="py-2 px-2 text-right font-mono">${formatNum(sp.turnover_share_pct, 1)}%</td>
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
    const sectors = (state.summary?.sectors || []).filter((s) => (state.showSmallSectors || !s.is_small) && s[mode]);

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
        // 4 quadrant soft tints
        ctx.fillStyle = "rgba(244, 63, 94, 0.08)";
        ctx.fillRect(cx, chartArea.top, chartArea.right - cx, cy - chartArea.top);
        ctx.fillStyle = "rgba(14, 165, 233, 0.08)";
        ctx.fillRect(chartArea.left, chartArea.top, cx - chartArea.left, cy - chartArea.top);
        ctx.fillStyle = "rgba(245, 158, 11, 0.08)";
        ctx.fillRect(cx, cy, chartArea.right - cx, chartArea.bottom - cy);
        ctx.fillStyle = "rgba(16, 185, 129, 0.08)";
        ctx.fillRect(chartArea.left, cy, cx - chartArea.left, chartArea.bottom - cy);

        // Crosshair at (100,100)
        ctx.strokeStyle = isDark() ? "rgba(226, 232, 240, 0.3)" : "rgba(15, 23, 42, 0.25)";
        ctx.setLineDash([4, 4]);
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(cx, chartArea.top);
        ctx.lineTo(cx, chartArea.bottom);
        ctx.moveTo(chartArea.left, cy);
        ctx.lineTo(chartArea.right, cy);
        ctx.stroke();
        ctx.setLineDash([]);

        // Corner labels
        ctx.font = "600 11px sans-serif";
        ctx.fillStyle = "#f43f5e";
        ctx.textAlign = "right";
        ctx.fillText("領先 Leading", chartArea.right - 8, chartArea.top + 16);
        ctx.fillStyle = "#0ea5e9";
        ctx.textAlign = "left";
        ctx.fillText("改善 Improving", chartArea.left + 8, chartArea.top + 16);
        ctx.fillStyle = "#f59e0b";
        ctx.textAlign = "right";
        ctx.fillText("轉弱 Weakening", chartArea.right - 8, chartArea.bottom - 8);
        ctx.fillStyle = "#10b981";
        ctx.textAlign = "left";
        ctx.fillText("落後 Lagging", chartArea.left + 8, chartArea.bottom - 8);
        ctx.restore();
      },
      afterDatasetsDraw(chart) {
        const { ctx, scales } = chart;
        if (!scales.x || !scales.y) return;
        ctx.save();
        // Draw 5-period dynamic trails + sector short labels
        for (const sp of sectors) {
          const rrg = sp[mode];
          if (!rrg) continue;
          const q = QUAD_META[rrg.quad] || QUAD_META.lagging;
          const tr = rrg.trail || [];
          if (tr.length >= 2) {
            ctx.strokeStyle = q.color;
            ctx.globalAlpha = 0.45;
            ctx.lineWidth = 1.6;
            ctx.beginPath();
            tr.forEach((pt, idx) => {
              const px = scales.x.getPixelForValue(pt[0]);
              const py = scales.y.getPixelForValue(pt[1]);
              if (idx === 0) ctx.moveTo(px, py);
              else ctx.lineTo(px, py);
            });
            ctx.stroke();
          }
          ctx.globalAlpha = 0.92;
          ctx.font = "500 10px 'Noto Sans TC', sans-serif";
          ctx.fillStyle = c.text;
          ctx.textAlign = "left";
          const hx = scales.x.getPixelForValue(rrg.x);
          const hy = scales.y.getPixelForValue(rrg.y);
          const shortName = sp.name.replace(/業$/, "");
          ctx.fillText(shortName, hx + 7, hy + 3);
        }
        ctx.restore();
      },
    };

    const points = sectors.map((sp) => {
      const rrg = sp[mode];
      return {
        x: rrg.x,
        y: rrg.y,
        r: Math.max(5, Math.min(18, Math.sqrt(Math.max(1, sp.turnover_share_pct)) * 3.1)),
        sectorId: sp.id,
        name: sp.name,
        avg_pct: sp.avg_pct,
        lu_cnt: sp.lu_cnt,
        quad: rrg.quad,
        vip_smart: sp.vip_smart_net_yi,
      };
    });

    let maxAbsDev = 6.8;
    for (const sp of sectors) {
      const rrg = sp[mode];
      if (!rrg) continue;
      maxAbsDev = Math.max(maxAbsDev, Math.abs(rrg.x - 100), Math.abs(rrg.y - 100));
      for (const pt of (rrg.trail || [])) {
        maxAbsDev = Math.max(maxAbsDev, Math.abs(pt[0] - 100), Math.abs(pt[1] - 100));
      }
    }
    const maxDev = Math.max(8, Math.min(13, Math.ceil(maxAbsDev + 1.2)));

    state.charts.rrg = new Chart(cv.getContext("2d"), {
      type: "bubble",
      data: {
        datasets: [{
          label: mode === "short5" ? "5日短線 RRG" : "20日波段 RRG",
          data: points,
          backgroundColor: points.map((p) => (QUAD_META[p.quad]?.color || "#94a3b8") + "aa"),
          borderColor: points.map((p) => QUAD_META[p.quad]?.color || "#94a3b8"),
          borderWidth: 1.5,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        onClick: (_evt, elements) => {
          if (elements && elements.length) {
            const idx = elements[0].index;
            const pt = points[idx];
            if (pt) openSectorDrawer(pt.sectorId);
          }
        },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: c.tooltipBg,
            borderColor: c.tooltipBorder,
            borderWidth: 1,
            titleColor: c.tooltipText,
            bodyColor: c.tooltipText,
            callbacks: {
              label: (ctx) => {
                const p = ctx.raw;
                return [
                  `${p.name} (${QUAD_META[p.quad]?.label || ""})`,
                  `RS-Ratio: ${p.x} / RS-Mom: ${p.y}`,
                  `均漲: ${formatPct(p.avg_pct, 2)} · 漲停: ${p.lu_cnt} · VIP: ${formatNum(p.vip_smart, 1, true)}億`,
                ];
              },
            },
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
    const idNum = Number(sectorId);
    const sp = (state.summary?.sectors || []).find((x) => x.id === idNum);
    const dlg = document.getElementById("sectorDrawer");
    if (!sp || !dlg) return;
    const title = document.getElementById("sectorDrawerTitle");
    const sub = document.getElementById("sectorDrawerSub");
    const body = document.getElementById("sectorDrawerBody");
    const q = QUAD_META[(sp[state.rrgMode] || {}).quad] || QUAD_META.lagging;
    if (title) title.textContent = sp.name;
    if (sub) sub.textContent = `${sp.stock_count} 檔普通股 · ${q.label}象限 · 成交比重 ${formatNum(sp.turnover_share_pct, 2)}%`;
    if (body) {
      const leaders = Array.isArray(sp.leaders) ? sp.leaders : [];
      const rowsHtml = leaders.length
        ? leaders.map((l) => {
            const url = safeHttpUrl(`${SCREENER_BASE}?code=${encodeURIComponent(l.code)}`);
            return `
              <tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                <td class="sticky-col py-2 px-2 whitespace-nowrap">
                  <a href="${escHtml(url)}" target="_blank" rel="noopener noreferrer" class="font-semibold hover:text-rose-500">
                    <span class="font-mono">${escHtml(l.code)}</span> ${escHtml(l.name)} ↗
                  </a>
                  ${l.is_lu ? `<span class="ml-1 text-[10px] px-1 rounded bg-rose-500/20 text-rose-500">${l.streak >= 2 ? `${escHtml(l.streak)}連板` : "漲停"}</span>` : ""}
                  ${l.is_disposal ? `<span class="ml-1 text-[10px] px-1 rounded bg-amber-500/20 text-amber-600 dark:text-amber-300">處置</span>` : ""}
                </td>
                <td class="py-2 px-2 text-right font-mono">${formatNum(l.close, 2)}</td>
                <td class="py-2 px-2 text-right font-mono font-semibold ${twColorClass(l.pct)}">${formatPct(l.pct, 2)}</td>
                <td class="py-2 px-2 text-right font-mono">${formatNum(l.turnover_yi, 2)}</td>
                <td class="py-2 px-2 text-right font-mono">${l.rs ?? "—"}</td>
              </tr>`;
          }).join("")
        : `<tr><td colspan="5" class="py-4 text-center text-slate-400">無領頭羊資料</td></tr>`;

      body.innerHTML = `
        <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs font-mono">
          <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800"><div class="text-slate-400 font-sans">均漲幅</div><div class="text-sm font-bold ${twColorClass(sp.avg_pct)}">${formatPct(sp.avg_pct, 2)}</div></div>
          <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800"><div class="text-slate-400 font-sans">三大法人</div><div class="text-sm font-bold ${twColorClass(sp.inst_net_yi)}">${formatNum(sp.inst_net_yi, 1, true)}億</div></div>
          <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800"><div class="text-slate-400 font-sans">波段+外資VIP</div><div class="text-sm font-bold ${twColorClass(sp.vip_smart_net_yi)}">${formatNum(sp.vip_smart_net_yi, 1, true)}億</div></div>
          <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800"><div class="text-slate-400 font-sans">隔日沖VIP</div><div class="text-sm font-bold ${twColorClass(sp.vip_dt_net_yi)}">${formatNum(sp.vip_dt_net_yi, 1, true)}億</div></div>
        </div>
        <div class="space-y-2">
          <h3 class="text-xs font-bold text-slate-600 dark:text-slate-300">領頭羊 Top ${leaders.length}（點選連結前往主站查詢個股）</h3>
          <div class="overflow-x-auto scroll-thin" role="region" tabindex="0" aria-label="產業領頭羊明細">
            <table class="table-sticky w-full text-xs text-left min-w-[420px]">
              <thead>
                <tr class="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                  <th class="sticky-col py-1.5 px-2">代號 / 名稱</th>
                  <th class="py-1.5 px-2 text-right">收盤</th>
                  <th class="py-1.5 px-2 text-right">漲跌幅</th>
                  <th class="py-1.5 px-2 text-right">成交額(億)</th>
                  <th class="py-1.5 px-2 text-right">RS</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100 dark:divide-slate-800/70">${rowsHtml}</tbody>
            </table>
          </div>
        </div>`;
    }
    if (typeof dlg.showModal === "function") {
      if (!dlg.open) dlg.showModal();
    } else {
      dlg.setAttribute("open", "");
    }
  }

  /* ---------------- 模組 5：盤前 60 秒美股對照 & 多年度籌碼水位 ---------------- */
  function renderUsMarket() {
    const us = state.usMacroLive || state.summary?.macro?.us_market;
    const badge = document.getElementById("usMacroUpdateBadge");
    if (badge) {
      badge.textContent = `美股來源：${state.usMacroSource}${us?.updated_at ? ` · ${String(us.updated_at).slice(5, 16).replace("T", " ")}` : ""}`;
    }
    const grid = document.getElementById("usMarketGrid");
    if (grid) {
      const syms = us?.symbols || [];
      if (!syms.length) {
        grid.innerHTML = `<div class="col-span-full text-xs text-slate-400 pulse-card rounded-xl p-3">暫無美股隔夜快照</div>`;
      } else {
        grid.innerHTML = syms.map((it) => `
          <div class="pulse-card rounded-xl p-2.5 space-y-0.5">
            <div class="text-[10px] text-slate-500 dark:text-slate-400 truncate">${escHtml(it.short || it.symbol)} · ${escHtml(it.name || "")}</div>
            <div class="text-sm font-bold font-mono tabular-nums">${formatNum(it.price, it.unit === "fx" ? 3 : 2)}</div>
            <div class="text-[11px] font-mono font-semibold ${twColorClass(it.changePct)}">${formatPct(it.changePct, 2)}</div>
          </div>`).join("");
      }
    }

    const og = state.summary?.macro?.open_gap_stats || {};
    const ogBox = document.getElementById("openGapStatsBox");
    if (ogBox) {
      const buckets = [
        { title: "開高 ≥ +1.0%", d: og.gap_up_10 || {} },
        { title: "大跳空開高 ≥ +1.5%", d: og.gap_up_15 || {} },
        { title: "開低 ≤ -1.0%", d: og.gap_dn_10 || {} },
      ];
      ogBox.innerHTML = `
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-bold">台股歷史跳空統計（防止被美股紅盤誘多追高）</h3>
          <span class="text-[11px] text-slate-400 font-mono">${escHtml(og.source || "")} · ${escHtml(og.span?.[0] || "")} → ${escHtml(og.span?.[1] || "")}</span>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
          ${buckets.map((b) => `
            <div class="rounded-xl p-3 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800 space-y-1">
              <div class="font-bold">${escHtml(b.title)} <span class="text-slate-400 font-mono">(${escHtml(b.d.n ?? 0)}次)</span></div>
              <div class="font-mono">收黑率 <strong class="tw-down">${formatPct(b.d.black_k_rate, 1, false)}</strong> · 殺逾1% <strong>${formatPct(b.d.fade_1pct_rate, 1, false)}</strong></div>
              <div class="font-mono text-slate-500 dark:text-slate-400">日內均報 <span class="${twColorClass(b.d.avg_intraday_ret)}">${formatPct(b.d.avg_intraday_ret, 2)}</span> · 全日均報 <span class="${twColorClass(b.d.avg_close_ret)}">${formatPct(b.d.avg_close_ret, 2)}</span></div>
            </div>`).join("")}
        </div>`;
    }
  }

  function renderMacroCoverage() {
    const cov = state.summary?.macro?.coverage || {};
    const pills = document.getElementById("macroCoveragePills");
    if (!pills) return;
    const fields = cov.fields || {};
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
        data: {
          labels: tail.map((r) => r.d.slice(5)),
          datasets: [
            { type: "bar", label: "三大法人估計(億)", data: tail.map((r) => r.inst_tot_yi), backgroundColor: tail.map((r) => (r.inst_tot_yi >= 0 ? c.up : c.down)), yAxisID: "y" },
            { type: "line", label: "融資單日增減(張)", data: tail.map((r) => r.margin_lots_chg), borderColor: c.amber, borderWidth: 1.5, pointRadius: 0, yAxisID: "y1" },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } },
            tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText },
          },
          scales: {
            x: { ticks: { color: c.muted, maxTicksLimit: 10, font: { size: 10 } }, grid: { display: false } },
            y: { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } },
            y1: { position: "right", ticks: { color: c.amber, font: { size: 10 } }, grid: { display: false } },
          },
        },
      });
    } else if (state.macroMode === "futures") {
      const ms = state.summary?.macro?.series || [];
      state.charts.macro = new Chart(cv.getContext("2d"), {
        type: "line",
        data: {
          labels: ms.map((r) => r.d.slice(5)),
          datasets: [
            { label: "外資台指期未平倉(口)", data: ms.map((r) => r.txForeignOiNet), borderColor: c.up, borderWidth: 2, pointRadius: 1.5, spanGaps: false },
            { label: "十大特法近月(口)", data: ms.map((r) => r.top10SpecNearNet), borderColor: c.sky, borderWidth: 2, pointRadius: 1.5, spanGaps: false },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } },
            tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText },
          },
          scales: {
            x: { ticks: { color: c.muted, maxTicksLimit: 10, font: { size: 10 } }, grid: { display: false } },
            y: { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } },
          },
        },
      });
    } else {
      const ms = state.summary?.macro?.series || [];
      state.charts.macro = new Chart(cv.getContext("2d"), {
        type: "line",
        data: {
          labels: ms.map((r) => r.d.slice(5)),
          datasets: [
            { label: "小台散戶多空比(%)", data: ms.map((r) => r.mtxRetailRatio), borderColor: c.amber, borderWidth: 2, pointRadius: 1.5, spanGaps: false, yAxisID: "y" },
            { label: "微台散戶多空比(%)", data: ms.map((r) => r.tmfRetailRatio), borderColor: c.sky, borderWidth: 2, pointRadius: 1.5, spanGaps: false, yAxisID: "y" },
            { label: "外資 Call 金額(億)", data: ms.map((r) => r.txoForeignCallValYi), borderColor: c.up, borderWidth: 1.5, pointRadius: 1.5, spanGaps: false, yAxisID: "y1" },
            { label: "外資 Put 金額(億)", data: ms.map((r) => r.txoForeignPutValYi), borderColor: c.down, borderWidth: 1.5, pointRadius: 1.5, spanGaps: false, yAxisID: "y1" },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } },
            tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText },
          },
          scales: {
            x: { ticks: { color: c.muted, maxTicksLimit: 10, font: { size: 10 } }, grid: { display: false } },
            y: { ticks: { color: c.muted, font: { size: 10 }, callback: (v) => `${v}%` }, grid: { color: c.grid } },
            y1: { position: "right", ticks: { color: c.up, font: { size: 10 } }, grid: { display: false } },
          },
        },
      });
    }
  }

  /* ---------------- 模組 6：2026–2027 重大事件避雷日曆 ---------------- */
  function computeCountdownEvents(events, refDateIso) {
    const refMs = Date.parse(`${refDateIso}T00:00:00Z`);
    if (!Number.isFinite(refMs) || !Array.isArray(events)) return [];
    return events.map((ev) => {
      const evMs = Date.parse(`${ev.date}T00:00:00Z`);
      const calDays = Number.isFinite(evMs) ? Math.round((evMs - refMs) / 86400000) : null;
      return { ...ev, calDays };
    });
  }

  function renderEventsSection() {
    const allEv = state.summary?.events_calendar || [];
    const todayTw = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10);
    const refDate = state.summary?.trade_date && state.summary.trade_date > todayTw ? state.summary.trade_date : todayTw;
    const withDays = computeCountdownEvents(allEv, refDate);
    const upcoming = withDays.filter((e) => e.calDays !== null && e.calDays >= 0 && e.calDays <= 14);

    const upGrid = document.getElementById("upcomingEventsGrid");
    if (upGrid) {
      if (!upcoming.length) {
        upGrid.innerHTML = `<div class="col-span-full pulse-card rounded-xl p-3 text-xs text-slate-500">未來 14 天內無重大公告或結算事件。</div>`;
      } else {
        upGrid.innerHTML = upcoming.slice(0, 8).map((ev) => {
          const badgeCls = ev.severity === "high" ? "tw-up-bg" : ev.severity === "medium" ? "tw-amber-bg" : "bg-slate-200/80 dark:bg-slate-800 text-slate-600 dark:text-slate-300";
          const dayTxt = ev.calDays === 0 ? "今天" : `${ev.calDays} 天後`;
          return `
            <div class="pulse-card rounded-xl p-3 space-y-1">
              <div class="flex items-center justify-between gap-2 text-[11px]">
                <span class="font-mono text-slate-500 dark:text-slate-400">${escHtml(ev.date)}</span>
                <span class="px-1.5 py-0.5 rounded font-semibold ${badgeCls}">${escHtml(dayTxt)}</span>
              </div>
              <div class="text-xs font-bold">${escHtml(ev.title)}</div>
              <div class="text-[11px] text-slate-500 dark:text-slate-400">${escHtml(ev.note)}</div>
            </div>`;
        }).join("");
      }
    }

    const tb = document.getElementById("eventsTableBody");
    if (tb) {
      const filtered = withDays.filter((e) => state.eventFilter === "all" || e.type === state.eventFilter);
      tb.innerHTML = filtered.map((ev) => {
        const dayTxt = ev.calDays === null ? "—" : ev.calDays === 0 ? "今天" : ev.calDays > 0 ? `${ev.calDays} 天後` : `已過 ${Math.abs(ev.calDays)} 天`;
        const rowCls = ev.calDays !== null && ev.calDays < 0 ? "opacity-55" : "";
        return `
          <tr class="${rowCls} hover:bg-slate-50 dark:hover:bg-slate-800/50">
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
    renderSentimentCharts();
    renderBreadthCharts();
    renderVipChart();
    renderRrgChart();
    renderChipMacroChart();
  }

  function renderAll() {
    renderPlaybook();
    renderSentimentSection();
    renderBreadthSection();
    renderVipSection();
    renderRrgSection();
    renderUsMarket();
    renderMacroCoverage();
    renderEventsSection();
    renderAllCharts();
    if (typeof lucide !== "undefined" && lucide.createIcons) lucide.createIcons();
  }

  function bindControls() {
    document.getElementById("themeToggleBtn")?.addEventListener("click", () => {
      applyTheme(isDark() ? "light" : "dark");
    });

    // Sentiment range
    setPillActive(".range-btn", "data-range", state.sentimentRange);
    document.querySelectorAll(".range-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const val = btn.getAttribute("data-range");
        state.sentimentRange = val;
        setPillActive(".range-btn", "data-range", val);
        if (val === "long") await ensureLongSeries();
        renderSentimentCharts();
      });
    });

    // Breadth modes
    setPillActive(".bmode-btn", "data-bmode", state.breadthMode);
    document.querySelectorAll(".bmode-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.breadthMode = btn.getAttribute("data-bmode");
        setPillActive(".bmode-btn", "data-bmode", state.breadthMode);
        renderBreadthCharts();
      });
    });

    // VIP modes
    setPillActive(".vmode-btn", "data-vmode", state.vipMode);
    document.querySelectorAll(".vmode-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.vipMode = btn.getAttribute("data-vmode");
        setPillActive(".vmode-btn", "data-vmode", state.vipMode);
        renderVipChart();
      });
    });

    // RRG horizon
    setPillActive(".rmode-btn", "data-rmode", state.rrgMode);
    document.querySelectorAll(".rmode-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.rrgMode = btn.getAttribute("data-rmode");
        setPillActive(".rmode-btn", "data-rmode", state.rrgMode);
        renderRrgSection();
        renderRrgChart();
      });
    });

    document.getElementById("showSmallSectorsChk")?.addEventListener("change", (e) => {
      state.showSmallSectors = Boolean(e.target.checked);
      renderRrgSection();
      renderRrgChart();
    });

    document.getElementById("sectorSortSelect")?.addEventListener("change", (e) => {
      state.sectorSort = e.target.value;
      renderRrgSection();
    });

    // Macro modes
    setPillActive(".mmode-btn", "data-mmode", state.macroMode);
    document.querySelectorAll(".mmode-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.macroMode = btn.getAttribute("data-mmode");
        setPillActive(".mmode-btn", "data-mmode", state.macroMode);
        renderChipMacroChart();
      });
    });

    document.getElementById("eventTypeFilter")?.addEventListener("change", (e) => {
      state.eventFilter = e.target.value;
      renderEventsSection();
    });

    // Delegate click to open sector drawer
    document.addEventListener("click", (e) => {
      const target = e.target?.closest?.("[data-sector-id]");
      if (!target) return;
      const sid = target.getAttribute("data-sector-id");
      if (sid !== null && sid !== "") openSectorDrawer(sid);
    });

    // Safari fallback for <dialog closedby="any">
    const dlg = document.getElementById("sectorDrawer");
    if (dlg && typeof HTMLDialogElement !== "undefined" && !("closedBy" in HTMLDialogElement.prototype)) {
      const outside = (ev) => {
        const r = dlg.getBoundingClientRect();
        return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom;
      };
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

    // 背景非同步讀取主站最新美股隔夜快照（5 秒逾時，失敗靜默降級回本地快取）
    const liveUs = await fetchLiveUsMacro();
    if (liveUs) {
      state.usMacroLive = liveUs;
      state.usMacroSource = "主站即時快照";
      renderUsMarket();
    }
  }

  if (typeof document !== "undefined" && document.addEventListener) {
    document.addEventListener("DOMContentLoaded", init);
  }

  // Export pure helpers for zero-dependency Node tests
  globalThis.__TW_PULSE_TEST_API__ = {
    escHtml,
    safeHttpUrl,
    safeGetStorage,
    safeSetPulseStorage,
    classifyQuadrant,
    computeCountdownEvents,
    buildPersonalEcoSummary,
    formatNum,
    formatPct,
    twColorClass,
    getStageMeta,
    loadPulseData,
    decodeLongRows,
    fetchLiveUsMacro,
    _getState: () => state,
  };
})();
