/* 台股動能水溫與資金輪動戰情室 — 前端主程式 (v2.3.2) */
(function () {
  "use strict";

  const APP_VERSION = "2.3.2";
  const LOW_SAMPLE_THRESHOLD = 15;
  const MAINT_REGIME_CHANGE_DATE = "2026-11-24";
  const SCREENER_BASE = "https://traderdreamk.github.io/tw-stock-screener/";
  const FUND_BASE = "https://traderdreamk.github.io/tw-fundamental-lab/";
  const SCREENER_MACRO_URL = "https://traderdreamk.github.io/tw-stock-screener/data/macro.json";

  const TEMP_STATE_3_LABELS = {
    low: "低檔（冰點／啟動）",
    mid: "中段（主升）",
    high: "高檔（高潮／退潮）",
  };

  const US_SCEN_2D_LABELS = {
    us_surge: "美股大漲",
    us_flat: "美股震盪",
    us_drop: "美股重挫",
    tsm_bleed: "拉積盤（TSM強於大盤）",
  };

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

  // 多頭籌碼共振改用天藍，避免與台股下跌綠色混用
  const CHIP_TAG_CLS = {
    resonance: "tw-sky-bg",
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
    sentimentFullScale: false,
    boardTab: "streak",       // streak | first | broken
    filterLiquidStreak: true,
    calibTab: "calib",        // calib | twins
    replayDate: "",           // "" = latest
    breadthMode: "ma20",
    breadthFullScale: false,
    vipMode: "net",           // net | overnight | heavy
    rrgScope: "official",     // official | subthemes | custom
    rrgMode: "short5",
    rrgFilter: "top12",       // top12 | leading | improving | all
    showSmallSectors: false,
    sectorSort: "avg_pct",
    macroMode: "inst",        // inst | maint | futures | retail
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

  function popcountInt(n) {
    let x = Number(n) | 0;
    let cnt = 0;
    while (x > 0) { cnt += x & 1; x >>= 1; }
    return cnt;
  }

  /* ---------------- 第 4 站基本面微標籤 & 跳轉連結 ---------------- */
  function fundamentalBadgeHtml(code, fv, frm, fry) {
    const safeCode = String(code || "").trim();
    const badges = [];
    const v = Number(fv);
    const rm = Number(frm) || 0;
    const yoyTxt = (fry !== null && fry !== undefined && Number.isFinite(Number(fry))) ? ` (營收${formatPct(fry, 0)})` : "";
    if (v === 1) badges.push(`<span title="基本面：真業績${escHtml(yoyTxt)}" class="ml-1 text-[10px] px-1 py-0.5 rounded font-semibold tw-up-bg">🔥真業績</span>`);
    else if (v === 2) badges.push(`<span title="基本面：轉機${escHtml(yoyTxt)}" class="ml-1 text-[10px] px-1 py-0.5 rounded font-semibold tw-sky-bg">🌱轉機</span>`);
    else if (v === 5) badges.push(`<span title="基本面：空氣局${escHtml(yoyTxt)}" class="ml-1 text-[10px] px-1 py-0.5 rounded font-semibold tw-amber-bg">💨空氣局</span>`);
    const isRedMine = (popcountInt(rm) >= 3) || (((rm & 4) !== 0) && ((rm & 1) !== 0)) || ((rm & 8) !== 0);
    if (isRedMine) {
      badges.push(`<span title="高危排雷紅燈 (mask=${escHtml(rm)})" class="ml-1 text-[10px] px-1 py-0.5 rounded font-bold bg-rose-600/20 text-rose-600 dark:text-rose-300 border border-rose-500/35">🔴雷</span>`);
    }
    const fUrl = safeCode ? safeHttpUrl(`${FUND_BASE}?code=${encodeURIComponent(safeCode)}`) : "#";
    const linkHtml = safeCode
      ? `<a href="${escHtml(fUrl)}" target="_blank" rel="noopener noreferrer" title="前往白話基本面健檢 ${escHtml(safeCode)}" class="ml-1 inline-block text-[11px] opacity-80 hover:opacity-100">📊</a>`
      : "";
    return `${badges.join("")}${linkHtml}`;
  }

  /* ---------------- v2.1 官方注意股／處置股微標籤 ＆ 低樣本降級標籤 ---------------- */
  function noticeDisposalBadgeHtml(nt, dp, dpEnd) {
    const out = [];
    const endTxt = dpEnd ? `（至 ${escHtml(dpEnd)}）` : "";
    if (dp === "release") {
      out.push(`<span title="處置最後日，明日出關恢復正常交易${endTxt}" class="ml-1 text-[10px] px-1 py-0.5 rounded font-semibold tw-sky-bg">[明日出關]</span>`);
    } else if (dp === "active") {
      out.push(`<span title="交易所處置中（分盤交易）${endTxt}" class="ml-1 text-[10px] px-1 py-0.5 rounded font-semibold tw-up-bg border border-rose-500/30">[處置中]</span>`);
    } else if (dp === "enter") {
      out.push(`<span title="明日進入處置分盤交易${endTxt}" class="ml-1 text-[10px] px-1 py-0.5 rounded font-semibold tw-amber-bg border border-amber-500/35">[明日處置]</span>`);
    }
    if (nt) {
      out.push(`<span title="交易所公告注意交易資訊股" class="ml-1 text-[10px] px-1 py-0.5 rounded font-semibold tw-amber-bg">[注意]</span>`);
    }
    return out.join("");
  }

  function lowSampleBadgeHtml(n, threshold = LOW_SAMPLE_THRESHOLD) {
    if (n === null || n === undefined || !Number.isFinite(Number(n))) return "";
    if (Number(n) >= threshold) return "";
    return `<span title="樣本數 n=${escHtml(n)} < ${escHtml(threshold)}，統計代表性不足僅供參考" class="ml-1 text-[10px] px-1 py-0.5 rounded bg-slate-200/80 dark:bg-slate-800 text-slate-500 dark:text-slate-400 font-sans">低樣本參考</span>`;
  }

  function mapTempState3(stageKey) {
    if (stageKey === "ice" || stageKey === "startup") return "low";
    if (stageKey === "main_rally") return "mid";
    if (stageKey === "climax" || stageKey === "ebb") return "high";
    return "mid";
  }

  function classifyUsScenario2d(soxPct, tsmPct, ixicPct) {
    const sox = (soxPct !== null && soxPct !== undefined && Number.isFinite(Number(soxPct))) ? Number(soxPct) : null;
    const tsm = (tsmPct !== null && tsmPct !== undefined && Number.isFinite(Number(tsmPct))) ? Number(tsmPct) : null;
    const ixic = (ixicPct !== null && ixicPct !== undefined && Number.isFinite(Number(ixicPct))) ? Number(ixicPct) : null;
    if (tsm !== null && ixic !== null && tsm >= 2.0 && (tsm - ixic) >= 1.0) return "tsm_bleed";
    if ((sox !== null && sox >= 1.5) || (tsm !== null && tsm >= 2.0)) return "us_surge";
    if ((sox !== null && sox <= -1.5) || (tsm !== null && tsm <= -2.0)) return "us_drop";
    return "us_flat";
  }

  function evaluatePremarketBleedWarning(temp3, soxPct, tsmPct, ixicPct) {
    const sox = (soxPct !== null && soxPct !== undefined && Number.isFinite(Number(soxPct))) ? Number(soxPct) : null;
    const tsm = (tsmPct !== null && tsmPct !== undefined && Number.isFinite(Number(tsmPct))) ? Number(tsmPct) : null;
    const ixic = (ixicPct !== null && ixicPct !== undefined && Number.isFinite(Number(ixicPct))) ? Number(ixicPct) : null;
    const usBigUp = (sox !== null && sox >= 1.5) || (tsm !== null && tsm >= 2.0);
    const tsmSpread = (tsm !== null && ixic !== null) ? +(tsm - ixic).toFixed(2) : null;
    const tsmOutperform = (tsm !== null && tsm >= 2.0) && (tsmSpread !== null && tsmSpread >= 1.0);
    if (temp3 === "high" && (usBigUp || tsmOutperform)) {
      const level = tsmOutperform ? "danger" : "warning";
      const spreadTxt = tsmSpread !== null ? `（TSM ${formatPct(tsm, 2)} 強於那指 ${formatPct(tsmSpread, 2)}）` : "";
      return {
        active: true,
        level,
        tsmOutperform,
        tsmVsIxicPct: tsmSpread,
        title: "🚨 慎防拉積盤抽血／昨日漲停開高減碼",
        detail: `台股水溫處於高檔（高潮／退潮）且美股強攻${spreadTxt}：權值股吸金易抽離中小型動能，昨日漲停與高標開高優先分批減碼、切忌開盤追價。`,
      };
    }
    return { active: false, level: "none", tsmOutperform, tsmVsIxicPct: tsmSpread, title: "", detail: "" };
  }

  function evaluateDataFreshness(tradeDateIso, generatedAtIso = "", source = "live", nowDate = new Date(), holidayDates = null) {
    const td = String(tradeDateIso || "").trim();
    if (source !== "live") {
      return {
        status: "demo", stale: false, tradeDate: td, expectedDate: td, lagDays: 0,
        shortText: `示範基準 ${td ? td.slice(5) : "—"}`,
        detail: "目前顯示離線示範資料包，非即時盤後資料。",
        dotCls: "bg-slate-400",
        pillCls: "bg-slate-200/80 dark:bg-slate-800 text-slate-600 dark:text-slate-300",
      };
    }
    const holSet = new Set(Array.isArray(holidayDates) ? holidayDates : []);
    const twNow = new Date(nowDate.getTime() + 8 * 3600000);
    const todayIso = twNow.toISOString().slice(0, 10);
    const mins = twNow.getUTCHours() * 60 + twNow.getUTCMinutes();
    const toIso = (ms) => new Date(ms).toISOString().slice(0, 10);
    const isTradingDay = (ms) => {
      const d = new Date(ms);
      const wd = d.getUTCDay();
      return wd >= 1 && wd <= 5 && !holSet.has(toIso(ms));
    };
    const prevTradingDayIso = (startIso) => {
      let ms = Date.parse(`${startIso}T00:00:00Z`) - 86400000;
      for (let i = 0; i < 20; i++) {
        if (isTradingDay(ms)) return toIso(ms);
        ms -= 86400000;
      }
      return toIso(ms);
    };
    const todayMs = Date.parse(`${todayIso}T00:00:00Z`);
    const todayIsTrading = isTradingDay(todayMs);
    let expectedDate = prevTradingDayIso(todayIso);
    let inPublishWindow = false;
    if (todayIsTrading) {
      if (mins >= 22 * 60 + 50) {
        expectedDate = todayIso;
      } else if (mins >= 22 * 60 + 15) {
        inPublishWindow = true;
      }
    }
    const genTxt = generatedAtIso ? ` · 產製 ${String(generatedAtIso).slice(5, 16).replace("T", " ")}` : "";
    const shortTd = td ? td.slice(5) : "—";

    if (!td || td < expectedDate) {
      let lag = 0;
      if (td) {
        let ms = Date.parse(`${td}T00:00:00Z`) + 86400000;
        const expMs = Date.parse(`${expectedDate}T00:00:00Z`);
        while (ms <= expMs && lag < 30) {
          if (isTradingDay(ms)) lag += 1;
          ms += 86400000;
        }
      }
      return {
        status: "stale", stale: true, tradeDate: td, expectedDate, lagDays: Math.max(1, lag),
        shortText: `基準 ${shortTd} · ⚠️過期(${Math.max(1, lag)}日)`,
        detail: `警告：目前基準交易日 ${td || "未知"} 落後預期最新交易日 ${expectedDate}（落後 ${Math.max(1, lag)} 個交易日）${genTxt}，盤前操作請先確認排程狀態。`,
        dotCls: "bg-rose-500 animate-pulse",
        pillCls: "tw-up-bg border border-rose-500/40",
      };
    }
    if (inPublishWindow && td < todayIso) {
      return {
        status: "pending", stale: false, tradeDate: td, expectedDate, lagDays: 0,
        shortText: `基準 ${shortTd} · 待22:25更新`,
        detail: `目前為 22:15–22:50 盤後排程更新時段，基準日為前交易日 ${td}${genTxt}。`,
        dotCls: "bg-amber-500",
        pillCls: "tw-amber-bg border border-amber-500/35",
      };
    }
    return {
      status: "fresh", stale: false, tradeDate: td, expectedDate, lagDays: 0,
      shortText: `基準 ${shortTd} · 最新`,
      detail: `資料鮮度正常：基準交易日 ${td}（符合最新已發布交易日 ${expectedDate}）${genTxt}。`,
      dotCls: "bg-sky-500",
      pillCls: "tw-sky-bg border border-sky-500/30",
    };
  }

  /* ---------------- URL 深連結白名單解析 ---------------- */
  function parseUrlDeepLink(searchStr) {
    const out = { sector: "", date: "", premarket: false };
    try {
      const qs = String(searchStr ?? "");
      if (!qs) return out;
      const cleanQs = qs.startsWith("?") ? qs.slice(1) : qs;
      let getParam;
      if (typeof URLSearchParams !== "undefined") {
        const params = new URLSearchParams(cleanQs);
        getParam = (k) => params.get(k);
      } else {
        const map = new Map();
        for (const pair of cleanQs.split("&")) {
          if (!pair) continue;
          const idx = pair.indexOf("=");
          const k = decodeURIComponent((idx >= 0 ? pair.slice(0, idx) : pair).replace(/\+/g, " "));
          const v = idx >= 0 ? decodeURIComponent(pair.slice(idx + 1).replace(/\+/g, " ")) : "";
          if (!map.has(k)) map.set(k, v);
        }
        getParam = (k) => (map.has(k) ? map.get(k) : null);
      }
      const rawSec = (getParam("sector") || "").replace(/[\u0000-\u001f\u007f<>]/g, "").trim().slice(0, 40);
      if (rawSec) out.sector = rawSec;
      const rawDate = (getParam("date") || "").trim();
      if (/^\d{4}-\d{2}-\d{2}$/.test(rawDate)) out.date = rawDate;
      const rawPre = (getParam("premarket") || "").trim().toLowerCase();
      if (rawPre === "1" || rawPre === "true") out.premarket = true;
    } catch (_e) {}
    return out;
  }

  /* ---------------- Chart.js 極端值軟截斷純函式 ---------------- */
  function softClipSeries(values, capPos = 150, capNeg = -150) {
    const clipped = [];
    const marks = [];
    const arr = Array.isArray(values) ? values : [];
    for (let i = 0; i < arr.length; i++) {
      const raw = arr[i];
      if (raw === null || raw === undefined || !Number.isFinite(Number(raw))) {
        clipped.push(raw);
        continue;
      }
      const v = Number(raw);
      if (v > capPos) {
        clipped.push(capPos);
        marks.push({ index: i, raw: v, dir: "pos" });
      } else if (v < capNeg) {
        clipped.push(capNeg);
        marks.push({ index: i, raw: v, dir: "neg" });
      } else {
        clipped.push(v);
      }
    }
    return { clipped, marks, hasClipped: marks.length > 0 };
  }

  /* ---------------- 盤前快覽 / 覆盤時光機 / RRG 2D 防疊字 / 事件補齊 ---------------- */
  function isTaiwanPremarketWindow(nowDate = new Date()) {
    const tw = new Date(nowDate.getTime() + 8 * 3600000);
    const wd = tw.getUTCDay();
    const mins = tw.getUTCHours() * 60 + tw.getUTCMinutes();
    return wd >= 1 && wd <= 5 && mins >= 7 * 60 && mins <= 9 * 60 + 5;
  }

  function resolveEventRefDate(tradeDate, todayIso) {
    const todayTw = todayIso || new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10);
    return (tradeDate && tradeDate > todayTw) ? tradeDate : todayTw;
  }

  function buildPremarketBrief(usMarket, openGapStats, usCondMatrix = null, playbook = null) {
    const syms = usMarket?.symbols || [];
    const pick = (k) => syms.find((s) => s.short === k);
    const pickIxic = () => syms.find((s) => s.short === "IXIC" || s.short === "NASDAQ" || String(s.symbol || "").toUpperCase() === "^IXIC");
    const key5 = ["SOX", "TSM", "NVDA", "VIX", "USDTWD"].map(pick).filter(Boolean);
    const soxObj = pick("SOX");
    const tsmObj = pick("TSM");
    const ixicObj = pickIxic();
    const avgTech = [soxObj, tsmObj].filter(Boolean).map((x) => Number(x.changePct || 0));
    const techMove = avgTech.length ? avgTech.reduce((a, b) => a + b, 0) / avgTech.length : 0;

    const hint = usCondMatrix?.overnight_hint || null;
    const temp3 = playbook?.stage ? mapTempState3(playbook.stage) : (hint?.temp_state_3 || "mid");
    const useAccum = Boolean(hint && Number(hint.us_bars_accumulated) >= 2 && hint.sox_pct !== null && hint.sox_pct !== undefined);
    const soxVal = useAccum ? Number(hint.sox_pct) : (soxObj?.changePct ?? hint?.sox_pct ?? null);
    const tsmVal = useAccum ? Number(hint.tsm_pct) : (tsmObj?.changePct ?? hint?.tsm_pct ?? null);
    const ixicVal = useAccum ? Number(hint.ixic_pct) : (ixicObj?.changePct ?? hint?.ixic_pct ?? null);

    const usScenario2d = classifyUsScenario2d(soxVal, tsmVal, ixicVal);
    const cells2d = usCondMatrix?.temp_x_us_matrix?.cells || [];
    const matched2d = cells2d.find((c) => c.temp_state === temp3 && c.us_scenario === usScenario2d)
      || hint?.matched_2d_cell
      || null;
    const bleedWarning = evaluatePremarketBleedWarning(temp3, soxVal, tsmVal, ixicVal);
    const lowSample = Boolean((matched2d && (matched2d.low_sample || Number(matched2d.n) < LOW_SAMPLE_THRESHOLD)) || hint?.low_sample);

    if (hint && hint.summary) {
      return {
        key5,
        caution: hint.summary,
        techMove: +techMove.toFixed(2),
        hintKey: hint.bucket_key,
        severity: bleedWarning.active ? bleedWarning.level : (hint.severity || "neutral"),
        temp3,
        usScenario2d,
        matched2d,
        bleedWarning,
        lowSample,
        usBarsAccumulated: Number(hint.us_bars_accumulated || 1),
      };
    }

    const g15 = openGapStats?.gap_up_15;
    const gd = openGapStats?.gap_dn_10;
    let caution = "美股隔夜波動溫和，回歸台股自身主線與籌碼強弱。";
    if (techMove >= 1.5 && g15?.red_k_rate != null) {
      caution = `費半/TSM 偏強（均 ${formatPct(techMove, 2)}），歷史跳空開高 ≥1.5% 全日收紅率 ${formatNum(100 - (g15.black_k_rate || 0), 1)}%（收黑率 ${formatNum(g15.black_k_rate, 1)}%），留意開高後籌碼換手。`;
    } else if (techMove <= -1.2 && gd?.black_k_rate != null) {
      caution = `費半/TSM 偏弱（均 ${formatPct(techMove, 2)}），歷史開低 ≤-1.0% 收黑率 ${formatNum(gd.black_k_rate, 1)}%，早盤宜控管接刀部位。`;
    }
    return {
      key5, caution, techMove: +techMove.toFixed(2), hintKey: null,
      severity: bleedWarning.active ? bleedWarning.level : "neutral",
      temp3, usScenario2d, matched2d, bleedWarning, lowSample, usBarsAccumulated: 1,
    };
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

  function resolveRrgLabelPositions(items, minGapPx = 13, chartArea = null) {
    const arr = (Array.isArray(items) ? items : []).map((it) => {
      const txt = String(it.text || "");
      const w = Number(it.w) || Math.max(24, txt.length * 10);
      let labelX = Number(it.x || 0);
      let textAlign = "left";
      if (chartArea && Number.isFinite(chartArea.left) && Number.isFinite(chartArea.right)) {
        const width = chartArea.right - chartArea.left;
        const flipThreshold = chartArea.left + width * 0.72;
        const basePx = Number.isFinite(it.px) ? it.px : (labelX - 8);
        if (basePx > flipThreshold) {
          textAlign = "right";
          labelX = Math.max(chartArea.left + w + 4, basePx - 9);
        } else {
          labelX = Math.min(chartArea.right - w - 4, basePx + 9);
        }
      }
      const xStart = textAlign === "right" ? labelX - w : labelX;
      const xEnd = xStart + w;
      return { ...it, w, labelX, textAlign, xStart, xEnd, labelY: Number(it.y || 0) };
    });

    arr.sort((a, b) => a.labelY - b.labelY);
    for (let i = 1; i < arr.length; i++) {
      const cur = arr[i];
      if (!chartArea) {
        // 向下相容純 1D 呼叫
        if (cur.labelY - arr[i - 1].labelY < minGapPx) {
          cur.labelY = arr[i - 1].labelY + minGapPx;
        }
        continue;
      }
      // 真 2D 碰撞偵測（僅在 X+Y 邊界盒同時重疊時錯開）
      for (let pass = 0; pass < 3; pass++) {
        let moved = false;
        for (let j = 0; j < i; j++) {
          const prev = arr[j];
          const xOverlap = !(cur.xEnd + 3 < prev.xStart || prev.xEnd + 3 < cur.xStart);
          const yOverlap = Math.abs(cur.labelY - prev.labelY) < minGapPx;
          if (xOverlap && yOverlap) {
            cur.labelY = prev.labelY + minGapPx;
            moved = true;
          }
        }
        if (!moved) break;
      }
      if (Number.isFinite(chartArea.top) && Number.isFinite(chartArea.bottom)) {
        cur.labelY = Math.max(chartArea.top + 14, Math.min(chartArea.bottom - 12, cur.labelY));
      }
    }
    return arr;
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
      ? "tw-sky-bg"
      : vipTag === "foreign_buy"
        ? "tw-up-bg"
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
      text: dark ? "#F3F4F6" : "#141518",
      muted: dark ? "#9499A6" : "#6F6D66",
      grid: dark ? "rgba(148, 153, 166, 0.14)" : "rgba(20, 21, 24, 0.07)",
      up: dark ? "#F87171" : "#B91C1C",
      down: dark ? "#4ADE80" : "#15803D",
      amber: dark ? "#FBBF24" : "#B45309",
      sky: dark ? "#38BDF8" : "#0284C7",
      tooltipBg: dark ? "rgba(17, 19, 24, 0.96)" : "rgba(255, 255, 255, 0.98)",
      tooltipBorder: dark ? "#23262F" : "#E6E4DD",
      tooltipText: dark ? "#F3F4F6" : "#141518",
    };
  }

  function destroyChart(key) {
    if (state.charts[key]) { state.charts[key].destroy(); state.charts[key] = null; }
  }

  function setPillActive(selector, attrName, activeVal) {
    const activeCls = ["bg-[#141518]", "text-white", "dark:bg-[#F3F2EE]", "dark:text-[#090A0D]"];
    const idleCls = ["text-[#6F6D66]", "dark:text-[#9499A6]", "hover:bg-[#E6E4DD]/60", "dark:hover:bg-[#23262F]/80"];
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
    const tcMeta = document.querySelector?.('meta[name="theme-color"]');
    if (tcMeta?.setAttribute) tcMeta.setAttribute("content", m === "light" ? "#F6F5F1" : "#090A0D");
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

  /* ---------------- ☀️ 盤前 60 秒快覽 ＆ 頂部鮮度燈 ---------------- */
  function setPremarketOpen(open) {
    state.premarketOpen = Boolean(open);
    const el = document.getElementById("premarketBanner");
    const btn = document.getElementById("premarketToggleBtn");
    if (el) el.classList.toggle("hidden", !state.premarketOpen);
    if (btn) btn.setAttribute("aria-expanded", state.premarketOpen ? "true" : "false");
  }

  function renderFreshnessBar() {
    const s = state.summary;
    const holidays = (s?.events_calendar || []).filter((e) => e.type === "holiday").map((e) => e.date);
    const fresh = evaluateDataFreshness(s?.trade_date, s?.generated_at, state.summarySource, new Date(), holidays);
    const badge = document.getElementById("freshnessBadge");
    const dot = document.getElementById("freshnessDot");
    const txt = document.getElementById("freshnessText");
    if (badge) {
      badge.className = `inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] sm:text-[11px] font-mono font-semibold whitespace-nowrap shrink-0 ${fresh.pillCls}`;
      badge.setAttribute("title", fresh.detail);
    }
    if (dot) dot.className = `w-1.5 h-1.5 rounded-full shrink-0 ${fresh.dotCls}`;
    if (txt) txt.textContent = fresh.shortText;

    const statusBadge = document.getElementById("dataStatusBadge");
    if (statusBadge) {
      statusBadge.textContent = state.summarySource === "live"
        ? `資料日 ${s?.trade_date || "—"} · ${s?.history_days || 0}日`
        : "離線示範資料";
    }
    return fresh;
  }

  function renderPremarketBanner() {
    const s = state.summary;
    const us = state.usMacroLive || s?.macro?.us_market;
    const brief = buildPremarketBrief(us, s?.macro?.open_gap_stats, s?.macro?.us_cond_matrix, s?.playbook);
    const fresh = renderFreshnessBar();

    const advEl = document.getElementById("premarketAdviceText");
    if (advEl) advEl.textContent = brief.caution;

    const freshAlert = document.getElementById("premarketFreshnessAlert");
    if (freshAlert) {
      if (fresh.stale) {
        freshAlert.classList.remove("hidden");
        freshAlert.textContent = `⚠️ 鮮度防呆警報：${fresh.detail}`;
      } else {
        freshAlert.classList.add("hidden");
      }
    }

    const bleedEl = document.getElementById("premarketBleedAlert");
    if (bleedEl) {
      if (brief.bleedWarning?.active) {
        const isDanger = brief.bleedWarning.level === "danger";
        bleedEl.className = `rounded-xl px-3 py-2 text-xs font-semibold border ${isDanger ? "bg-rose-500/15 border-rose-500/45 text-rose-700 dark:text-rose-200" : "bg-amber-500/15 border-amber-500/45 text-amber-800 dark:text-amber-200"}`;
        bleedEl.innerHTML = `<strong>${escHtml(brief.bleedWarning.title)}：</strong>${escHtml(brief.bleedWarning.detail)}`;
      } else {
        bleedEl.className = "hidden rounded-xl px-3 py-2 text-xs font-semibold border";
      }
    }

    const content = document.getElementById("premarketContent");
    if (!content) return;
    const accTag = brief.usBarsAccumulated >= 2
      ? `<span class="ml-1 text-[10px] px-1 py-0.5 rounded tw-sky-bg">休市累計${escHtml(brief.usBarsAccumulated)}日</span>`
      : "";
    const usHtml = brief.key5.length
      ? brief.key5.map((x) => `<span class="px-2 py-1 rounded-lg bg-white/80 dark:bg-slate-900/80 border border-slate-200/70 dark:border-slate-700/80 font-mono">${escHtml(x.short)} <strong class="${twColorClass(x.changePct)}">${formatPct(x.changePct, 2)}</strong></span>`).join("")
      : `<span class="text-slate-500">暫無美股隔夜快照</span>`;

    const c2d = brief.matched2d;
    const low2d = Boolean(c2d && (c2d.low_sample || Number(c2d.n) < LOW_SAMPLE_THRESHOLD));
    const card2dHtml = c2d
      ? `<div class="space-y-1 font-mono ${low2d ? "text-slate-400 dark:text-slate-500" : ""}">
          <div class="font-sans font-semibold text-[11px] flex flex-wrap items-center gap-1">
            <span>${escHtml(c2d.temp_label || TEMP_STATE_3_LABELS[brief.temp3] || "")} × ${escHtml(c2d.us_label || US_SCEN_2D_LABELS[brief.usScenario2d] || "")}</span>
            <span class="font-mono text-[10px] text-slate-400">(n=${escHtml(c2d.n)})</span>${lowSampleBadgeHtml(c2d.n)}
          </div>
          <div class="text-[11px]">開盤 <strong class="${low2d ? "" : twColorClass(c2d.avg_gap)}">${formatPct(c2d.avg_gap, 2)}</strong> · 收紅 <strong>${formatPct(c2d.day_up_rate, 1, false)}</strong> · 收黑 <strong>${formatPct(c2d.black_k_rate, 1, false)}</strong></div>
          <div class="text-[11px]">昨漲停 <strong class="${low2d ? "" : twColorClass(c2d.prev_lu_close)}">${formatPct(c2d.prev_lu_close, 2)}</strong> · 悶殺 <strong class="${low2d ? "" : (c2d.prev_lu_stifle >= 35 ? "tw-down" : "")}">${formatPct(c2d.prev_lu_stifle, 1, false)}</strong> · 櫃買差 <strong class="${low2d ? "" : twColorClass(c2d.otc_vs_taiex)}">${formatPct(c2d.otc_vs_taiex, 2)}</strong></div>
        </div>`
      : `<div class="text-slate-500">水溫態：${escHtml(TEMP_STATE_3_LABELS[brief.temp3] || "—")} × ${escHtml(US_SCEN_2D_LABELS[brief.usScenario2d] || "—")}（待歷史矩陣載入）</div>`;

    const refDate = resolveEventRefDate(s?.trade_date);
    const evs = selectUpcomingEvents(computeCountdownEvents(s?.events_calendar || [], refDate)).slice(0, 3);
    const evHtml = evs.length
      ? evs.map((e) => `<div class="truncate font-mono">• ${escHtml(e.date.slice(5))} ${escHtml(e.title)} (${e.calDays === 0 ? "今天" : `${e.calDays}天後`})</div>`).join("")
      : `<div>近期無重大事件</div>`;

    const dw = (s?.vip?.dump_watchlist || []).slice(0, 5);
    const dwHtml = dw.length
      ? dw.map((x) => {
          const isRed = x.risk_tier === "red" || (!x.risk_tier && x.risk_tag === "pure_dt");
          const pillCls = isRed ? "tw-up-bg border border-rose-500/30" : "tw-amber-bg border border-amber-500/30";
          const dotEmoji = isRed ? "🔴" : "🟡";
          const volShare = x.dt_pure_vol_share_pct != null ? ` ${formatNum(x.dt_pure_vol_share_pct, 1)}%` : "";
          return `<span title="${escHtml(x.tier_reason || "")}" class="px-1.5 py-0.5 rounded font-mono ${pillCls}">${dotEmoji} ${escHtml(x.code)} ${escHtml(x.name)} (${formatNum(x.dt_pure_net_yi, 2)}億${escHtml(volShare)})${noticeDisposalBadgeHtml(x.nt, x.dp, x.dp_end)}</span>`;
        }).join("")
      : `<span class="text-slate-500">無顯著純隔日沖重押股</span>`;

    content.innerHTML = `
      <div class="rounded-xl p-2.5 bg-white/70 dark:bg-slate-900/60 border border-amber-500/20 space-y-1.5">
        <div class="font-bold text-slate-600 dark:text-slate-300">昨夜美股關鍵 5 指標${accTag}</div>
        <div class="flex flex-wrap gap-1.5">${usHtml}</div>
      </div>
      <div class="rounded-xl p-2.5 bg-white/70 dark:bg-slate-900/60 border border-amber-500/20 space-y-1.5">
        <div class="font-bold text-slate-600 dark:text-slate-300">🎯 水溫 3 態 × 美股二維命中</div>
        ${card2dHtml}
      </div>
      <div class="rounded-xl p-2.5 bg-white/70 dark:bg-slate-900/60 border border-amber-500/20 space-y-1">
        <div class="font-bold text-slate-600 dark:text-slate-300">近期避雷事件（基準 ${escHtml(refDate)}）</div>
        ${evHtml}
      </div>
      <div class="rounded-xl p-2.5 bg-white/70 dark:bg-slate-900/60 border border-amber-500/20 space-y-1.5">
        <div class="font-bold text-rose-600 dark:text-rose-300">早盤純14隔日沖雙級高危 Top 5</div>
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

  /* ---------------- v2.2 2027 四階倉位紅綠燈 ---------------- */
  const POSITION_GUIDE_META = {
    full: {
      badgeCls: "bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 border border-emerald-500/40",
      cardCls: "border-emerald-500/40 bg-emerald-50/50 dark:bg-emerald-950/20",
      pctCls: "text-emerald-700 dark:text-emerald-300",
    },
    half: {
      badgeCls: "bg-amber-500/20 text-amber-700 dark:text-amber-300 border border-amber-500/40",
      cardCls: "border-amber-500/40 bg-amber-50/50 dark:bg-amber-950/20",
      pctCls: "text-amber-700 dark:text-amber-300",
    },
    probe: {
      badgeCls: "bg-orange-500/20 text-orange-700 dark:text-orange-300 border border-orange-500/40",
      cardCls: "border-orange-500/40 bg-orange-50/50 dark:bg-orange-950/20",
      pctCls: "text-orange-700 dark:text-orange-300",
    },
    stop: {
      badgeCls: "bg-rose-500/20 text-rose-700 dark:text-rose-300 border border-rose-500/40",
      cardCls: "border-rose-500/40 bg-rose-50/50 dark:bg-rose-950/20",
      pctCls: "text-rose-700 dark:text-rose-300",
    },
  };

  function formatPositionGuideView(pg, latest) {
    if (!pg || typeof pg !== "object") {
      return {
        tier: "probe",
        label: "🟠 慢熊假反彈警戒",
        pctLabel: "0%～20%",
        slotsText: "0～1 檔",
        reason: "尚未載入倉位紅綠燈資料，暫採保守偵察。",
        metaText: "TAIEX vs 20MA / 60MA · 20MA寬度 —",
        overrideActive: false,
        overrideNote: "",
        style: POSITION_GUIDE_META.probe,
      };
    }
    const tier = POSITION_GUIDE_META[pg.tier] ? pg.tier : "probe";
    const style = POSITION_GUIDE_META[tier];
    const slotsVal = pg.max_slots;
    const slotsText = slotsVal === 0 ? "0 檔" : (tier === "half" ? `2～${slotsVal} 檔` : (tier === "probe" ? `0～${slotsVal} 檔` : `最多 ${slotsVal} 檔`));
    const m20 = pg.taiex_vs_ma20 != null ? `${formatPct(pg.taiex_vs_ma20, 2, true)}` : "—";
    const m60 = pg.taiex_vs_ma60 != null ? `${formatPct(pg.taiex_vs_ma60, 2, true)}` : "—";
    const pm20 = latest?.pct_ma20 != null ? `${formatNum(latest.pct_ma20, 1)}%` : "—";
    const overrideActive = Boolean(pg.capitulation_override);
    return {
      tier,
      label: pg.label || "—",
      pctLabel: pg.pct_label || "—",
      slotsText,
      reason: pg.reason || "—",
      metaText: `TAIEX vs 20MA ${m20} · vs 60MA ${m60} · 20MA寬度 ${pm20}`,
      overrideActive,
      overrideNote: overrideActive ? (pg.override_note || "⚡ 極端斷頭反核觸發：可破格解鎖 40%～60%（2～3 檔）搶 V 轉") : "",
      style,
    };
  }

  function renderPositionGuide() {
    const card = document.getElementById("positionGuideCard");
    if (!card) return;
    const s = state.summary || {};
    const view = formatPositionGuideView(s.position_guide, s.latest);
    card.className = `rounded-xl border p-3.5 space-y-2 ${view.style.cardCls}`;
    const badgeEl = document.getElementById("posGuideBadge");
    if (badgeEl) {
      badgeEl.textContent = view.label;
      badgeEl.className = `px-2.5 py-0.5 rounded-full text-xs font-bold ${view.style.badgeCls}`;
    }
    const pctEl = document.getElementById("posGuidePct");
    if (pctEl) {
      pctEl.textContent = view.pctLabel;
      pctEl.className = `text-lg sm:text-xl font-bold font-mono tabular-nums tracking-tight ${view.style.pctCls}`;
    }
    const slotsEl = document.getElementById("posGuideSlots");
    if (slotsEl) slotsEl.textContent = view.slotsText;
    const metaEl = document.getElementById("posGuideMeta");
    if (metaEl) metaEl.textContent = view.metaText;
    const reasonEl = document.getElementById("posGuideReason");
    if (reasonEl) reasonEl.textContent = view.reason;
    const ovEl = document.getElementById("posGuideOverrideBar");
    if (ovEl) {
      ovEl.classList.toggle("hidden", !view.overrideActive);
      ovEl.textContent = view.overrideNote;
    }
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

    renderFreshnessBar();
    const headerMeta = document.getElementById("headerMetaText");
    if (headerMeta) {
      headerMeta.textContent = `${s.span_years || 6} 年校準 · 35 產業 / 25 次題材 RRG · 純14隔日沖 · 融資維持率 ${dq.maint_ratio_days || 0}日`;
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
    renderPositionGuide();

    const top3El = document.getElementById("top3FocusContainer");
    if (top3El) {
      const list = Array.isArray(pb.top3_focus) ? pb.top3_focus : [];
      top3El.innerHTML = list.length ? list.map((it, idx) => {
        const q = QUAD_META[it.quad] || QUAD_META.lagging;
        const ctCls = CHIP_TAG_CLS[it.chip_tag] || CHIP_TAG_CLS.neutral;
        const warnHtml = it.warning ? `<span class="text-[10px] px-1 rounded tw-up-bg">${escHtml(it.warning)}</span>` : "";
        return `
          <button type="button" data-sector-id="${escHtml(it.id)}" data-sector-scope="official"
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
        ? (replay ? "" : `<div class="rounded-xl px-3.5 py-2 text-xs bg-sky-500/10 text-sky-700 dark:text-sky-300 border border-sky-500/25">✅ 今日無明顯異常排雷紅燈。</div>`)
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

  /* ---------------- 動能微結構 2.1 卡片（含注意/處置監控 ＆ 炸板修復/跌停反核） ---------------- */
  function renderMicrostructure() {
    const grid = document.getElementById("microstructureGrid");
    if (!grid) return;
    const ms = state.summary?.microstructure || {};
    const hb = ms.high_board_nuke || {};
    const pf = ms.promotion_funnel || {};
    const cs = (ms.capital_style || {}).d20 || {};
    const cs5 = (ms.capital_style || {}).d5 || {};
    const lb = ms.loss_bleed_turnaround || {};
    const tPf = pf.today || {};
    const aPf = pf.avg20 || {};

    const hbCls = hb.alert ? "border-rose-500/45 bg-rose-500/10" : "";
    const hbStatus = hb.alert
      ? `<span class="px-2 py-0.5 rounded text-[11px] font-bold tw-up-bg">🚨 核按鈕警報</span>`
      : `<span class="px-2 py-0.5 rounded text-[11px] font-semibold tw-sky-bg">風險可控</span>`;
    const nukeItems = Array.isArray(hb.today_nuke_items) && hb.today_nuke_items.length
      ? hb.today_nuke_items
      : (hb.today_nuke_codes || []).map((c) => ({ code: c, name: "" }));
    const nukeCodesHtml = nukeItems.length
      ? `<div class="text-[11px] text-rose-600 dark:text-rose-300 font-mono flex flex-wrap gap-1">${nukeItems.map((it) => `<span>${escHtml(it.code)}${it.name ? ` ${escHtml(it.name)}` : ""}${noticeDisposalBadgeHtml(it.nt, it.dp, it.dp_end)}</span>`).join("、")}</div>`
      : `<div class="text-[11px] text-slate-500 dark:text-slate-400">昨日 ≥3 連板今日無重挫（≥-5%/跌停）</div>`;

    const hbWatch = Array.isArray(hb.today_high_board_watch) ? hb.today_high_board_watch : [];
    const hbWatchHtml = hbWatch.length
      ? `<div class="pt-1 border-t border-slate-200/60 dark:border-slate-800/70 space-y-1">
          <div class="text-[10px] text-slate-400">今日 ≥3 板高標監控（官方注意／處置）：</div>
          <div class="flex flex-wrap gap-1 text-[10px] font-mono">${hbWatch.slice(0, 4).map((w) => `<span class="px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800/90">${escHtml(w.code)} ${escHtml(w.name)} <strong class="tw-up">${escHtml(w.streak)}板</strong>${noticeDisposalBadgeHtml(w.nt, w.dp, w.dp_end)}</span>`).join("")}</div>
        </div>`
      : "";

    const px = cs.lu_by_price || {};
    const px5 = cs5.lu_by_price || {};
    const tv = cs.tv_by_tv || {};

    const lbToday = lb.today || {};
    const lb5 = lb.ma5 || {};
    const lbHist = lb.hist_baseline || {};
    const lbTurn = lb.ice_to_startup_avg || {};
    const lbCls = lb.bleed_state === "stopped"
      ? "tw-sky-bg"
      : lb.bleed_state === "bleeding"
        ? "tw-down-bg"
        : "tw-amber-bg";
    const turnLow = Boolean(lbTurn.low_sample || (lbTurn.n != null && Number(lbTurn.n) < LOW_SAMPLE_THRESHOLD));

    grid.innerHTML = `
      <div class="pulse-card rounded-2xl p-3.5 space-y-2 ${hbCls}">
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-xs font-bold">💥 高標股（≥3板）隔日核按鈕</h3>
          ${hbStatus}
        </div>
        <div class="flex flex-wrap items-baseline gap-2 font-mono text-sm">
          <span>樣本 <strong>${escHtml(hb.today_base ?? 0)}</strong></span>
          <span class="tw-up">續板 <strong>${escHtml(hb.today_cont_cnt ?? 0)}</strong></span>
          <span class="text-slate-500">溫和 ${escHtml(hb.today_mild_cnt ?? 0)}</span>
          <span class="tw-down">核按鈕 <strong>${escHtml(hb.today_nuke_cnt ?? 0)}</strong></span>
        </div>
        ${nukeCodesHtml}
        <div class="text-[11px] text-slate-500 dark:text-slate-400 font-mono">近20日存活率 ${formatPct(hb.avg20_survival_rate, 1, false)} · 核按鈕率 ${formatPct(hb.avg20_nuke_rate, 1, false)} · 續板 ${formatPct(hb.avg20_cont_rate, 1, false)}</div>
        ${hbWatchHtml}
      </div>

      <div class="pulse-card rounded-2xl p-3.5 space-y-2">
        <div class="flex items-center justify-between gap-1.5">
          <h3 class="text-xs font-bold">🩹 炸板修復 / 跌停反核（止血轉折）</h3>
          <span class="px-1.5 py-0.5 rounded text-[10px] font-semibold whitespace-nowrap ${lbCls}">${escHtml(lb.bleed_label || "觀察中")}</span>
        </div>
        <div class="grid grid-cols-2 gap-1.5 font-mono text-xs">
          <div class="rounded-lg bg-slate-50 dark:bg-slate-900/70 p-2 space-y-0.5">
            <div class="text-[10px] text-slate-400 font-sans">昨炸板今日修復率</div>
            <div class="font-bold ${(lbToday.broken_repair_rate ?? 0) >= 50 ? "tw-up" : "tw-down"}">${formatPct(lbToday.broken_repair_rate, 1, false)} <span class="text-[10px] font-normal text-slate-400">(${escHtml(lbToday.broken_repair_cnt ?? 0)}/${escHtml(lbToday.prev_broken_n ?? 0)})</span></div>
            <div class="text-[10px] text-slate-500">5日 ${formatPct(lb5.broken_repair_rate, 1, false)} · 6年均 ${formatPct(lbHist.broken_repair_rate, 1, false)}</div>
          </div>
          <div class="rounded-lg bg-slate-50 dark:bg-slate-900/70 p-2 space-y-0.5">
            <div class="text-[10px] text-slate-400 font-sans">昨跌停今日反核率</div>
            <div class="font-bold ${(lbToday.ld_antinuke_rate ?? 0) >= 50 ? "tw-up" : "tw-down"}">${formatPct(lbToday.ld_antinuke_rate, 1, false)} <span class="text-[10px] font-normal text-slate-400">(${escHtml(lbToday.ld_antinuke_cnt ?? 0)}/${escHtml(lbToday.prev_ld_n ?? 0)})</span></div>
            <div class="text-[10px] text-slate-500">5日 ${formatPct(lb5.ld_antinuke_rate, 1, false)} · 6年均 ${formatPct(lbHist.ld_antinuke_rate, 1, false)}</div>
          </div>
        </div>
        <div class="text-[10px] font-mono ${turnLow ? "text-slate-400" : "text-sky-700 dark:text-sky-300"}">
          冰點→啟動歷史均值(n=${escHtml(lbTurn.n ?? 0)})：修復 ${formatPct(lbTurn.broken_repair_rate, 1, false)} / 反核 ${formatPct(lbTurn.ld_antinuke_rate, 1, false)}${lowSampleBadgeHtml(lbTurn.n)}
        </div>
        <div class="text-[11px] text-slate-500 dark:text-slate-400 leading-snug">${escHtml(lb.hint || "")}</div>
      </div>

      <div class="pulse-card rounded-2xl p-3.5 space-y-2">
        <h3 class="text-xs font-bold">🪜 完整連板晉級漏斗（今日 vs 20日均）</h3>
        <div class="grid grid-cols-3 gap-2 text-center font-mono text-xs">
          <div class="rounded-lg bg-slate-50 dark:bg-slate-900/70 p-2">
            <div class="text-[10px] text-slate-400 font-sans">1 → 2 板</div>
            <div class="font-bold tw-up">${formatPct(tPf.p12?.rate, 1, false)}</div>
            <div class="text-[10px] text-slate-500">20日 ${formatPct(aPf.p12?.rate, 1, false)}</div>
          </div>
          <div class="rounded-lg bg-slate-50 dark:bg-slate-900/70 p-2">
            <div class="text-[10px] text-slate-400 font-sans">2 → 3 板</div>
            <div class="font-bold tw-up">${formatPct(tPf.p23?.rate, 1, false)}</div>
            <div class="text-[10px] text-slate-500">20日 ${formatPct(aPf.p23?.rate, 1, false)}</div>
          </div>
          <div class="rounded-lg bg-slate-50 dark:bg-slate-900/70 p-2">
            <div class="text-[10px] text-slate-400 font-sans">3 → 4+ 板</div>
            <div class="font-bold tw-up">${formatPct(tPf.p3p?.rate, 1, false)}</div>
            <div class="text-[10px] text-slate-500">20日 ${formatPct(aPf.p3p?.rate, 1, false)}</div>
          </div>
        </div>
      </div>

      <div class="pulse-card rounded-2xl p-3.5 space-y-2">
        <h3 class="text-xs font-bold">🐘 資金風格偏好（大象權值 vs 中小低價）</h3>
        <div class="space-y-1 text-[11px] font-mono">
          <div class="flex justify-between gap-2">
            <span class="font-sans text-slate-500 dark:text-slate-400">20日漲停股價</span>
            <span>&lt;50: <strong>${formatNum(px.lt50, 0)}%</strong> · 50–200: <strong>${formatNum(px.mid50_200, 0)}%</strong> · &gt;200: <strong>${formatNum(px.gt200, 0)}%</strong></span>
          </div>
          <div class="flex justify-between gap-2">
            <span class="font-sans text-slate-500 dark:text-slate-400">近5日漲停股價</span>
            <span>&lt;50: ${formatNum(px5.lt50, 0)}% · 50–200: ${formatNum(px5.mid50_200, 0)}% · &gt;200: ${formatNum(px5.gt200, 0)}%</span>
          </div>
          <div class="flex justify-between gap-2">
            <span class="font-sans text-slate-500 dark:text-slate-400">20日強勢額級距</span>
            <span>&lt;2億 ${formatNum(tv.lt2, 0)}% · 2–20億 ${formatNum(tv.mid2_20, 0)}% · ≥20億 <strong>${formatNum(tv.ge20, 0)}%</strong></span>
          </div>
        </div>
      </div>`;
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
        const aCls = x.absorb_tag === "absorb" ? "tw-sky-bg" : x.absorb_tag === "dump" ? "tw-up-bg" : "bg-slate-100 dark:bg-slate-800 text-slate-500";
        return `<tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
          <td class="sticky-col py-2 px-2 whitespace-nowrap">
            <a href="${escHtml(url)}" target="_blank" rel="noopener noreferrer" class="font-semibold hover:text-rose-500"><span class="font-mono">${escHtml(x.code)}</span> ${escHtml(x.name)}</a>${noticeDisposalBadgeHtml(x.nt, x.dp, x.dp_end)}${vipBadgeHtml(x.vip_tag, x.vip_label)}${fundamentalBadgeHtml(x.code, x.fv, x.frm, x.fry)}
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
            <span class="ml-1 text-[10px] px-1 rounded bg-slate-100 dark:bg-slate-800">${x.one_word ? "一字" : "換手"}</span>${noticeDisposalBadgeHtml(x.nt, x.dp, x.dp_end)}${vipBadgeHtml(x.vip_tag, x.vip_label)}${fundamentalBadgeHtml(x.code, x.fv, x.frm, x.fry)}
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
            <span class="ml-1 text-[10px] px-1 rounded ${x.one_word ? "bg-rose-500/20 text-rose-500" : "bg-slate-100 dark:bg-slate-800"}">${x.one_word ? "一字" : "換手"}</span>${noticeDisposalBadgeHtml(x.nt, x.dp, x.dp_end)}${vipBadgeHtml(x.vip_tag, x.vip_label)}${fundamentalBadgeHtml(x.code, x.fv, x.frm, x.fry)}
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

    renderMicrostructure();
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

    const bearSplitEl = document.getElementById("bearSplitBox");
    if (bearSplitEl) {
      const split = s.stage_calibration_bear_split || {};
      const lines = [["main_rally", "🔥 主升"], ["climax", "⚡ 高潮分歧"]]
        .map(([k, lbl]) => {
          const obj = split[k];
          if (!obj) return "";
          const nm = obj.normal || {};
          const br = obj.bear || {};
          if (!nm.days && !br.days) return "";
          return `<div class="flex flex-wrap justify-between gap-2 font-mono"><span class="font-sans font-semibold">${escHtml(lbl)}</span><span>正常環境(${nm.days || 0}天) T+1 ${formatPct(nm.t1_close_ret, 2)} / 勝率 ${formatPct(nm.t1_win_rate, 1, false)} ｜ <span class="text-amber-600 dark:text-amber-300">空頭降階(${br.days || 0}天) T+1 ${formatPct(br.t1_close_ret, 2)} / 勝率 ${formatPct(br.t1_win_rate, 1, false)}</span></span></div>`;
        }).filter(Boolean);
      bearSplitEl.innerHTML = lines.length
        ? `<div class="font-bold text-slate-600 dark:text-slate-300">正常環境 vs 空頭反彈降階（bear_override）對照</div>${lines.join("")}`
        : `<div class="text-slate-400">尚無空頭降階拆解資料</div>`;
    }

    const twObj = s.historical_twins || {};
    const twSum = twObj.summary || {};
    const twBar = document.getElementById("twinsSummaryBar");
    if (twBar) {
      twBar.textContent = twSum.count
        ? `最相似 ${twSum.count} 日（7維距離含斜率與月線乖離）：漲停 T+1 ${formatPct(twSum.avg_t1_lu_ret, 2)} ｜ T+3 ${formatPct(twSum.avg_t3_lu_ret, 2)}（勝率 ${formatPct(twSum.t3_win_rate, 1, false)}）｜ T+5 ${formatPct(twSum.avg_t5_lu_ret, 2)} ｜ 大盤 T+3 ${formatPct(twSum.avg_t3_taiex_pct, 2)}`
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

  function makeClipMarkPlugin(id, marksPerDataset, colorText) {
    return {
      id,
      afterDatasetsDraw(chart) {
        const { ctx, chartArea } = chart;
        if (!chartArea) return;
        ctx.save();
        ctx.font = "700 9px 'JetBrains Mono', monospace";
        ctx.textAlign = "center";
        ctx.fillStyle = colorText;
        for (const [dsIdx, marks] of marksPerDataset) {
          const meta = chart.getDatasetMeta(dsIdx);
          if (!meta || meta.hidden || !marks?.length) continue;
          const drawMarks = marks.slice(0, 6);
          for (const m of drawMarks) {
            const elem = meta.data[m.index];
            if (!elem) continue;
            const txt = m.dir === "pos" ? `▲${Math.abs(Math.round(m.raw))}` : `▼${Math.abs(Math.round(m.raw))}`;
            const yPos = m.dir === "pos" ? Math.max(chartArea.top + 9, elem.y - 3) : Math.min(chartArea.bottom - 3, elem.y + 10);
            ctx.fillText(txt, elem.x, yPos);
          }
        }
        ctx.restore();
      },
    };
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

    const scaleBtn = document.getElementById("sentimentScaleBtn");
    if (scaleBtn) {
      scaleBtn.textContent = state.sentimentFullScale ? "啟用防壓扁縮放" : "展開完整尺度";
      scaleBtn.setAttribute("aria-pressed", state.sentimentFullScale ? "true" : "false");
    }

    destroyChart("sentiment");
    const cv1 = document.getElementById("sentimentChart");
    if (cv1) {
      const rawLu = series.map((r) => r.lu);
      const rawBroken = series.map((r) => r.broken);
      const rawLdNeg = series.map((r) => -(r.ld || 0));
      const clipLu = state.sentimentFullScale ? { clipped: rawLu, marks: [] } : softClipSeries(rawLu, 150, -150);
      const clipBr = state.sentimentFullScale ? { clipped: rawBroken, marks: [] } : softClipSeries(rawBroken, 100, -100);
      const clipLd = state.sentimentFullScale ? { clipped: rawLdNeg, marks: [] } : softClipSeries(rawLdNeg, 150, -150);
      const rawByDs = [rawLu, rawBroken, rawLdNeg, series.map((r) => r.lock_rate)];
      const plugins = [];
      if (!state.sentimentFullScale && (clipLu.marks.length || clipLd.marks.length)) {
        plugins.push(makeClipMarkPlugin("sentimentClipMarks", [[0, clipLu.marks], [2, clipLd.marks]], c.amber));
      }

      state.charts.sentiment = new Chart(cv1.getContext("2d"), {
        data: {
          labels,
          datasets: [
            { type: "bar", label: "漲停家數", data: clipLu.clipped, backgroundColor: c.up, yAxisID: "y", order: 2, borderRadius: 2 },
            { type: "bar", label: "盤中炸板", data: clipBr.clipped, backgroundColor: c.amber, yAxisID: "y", order: 2, borderRadius: 2 },
            { type: "bar", label: "跌停家數", data: clipLd.clipped, backgroundColor: c.down, yAxisID: "y", order: 2, borderRadius: 2 },
            { type: "line", label: "封板率 (%)", data: rawByDs[3], borderColor: c.sky, backgroundColor: "transparent", borderWidth: 1.8, pointRadius: 0, spanGaps: false, yAxisID: "y1", order: 1 },
          ],
        },
        options: {
          responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } },
            tooltip: {
              backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText,
              callbacks: {
                label: (ctx) => {
                  const rv = rawByDs[ctx.datasetIndex]?.[ctx.dataIndex];
                  if (ctx.datasetIndex === 3) return `${ctx.dataset.label}: ${rv == null ? "—" : `${rv}%`}`;
                  return `${ctx.dataset.label}: ${rv == null ? "—" : Math.abs(rv)} 檔`;
                },
              },
            },
          },
          scales: {
            x: { stacked: true, ticks: { color: c.muted, maxTicksLimit: 8, font: { size: 10 } }, grid: { display: false } },
            y: { stacked: true, ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } },
            y1: { position: "right", min: 0, max: 100, ticks: { color: c.sky, font: { size: 10 }, callback: (v) => `${v}%` }, grid: { display: false } },
          },
        },
        plugins,
      });
    }

    destroyChart("profit");
    const cv2 = document.getElementById("profitEffectChart");
    if (cv2) {
      const ds = [
        { label: "開盤溢價 (%)", data: series.map((r) => r.prev_lu_open_prem), borderColor: c.amber, borderWidth: 1.2, pointRadius: isLong ? 0 : 1.5, spanGaps: false, yAxisID: "y" },
        { label: "收盤均報 (%)", data: series.map((r) => r.prev_lu_close_ret), borderColor: c.up, borderWidth: 1.3, pointRadius: isLong ? 0 : 1.5, spanGaps: false, yAxisID: "y" },
      ];
      if (!isLong) {
        ds.push({ label: "收盤 5 日平滑", data: series.map((r) => r.prev_lu_close_ret_ma5), borderColor: c.sky, borderWidth: 2.2, pointRadius: 0, spanGaps: false, yAxisID: "y" });
        ds.push({ label: "炸板修復率 (%)", data: series.map((r) => r.br_rep ?? r.broken_repair_rate ?? null), borderColor: "#a855f7", borderWidth: 1.4, borderDash: [4, 3], pointRadius: 0, spanGaps: true, yAxisID: "y1" });
      } else {
        ds.push({ label: "3日平滑水溫 EMA3", data: series.map((r) => r.temp_ema3 ?? r.temp), borderColor: c.sky, borderWidth: 1.3, pointRadius: 0, yAxisID: "y1" });
      }
      state.charts.profit = new Chart(cv2.getContext("2d"), {
        type: "line", data: { labels, datasets: ds },
        options: {
          responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
          plugins: { legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } }, tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText } },
          scales: {
            x: { ticks: { color: c.muted, maxTicksLimit: 8, font: { size: 10 } }, grid: { display: false } },
            y: { ticks: { color: c.muted, font: { size: 10 }, callback: (v) => `${v}%` }, grid: { color: c.grid } },
            y1: { position: "right", min: 0, max: 100, ticks: { color: isLong ? c.sky : "#a855f7", font: { size: 10 }, callback: (v) => (isLong ? `${v}` : `${v}%`) }, grid: { display: false } },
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
        banner.className = "rounded-2xl border px-4 py-3 text-xs sm:text-sm bg-sky-500/10 border-sky-500/25 text-sky-700 dark:text-sky-300";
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

    const bScaleBtn = document.getElementById("breadthScaleBtn");
    if (bScaleBtn) {
      bScaleBtn.classList.toggle("hidden", state.breadthMode !== "nhnl");
      bScaleBtn.textContent = state.breadthFullScale ? "啟用防壓扁縮放" : "展開完整尺度";
      bScaleBtn.setAttribute("aria-pressed", state.breadthFullScale ? "true" : "false");
    }

    destroyChart("breadth");
    const cv1 = document.getElementById("breadthChart");
    if (cv1) {
      let ds = [];
      let plugins = [];
      let tooltipCb = {};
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
        const rawNh = series.map((r) => r.nh60);
        const rawNlNeg = series.map((r) => -(r.nl60 || 0));
        const clipNh = state.breadthFullScale ? { clipped: rawNh, marks: [] } : softClipSeries(rawNh, 250, -250);
        const clipNl = state.breadthFullScale ? { clipped: rawNlNeg, marks: [] } : softClipSeries(rawNlNeg, 250, -250);
        ds = [
          { type: "bar", label: "60日新高", data: clipNh.clipped, backgroundColor: c.up },
          { type: "bar", label: "60日新低", data: clipNl.clipped, backgroundColor: c.down },
        ];
        if (!state.breadthFullScale && (clipNh.marks.length || clipNl.marks.length)) {
          plugins = [makeClipMarkPlugin("breadthClipMarks", [[0, clipNh.marks], [1, clipNl.marks]], c.amber)];
        }
        tooltipCb = {
          label: (ctx) => {
            const rv = (ctx.datasetIndex === 0 ? rawNh : rawNlNeg)[ctx.dataIndex];
            return `${ctx.dataset.label}: ${rv == null ? "—" : Math.abs(rv)} 檔`;
          },
        };
        yOpts = { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid }, stacked: true };
      }
      state.charts.breadth = new Chart(cv1.getContext("2d"), {
        type: state.breadthMode === "nhnl" ? "bar" : "line", data: { labels, datasets: ds },
        options: {
          responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } },
            tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText, callbacks: tooltipCb },
          },
          scales: { x: { stacked: state.breadthMode === "nhnl", ticks: { color: c.muted, maxTicksLimit: 8, font: { size: 10 } }, grid: { display: false } }, y: yOpts },
        },
        plugins,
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

  /* ---------------- 模組 3：VIP 27 分點純 14 家口徑 & 雙級倒貨分層 & 實盤溢價對照 ---------------- */
  function renderVipSection() {
    const vip = state.summary?.vip || {};
    const lt = vip.latest || {};
    const cov = document.getElementById("vipCoverageBadge");
    if (cov) cov.textContent = `已累積 ${vip.days_count || 0} 交易日 (${vip.date_range?.[0] || "—"} → ${vip.date_range?.[1] || "—"})`;

    const dump = document.getElementById("vipDumpBanner");
    if (dump) {
      if (vip.dt_dump_alert) {
        dump.className = "rounded-2xl border px-4 py-3 text-xs sm:text-sm bg-rose-500/12 border-rose-500/40 text-rose-700 dark:text-rose-200";
        dump.innerHTML = `<strong>🚨 明日早盤純 14 家倒貨賣壓警報：</strong>${escHtml(vip.dt_dump_reason)}`;
      } else {
        dump.className = "rounded-2xl border px-4 py-3 text-xs sm:text-sm bg-slate-100/80 dark:bg-slate-900/70 border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300";
        dump.innerHTML = `純14家隔日沖留倉百分位 <strong>${formatNum(vip.dt_pure_ov_pctile, 0)}%</strong> · 純14家漲停留倉百分位 <strong>${formatNum(vip.dt_pure_lu_ov_pctile ?? vip.dt_lu_ov_pctile, 0)}%</strong> · 波段＋外資淨額百分位 <strong>${formatNum(vip.smart_net_pctile, 0)}%</strong> — 目前未觸發極端倒貨警告。`;
      }
    }

    const cards = [
      { title: "外資券商（5 家）", desc: "美林 / 大摩 / 小摩 / 高盛 / 瑞銀", net: lt.foreign_net, sub: `買進 ${formatNum(lt.foreign_buy, 1)} 億 · 賣出 ${formatNum(lt.foreign_sell, 1)} 億`, heavy: lt.foreign_heavy },
      { title: "波段主力（3 家）", desc: "凱基信義 / 凱基三多 / 富邦新店", net: lt.swing_net, sub: `買進 ${formatNum(lt.swing_buy, 1)} 億 · 賣出 ${formatNum(lt.swing_sell, 1)} 億`, heavy: lt.swing_heavy },
      { title: "純隔日沖（14 家經典）", desc: `純漲停留倉 ${formatNum(lt.dt_pure_lu_overnight_yi ?? lt.dt_lu_overnight_yi, 1)} 億`, net: lt.dt_pure_overnight_yi, netSuffix: " 億(純14)", sub: `全19留倉 ${formatNum(lt.dt_overnight_yi, 1)} 億 · 總公司5家 ${formatNum(lt.dt_hq_overnight_yi, 1)} 億`, heavy: lt.daytrade_pure_heavy ?? lt.daytrade_heavy },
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

    const dw = vip.dump_watchlist || [];
    const tierSumEl = document.getElementById("vipDumpTierSummary");
    if (tierSumEl) {
      const redCnt = dw.filter((x) => x.risk_tier === "red" || (!x.risk_tier && x.risk_tag === "pure_dt")).length;
      const yelCnt = Math.max(0, dw.length - redCnt);
      tierSumEl.textContent = dw.length ? `🔴 孤軍高危 ${redCnt} 檔 · 🟡 接力換手 ${yelCnt} 檔` : "今日無高危名單";
    }

    const dwBody = document.getElementById("vipDumpWatchlistBody");
    if (dwBody) {
      dwBody.innerHTML = dw.length ? dw.map((x) => {
        const url = safeHttpUrl(`${SCREENER_BASE}?code=${encodeURIComponent(x.code)}`);
        const fallbackCls = x.risk_tag === "pure_dt" ? "tw-up-bg" : x.risk_tag === "backed" ? "tw-sky-bg" : "tw-amber-bg";
        const tierCls = x.risk_tier === "red"
          ? "tw-up-bg border border-rose-500/40 font-bold"
          : x.risk_tier === "yellow"
            ? "tw-amber-bg border border-amber-500/40 font-semibold"
            : fallbackCls;
        const tierLbl = x.risk_tier_label || x.risk_label || x.risk_tag;
        const pureLots = x.dt_pure_net_lots ?? x.dt_net_lots ?? 0;
        const volShare = x.dt_pure_vol_share_pct ?? x.dt_pure_share_pct ?? x.dt_share_pct ?? 0;
        const ampTxt = x.amplitude_pct != null ? ` / 振${formatNum(x.amplitude_pct, 1)}%` : "";
        const hqTxt = x.dt_hq_net_yi != null ? `${formatNum(x.dt_hq_net_yi, 2, true)}億` : "—";
        const tipParts = [];
        if (x.tier_reason) tipParts.push(x.tier_reason);
        if ((x.top_pure_branches || []).length) tipParts.push(`主力純分點：${x.top_pure_branches.join("、")}`);
        const brTitle = tipParts.length ? ` title="${escHtml(tipParts.join("｜"))}"` : "";
        return `<tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50"${brTitle}>
          <td class="sticky-col py-2 px-2 whitespace-nowrap">
            <a href="${escHtml(url)}" target="_blank" rel="noopener noreferrer" class="font-semibold hover:text-rose-500"><span class="font-mono">${escHtml(x.code)}</span> ${escHtml(x.name)}</a>
            ${x.is_lu ? `<span class="ml-1 text-[10px] px-1 rounded bg-rose-500/20 text-rose-500">漲停</span>` : (x.is_broken ? `<span class="ml-1 text-[10px] px-1 rounded tw-amber-bg">炸板</span>` : "")}${noticeDisposalBadgeHtml(x.nt, x.dp, x.dp_end)}${fundamentalBadgeHtml(x.code, x.fv, x.frm, x.fry)}
          </td>
          <td class="py-2 px-2 text-right font-mono ${twColorClass(x.pct)}">${formatPct(x.pct, 2)}</td>
          <td class="py-2 px-2 text-right font-mono">${escHtml(x.dt_pure_cnt)} / ${escHtml(x.dt_cnt)}</td>
          <td class="py-2 px-2 text-right font-mono whitespace-nowrap">${Number(pureLots).toLocaleString()}張 / <strong>${formatNum(x.dt_pure_net_yi, 2)}億</strong></td>
          <td class="py-2 px-2 text-right font-mono whitespace-nowrap"><strong>${formatPct(volShare, 1, false)}</strong><span class="text-[10px] text-slate-400">${escHtml(ampTxt)}</span></td>
          <td class="py-2 px-2 text-right font-mono text-slate-500 dark:text-slate-400">${hqTxt}</td>
          <td class="py-2 px-2 text-right font-mono ${twColorClass(x.smart_net_yi)}">${formatNum(x.smart_net_yi, 2, true)}億</td>
          <td class="py-2 px-2 text-center whitespace-nowrap"><span title="${escHtml(x.tier_reason || "")}" class="px-2 py-0.5 rounded text-[10px] ${tierCls}">${escHtml(tierLbl)}</span></td>
        </tr>`;
      }).join("") : `<tr><td colspan="8" class="py-4 text-center text-slate-400">今日無符合純14家高危門檻之隔日沖重押個股</td></tr>`;
    }

    const pcBody = document.getElementById("vipPremiumCompareBody");
    if (pcBody) {
      const pc = vip.lu_premium_compare || [];
      pcBody.innerHTML = pc.length ? pc.map((r) => {
        const isLow = Boolean(r.low_sample || Number(r.n ?? 0) < LOW_SAMPLE_THRESHOLD);
        const rowCls = isLow ? "text-slate-400 dark:text-slate-500 opacity-75" : "";
        return `<tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50 ${rowCls}">
          <td class="sticky-col py-2 px-2 font-sans font-semibold whitespace-nowrap">${escHtml(r.label)}${lowSampleBadgeHtml(r.n)}</td>
          <td class="py-2 px-2 text-right">${escHtml(r.n)}</td>
          <td class="py-2 px-2 text-right ${isLow ? "" : twColorClass(r.open_prem)}">${formatPct(r.open_prem, 2)}</td>
          <td class="py-2 px-2 text-right ${isLow ? "" : twColorClass(r.close_ret)}">${formatPct(r.close_ret, 2)}</td>
          <td class="py-2 px-2 text-right">${formatPct(r.win_rate, 1, false)}</td>
          <td class="py-2 px-2 text-right ${isLow ? "" : (r.stifle_rate >= 35 ? "tw-down" : "tw-flat")}">${formatPct(r.stifle_rate, 1, false)}</td>
          <td class="py-2 px-2 text-right">${formatPct(r.cont_lu_rate, 1, false)}</td>
        </tr>`;
      }).join("") : `<tr><td colspan="7" class="py-4 text-center text-slate-400">尚無足夠 VIP 鎖漲隔日樣本</td></tr>`;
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
            <button type="button" data-sector-id="${escHtml(sid)}" data-sector-scope="official" ${sid === "" ? "disabled" : ""} class="sector-open-btn text-xs font-bold hover:text-rose-500 transition text-left">#${idx + 1} ${escHtml(it.sector)}</button>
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
        { label: "純隔日沖漲停留倉(億)", data: series.map((r) => r.dt_pure_lu_overnight_yi ?? r.dt_lu_overnight_yi), borderColor: c.amber, borderWidth: 2, pointRadius: 1.5 },
        { label: "券商總公司5家留倉(億)", data: series.map((r) => r.dt_hq_overnight_yi), borderColor: c.sky, borderWidth: 1.5, pointRadius: 1.5 },
      ];
    } else if (state.vipMode === "heavy") {
      ds = [
        { label: "外資重押檔數", data: series.map((r) => r.foreign_heavy), borderColor: c.up, borderWidth: 2, pointRadius: 1.5 },
        { label: "波段重押檔數", data: series.map((r) => r.swing_heavy), borderColor: c.sky, borderWidth: 2, pointRadius: 1.5 },
        { label: "純隔日沖重押檔數", data: series.map((r) => r.daytrade_pure_heavy ?? r.daytrade_heavy), borderColor: c.amber, borderWidth: 2, pointRadius: 1.5 },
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

  /* ---------------- 模組 4：3 軌 RRG（官方 35 產業 ⇄ 25 動能次題材 ⇄ 我的自訂題材） ---------------- */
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
    const hasData = summary.totalMatched > 0 || summary.groupRanks.length > 0;
    if (!hasData && state.rrgScope !== "custom") { el.classList.add("hidden"); return; }
    el.classList.remove("hidden");
    if (!hasData) {
      el.innerHTML = `<div class="text-sm font-bold text-sky-700 dark:text-sky-300">👤 我的自訂題材（同源唯讀）</div><div class="text-xs text-slate-500 dark:text-slate-400">目前瀏覽器尚無主站「自選股 / 持股 / 自訂題材」紀錄（僅同網域唯讀讀取，絕不修改主站設定）。</div>`;
      return;
    }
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

  function getActiveRrgPool() {
    if (state.rrgScope === "subthemes") return Array.isArray(state.summary?.subthemes) ? state.summary.subthemes : [];
    return Array.isArray(state.summary?.sectors) ? state.summary.sectors : [];
  }

  function getFilteredRrgSectors() {
    const mode = state.rrgMode;
    const allowSmall = state.rrgScope === "subthemes" || state.showSmallSectors;
    const base = getActiveRrgPool().filter((s) => (allowSmall || !s.is_small) && s[mode]);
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
      bar.classList.toggle("hidden", state.rrgScope === "custom");
      const top3 = (ml.top3_sectors || []).map((t) => `${escHtml(t.name)} ${formatNum(t.share_pct, 1)}%`).join(" · ");
      bar.innerHTML = `
        <div class="flex flex-wrap items-center gap-2.5">
          <span class="px-3 py-1 rounded-full text-sm font-bold ${ml.mode === "mainline" ? "tw-up-bg" : ml.mode === "fan" ? "tw-amber-bg" : "tw-sky-bg"}">${escHtml(ml.label || "—")}</span>
          <span class="text-xs font-mono text-slate-600 dark:text-slate-300">前 3 產業佔比 <strong>${formatNum(ml.top3_share_pct, 1)}%</strong> · HHI <strong>${formatNum(ml.hhi, 0)}</strong></span>
        </div>
        <div class="text-xs text-slate-500 dark:text-slate-400">焦點：${top3 || "—"} <span class="opacity-70">（${escHtml(ml.basis || "")}）</span></div>`;
    }

    const edNote = document.getElementById("subthemesEditorialNote");
    if (edNote) {
      const showSub = state.rrgScope === "subthemes";
      edNote.classList.toggle("hidden", !showSub);
      if (showSub) edNote.textContent = `ℹ️ ${state.summary?.subthemes_meta?.editorial_note || "編輯參考分類（非交易所官方分類）"}`;
    }
    document.getElementById("smallSectorsWrap")?.classList.toggle("hidden", state.rrgScope !== "official");
    document.getElementById("rrgChartCard")?.classList.toggle("hidden", state.rrgScope === "custom");

    const heading = document.getElementById("sectorTableHeading");
    if (heading) {
      heading.textContent = state.rrgScope === "subthemes"
        ? "25 條動能細分次題材資金、純籌碼與 5 日流入斜率"
        : state.rrgScope === "custom"
          ? "官方產業參考表（我的自訂題材請見上方卡片）"
          : "官方產業資金、籌碼標籤與 5 日流入斜率";
    }

    const poolScope = state.rrgScope === "subthemes" ? "subthemes" : "official";
    const allowSmall = poolScope === "subthemes" || state.showSmallSectors;
    const rows = getActiveRrgPool().filter((s) => allowSmall || !s.is_small);
    const mode = state.rrgMode;
    rows.sort((a, b) => {
      if (state.sectorSort === "turnover_delta_5d") return (b.turnover_share_delta_5d ?? 0) - (a.turnover_share_delta_5d ?? 0);
      if (state.sectorSort === "lu_cnt") return (b.lu_cnt - a.lu_cnt) || (b.avg_pct - a.avg_pct);
      if (state.sectorSort === "vip_smart") return (b.vip_smart_net_yi - a.vip_smart_net_yi);
      if (state.sectorSort === "turnover_share") return (b.turnover_share_pct - a.turnover_share_pct);
      return b.avg_pct - a.avg_pct;
    });

    const tb = document.getElementById("sectorTableBody");
    if (tb) {
      tb.innerHTML = rows.map((sp) => {
        const pt = sp[mode] || {};
        const q = QUAD_META[pt.quad] || QUAD_META.lagging;
        const ctCls = CHIP_TAG_CLS[sp.chip_tag] || CHIP_TAG_CLS.neutral;
        return `
          <tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50 cursor-pointer" data-sector-id="${escHtml(sp.id)}" data-sector-scope="${poolScope}">
            <td class="sticky-col py-2 px-2 whitespace-nowrap font-semibold">
              <button type="button" data-sector-id="${escHtml(sp.id)}" data-sector-scope="${poolScope}" class="sector-open-btn text-left hover:text-rose-500 transition">${escHtml(sp.name)} <span class="text-[10px] text-slate-400 font-mono">(${escHtml(sp.stock_count)})</span></button>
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
    if (typeof Chart === "undefined" || state.rrgScope === "custom") return;
    const c = chartThemeColors();
    const mode = state.rrgMode;
    const activeScope = state.rrgScope === "subthemes" ? "subthemes" : "official";
    const sectors = getFilteredRrgSectors();
    const pool = getActiveRrgPool().filter((s) => (activeScope === "subthemes" || state.showSmallSectors || !s.is_small));
    const topIds = new Set(
      [...pool]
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
        const { ctx, chartArea, scales } = chart;
        if (!scales.x || !scales.y) return;
        ctx.save();
        ctx.font = "500 10px 'Noto Sans TC', sans-serif";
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
          const px = scales.x.getPixelForValue(rrg.x);
          const py = scales.y.getPixelForValue(rrg.y);
          const shortName = sp.name.replace(/(工業|業)$/, "").split("／")[0];
          const tw = ctx.measureText ? ctx.measureText(shortName).width : shortName.length * 10;
          labelItems.push({ x: px + 8, px, y: py + 3, text: shortName, w: tw });
        }
        const placed = resolveRrgLabelPositions(labelItems, 13, chartArea);
        ctx.globalAlpha = 0.95; ctx.fillStyle = c.text;
        for (const lb of placed) {
          ctx.textAlign = lb.textAlign || "left";
          ctx.fillText(lb.text, lb.labelX ?? lb.x, lb.labelY);
        }
        ctx.restore();
      },
    };

    const points = sectors.map((sp) => {
      const rrg = sp[mode];
      return { x: rrg.x, y: rrg.y, r: Math.max(5, Math.min(18, Math.sqrt(Math.max(1, sp.turnover_share_pct)) * 3.1)), sectorId: sp.id, scope: activeScope, name: sp.name, avg_pct: sp.avg_pct, lu_cnt: sp.lu_cnt, quad: rrg.quad, vip_smart: sp.vip_smart_net_yi, delta5: sp.turnover_share_delta_5d };
    });

    let maxAbsDev = 6.8;
    for (const sp of sectors) {
      const rrg = sp[mode];
      if (!rrg) continue;
      maxAbsDev = Math.max(maxAbsDev, Math.abs(rrg.x - 100), Math.abs(rrg.y - 100));
      for (const pt of (rrg.trail || [])) maxAbsDev = Math.max(maxAbsDev, Math.abs(pt[0] - 100), Math.abs(pt[1] - 100));
    }
    const maxDev = Math.max(8, Math.min(14, Math.ceil(maxAbsDev + 1.2)));

    state.charts.rrg = new Chart(cv.getContext("2d"), {
      type: "bubble",
      data: { datasets: [{ label: mode === "short5" ? "5日短線 RRG" : "20日波段 RRG", data: points, backgroundColor: points.map((p) => (QUAD_META[p.quad]?.color || "#94a3b8") + "aa"), borderColor: points.map((p) => QUAD_META[p.quad]?.color || "#94a3b8"), borderWidth: 1.5 }] },
      options: {
        responsive: true, maintainAspectRatio: false,
        onClick: (_evt, elements) => { if (elements?.length) { const pt = points[elements[0].index]; if (pt) openSectorDrawer(pt.sectorId, pt.scope); } },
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

  function openSectorDrawer(sectorIdOrName, scope = null) {
    const offList = state.summary?.sectors || [];
    const subList = state.summary?.subthemes || [];
    const rawKey = String(sectorIdOrName ?? "").trim();
    if (!rawKey) return;

    let sp = null;
    if (scope === "subthemes") {
      sp = subList.find((x) => String(x.id) === rawKey || x.name === rawKey);
    } else if (scope === "official") {
      sp = offList.find((x) => String(x.id) === rawKey || x.name === rawKey);
    } else {
      sp = offList.find((x) => String(x.id) === rawKey || x.name === rawKey)
        || subList.find((x) => String(x.id) === rawKey || x.name === rawKey);
    }

    const dlg = document.getElementById("sectorDrawer");
    if (!sp || !dlg) return;
    const q = QUAD_META[(sp[state.rrgMode] || {}).quad] || QUAD_META.lagging;
    document.getElementById("sectorDrawerTitle").textContent = sp.name;
    document.getElementById("sectorDrawerSub").textContent = `${sp.stock_count} 檔 · ${q.label}象限 · ${sp.chip_tag_label || "一般"} · 成交比重 ${formatNum(sp.turnover_share_pct, 2)}% (${formatNum(sp.turnover_share_delta_5d, 2, true)}pp)`;
    const leaders = Array.isArray(sp.leaders) ? sp.leaders : [];
    const descHtml = sp.desc ? `<div class="text-[11px] px-2.5 py-1.5 rounded-lg bg-amber-500/10 text-amber-800 dark:text-amber-200 border border-amber-500/25">編輯參考分類：${escHtml(sp.desc)}</div>` : "";
    const rowsHtml = leaders.length ? leaders.map((l) => {
      const url = safeHttpUrl(`${SCREENER_BASE}?code=${encodeURIComponent(l.code)}`);
      const dpEff = l.dp || (l.is_disposal ? "active" : null);
      return `<tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
        <td class="sticky-col py-2 px-2 whitespace-nowrap"><a href="${escHtml(url)}" target="_blank" rel="noopener noreferrer" class="font-semibold hover:text-rose-500"><span class="font-mono">${escHtml(l.code)}</span> ${escHtml(l.name)} ↗</a>${l.is_lu ? `<span class="ml-1 text-[10px] px-1 rounded bg-rose-500/20 text-rose-500">${l.streak >= 2 ? `${escHtml(l.streak)}連板` : "漲停"}</span>` : ""}${noticeDisposalBadgeHtml(l.nt, dpEff, l.dp_end)}${fundamentalBadgeHtml(l.code, l.fv, l.frm, l.fry)}</td>
        <td class="py-2 px-2 text-right font-mono">${formatNum(l.close, 2)}</td>
        <td class="py-2 px-2 text-right font-mono font-semibold ${twColorClass(l.pct)}">${formatPct(l.pct, 2)}</td>
        <td class="py-2 px-2 text-right font-mono">${formatNum(l.turnover_yi, 2)}</td>
        <td class="py-2 px-2 text-right font-mono">${l.rs ?? "—"}</td>
      </tr>`;
    }).join("") : `<tr><td colspan="5" class="py-4 text-center text-slate-400">無領頭羊資料</td></tr>`;
    document.getElementById("sectorDrawerBody").innerHTML = `
      ${descHtml}
      <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs font-mono">
        <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800"><div class="text-slate-400 font-sans">均漲幅</div><div class="text-sm font-bold ${twColorClass(sp.avg_pct)}">${formatPct(sp.avg_pct, 2)}</div></div>
        <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800"><div class="text-slate-400 font-sans">三大法人</div><div class="text-sm font-bold ${twColorClass(sp.inst_net_yi)}">${formatNum(sp.inst_net_yi, 1, true)}億</div></div>
        <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800"><div class="text-slate-400 font-sans">波段+外資VIP</div><div class="text-sm font-bold ${twColorClass(sp.vip_smart_net_yi)}">${formatNum(sp.vip_smart_net_yi, 1, true)}億</div></div>
        <div class="rounded-xl p-2.5 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800"><div class="text-slate-400 font-sans">純隔日沖VIP</div><div class="text-sm font-bold ${twColorClass(sp.vip_dt_net_yi)}">${formatNum(sp.vip_dt_net_yi, 1, true)}億</div></div>
      </div>
      <div class="overflow-x-auto scroll-thin" role="region" tabindex="0" aria-label="族群領頭羊明細">
        <table class="table-sticky w-full text-xs text-left min-w-[460px]">
          <thead><tr class="border-b border-slate-200 dark:border-slate-800 text-slate-500"><th class="sticky-col py-1.5 px-2">代號 / 名稱</th><th class="py-1.5 px-2 text-right">收盤</th><th class="py-1.5 px-2 text-right">漲跌幅</th><th class="py-1.5 px-2 text-right">成交額(億)</th><th class="py-1.5 px-2 text-right">RS</th></tr></thead>
          <tbody class="divide-y divide-slate-100 dark:divide-slate-800/70">${rowsHtml}</tbody>
        </table>
      </div>`;
    if (typeof dlg.showModal === "function") { if (!dlg.open) dlg.showModal(); } else dlg.setAttribute("open", "");
  }

  /* ---------------- 模組 5：美股條件勝率矩陣（含 2D 水溫×美股）、維持率、4 年期權、借券 ---------------- */
  function renderUsCondMatrix() {
    const box = document.getElementById("usCondMatrixBox");
    if (!box) return;
    const mat = state.summary?.macro?.us_cond_matrix || {};
    if (!mat.available || !(mat.buckets || []).length) {
      box.innerHTML = `<div class="text-xs text-slate-400">尚未載入 5~6 年美股歷史（us_history.json.gz），請執行 backfill_macro.py --us-history。</div>`;
      return;
    }
    const us = state.usMacroLive || state.summary?.macro?.us_market;
    const brief = buildPremarketBrief(us, state.summary?.macro?.open_gap_stats, mat, state.summary?.playbook);
    const hintKey = mat.overnight_hint?.bucket_key;
    const alignNote = mat.alignment_mode === "cumulative_holiday_window"
      ? `休市多日幾何累計對齊（已修正 ${escHtml(mat.multi_bar_holiday_days ?? 0)} 個連假開紅盤・略過 ${escHtml(mat.skipped_us_holiday_days ?? 0)} 個美股休市日）`
      : "";

    const bleedBanner = brief.bleedWarning?.active
      ? `<div class="rounded-xl px-3 py-2 text-xs font-semibold border ${brief.bleedWarning.level === "danger" ? "bg-rose-500/15 border-rose-500/45 text-rose-700 dark:text-rose-200" : "bg-amber-500/15 border-amber-500/45 text-amber-800 dark:text-amber-200"}"><strong>${escHtml(brief.bleedWarning.title)}：</strong>${escHtml(brief.bleedWarning.detail)}</div>`
      : "";

    const hintBanner = mat.overnight_hint
      ? `<div class="rounded-xl px-3 py-2 text-xs border ${mat.overnight_hint.severity === "danger" ? "bg-rose-500/12 border-rose-500/35 text-rose-700 dark:text-rose-200" : mat.overnight_hint.severity === "warning" ? "bg-amber-500/12 border-amber-500/35 text-amber-800 dark:text-amber-200" : "bg-sky-500/10 border-sky-500/30 text-sky-700 dark:text-sky-200"}"><strong>昨夜命中情境「${escHtml(mat.overnight_hint.label)}」${lowSampleBadgeHtml(mat.overnight_hint.n)}：</strong>${escHtml(mat.overnight_hint.summary)}</div>`
      : "";

    // v2.1 二維「水溫 3 態 × 美股情境」條件勝率矩陣
    const m2d = mat.temp_x_us_matrix;
    let matrix2dHtml = "";
    if (m2d && Array.isArray(m2d.cells) && m2d.cells.length) {
      const tStates = m2d.temp_states || [
        { key: "low", label: TEMP_STATE_3_LABELS.low },
        { key: "mid", label: TEMP_STATE_3_LABELS.mid },
        { key: "high", label: TEMP_STATE_3_LABELS.high },
      ];
      const uScens = m2d.us_scenarios || Object.entries(US_SCEN_2D_LABELS).map(([key, label]) => ({ key, label }));
      const cellMap = new Map(m2d.cells.map((c) => [`${c.temp_state}|${c.us_scenario}`, c]));
      const active2dKey = `${brief.temp3}|${brief.usScenario2d}`;
      const rows2d = tStates.map((ts) => {
        const tds = uScens.map((usS) => {
          const cell = cellMap.get(`${ts.key}|${usS.key}`);
          if (!cell) return `<td class="py-2 px-2 text-center text-slate-400">—</td>`;
          const isLow = Boolean(cell.low_sample || Number(cell.n ?? 0) < LOW_SAMPLE_THRESHOLD);
          const isHit = `${ts.key}|${usS.key}` === active2dKey;
          const cellCls = isLow
            ? "text-slate-400 dark:text-slate-500 opacity-75"
            : isHit
              ? "bg-amber-500/15 ring-1 ring-inset ring-amber-500/45"
              : "";
          return `<td class="py-2 px-2 align-top font-mono text-[11px] ${cellCls}">
            <div class="flex items-center justify-between gap-1">
              <span class="${isLow ? "" : twColorClass(cell.avg_gap)} font-bold">${isHit ? "▶" : ""}${formatPct(cell.avg_gap, 2)}</span>
              <span class="text-[10px] text-slate-400">n=${escHtml(cell.n)}</span>
            </div>
            <div>收紅 <strong class="${isLow ? "" : (cell.day_up_rate >= 60 ? "tw-up" : "")}">${formatPct(cell.day_up_rate, 0, false)}</strong> · 悶殺 <strong class="${isLow ? "" : (cell.prev_lu_stifle >= 35 ? "tw-down" : "")}">${formatPct(cell.prev_lu_stifle, 0, false)}</strong></div>
            <div class="text-[10px] text-slate-500 dark:text-slate-400">昨漲停 ${formatPct(cell.prev_lu_close, 1)} · 櫃差 ${formatPct(cell.otc_vs_taiex, 2)}</div>
            ${isLow ? `<div class="mt-0.5">${lowSampleBadgeHtml(cell.n)}</div>` : ""}
          </td>`;
        }).join("");
        return `<tr class="hover:bg-slate-50 dark:hover:bg-slate-800/40"><td class="sticky-col py-2 px-2 font-sans font-semibold whitespace-nowrap text-xs">${escHtml(ts.label)}</td>${tds}</tr>`;
      }).join("");
      matrix2dHtml = `
        <div class="space-y-1.5 pt-1">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h4 class="text-xs font-bold text-slate-700 dark:text-slate-200">🎯 水溫 3 態 × 隔夜美股二維勝率矩陣（開盤跳空／收紅率／昨漲停悶殺／櫃買差）</h4>
            <span class="text-[10px] text-slate-400">依前日收盤水溫階段切分（零前瞻偏差）；n &lt; ${LOW_SAMPLE_THRESHOLD} 灰字降級標註「低樣本參考」</span>
          </div>
          <div class="overflow-x-auto scroll-thin" role="region" tabindex="0" aria-label="水溫3態與美股二維勝率矩陣">
            <table class="table-sticky w-full text-xs text-left min-w-[680px]">
              <thead>
                <tr class="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
                  <th class="sticky-col py-1.5 px-2">台股水溫 3 態</th>
                  ${uScens.map((u) => `<th class="py-1.5 px-2 whitespace-nowrap">${escHtml(u.label)}</th>`).join("")}
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100 dark:divide-slate-800/70">${rows2d}</tbody>
            </table>
          </div>
        </div>`;
    }

    const rowsHtml = mat.buckets.map((b) => {
      const isLow = Boolean(b.low_sample || Number(b.n ?? 0) < LOW_SAMPLE_THRESHOLD);
      const active = b.key === hintKey ? "bg-amber-500/10 font-semibold" : "";
      const rowCls = isLow ? "text-slate-400 dark:text-slate-500 opacity-75" : active;
      return `<tr class="hover:bg-slate-50 dark:hover:bg-slate-800/50 ${rowCls}">
        <td class="sticky-col py-1.5 px-2 font-sans whitespace-nowrap">${b.key === hintKey ? "▶ " : ""}${escHtml(b.label)}${lowSampleBadgeHtml(b.n)}</td>
        <td class="py-1.5 px-2 text-right">${escHtml(b.n)}</td>
        <td class="py-1.5 px-2 text-right ${isLow ? "" : twColorClass(b.avg_gap)}">${formatPct(b.avg_gap, 2)}</td>
        <td class="py-1.5 px-2 text-right ${isLow ? "" : (b.black_k_rate >= 55 ? "tw-down" : "tw-flat")}">${formatPct(b.black_k_rate, 1, false)}</td>
        <td class="py-1.5 px-2 text-right ${isLow ? "" : (b.day_up_rate >= 60 ? "tw-up" : "tw-flat")}">${formatPct(b.day_up_rate, 1, false)}</td>
        <td class="py-1.5 px-2 text-right">${formatNum(b.avg_lu, 1)}</td>
        <td class="py-1.5 px-2 text-right ${isLow ? "" : (b.prev_lu_stifle >= 35 ? "tw-down" : "tw-flat")}">${formatPct(b.prev_lu_stifle, 1, false)}</td>
        <td class="py-1.5 px-2 text-right whitespace-nowrap"><span class="${isLow ? "" : twColorClass(b.t1_lu_ret)}">${formatPct(b.t1_lu_ret, 2)}</span><span class="text-slate-400">/${formatPct(b.t1_lu_win_rate, 1, false)}</span></td>
      </tr>`;
    }).join("");
    box.innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 class="text-sm font-bold">🇺🇸→🇹🇼 隔夜美股 × 台股次日條件勝率矩陣（真實 ${escHtml(mat.matched_tw_days)} 交易日）</h3>
          ${alignNote ? `<p class="text-[11px] text-slate-500 dark:text-slate-400">${alignNote}</p>` : ""}
        </div>
        <span class="text-[11px] font-mono text-slate-400">${escHtml(mat.us_span?.[0] || "")} → ${escHtml(mat.us_span?.[1] || "")}</span>
      </div>
      ${bleedBanner}
      ${hintBanner}
      ${matrix2dHtml}
      <div class="overflow-x-auto scroll-thin" role="region" tabindex="0" aria-label="美股隔夜條件勝率矩陣">
        <table class="table-sticky w-full text-xs text-left min-w-[680px]">
          <thead>
            <tr class="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
              <th class="sticky-col py-1.5 px-2">昨夜美股情境（1D 單軸細分）</th>
              <th class="py-1.5 px-2 text-right">天數</th>
              <th class="py-1.5 px-2 text-right">開盤跳空</th>
              <th class="py-1.5 px-2 text-right">收黑率</th>
              <th class="py-1.5 px-2 text-right">全日收紅</th>
              <th class="py-1.5 px-2 text-right">均漲停數</th>
              <th class="py-1.5 px-2 text-right">昨漲停悶殺</th>
              <th class="py-1.5 px-2 text-right">打板T+1均報/勝率</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-slate-100 dark:divide-slate-800/70 font-mono">${rowsHtml}</tbody>
        </table>
      </div>`;
  }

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
        <div class="flex flex-wrap items-center justify-between gap-2"><h3 class="text-sm font-bold">台股歷史跳空實測（開盤跳空 → 當日 K 線表現）</h3><span class="text-[11px] text-slate-400 font-mono">${escHtml(og.source || "")} · ${escHtml(og.span?.[0] || "")} → ${escHtml(og.span?.[1] || "")}</span></div>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">${buckets.map((b) => {
          const isLow = Number(b.d.n ?? 0) < LOW_SAMPLE_THRESHOLD;
          return `<div class="rounded-xl p-3 bg-slate-50 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800 space-y-1 ${isLow ? "text-slate-400 opacity-75" : ""}"><div class="font-bold">${escHtml(b.title)} <span class="text-slate-400 font-mono">(${escHtml(b.d.n ?? 0)}次)</span>${lowSampleBadgeHtml(b.d.n)}</div><div class="font-mono">收黑率 <strong class="${isLow ? "" : "tw-down"}">${formatPct(b.d.black_k_rate, 1, false)}</strong> · 殺逾1% <strong>${formatPct(b.d.fade_1pct_rate, 1, false)}</strong></div><div class="font-mono text-slate-500 dark:text-slate-400">日內 <span class="${isLow ? "" : twColorClass(b.d.avg_intraday_ret)}">${formatPct(b.d.avg_intraday_ret, 2)}</span> · 全日 <span class="${isLow ? "" : twColorClass(b.d.avg_close_ret)}">${formatPct(b.d.avg_close_ret, 2)}</span></div></div>`;
        }).join("")}</div>`;
    }
    renderUsCondMatrix();
    renderPremarketBanner();
  }

  function renderMacroSlopeNote() {
    const el = document.getElementById("macroSlopeNote");
    if (!el) return;
    const mac = state.summary?.macro || {};
    if (state.macroMode === "maint") {
      const mr = mac.maint_regime || {};
      if (mr.latest_twse != null || mr.current_call_pct != null) {
        el.classList.remove("hidden");
        const bufTxt = mr.buffer_to_call_pp != null ? `距追繳門檻緩衝 ${formatNum(mr.buffer_to_call_pp, 2, true)}pp` : "";
        const anomTxt = (mr.anomaly_count ?? 0) > 0 ? `⚠️ 異常尖刺 ${mr.anomaly_count} 筆` : "✅ 除權息跳變防呆 0 異常";
        el.innerHTML = `⚖️ <strong>法定整戶追繳新制（${escHtml(mr.change_date || MAINT_REGIME_CHANGE_DATE)} 起 130% → 120%）</strong>：上市 <strong>${formatPct(mr.latest_twse, 2, false)}</strong> · 上櫃 <strong>${formatPct(mr.latest_otc, 2, false)}</strong> · ${escHtml(bufTxt)} · <strong>2027 實盤斷頭極端區 130%～138%</strong>（舊制 140%～148%） · ${escHtml(anomTxt)}`;
      } else {
        el.classList.add("hidden");
      }
      return;
    }
    if (state.macroMode === "futures" || state.macroMode === "retail") {
      const fs = mac.futures_slopes || {};
      const m = fs.metrics || {};
      const parts = [];
      if (fs.crosses_settlement) {
        const sDates = (fs.settlement_dates_in_win || []).map((d) => d.slice(5)).join("、");
        parts.push(`<span class="text-amber-600 dark:text-amber-300 font-bold">⚠️ 近5日跨台指期結算日(${escHtml(sDates)})，換約OI驟降不計入方向減倉</span>`);
      } else if (fs.latest_is_settlement) {
        parts.push(`<span class="text-amber-600 dark:text-amber-300 font-bold">⚠️ 當日為台指期月結算換約日</span>`);
      }
      if (state.macroMode === "futures" && m.txForeignOiNet) {
        const tx = m.txForeignOiNet;
        const dTxt = fs.crosses_settlement ? `結算後乾淨變化 ${formatNum(tx.clean_post_settle_chg, 0, true)} 口（基準 ${escHtml(tx.clean_base_date?.slice(5) || "")}）` : `5日變化 ${formatNum(tx.raw_5d_chg, 0, true)} 口`;
        parts.push(`外資台指期最新 <strong>${formatNum(tx.latest, 0)} 口</strong> · ${dTxt} · 虛線標註每月第三週三結算日`);
      }
      if (state.macroMode === "retail") {
        const req = m.retailEqRatio;
        const tmfShare = fs.tmf_eq_share_pct != null ? `（微台當量佔比 ${formatNum(fs.tmf_eq_share_pct, 1)}%）` : "";
        if (req && req.latest != null) {
          const dTxt = fs.crosses_settlement ? `結算後 ${formatNum(req.clean_post_settle_chg, 2, true)}pp` : `5日 ${formatNum(req.raw_5d_chg, 2, true)}pp`;
          parts.push(`🧮 <strong>小台＋0.2×微台綜合散戶比</strong>：<strong>${formatPct(req.latest, 2, false)}</strong>${escHtml(tmfShare)} · ${dTxt} · 虛線標註結算換約日`);
        }
      }
      if (parts.length) {
        el.classList.remove("hidden");
        el.innerHTML = parts.join(" ｜ ");
      } else {
        el.classList.add("hidden");
      }
      return;
    }
    el.classList.add("hidden");
  }

  function renderMacroCoverage() {
    const sblEl = document.getElementById("sblSummaryBar");
    const sbl = state.summary?.macro?.sbl_summary;
    if (sblEl) {
      if (sbl && sbl.valid_days > 0) {
        sblEl.classList.remove("hidden");
        const dirTxt = sbl.streak_dir === "cover" ? `連續回補 ${sbl.streak_days} 日` : (sbl.streak_dir === "short" ? `連續加空 ${sbl.streak_days} 日` : "持平");
        const pctTxt = sbl.pctile_ready && sbl.pctile !== null ? `百分位 ${formatNum(sbl.pctile, 0)}%` : `不足60日不算百分位（已累積 ${sbl.valid_days} 日）`;
        sblEl.innerHTML = `🪖 <strong>外資借券空軍水位 (${escHtml(sbl.latest_date)})</strong>：餘額 <strong>${Number(sbl.latest_balance_lots || 0).toLocaleString()} 張</strong> · 今日 <span class="${twColorClass(-(sbl.latest_chg_lots || 0))}">${formatNum(sbl.latest_chg_lots, 0, true)} 張</span> · ${escHtml(dirTxt)} · ${escHtml(pctTxt)}`;
      } else {
        sblEl.classList.add("hidden");
      }
    }

    renderMacroSlopeNote();

    const pills = document.getElementById("macroCoveragePills");
    if (!pills) return;
    const fields = state.summary?.macro?.coverage?.fields || {};
    pills.innerHTML = Object.entries(fields).map(([k, info]) => {
      const pctTxt = info.pctile_ready && info.pctile !== null ? ` · 百分位 ${formatNum(info.pctile, 0)}%` : " · 不足60日不算百分位";
      const extraNote = k === "tmfRetailRatio" ? " (起2024-07)" : (k === "retailEqRatio" ? " (MTX+0.2×TMF)" : "");
      return `<span class="px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 font-mono">${escHtml(info.label)}${escHtml(extraNote)}：<strong>${escHtml(info.valid_days)}</strong>日${pctTxt}</span>`;
    }).join("");
  }

  function makeSettlementMarkerPlugin(rows, colorMuted) {
    return {
      id: "settlementMarkers",
      afterDatasetsDraw(chart) {
        const { ctx, chartArea, scales } = chart;
        if (!chartArea || !scales.x || !Array.isArray(rows)) return;
        ctx.save();
        ctx.strokeStyle = isDark() ? "rgba(251, 191, 36, 0.45)" : "rgba(217, 119, 6, 0.45)";
        ctx.fillStyle = colorMuted;
        ctx.setLineDash([3, 3]);
        ctx.lineWidth = 1;
        ctx.font = "600 9px sans-serif";
        ctx.textAlign = "center";
        for (let i = 0; i < rows.length; i++) {
          if (rows[i]?.is_settlement !== 1) continue;
          const px = scales.x.getPixelForValue(i);
          if (px < chartArea.left || px > chartArea.right) continue;
          ctx.beginPath(); ctx.moveTo(px, chartArea.top); ctx.lineTo(px, chartArea.bottom); ctx.stroke();
          ctx.fillText("結算", px, chartArea.top + 9);
        }
        ctx.restore();
      },
    };
  }

  function renderChipMacroChart() {
    renderMacroSlopeNote();
    if (typeof Chart === "undefined") return;
    const c = chartThemeColors();
    destroyChart("macro");
    const cv = document.getElementById("chipMacroChart");
    if (!cv) return;
    if (state.macroMode === "inst") {
      const tail = (state.summary?.recent_series || []).slice(-120);
      state.charts.macro = new Chart(cv.getContext("2d"), {
        data: { labels: tail.map((r) => r.d.slice(5)), datasets: [{ type: "bar", label: "三大法人估計(億)", data: tail.map((r) => r.inst_tot_yi), backgroundColor: tail.map((r) => (r.inst_tot_yi >= 0 ? c.up : c.down)), yAxisID: "y" }, { type: "line", label: "融資單日增減(張)", data: tail.map((r) => r.margin_lots_chg), borderColor: c.amber, borderWidth: 1.5, pointRadius: 0, yAxisID: "y1" }] },
        options: { responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false }, plugins: { legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } }, tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText } }, scales: { x: { ticks: { color: c.muted, maxTicksLimit: 10, font: { size: 10 } }, grid: { display: false } }, y: { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } }, y1: { position: "right", ticks: { color: c.amber, font: { size: 10 } }, grid: { display: false } } } },
      });
    } else if (state.macroMode === "maint") {
      const ms = (state.summary?.macro?.series || []).filter((r) => r.twseMaintRatio != null || r.otcMaintRatio != null);
      const changeDate = state.summary?.macro?.maint_regime?.change_date || MAINT_REGIME_CHANGE_DATE;
      const maintLinePlugin = {
        id: "maintThresholds",
        afterDatasetsDraw(chart) {
          const { ctx, chartArea, scales } = chart;
          if (!chartArea || !scales.y) return;
          ctx.save();
          // v2.2: 2027 新制實盤斷頭極端參考帶（130%～138%，對應舊制 140%～148%）
          const py138 = scales.y.getPixelForValue(138);
          const py130b = scales.y.getPixelForValue(130);
          if (py130b >= chartArea.top && py138 <= chartArea.bottom) {
            const topY = Math.max(chartArea.top, py138);
            const botY = Math.min(chartArea.bottom, py130b);
            ctx.fillStyle = isDark() ? "rgba(16, 185, 129, 0.10)" : "rgba(16, 185, 129, 0.12)";
            ctx.fillRect(chartArea.left, topY, chartArea.right - chartArea.left, Math.max(0, botY - topY));
          }
          for (const [val, txt, col] of [
            [138, "130%～138% 2027新制斷頭極端區（舊制140%～148%）", c.down],
            [166, "166% 偏熱警戒", c.up],
          ]) {
            const py = scales.y.getPixelForValue(val);
            if (py < chartArea.top || py > chartArea.bottom) continue;
            ctx.strokeStyle = col;
            ctx.setLineDash([5, 4]);
            ctx.lineWidth = 1.2;
            ctx.beginPath(); ctx.moveTo(chartArea.left, py); ctx.lineTo(chartArea.right, py); ctx.stroke();
            ctx.setLineDash([]);
            ctx.fillStyle = col;
            ctx.font = "600 10px sans-serif";
            ctx.textAlign = "left";
            ctx.fillText(txt, chartArea.left + 6, py - 4);
          }
          // v2.1: 2026/11/24 法定整戶追繳門檻 130% → 120% 階段切換階梯線
          const splitIdx = ms.findIndex((r) => r.d >= changeDate);
          const py130 = scales.y.getPixelForValue(130);
          const py120 = scales.y.getPixelForValue(120);
          ctx.strokeStyle = c.amber;
          ctx.fillStyle = c.amber;
          ctx.lineWidth = 1.8;
          ctx.setLineDash([6, 3]);
          if (splitIdx > 0 && scales.x) {
            const sx = scales.x.getPixelForValue(splitIdx);
            ctx.beginPath();
            ctx.moveTo(chartArea.left, py130);
            ctx.lineTo(sx, py130);
            ctx.lineTo(sx, py120);
            ctx.lineTo(chartArea.right, py120);
            ctx.stroke();
            // 垂直制度切換標線
            ctx.strokeStyle = isDark() ? "rgba(251, 191, 36, 0.55)" : "rgba(217, 119, 6, 0.55)";
            ctx.lineWidth = 1.1;
            ctx.setLineDash([2, 3]);
            ctx.beginPath(); ctx.moveTo(sx, chartArea.top); ctx.lineTo(sx, chartArea.bottom); ctx.stroke();
            ctx.setLineDash([]);
            ctx.font = "700 10px sans-serif";
            ctx.textAlign = "left";
            ctx.fillText("舊制追繳 130%", chartArea.left + 6, py130 - 4);
            ctx.textAlign = "right";
            ctx.fillText("11/24新制追繳 120%", chartArea.right - 6, py120 - 4);
            ctx.textAlign = "center";
            ctx.fillText("11/24 130%→120%", Math.min(chartArea.right - 46, Math.max(chartArea.left + 46, sx)), chartArea.top + 11);
          } else {
            const isNewOnly = splitIdx === 0;
            const py = isNewOnly ? py120 : py130;
            const lbl = isNewOnly ? "120% 法定追繳門檻（2026/11/24新制）" : "130% 法定追繳門檻（舊制）";
            if (py >= chartArea.top && py <= chartArea.bottom) {
              ctx.beginPath(); ctx.moveTo(chartArea.left, py); ctx.lineTo(chartArea.right, py); ctx.stroke();
              ctx.setLineDash([]);
              ctx.font = "700 10px sans-serif";
              ctx.textAlign = "left";
              ctx.fillText(lbl, chartArea.left + 6, py - 4);
            }
          }
          ctx.restore();
        },
      };
      state.charts.macro = new Chart(cv.getContext("2d"), {
        type: "line",
        data: {
          labels: ms.map((r) => r.d.slice(5)),
          datasets: [
            { label: "上市融資維持率(%)", data: ms.map((r) => r.twseMaintRatio), borderColor: c.up, borderWidth: 2.2, pointRadius: 1, spanGaps: true },
            { label: "上櫃融資維持率(%)", data: ms.map((r) => r.otcMaintRatio), borderColor: c.sky, borderWidth: 1.8, pointRadius: 1, spanGaps: true },
          ],
        },
        options: {
          responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
          plugins: { legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } }, tooltip: { backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText } },
          scales: { x: { ticks: { color: c.muted, maxTicksLimit: 10, font: { size: 10 } }, grid: { display: false } }, y: { suggestedMin: 115, suggestedMax: 185, ticks: { color: c.muted, font: { size: 10 }, callback: (v) => `${v}%` }, grid: { color: c.grid } } },
        },
        plugins: [maintLinePlugin],
      });
    } else if (state.macroMode === "futures") {
      const ms = state.summary?.macro?.series || [];
      state.charts.macro = new Chart(cv.getContext("2d"), {
        type: "line", data: { labels: ms.map((r) => r.d.slice(5)), datasets: [{ label: "外資台指期未平倉(口)", data: ms.map((r) => r.txForeignOiNet), borderColor: c.up, borderWidth: 2, pointRadius: 1.2, spanGaps: false }, { label: "十大特法近月(口)", data: ms.map((r) => r.top10SpecNearNet), borderColor: c.sky, borderWidth: 2, pointRadius: 1.2, spanGaps: false }] },
        options: {
          responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } },
            tooltip: {
              backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText,
              callbacks: { title: (items) => { const idx = items?.[0]?.dataIndex; const row = ms[idx]; return row ? `${row.d}${row.is_settlement === 1 ? " (台指期結算換約日)" : ""}` : ""; } },
            },
          },
          scales: { x: { ticks: { color: c.muted, maxTicksLimit: 10, font: { size: 10 } }, grid: { display: false } }, y: { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } } },
        },
        plugins: [makeSettlementMarkerPlugin(ms, c.amber)],
      });
    } else {
      const ms = state.summary?.macro?.series || [];
      state.charts.macro = new Chart(cv.getContext("2d"), {
        type: "line",
        data: {
          labels: ms.map((r) => r.d.slice(5)),
          datasets: [
            { label: "大小微台綜合散戶比(MTX+0.2×TMF %)", data: ms.map((r) => r.retailEqRatio), borderColor: "#a855f7", borderWidth: 2.3, pointRadius: 1.2, spanGaps: false, yAxisID: "y" },
            { label: "小台散戶多空比(%)", data: ms.map((r) => r.mtxRetailRatio), borderColor: c.amber, borderWidth: 1.6, pointRadius: 1, spanGaps: false, yAxisID: "y" },
            { label: "微台散戶多空比(%)", data: ms.map((r) => r.tmfRetailRatio), borderColor: c.sky, borderWidth: 1.6, pointRadius: 1, spanGaps: false, yAxisID: "y" },
            { label: "外資 Call(億)", data: ms.map((r) => r.txoForeignCallValYi), borderColor: c.up, borderWidth: 1.4, pointRadius: 1, spanGaps: false, yAxisID: "y1" },
            { label: "外資 Put(億)", data: ms.map((r) => r.txoForeignPutValYi), borderColor: c.down, borderWidth: 1.4, pointRadius: 1, spanGaps: false, yAxisID: "y1" },
          ],
        },
        options: {
          responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { labels: { color: c.text, boxWidth: 10, font: { size: 11 } } },
            tooltip: {
              backgroundColor: c.tooltipBg, borderColor: c.tooltipBorder, borderWidth: 1, titleColor: c.tooltipText, bodyColor: c.tooltipText,
              callbacks: { title: (items) => { const idx = items?.[0]?.dataIndex; const row = ms[idx]; return row ? `${row.d}${row.is_settlement === 1 ? " (台指期結算換約日)" : ""}` : ""; } },
            },
          },
          scales: { x: { ticks: { color: c.muted, maxTicksLimit: 10, font: { size: 10 } }, grid: { display: false } }, y: { ticks: { color: c.muted, font: { size: 10 }, callback: (v) => `${v}%` }, grid: { color: c.grid } }, y1: { position: "right", ticks: { color: c.up, font: { size: 10 } }, grid: { display: false } } },
        },
        plugins: [makeSettlementMarkerPlugin(ms, c.amber)],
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
    const refDate = resolveEventRefDate(state.summary?.trade_date);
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

  /* ---------------- v2.3 一鍵複製「投資長晨會／每週覆盤」報告 Prompt ---------------- */
  function _bpFmt(v, digits = 2, signed = false, suffix = "") {
    if (v === null || v === undefined || v === "" || !Number.isFinite(Number(v))) return "N/A";
    const n = Number(v);
    const sign = signed && n > 0 ? "+" : "";
    return `${sign}${n.toFixed(digits)}${suffix}`;
  }

  function _bpInt(v, signed = false, suffix = "") {
    if (v === null || v === undefined || v === "" || !Number.isFinite(Number(v))) return "N/A";
    const n = Math.round(Number(v));
    const sign = signed && n > 0 ? "+" : "";
    return `${sign}${n.toLocaleString("en-US")}${suffix}`;
  }

  function _bpTopThemes(list, limit = 5) {
    const arr = Array.isArray(list) ? list : [];
    const ranked = arr
      .filter((x) => x && (x.short5?.quad === "leading" || x.short5?.quad === "improving" || x.swing20?.quad === "leading" || x.swing20?.quad === "improving"))
      .sort((a, b) => (Number(b.turnover_share_delta_5d ?? 0) - Number(a.turnover_share_delta_5d ?? 0)) || (Number(b.lu_cnt ?? 0) - Number(a.lu_cnt ?? 0)))
      .slice(0, limit);
    const pick = ranked.length ? ranked : arr.slice(0, limit);
    if (!pick.length) return "  - N/A";
    return pick.map((x) => {
      const q5 = x.short5?.quad || x.swing20?.quad || "N/A";
      return `  - ${x.name || "N/A"}｜象限 ${q5}｜漲停 ${_bpInt(x.lu_cnt)}｜成交佔比 ${_bpFmt(x.turnover_share_pct, 1, false, "%")}（5日 ${_bpFmt(x.turnover_share_delta_5d, 2, true, "pp")}）｜籌碼標籤：${x.chip_tag_label || "一般"}｜VIP聰明錢 ${_bpFmt(x.vip_smart_net_yi, 2, true, "億")}`;
    }).join("\n");
  }

  function _bpCollectTagStocks(summary) {
    const seen = new Set();
    const notices = [];
    const disposals = [];
    const releases = [];
    const pools = [
      ...(Array.isArray(summary?.streak_leaders) ? summary.streak_leaders : []),
      ...(Array.isArray(summary?.first_board_top15) ? summary.first_board_top15 : []),
      ...(Array.isArray(summary?.broken_board_top15) ? summary.broken_board_top15 : []),
      ...(Array.isArray(summary?.vip?.dump_watchlist) ? summary.vip.dump_watchlist : []),
    ];
    for (const item of pools) {
      if (!item || !item.code) continue;
      const key = `${item.code}:${item.dp || ""}:${item.nt || 0}`;
      if (seen.has(key)) continue;
      seen.add(key);
      const label = `${item.code} ${item.name || ""}`.trim();
      if (item.dp === "release") releases.push(`${label}${item.dp_end ? `(${item.dp_end}出關)` : ""}`);
      else if (item.dp === "active" || item.dp === "enter" || item.is_disposal) disposals.push(`${label}${item.dp_end ? `(~${item.dp_end})` : ""}`);
      if (item.nt) notices.push(label);
    }
    return {
      notices: notices.length ? notices.slice(0, 12).join("、") : "N/A",
      disposals: disposals.length ? disposals.slice(0, 12).join("、") : "N/A",
      releases: releases.length ? releases.slice(0, 10).join("、") : "N/A",
    };
  }

  function buildMacroBriefingPrompt(summary) {
    const s = (summary && typeof summary === "object") ? summary : {};
    const dt = s.trade_date || "N/A";
    const pg = s.position_guide || {};
    const pb = s.playbook || {};
    const lt = s.latest || {};
    const tw = s.historical_twins?.summary || {};
    const mac = s.macro || {};
    const usm = mac.us_market || {};
    const oh = mac.us_cond_matrix?.overnight_hint || {};
    const m2d = oh.matched_2d_cell || {};
    const bleed = oh.bleed_warning || {};
    const fs = mac.futures_slopes || {};
    const fm = fs.metrics || {};
    const mr = mac.maint_regime || {};
    const cf = mac.coverage?.fields || {};
    const sbl = mac.sbl_summary || {};
    const micro = s.microstructure || {};
    const hbn = micro.high_board_nuke || {};
    const pf = micro.promotion_funnel || {};
    const lb = micro.loss_bleed_turnaround || {};
    const vip = s.vip || {};
    const ml = s.mainline || {};
    const dumpList = Array.isArray(vip.dump_watchlist) ? vip.dump_watchlist.slice(0, 10) : [];
    const usSyms = Array.isArray(usm.symbols) ? usm.symbols.slice(0, 7) : [];
    const evs = Array.isArray(s.events_upcoming) ? s.events_upcoming.slice(0, 10) : [];
    const tags = _bpCollectTagStocks(s);

    const breakdownLines = (Array.isArray(pb.temp_breakdown) && pb.temp_breakdown.length)
      ? pb.temp_breakdown.map((b) => `  - ${b.label || b.key || "N/A"}（權重 ${b.weight_pct ?? "N/A"}%）：${b.raw_display || "N/A"} → 得分 ${_bpFmt(b.score, 1)}（加權 ${_bpFmt(b.weighted_pts, 2)}）`).join("\n")
      : "  - N/A";

    const usLines = usSyms.length
      ? usSyms.map((u) => `${u.short || u.symbol || "N/A"} ${_bpFmt(u.changePct, 2, true, "%")}`).join("｜")
      : "N/A";

    const dumpLines = dumpList.length
      ? dumpList.map((d, i) => `  ${i + 1}. ${d.code || "N/A"} ${d.name || ""}｜${d.risk_tier_label || d.risk_tier || "N/A"}｜純14買超 ${_bpFmt(d.dt_pure_net_yi, 2, true, "億")}｜純佔總量 ${_bpFmt(d.dt_pure_vol_share_pct, 1, false, "%")}｜振幅 ${_bpFmt(d.amplitude_pct, 1, false, "%")}｜聰明錢 ${_bpFmt(d.smart_net_yi, 2, true, "億")}`).join("\n")
      : "  - N/A";

    const evLines = evs.length
      ? evs.map((e) => `  - ${e.date || "N/A"}（倒數 ${_bpInt(e.trading_days, false, " 交易日")}）｜${e.title || "N/A"}｜${e.note || ""}`).join("\n")
      : "  - N/A";

    const recentTail = (Array.isArray(s.recent_series) ? s.recent_series.slice(-10) : []);
    const tailStr = recentTail.length
      ? recentTail.map((r) => `${(r.d || "").slice(5)}(水溫${_bpFmt(r.temp_ema3 ?? r.temp, 1)}/20MA${_bpFmt(r.pct_ma20, 1)}%)`).join(" → ")
      : "N/A";

    return [
      `你現在是【外資首席策略師 × 台股自營交易長】，請依據下方「已驗證官方量化硬數據」（基準交易日：${dt}），撰寫一份機構級《台股盤前晨會／每週策略備忘錄》。`,
      `嚴格紀律：只能引用下方提供的真實數字，缺值請誠實寫「N/A」，禁止自行杜撰價格、籌碼或目標價；所有顏色規範遵守台股「紅漲／買超、綠跌／賣超」。`,
      ``,
      `━━━━━━━━━━━━━━━━━━━━`,
      `【已驗證官方硬數據包（基準日：${dt}）】`,
      `━━━━━━━━━━━━━━━━━━━━`,
      ``,
      `1. 2027 四階倉位紅綠燈（position_guide）`,
      `- 檔位：${pg.label || "N/A"}（tier=${pg.tier || "N/A"}）｜建議倉位：${pg.pct_label || "N/A"}｜上限檔數：${pg.max_slots ?? "N/A"} 檔`,
      `- TAIEX vs 20MA：${_bpFmt(pg.taiex_vs_ma20, 2, true, "%")}｜vs 60MA：${_bpFmt(pg.taiex_vs_ma60, 2, true, "%")}｜20MA寬度：${_bpFmt(lt.pct_ma20, 1, false, "%")}`,
      `- 斷頭反核破格解鎖（capitulation_override）：${pg.capitulation_override ? `是（${pg.override_note || ""}）` : "否"}`,
      `- 系統判定理由：${pg.reason || "N/A"}`,
      ``,
      `2. 5 因子動能水溫與 7 維歷史鏡像`,
      `- 水溫：${_bpFmt(pb.temperature, 1)} / 100｜EMA3：${_bpFmt(pb.temp_ema3, 1)}（5日 ${_bpFmt(pb.temp_ema3_delta_5d ?? pb.temp_delta_5d, 1, true)}）｜階段：${pb.stage_label || pb.stage || "N/A"}｜空頭降階 bear_override：${pb.bear_override ? "是" : "否"}`,
      `- 近 10 日水溫與寬度軌跡：${tailStr}`,
      breakdownLines,
      `- 7 維歷史鏡像（n=${tw.count ?? "N/A"}）：平均 T+1 漲停 ${_bpFmt(tw.avg_t1_lu_ret, 2, true, "%")}｜T+3 ${_bpFmt(tw.avg_t3_lu_ret, 2, true, "%")}（勝率 ${_bpFmt(tw.t3_win_rate, 1, false, "%")}）｜T+5 ${_bpFmt(tw.avg_t5_lu_ret, 2, true, "%")}`,
      ``,
      `3. 隔夜美股 7 標的連假累計報酬 × 2D 條件勝率矩陣`,
      `- 美股快照：${usLines}`,
      `- 休市累計天數：${oh.us_bars_accumulated ?? "N/A"} 日｜SOX ${_bpFmt(oh.sox_pct, 2, true, "%")}｜TSM ADR ${_bpFmt(oh.tsm_pct, 2, true, "%")}｜IXIC ${_bpFmt(oh.ixic_pct, 2, true, "%")}｜VIX ${_bpFmt(oh.vix, 2)}`,
      `- 2D 命中桶：${m2d.temp_label || oh.temp_state_label || "N/A"} × ${m2d.us_label || oh.us_scenario_2d || "N/A"}（n=${m2d.n ?? oh.n ?? "N/A"}）｜預期開盤 ${_bpFmt(m2d.avg_gap ?? oh.avg_gap, 2, true, "%")}｜過去開高收黑率 ${_bpFmt(m2d.black_k_rate ?? oh.black_k_rate, 1, false, "%")}｜昨漲停悶殺率 ${_bpFmt(m2d.prev_lu_stifle ?? oh.prev_lu_stifle, 1, false, "%")}`,
      `- 拉積盤抽血預警：${bleed.active ? `⚠️ 觸發（${bleed.title || bleed.level}）：${bleed.detail || ""}` : "未觸發"}`,
      ``,
      `4. 4 年期權散戶、962 日官方融資維持率與借券`,
      `- 外資台指期未平倉：${_bpInt(fm.txForeignOiNet?.latest, false, " 口")}（5日 ${_bpInt(fm.txForeignOiNet?.raw_5d_chg, true, " 口")}｜結算後純斜率 ${_bpInt(fm.txForeignOiNet?.clean_post_settle_chg, true, " 口")}）`,
      `- 小台＋0.2×微台綜合散戶比：${_bpFmt(fm.retailEqRatio?.latest, 2, false, "%")}（微台當量佔比 ${_bpFmt(fs.tmf_eq_share_pct, 1, false, "%")}｜5日 ${_bpFmt(fm.retailEqRatio?.raw_5d_chg, 2, true, "pp")}｜結算後 ${_bpFmt(fm.retailEqRatio?.clean_post_settle_chg, 2, true, "pp")}）｜跨結算日：${fs.crosses_settlement ? "是" : "否"}`,
      `- 官方融資維持率（2026/11/24 新制法定追繳 120%，2027 斷頭極端區 130%～138%）：上市 ${_bpFmt(mr.latest_twse, 2, false, "%")}｜上櫃 ${_bpFmt(mr.latest_otc, 2, false, "%")}｜全市場 ${_bpFmt(mr.latest_all, 2, false, "%")}｜百分位 ${_bpFmt(cf.twseMaintRatio?.pctile, 0, false, "%")}｜距 120% 追繳緩衝 ${_bpFmt(mr.buffer_to_call_pp, 2, true, "pp")}`,
      `- 外資借券水位（${sbl.latest_date || "N/A"}，累積 ${sbl.valid_days ?? "N/A"} 日）：餘額 ${_bpInt(sbl.latest_balance_lots, false, " 張")}｜單日 ${_bpInt(sbl.latest_chg_lots, true, " 張")}｜連續方向 ${sbl.streak_dir || "N/A"}（${sbl.streak_days ?? "N/A"} 日）`,
      ``,
      `5. 3 軌資金輪動（官方 35 產業 ＆ 25 條動能次題材）`,
      `- 主線定調：${ml.label || "N/A"}｜HHI ${_bpFmt(ml.hhi, 1)}｜Top 3 佔比 ${_bpFmt(ml.top3_share_pct, 1, false, "%")}`,
      `- 官方 35 產業領先／改善 Top 5：`,
      _bpTopThemes(s.sectors, 5),
      `- 25 條細分次題材領先／改善 Top 5（編輯參考分類）：`,
      _bpTopThemes(s.subthemes, 5),
      ``,
      `6. 鎖漲微結構、純 14 家隔日沖高危 Top 10 ＆ 注意處置`,
      `- 漲停 ${_bpInt(lt.lu)}｜跌停 ${_bpInt(lt.ld)}｜炸板 ${_bpInt(lt.broken)}｜封板率 ${_bpFmt(lt.lock_rate, 1, false, "%")}｜最高連板：有效 ${_bpInt(lt.max_streak)}（名義 ${_bpInt(lt.max_streak_raw)}）`,
      `- 晉級漏斗：1→2 板 ${_bpFmt(pf.latest?.p12 ?? lt.promo_1to2_rate, 1, false, "%")}｜2→3 板 ${_bpFmt(pf.latest?.p23 ?? lt.promo_2to3_rate, 1, false, "%")}｜3+ 板 ${_bpFmt(pf.latest?.p3p ?? lt.promo_3plus_rate, 1, false, "%")}`,
      `- 高標核按鈕：昨日 ≥3 板基數 ${_bpInt(hbn.today_base)}｜核殺 ${_bpInt(hbn.today_nuke_cnt)}｜續板 ${_bpInt(hbn.today_cont_cnt)}｜20日核按鈕率 ${_bpFmt(hbn.avg20_nuke_rate, 1, false, "%")}`,
      `- 虧錢止血領先指標：${lb.bleed_label || "N/A"}｜當日炸板修復率 ${_bpFmt(lb.today?.broken_repair_rate, 1, false, "%")}（5日 ${_bpFmt(lb.ma5?.broken_repair_rate, 1, false, "%")}）｜跌停反核率 ${_bpFmt(lb.today?.ld_antinuke_rate, 1, false, "%")}（5日 ${_bpFmt(lb.ma5?.ld_antinuke_rate, 1, false, "%")}）`,
      `- 明日 09:00 純 14 家隔日沖高危 Top 10（紅燈孤軍 vs 黃燈接力）：`,
      dumpLines,
      `- 最新注意股：${tags.notices}`,
      `- 處置中：${tags.disposals}`,
      `- 明日出關：${tags.releases}`,
      ``,
      `7. 未來 14 天台美重大事件日曆`,
      evLines,
      ``,
      `━━━━━━━━━━━━━━━━━━━━`,
      `【報告輸出規格（嚴格遵守）】`,
      `━━━━━━━━━━━━━━━━━━━━`,
      `請以《台股盤前晨會／每週策略備忘錄》結構，完整輸出 **7 大章節**：`,
      `① 總倉位指令與一句話定調（對應 2027 四階倉位紅綠燈與上限檔數）`,
      `② 美股連假累計與拉積盤抽血劇本（含開高收黑率與權值／中小型應對）`,
      `③ 情緒水溫、均線寬度、120% 新制融資維持率與止血領先訊號`,
      `④ 期權外資與大小微台綜合散戶跨結算純斜率解讀`,
      `⑤ 25 條次題材資金主線與必須避開的退潮族群`,
      `⑥ 明日 09:00 純 14 家隔日沖倒貨與高標注意／處置攻防表`,
      `⑦ 交易員今日／本週行動紅綠燈清單與明確禁忌（含事件避雷）`,
      ``,
      `【必須內建 4 張數據視覺化圖表】`,
      `1. 水溫與寬度雙軌圖（EMA3 水溫 vs 20MA 寬度）`,
      `2. 美股情境勝率圖（2D 命中桶開高收黑／悶殺率對照）`,
      `3. 次題材輪動熱度圖（5 日成交比重變化與漲停家數）`,
      `4. 明日 09:00 純隔日沖風險分佈圖（紅燈孤軍 vs 黃燈接力純買超與佔量%）`,
      ``,
      `【跨 AI 環境自適應成檔協議】`,
      `- 若你在 Claude Artifacts 或 Gemini Canvas：請直接輸出「單檔 Quiet Luxury 淺色紙本可列印 PDF HTML」（背景 #F6F5F1、卡片 #FFFFFF、邊框 #E6E4DD、主字 #141518、紅漲 #B91C1C、綠跌 #15803D，並內建深／淺色主題切換鈕），圖表強制優先使用原生內嵌 <svg>（避免手機列印 PDF 空白），含 @media print 分頁優化；列印按鈕須偵測是否處於受限 iframe 沙盒，若受限則顯示頁內提示（禁用 alert）引導複製 HTML 並貼至 https://traderdreamk.github.io/tw-fundamental-lab/report-pdf.html 轉存 PDF。`,
      `- 若你在 ChatGPT：請用 Python 產生並提供上述單檔 HTML 報告供使用者直接下載。`,
      `- 若在純文字環境：請先輸出精煉 Markdown 7 大章節，再附上完整單檔 HTML 原始碼供另存瀏覽。`,
    ].join("\n");
  }

  function bindControls() {
    document.getElementById("themeToggleBtn")?.addEventListener("click", () => applyTheme(isDark() ? "light" : "dark"));
    document.getElementById("copyBriefingPromptBtn")?.addEventListener("click", async () => {
      const btn = document.getElementById("copyBriefingPromptBtn");
      const promptText = buildMacroBriefingPrompt(state.summary);
      const ok = await copyTextSafe(promptText);
      showToast(ok ? `已複製晨會／週報 Prompt（共 ${promptText.length.toLocaleString("en-US")} 字），可貼至 AI 生成報告` : "瀏覽器拒絕剪貼簿存取，請確認權限");
      if (btn && typeof btn.focus === "function") btn.focus();
    });
    document.getElementById("premarketToggleBtn")?.addEventListener("click", () => setPremarketOpen(!state.premarketOpen));
    document.getElementById("premarketCloseBtn")?.addEventListener("click", () => {
      setPremarketOpen(false);
      const todayTw = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10);
      safeSetPulseStorage("tw_pulse_premarket_dismissed", todayTw);
    });

    document.getElementById("sentimentScaleBtn")?.addEventListener("click", () => {
      state.sentimentFullScale = !state.sentimentFullScale;
      renderSentimentCharts();
    });
    document.getElementById("breadthScaleBtn")?.addEventListener("click", () => {
      state.breadthFullScale = !state.breadthFullScale;
      renderBreadthCharts();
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

    setPillActive(".rscope-btn", "data-rscope", state.rrgScope);
    document.querySelectorAll(".rscope-btn").forEach((btn) => btn.addEventListener("click", () => {
      state.rrgScope = btn.getAttribute("data-rscope");
      setPillActive(".rscope-btn", "data-rscope", state.rrgScope);
      renderRrgSection(); renderRrgChart();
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
      const scope = target?.getAttribute?.("data-sector-scope") || null;
      if (sid !== null && sid !== undefined && sid !== "") openSectorDrawer(sid, scope);
    });

    const dlg = document.getElementById("sectorDrawer");
    if (dlg && typeof HTMLDialogElement !== "undefined" && !("closedBy" in HTMLDialogElement.prototype)) {
      const outside = (ev) => { const r = dlg.getBoundingClientRect(); return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom; };
      let pressedOut = false;
      dlg.addEventListener("pointerdown", (ev) => { pressedOut = outside(ev); });
      dlg.addEventListener("pointerup", (ev) => { if (pressedOut && outside(ev)) dlg.close(); });
    }
  }

  function applyDeepLink(searchStr) {
    const dl = parseUrlDeepLink(searchStr);
    if (dl.date && (state.summary?.recent_series || []).some((r) => r.d === dl.date)) {
      state.replayDate = dl.date === state.summary.trade_date ? "" : dl.date;
      const sel = document.getElementById("replayDateSelect");
      if (sel) sel.value = dl.date;
      renderPlaybook(); renderSentimentSection(); renderBreadthSection();
    }
    if (dl.premarket) setPremarketOpen(true);
    if (dl.sector) openSectorDrawer(dl.sector, null);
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

    if (typeof window !== "undefined" && window.location?.search) {
      applyDeepLink(window.location.search);
    }

    const liveUs = await fetchLiveUsMacro();
    if (liveUs) { state.usMacroLive = liveUs; state.usMacroSource = "主站即時快照"; renderUsMarket(); }
  }

  if (typeof document !== "undefined" && document.addEventListener) {
    document.addEventListener("DOMContentLoaded", init);
  }

  globalThis.__TW_PULSE_TEST_API__ = {
    APP_VERSION, LOW_SAMPLE_THRESHOLD, MAINT_REGIME_CHANGE_DATE, FUND_BASE, CHIP_TAG_CLS,
    escHtml, safeHttpUrl, safeGetStorage, safeSetPulseStorage,
    classifyQuadrant, computeCountdownEvents, resolveEventRefDate, selectUpcomingEvents,
    buildPersonalEcoSummary, formatNum, formatPct, twColorClass, getStageMeta,
    formatCopyCodes, isTaiwanPremarketWindow, buildPremarketBrief,
    buildReplaySnapshot, resolveRrgLabelPositions, softClipSeries,
    fundamentalBadgeHtml, noticeDisposalBadgeHtml, lowSampleBadgeHtml,
    mapTempState3, classifyUsScenario2d, evaluatePremarketBleedWarning, evaluateDataFreshness,
    POSITION_GUIDE_META, formatPositionGuideView, buildMacroBriefingPrompt,
    parseUrlDeepLink, loadPulseData, decodeLongRows, fetchLiveUsMacro,
    _getState: () => state,
  };
})();
