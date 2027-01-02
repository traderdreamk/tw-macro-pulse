import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");

const indexHtml = fs.readFileSync(path.join(ROOT, "index.html"), "utf8");
const appJs = fs.readFileSync(path.join(ROOT, "assets/app.js"), "utf8");
const demoJs = fs.readFileSync(path.join(ROOT, "assets/demo_bundle.js"), "utf8");
const robotsTxt = fs.readFileSync(path.join(ROOT, "robots.txt"), "utf8");
const manifestJson = JSON.parse(fs.readFileSync(path.join(ROOT, "manifest.json"), "utf8"));
const reqTxt = fs.readFileSync(path.join(ROOT, "requirements.txt"), "utf8");
const workflowYml = fs.readFileSync(path.join(ROOT, ".github/workflows/daily_pulse.yml"), "utf8");
const backfillYml = fs.readFileSync(path.join(ROOT, ".github/workflows/backfill_macro.yml"), "utf8");
const agentsMd = fs.readFileSync(path.join(ROOT, "AGENTS.md"), "utf8");
const memoryMd = fs.readFileSync(path.join(ROOT, "PROJECT_MEMORY.md"), "utf8");
const readmeMd = fs.readFileSync(path.join(ROOT, "README.md"), "utf8");

function loadAppSandbox(storageSeed = {}) {
  const store = new Map(Object.entries(storageSeed));
  const writes = [];
  const noop = () => {};
  const makeEl = () => ({
    className: "",
    textContent: "",
    innerHTML: "",
    value: "",
    checked: false,
    style: {},
    open: false,
    classList: { add: noop, remove: noop, toggle: noop, contains: () => false },
    addEventListener: noop,
    querySelectorAll: () => [],
    getAttribute: () => "",
    setAttribute: noop,
    getContext: () => ({}),
  });
  const doc = {
    documentElement: { classList: { add: noop, remove: noop, contains: () => true } },
    getElementById: () => makeEl(),
    querySelector: () => makeEl(),
    querySelectorAll: () => [],
    addEventListener: noop,
    createElement: () => makeEl(),
  };
  const sandbox = {
    console, Math, Date, Number, String, Boolean, Array, Object, Set, Map, URL, URLSearchParams, JSON,
    setTimeout, clearTimeout,
    AbortController: class { constructor() { this.signal = {}; } abort() {} },
    window: {},
    document: doc,
    localStorage: {
      getItem: (k) => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => { writes.push([k, v]); store.set(k, v); },
    },
    fetch: async () => ({ ok: false }),
    Chart: undefined,
    lucide: undefined,
  };
  sandbox.globalThis = sandbox;
  sandbox.window = sandbox;
  vm.runInNewContext(demoJs, sandbox, { filename: "assets/demo_bundle.js" });
  vm.runInNewContext(appJs, sandbox, { filename: "assets/app.js" });
  return { api: sandbox.__TW_PULSE_TEST_API__, store, writes, win: sandbox };
}

test("index.html has zero duplicate element IDs", () => {
  const ids = [...indexHtml.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]);
  assert.ok(ids.length >= 70, `Expected >=70 IDs in v2.0, got ${ids.length}`);
  const counts = new Map();
  for (const id of ids) counts.set(id, (counts.get(id) || 0) + 1);
  const dups = [...counts.entries()].filter(([, c]) => c > 1);
  assert.deepEqual(dups, [], `Duplicate IDs: ${JSON.stringify(dups)}`);
});

test("all getElementById targets in assets/app.js exist in index.html", () => {
  const htmlIds = new Set([...indexHtml.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]));
  const jsIds = [...new Set([...appJs.matchAll(/getElementById\(\s*["']([^"']+)["']\s*\)/g)].map((m) => m[1]))];
  assert.ok(jsIds.length >= 45, `Expected >=45 getElementById refs, got ${jsIds.length}`);
  const missing = jsIds.filter((id) => !htmlIds.has(id));
  assert.deepEqual(missing, [], `Missing HTML IDs: ${JSON.stringify(missing)}`);
});

test("privacy meta tags and robots.txt disallow crawlers", () => {
  assert.match(indexHtml, /name="robots"\s+content="noindex,\s*nofollow,\s*noarchive,\s*nosnippet"/i);
  assert.match(indexHtml, /name="googlebot"\s+content="noindex,\s*nofollow,\s*noarchive,\s*nosnippet"/i);
  assert.match(indexHtml, /name="referrer"\s+content="no-referrer"/i);
  assert.match(robotsTxt, /User-agent:\s*\*/i);
  assert.match(robotsTxt, /Disallow:\s*\//i);
});

test("no native alert/confirm/prompt dialogs in assets/app.js", () => {
  const stripped = appJs.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
  const hits = [...stripped.matchAll(/(?<![\w.])(alert|confirm|prompt)\s*\(/g)].map((m) => m[0]);
  assert.deepEqual(hits, [], `Forbidden dialogs: ${JSON.stringify(hits)}`);
});

test("no inline onclick handlers in index.html or assets/app.js", () => {
  assert.doesNotMatch(indexHtml, /\bonclick\s*=/i);
  assert.doesNotMatch(appJs, /\bonclick\s*=/i);
});

test("no GitHub repo or Actions links exposed in UI", () => {
  assert.doesNotMatch(indexHtml, /https?:\/\/github\.com\//i);
  assert.doesNotMatch(appJs, /https?:\/\/github\.com\//i);
});

test("all target=_blank anchors include rel=noopener noreferrer", () => {
  const tags = [...indexHtml.matchAll(/<a\b[^>]*target=["']_blank["'][^>]*>/gi)].map((m) => m[0]);
  assert.ok(tags.length >= 3, "Expected 3 sister site target=_blank links");
  for (const tag of tags) {
    assert.match(tag, /rel=["'][^"']*noopener[^"']*noreferrer[^"']*["']/i, `Missing rel on: ${tag}`);
  }
});

test("4-site ecosystem switcher bar links to all three sister sites", () => {
  assert.match(indexHtml, /https:\/\/traderdreamk\.github\.io\/tw-stock-screener\//);
  assert.match(indexHtml, /https:\/\/traderdreamk\.github\.io\/tw-backtest-lab\//);
  assert.match(indexHtml, /https:\/\/traderdreamk\.github\.io\/tw-fundamental-lab\//);
  assert.match(indexHtml, /aria-current="page"/);
});

test("pinned CDN versions match ecosystem specification", () => {
  assert.match(indexHtml, /cdn\.tailwindcss\.com\/3\.4\.17/);
  assert.match(indexHtml, /chart\.js@4\.4\.1\/dist\/chart\.umd\.min\.js/);
  assert.match(indexHtml, /lucide@0\.460\.0\/dist\/umd\/lucide\.min\.js/);
});

test("all chart canvases sit inside fixed-height containers and use maintainAspectRatio false", () => {
  const canvasIds = [...indexHtml.matchAll(/<canvas\s+id="([^"]+)"/g)].map((m) => m[1]);
  assert.ok(canvasIds.length >= 6, `Expected >=6 charts, got ${canvasIds.length}`);
  const ratioFalseCount = (appJs.match(/maintainAspectRatio:\s*false/g) || []).length;
  assert.ok(ratioFalseCount >= canvasIds.length, `Expected >=${canvasIds.length} maintainAspectRatio: false, got ${ratioFalseCount}`);
});

test("sectorDrawer uses mobile 100dvh flex layout and responsive scroll-margin-top", () => {
  assert.match(indexHtml, /#sectorDrawer\[open\][\s\S]*?display:\s*flex/);
  assert.match(indexHtml, /height:\s*100dvh/);
  assert.match(indexHtml, /env\(safe-area-inset-top/);
  assert.match(indexHtml, /env\(safe-area-inset-bottom/);
  assert.match(indexHtml, /flex-1 min-h-0[\s\S]*?overflow-y-auto overscroll-contain/);
  assert.match(indexHtml, /scroll-margin-top:\s*152px/);
  assert.match(indexHtml, /scroll-margin-top:\s*112px/);
});

test("escHtml neutralizes script injection and attribute breakouts", () => {
  const { api } = loadAppSandbox();
  const out = api.escHtml(`<script>alert("x'&")</script>`);
  assert.equal(out, "&lt;script&gt;alert(&quot;x&#39;&amp;&quot;)&lt;/script&gt;");
});

test("safeHttpUrl permits http/https and blocks javascript/data schemes", () => {
  const { api } = loadAppSandbox();
  assert.equal(api.safeHttpUrl("https://traderdreamk.github.io/tw-fundamental-lab/?code=2330"), "https://traderdreamk.github.io/tw-fundamental-lab/?code=2330");
  assert.equal(api.safeHttpUrl("javascript:alert(1)"), "#");
  assert.equal(api.safeHttpUrl("data:text/html,<script>alert(1)</script>"), "#");
  assert.equal(api.safeHttpUrl(""), "#");
});

test("parseUrlDeepLink whitelists sector, date, and premarket and strips XSS", () => {
  const { api } = loadAppSandbox();
  const ok = api.parseUrlDeepLink("?sector=通信網路業&date=2026-12-23&premarket=1");
  assert.equal(ok.sector, "通信網路業");
  assert.equal(ok.date, "2026-12-23");
  assert.equal(ok.premarket, true);

  const bad = api.parseUrlDeepLink("?sector=<script>x</script>&date=2026/12/23&premarket=no");
  assert.doesNotMatch(bad.sector, /[<>]/);
  assert.equal(bad.date, "");
  assert.equal(bad.premarket, false);
});

test("localStorage write guard allows tw_pulse_* and blocks sister keys", () => {
  const { api, writes } = loadAppSandbox();
  assert.equal(api.safeSetPulseStorage("tw_pulse_theme", "light"), true);
  assert.deepEqual(writes, [["tw_pulse_theme", "light"]]);
  assert.throws(() => api.safeSetPulseStorage("tw_v25_theme", "light"), /Forbidden localStorage write/);
  assert.throws(() => api.safeSetPulseStorage("tw_lab_theme", "dark"), /Forbidden localStorage write/);
});

test("static audit confirms assets/app.js never writes tw_v* or tw_lab_* and drops long_inst_margin_tail", () => {
  assert.doesNotMatch(appJs, /localStorage\.setItem\s*\(\s*["']tw_(v|lab_)/);
  assert.doesNotMatch(appJs, /safeSetPulseStorage\s*\(\s*["']tw_(v|lab_)/);
  assert.doesNotMatch(appJs, /long_inst_margin_tail/);
  assert.doesNotMatch(demoJs, /long_inst_margin_tail/);
});

test("bullish chip/absorb badges use sky tone instead of green down color", () => {
  const { api } = loadAppSandbox();
  assert.equal(api.CHIP_TAG_CLS.resonance, "tw-sky-bg");
  assert.match(appJs, /absorb_tag === "absorb" \? "tw-sky-bg"/);
  assert.match(appJs, /risk_tag === "backed" \? "tw-sky-bg"/);
});

test("fundamentalBadgeHtml renders verdict tags, strict red-mine bitmask, and fundamental link", () => {
  const { api } = loadAppSandbox();
  const strong = api.fundamentalBadgeHtml("2330", 1, 0, 28.5);
  assert.match(strong, /🔥真業績/);
  assert.doesNotMatch(strong, /🔴雷/);
  assert.match(strong, /tw-fundamental-lab\/\?code=2330/);
  assert.match(strong, /rel="noopener noreferrer"/);

  const turn = api.fundamentalBadgeHtml("2454", 2, 1, 5.0); // single flag -> no red mine
  assert.match(turn, /🌱轉機/);
  assert.doesNotMatch(turn, /🔴雷/);

  const mine1 = api.fundamentalBadgeHtml("4174", 5, 21, -10.0); // popcount 3 -> red mine
  assert.match(mine1, /💨空氣局/);
  assert.match(mine1, /🔴雷/);

  const mine2 = api.fundamentalBadgeHtml("9999", 3, 5, 0); // 4 & 1 -> red mine
  assert.match(mine2, /🔴雷/);

  const mine3 = api.fundamentalBadgeHtml("8888", 3, 8, 0); // 8 insider sell -> red mine
  assert.match(mine3, /🔴雷/);
});

test("softClipSeries clips outliers, preserves raw marks, and keeps nulls", () => {
  const { api } = loadAppSandbox();
  const out = api.softClipSeries([20, 1389, null, -1695, -40], 150, -150);
  assert.deepEqual(Array.from(out.clipped), [20, 150, null, -150, -40]);
  assert.equal(out.hasClipped, true);
  assert.equal(out.marks.length, 2);
  assert.equal(out.marks[0].raw, 1389);
  assert.equal(out.marks[0].dir, "pos");
  assert.equal(out.marks[1].raw, -1695);
  assert.equal(out.marks[1].dir, "neg");
});

test("offline fallback loads DEMO_PULSE_SUMMARY v2.2 cleanly", async () => {
  const { api } = loadAppSandbox();
  const res = await api.loadPulseData(async () => null);
  assert.equal(res.source, "demo");
  assert.equal(res.data.schema_version, "2.2");
  assert.ok(res.data.position_guide && res.data.position_guide.tier);
  assert.ok(Array.isArray(res.data.subthemes));
  assert.ok(res.data.microstructure && res.data.microstructure.high_board_nuke);
  assert.ok(res.data.microstructure.loss_bleed_turnaround);
  assert.ok(res.data.macro && res.data.macro.maint_regime && res.data.macro.futures_slopes);
});

test("decodeLongRows converts columnar rows incl. bear_override", () => {
  const { api, win } = loadAppSandbox();
  const rows = api.decodeLongRows(win.DEMO_PULSE_LONG);
  assert.ok(rows.length > 0);
  assert.equal(rows[0].d, win.DEMO_PULSE_LONG.rows[0][0]);
  assert.ok("bear_override" in rows[0]);
});

test("classifyQuadrant maps all four RRG quadrants accurately", () => {
  const { api } = loadAppSandbox();
  assert.equal(api.classifyQuadrant(102, 101), "leading");
  assert.equal(api.classifyQuadrant(98, 102), "improving");
  assert.equal(api.classifyQuadrant(103, 97), "weakening");
  assert.equal(api.classifyQuadrant(96, 95), "lagging");
});

test("computeCountdownEvents and resolveEventRefDate prevent past weekend dates", () => {
  const { api } = loadAppSandbox();
  assert.equal(api.resolveEventRefDate("2026-12-24", "2026-12-26"), "2026-12-26");
  assert.equal(api.resolveEventRefDate("2026-12-28", "2026-12-26"), "2026-12-28");
  const res = api.computeCountdownEvents(
    [{ date: "2026-12-30", title: "A" }, { date: "2026-12-24", title: "B" }],
    "2026-12-26",
  );
  assert.equal(res[0].calDays, 4);
  assert.equal(res[1].calDays, -2);
});

test("selectUpcomingEvents backfills up to 6 nearest future events when 14d window is sparse", () => {
  const { api } = loadAppSandbox();
  const sparse = [
    { date: "2026-12-25", calDays: -1 },
    { date: "2026-12-30", calDays: 4 },
    { date: "2027-01-12", calDays: 17 },
    { date: "2027-01-15", calDays: 20 },
    { date: "2027-01-20", calDays: 25 },
    { date: "2027-01-25", calDays: 30 },
    { date: "2027-01-28", calDays: 33 },
    { date: "2027-02-01", calDays: 37 },
  ];
  const picked = api.selectUpcomingEvents(sparse);
  assert.equal(picked.length, 6);
  assert.equal(picked[0].calDays, 4);
  assert.equal(picked[5].calDays, 33);
});

test("buildPersonalEcoSummary handles watchlist, holdings, and custom groups read-only", () => {
  const { api } = loadAppSandbox();
  const lookup = { "2330": ["台積電", 2.5, 0, 0], "2454": ["聯發科", -1.0, 1, 0] };
  const sectors = [
    { id: 0, name: "半導體業", short5: { quad: "leading" } },
    { id: 1, name: "光電業", short5: { quad: "lagging" } },
  ];
  const res = api.buildPersonalEcoSummary(
    lookup, sectors, ["2330"], [{ code: "2454" }], [{ name: "AI 概念", codes: ["2330", "2454"] }],
  );
  assert.equal(res.totalMatched, 2);
  assert.equal(res.quadCounts.leading, 1);
  assert.equal(res.quadCounts.lagging, 1);
  assert.equal(res.holdingLagging.length, 1);
  assert.equal(res.holdingLagging[0].code, "2454");
  assert.equal(res.groupRanks[0].avgPct, 0.75);
});

test("twColorClass enforces Taiwan red-up / green-down convention", () => {
  const { api } = loadAppSandbox();
  assert.equal(api.twColorClass(1.2), "tw-up");
  assert.equal(api.twColorClass(-0.5), "tw-down");
  assert.equal(api.twColorClass(0), "tw-flat");
  assert.equal(api.twColorClass(null), "tw-flat");
});

test("fetchLiveUsMacro gracefully returns null on network error or invalid payload", async () => {
  const { api } = loadAppSandbox();
  assert.equal(await api.fetchLiveUsMacro(async () => { throw new Error("timeout"); }, 50), null);
  assert.equal(await api.fetchLiveUsMacro(async () => ({ ok: true, json: async () => ({}) }), 50), null);
  const ok = await api.fetchLiveUsMacro(async () => ({
    ok: true,
    json: async () => ({ us_market: { updated_at: "2026-12-26", symbols: [{ short: "SOX", price: 9700, changePct: -0.9 }] } }),
  }), 50);
  assert.equal(ok.symbols[0].short, "SOX");
});

test("formatCopyCodes deduplicates and formats comma-separated tickers", () => {
  const { api } = loadAppSandbox();
  const out = api.formatCopyCodes([{ code: "2359" }, { code: "6588" }, { code: "2359" }, { code: "" }, { code: " 4174 " }]);
  assert.equal(out, "2359, 6588, 4174");
  assert.equal(api.formatCopyCodes([]), "");
});

test("isTaiwanPremarketWindow matches Mon-Fri 07:00-09:05 TW time accurately", () => {
  const { api } = loadAppSandbox();
  assert.equal(api.isTaiwanPremarketWindow(new Date("2026-12-28T00:30:00Z")), true);
  assert.equal(api.isTaiwanPremarketWindow(new Date("2026-12-28T01:10:00Z")), false);
  assert.equal(api.isTaiwanPremarketWindow(new Date("2026-12-26T00:30:00Z")), false);
});

test("buildPremarketBrief prioritizes real 5y us_cond_matrix overnight_hint", () => {
  const { api } = loadAppSandbox();
  const us = {
    symbols: [
      { short: "SOX", changePct: -2.8 },
      { short: "TSM", changePct: -3.1 },
      { short: "NVDA", changePct: -2.5 },
      { short: "VIX", changePct: 18.0 },
      { short: "USDTWD", changePct: 0.4 },
    ],
  };
  const mat = {
    overnight_hint: {
      bucket_key: "sox_dn2_vix_hi25",
      severity: "danger",
      summary: "昨夜費半急殺＋恐慌飆高：歷史樣本 57 日中開低收黑率 75.4%。",
    },
  };
  const brief = api.buildPremarketBrief(us, {}, mat);
  assert.equal(brief.key5.length, 5);
  assert.equal(brief.hintKey, "sox_dn2_vix_hi25");
  assert.equal(brief.severity, "danger");
  assert.match(brief.caution, /75\.4%/);
});

test("buildPremarketBrief fallback never claims US big surge guarantees fade black K", () => {
  const { api } = loadAppSandbox();
  const us = { symbols: [{ short: "SOX", changePct: 2.5 }, { short: "TSM", changePct: 2.0 }] };
  const brief = api.buildPremarketBrief(us, { gap_up_15: { black_k_rate: 33.3, red_k_rate: 66.7 } }, null);
  assert.match(brief.caution, /全日收紅率 66\.7%/);
});

test("buildReplaySnapshot switches to earlier date and returns null for latest", () => {
  const { api } = loadAppSandbox();
  const sum = {
    trade_date: "2026-12-24",
    recent_series: [
      { d: "2026-12-23", temp: 54.4, temp_ema3: 63.7, stage: "ebb", lu: 37, ld: 55, one_word: 2, div_alert: 0 },
      { d: "2026-12-24", temp: 65.7, temp_ema3: 64.7, stage: "main_rally", lu: 46, ld: 6, one_word: 5, div_alert: 0 },
    ],
  };
  assert.equal(api.buildReplaySnapshot(sum, "2026-12-24"), null);
  const snap = api.buildReplaySnapshot(sum, "2026-12-23");
  assert.equal(snap.isReplay, true);
  assert.equal(snap.stage, "ebb");
});

test("resolveRrgLabelPositions stays 1D backward compatible without chartArea", () => {
  const { api } = loadAppSandbox();
  const placed = api.resolveRrgLabelPositions([
    { name: "A", y: 100 },
    { name: "B", y: 102 },
    { name: "C", y: 104 },
    { name: "D", y: 150 },
  ], 13);
  assert.equal(placed[0].labelY, 100);
  assert.equal(placed[1].labelY, 113);
  assert.equal(placed[2].labelY, 126);
  assert.equal(placed[3].labelY, 150);
});

test("resolveRrgLabelPositions performs 2D collision detection and right-edge flip", () => {
  const { api } = loadAppSandbox();
  const area = { left: 40, right: 440, top: 20, bottom: 320 };
  const placed = api.resolveRrgLabelPositions([
    { text: "半導體", px: 100, x: 108, y: 100, w: 30 },
    { text: "網通", px: 300, x: 308, y: 100, w: 24 },   // far right in X -> should NOT collide vertically!
    { text: "散熱", px: 105, x: 113, y: 102, w: 24 },   // overlaps 半導體 in X & Y -> push down!
    { text: "生技", px: 410, x: 418, y: 200, w: 30 },   // >72% width -> flip textAlign to right!
  ], 13, area);
  const byName = new Map(placed.map((p) => [p.text, p]));
  assert.equal(byName.get("半導體").labelY, 100);
  assert.equal(byName.get("網通").labelY, 100);
  assert.ok(byName.get("散熱").labelY >= 113);
  assert.equal(byName.get("生技").textAlign, "right");
  assert.ok(byName.get("生技").labelX < 410);
});

test("v2.2 UI controls exist across all modules", () => {
  for (const id of [
    "freshnessBadge", "freshnessDot", "freshnessText",
    "premarketToggleBtn", "premarketBanner", "premarketFreshnessAlert", "premarketBleedAlert",
    "positionGuideCard", "posGuideBadge", "posGuidePct", "posGuideSlots", "posGuideReason", "posGuideMeta", "posGuideOverrideBar",
    "replayDateSelect", "replayBanner", "replayResetBtn",
    "sentimentScaleBtn", "breadthScaleBtn", "microstructureGrid", "bearSplitBox",
    "boardTabPills", "filterLiquidStreakChk", "copyBoardCodesBtn", "pulseToast",
    "calibTabPills", "twinsPane", "vipDumpWatchlistBody", "vipDumpTierSummary", "vipPremiumCompareBody",
    "rrgScopePills", "subthemesEditorialNote", "rrgFilterPills",
    "usCondMatrixBox", "sblSummaryBar", "macroSlopeNote", "macroModePills",
  ]) {
    assert.match(indexHtml, new RegExp(`id="${id}"`), `Missing v2.2 element #${id}`);
  }
  assert.match(indexHtml, /data-mmode="maint"/);
  assert.match(indexHtml, /data-rscope="subthemes"/);
  assert.match(indexHtml, /data-rscope="custom"/);
  assert.match(indexHtml, /2026\/11\/24/);
  assert.match(appJs, /execCommand\??\.?\(\s*["']copy["']\s*\)/);
});

test("daily_pulse.yml v2.3 enforces 3 sister checkouts, self-heal gate, <370KB / <50KB and mtime=0 CI guard", () => {
  assert.match(workflowYml, /cron:\s*['"]25 14 \* \* 1-5['"]/);
  assert.match(workflowYml, /group:\s*tw-pulse-data-lock/);
  assert.match(workflowYml, /ref:\s*main/);
  assert.match(workflowYml, /traderdreamk\/tw-backtest-lab/);
  assert.match(workflowYml, /traderdreamk\/tw-stock-screener/);
  assert.match(workflowYml, /traderdreamk\/tw-fundamental-lab/);
  assert.match(workflowYml, /TW_MARKET_HOLIDAYS/);
  assert.match(workflowYml, /should_run/);
  assert.match(workflowYml, /txForeignOiNet/);
  assert.match(workflowYml, /mtxRetailRatio/);
  assert.match(workflowYml, /twseMaintRatio/);
  assert.match(workflowYml, /futures_slopes/);
  assert.match(workflowYml, /backfill_macro\.py --daily-incremental/);
  assert.match(workflowYml, /unittest discover/);
  assert.match(workflowYml, /node --test tests\/test_frontend\.mjs/);
  assert.match(workflowYml, /370 \* 1024/);
  assert.match(workflowYml, /50 \* 1024/);
  assert.match(workflowYml, /mtime == 0/);
  assert.match(workflowYml, /git pull --rebase --autostash origin main/);
});

test("backfill_macro.yml v2.3 enforces weekly Sun cron, shared lock, recent-3-day brake exclusion, <370KB and mtime=0 guard", () => {
  assert.match(backfillYml, /cron:\s*['"]40 19 \* \* 0['"]/);
  assert.match(backfillYml, /group:\s*tw-pulse-data-lock/);
  assert.match(backfillYml, /timeout-minutes:\s*25/);
  assert.match(backfillYml, /--max-minutes/);
  assert.match(backfillYml, /twseMaintRatio/);
  assert.match(backfillYml, /sorted\(lab_dates\)\[:-3\]/);
  assert.match(backfillYml, /dt < today_tw/);
  assert.match(backfillYml, /need_run/);
  assert.match(backfillYml, /370 \* 1024/);
  assert.match(backfillYml, /mtime == 0/);
});

test("v2.3.2 version is synced across code, manifest, workflows, and docs", () => {
  const { api } = loadAppSandbox();
  assert.equal(api.APP_VERSION, "2.3.2");
  assert.match(indexHtml, /v2\.3\.2/);
  assert.match(manifestJson.name, /v2\.3\.2/);
  assert.equal(manifestJson.short_name, "動能水溫");
  assert.match(indexHtml, /https:\/\/traderdreamk\.github\.io\/tw-industry-atlas\//);
  assert.match(indexHtml, /產業圖譜/);
  assert.match(workflowYml, /v2\.3/);
  assert.match(backfillYml, /v2\.3/);
  assert.match(reqTxt, /requests==2\.32\.3/);
  assert.ok(agentsMd.includes("tw_pulse_*") && agentsMd.includes("v2.2-classic-ui-backup"));
  assert.ok(memoryMd.includes("v2.3.2") && memoryMd.includes("v2.2-classic-ui-backup"));
  assert.ok(readmeMd.includes("v2.3") && readmeMd.includes("v2.2-classic-ui-backup"));
});

test("formatNum and formatPct handle nulls without NaN", () => {
  const { api } = loadAppSandbox();
  assert.equal(api.formatNum(null), "—");
  assert.equal(api.formatNum(undefined), "—");
  assert.equal(api.formatPct(NaN), "—");
  assert.equal(api.formatPct(1.5, 2, true), "+1.50%");
});

test("renderRrgChart uses dynamic centered axis bounds (100 - maxDev / 100 + maxDev)", () => {
  assert.match(appJs, /min:\s*100\s*-\s*maxDev,\s*max:\s*100\s*\+\s*maxDev/);
  assert.doesNotMatch(appJs, /min:\s*92,\s*max:\s*108/);
});

test("noticeDisposalBadgeHtml renders [注意], [處置中], [明日出關](sky), and [明日處置] cleanly", () => {
  const { api } = loadAppSandbox();
  const rel = api.noticeDisposalBadgeHtml(1, "release", "12/28");
  assert.match(rel, /\[明日出關\]/);
  assert.match(rel, /tw-sky-bg/);
  assert.doesNotMatch(rel, /tw-down-bg/);
  assert.match(rel, /\[注意\]/);

  const act = api.noticeDisposalBadgeHtml(0, "active", "12/31");
  assert.match(act, /\[處置中\]/);
  assert.match(act, /tw-up-bg/);
  assert.doesNotMatch(act, /\[注意\]/);

  const ent = api.noticeDisposalBadgeHtml(0, "enter", "01/05");
  assert.match(ent, /\[明日處置\]/);
  assert.equal(api.noticeDisposalBadgeHtml(0, null, null), "");
});

test("lowSampleBadgeHtml flags n < 15 with 低樣本參考 and hides for n >= 15", () => {
  const { api } = loadAppSandbox();
  assert.match(api.lowSampleBadgeHtml(14), /低樣本參考/);
  assert.match(api.lowSampleBadgeHtml(0), /低樣本參考/);
  assert.equal(api.lowSampleBadgeHtml(15), "");
  assert.equal(api.lowSampleBadgeHtml(120), "");
});

test("evaluatePremarketBleedWarning & 2D buildPremarketBrief trigger 拉積盤抽血 alert on high temp + US/TSM surge", () => {
  const { api } = loadAppSandbox();
  assert.equal(api.mapTempState3("ice"), "low");
  assert.equal(api.mapTempState3("startup"), "low");
  assert.equal(api.mapTempState3("main_rally"), "mid");
  assert.equal(api.mapTempState3("climax"), "high");
  assert.equal(api.mapTempState3("ebb"), "high");

  assert.equal(api.classifyUsScenario2d(2.0, 4.2, 1.0), "tsm_bleed");
  assert.equal(api.classifyUsScenario2d(2.0, 1.5, 1.4), "us_surge");
  assert.equal(api.classifyUsScenario2d(-2.1, -1.0, -1.5), "us_drop");
  assert.equal(api.classifyUsScenario2d(0.4, 0.5, 0.2), "us_flat");

  const us = {
    symbols: [
      { short: "SOX", changePct: 2.3 },
      { short: "TSM", changePct: 4.5 },
      { short: "IXIC", changePct: 1.1 },
      { short: "NVDA", changePct: 2.0 },
      { short: "VIX", changePct: -4.0 },
      { short: "USDTWD", changePct: -0.2 },
    ],
  };
  const mat = {
    temp_x_us_matrix: {
      cells: [
        { temp_state: "high", temp_label: "高檔（高潮／退潮）", us_scenario: "tsm_bleed", us_label: "拉積盤", n: 10, low_sample: true, avg_gap: 1.2, day_up_rate: 55.0, black_k_rate: 45.0, prev_lu_close: -0.8, prev_lu_stifle: 48.0, otc_vs_taiex: -0.9 },
      ],
    },
    overnight_hint: { bucket_key: "tsm_up_30", severity: "bull", summary: "昨夜美股強攻。" },
  };
  const briefHigh = api.buildPremarketBrief(us, {}, mat, { stage: "climax" });
  assert.equal(briefHigh.temp3, "high");
  assert.equal(briefHigh.usScenario2d, "tsm_bleed");
  assert.equal(briefHigh.bleedWarning.active, true);
  assert.equal(briefHigh.bleedWarning.level, "danger");
  assert.match(briefHigh.bleedWarning.title, /拉積盤抽血/);
  assert.equal(briefHigh.lowSample, true);
  assert.equal(briefHigh.matched2d.n, 10);

  const briefLow = api.buildPremarketBrief(us, {}, mat, { stage: "startup" });
  assert.equal(briefLow.bleedWarning.active, false);
});

test("evaluateDataFreshness classifies fresh 08:30 TW, pending 22:25 TW, stale lag, holiday, and demo", () => {
  const { api } = loadAppSandbox();
  // Tue 2026-12-29 08:30 TW (00:30 UTC): Mon 2026-12-28 EOD is 100% fresh!
  const f1 = api.evaluateDataFreshness("2026-12-28", "2026-12-28T22:26:00+08:00", "live", new Date("2026-12-29T00:30:00Z"), []);
  assert.equal(f1.status, "fresh");
  assert.equal(f1.stale, false);

  // Tue 2026-12-29 22:20 TW (14:20 UTC): Mon 2026-12-28 is in pending publish window
  const f2 = api.evaluateDataFreshness("2026-12-28", "", "live", new Date("2026-12-29T14:20:00Z"), []);
  assert.equal(f2.status, "pending");
  assert.equal(f2.stale, false);

  // Tue 2026-12-29 23:00 TW (15:00 UTC): still showing 2026-12-28 -> stale!
  const f3 = api.evaluateDataFreshness("2026-12-28", "", "live", new Date("2026-12-29T15:00:00Z"), []);
  assert.equal(f3.status, "stale");
  assert.equal(f3.stale, true);
  assert.equal(f3.lagDays, 1);

  // Holiday test: Mon 2026-12-28 08:30 TW with Fri 2026-12-25 holiday -> Thu 2026-12-24 is fresh!
  const f4 = api.evaluateDataFreshness("2026-12-24", "", "live", new Date("2026-12-28T00:30:00Z"), ["2026-12-25"]);
  assert.equal(f4.status, "fresh");
  assert.equal(f4.stale, false);

  // Offline demo never shows stale error
  const f5 = api.evaluateDataFreshness("2026-10-01", "", "demo", new Date("2026-12-29T00:30:00Z"), []);
  assert.equal(f5.status, "demo");
  assert.equal(f5.stale, false);
});

test("macro charts include 2026/11/24 130%->120% step line, settlement markers, and MTX+0.2xTMF retail composite", () => {
  assert.match(appJs, /11\/24新制追繳 120%/);
  assert.match(appJs, /舊制追繳 130%/);
  assert.match(appJs, /makeSettlementMarkerPlugin/);
  assert.match(appJs, /is_settlement === 1/);
  assert.match(appJs, /retailEqRatio/);
  assert.match(appJs, /MTX\+0\.2×TMF/);
});

test("formatPositionGuideView handles all 4 tiers and climax control cleanly", () => {
  const { api } = loadAppSandbox();
  const full = api.formatPositionGuideView(
    { tier: "full", label: "🟢 全速進攻", pct_label: "100%", max_slots: 5, reason: "站上季線", taiex_vs_ma20: 1.5, taiex_vs_ma60: 3.2, capitulation_override: false, override_note: "" },
    { pct_ma20: 58.0 },
  );
  assert.equal(full.tier, "full");
  assert.equal(full.slotsText, "最多 5 檔");
  assert.equal(full.overrideActive, false);
  assert.match(full.metaText, /20MA \+1\.50%/);
  assert.match(full.metaText, /60MA \+3\.20%/);

  const climax = api.formatPositionGuideView(
    { tier: "full", label: "🟢 全速進攻（高潮控倉）", pct_label: "80%（高潮控倉）", max_slots: 4, reason: "不追高", taiex_vs_ma20: 2.0, taiex_vs_ma60: 4.0, capitulation_override: false },
    { pct_ma20: 66.0 },
  );
  assert.equal(climax.slotsText, "最多 4 檔");
  assert.equal(climax.pctLabel, "80%（高潮控倉）");

  const half = api.formatPositionGuideView(
    { tier: "half", label: "🟡 先鋒試探", pct_label: "40%～60%", max_slots: 3, reason: "試探", taiex_vs_ma20: 0.8, taiex_vs_ma60: -1.1 },
    { pct_ma20: 51.0 },
  );
  assert.equal(half.slotsText, "2～3 檔");

  const probe = api.formatPositionGuideView(
    { tier: "probe", label: "🟠 慢熊假反彈警戒", pct_label: "0%～20%", max_slots: 1, reason: "慢熊", taiex_vs_ma20: -0.5, taiex_vs_ma60: -4.2 },
    { pct_ma20: 37.0 },
  );
  assert.equal(probe.slotsText, "0～1 檔");
});

test("formatPositionGuideView activates amber capitulation override banner when triggered", () => {
  const { api } = loadAppSandbox();
  const ov = api.formatPositionGuideView(
    {
      tier: "stop",
      label: "🔴 強制煞車",
      pct_label: "0%",
      max_slots: 0,
      reason: "冰點期",
      taiex_vs_ma20: -5.2,
      taiex_vs_ma60: -8.8,
      capitulation_override: true,
      override_note: "⚡ 極端斷頭反核觸發：可破格解鎖 40%～60%（2～3 檔）搶 V 轉",
    },
    { pct_ma20: 18.0 },
  );
  assert.equal(ov.tier, "stop");
  assert.equal(ov.slotsText, "0 檔");
  assert.equal(ov.overrideActive, true);
  assert.match(ov.overrideNote, /極端斷頭反核觸發/);
});

test("maint tab note and chart annotate 2027 130%-138% new-regime capitulation zone vs old 140%-148%", () => {
  assert.match(indexHtml, /130%～138%/);
  assert.match(indexHtml, /140%～148%/);
  assert.match(appJs, /130%～138%/);
  assert.match(appJs, /140%～148%/);
  assert.match(appJs, /2027新制斷頭極端區/);
});

test("v2.3 #copyBriefingPromptBtn exists with responsive labels and toast/focus binding", () => {
  assert.match(indexHtml, /id="copyBriefingPromptBtn"/);
  assert.match(indexHtml, /晨會報告 Prompt/);
  assert.match(indexHtml, /晨會/);
  assert.match(appJs, /getElementById\("copyBriefingPromptBtn"\)\?\.addEventListener\("click"/);
  assert.match(appJs, /btn\.focus\(\)/);
});

test("v2.3 Quiet Luxury v8.0 dual-theme CSS variables and font preconnect exist", () => {
  assert.match(indexHtml, /fonts\.googleapis\.com/);
  assert.match(indexHtml, /fonts\.gstatic\.com/);
  for (const token of [
    "--ql-bg: #F6F5F1",
    "--ql-surface: #FFFFFF",
    "--ql-surface-2: #F0EFEA",
    "--ql-border: #E6E4DD",
    "--ql-text: #141518",
    "--ql-text-2: #6F6D66",
    "--ql-cta-bg: #141518",
    "--ql-up: #B91C1C",
    "--ql-down: #15803D",
    "--ql-bg: #090A0D",
    "--ql-surface: #111318",
    "--ql-border: #23262F",
    "--ql-text: #F3F4F6",
    "--ql-up: #F87171",
    "--ql-down: #4ADE80",
  ]) {
    assert.ok(indexHtml.includes(token), `Missing Quiet Luxury token: ${token}`);
  }
  assert.match(appJs, /#F6F5F1/);
  assert.match(appJs, /#090A0D/);
});

test("buildMacroBriefingPrompt includes all 7 chapters, 4 charts, and cross-AI packaging protocol", () => {
  const { api } = loadAppSandbox();
  const prompt = api.buildMacroBriefingPrompt(globalThis.DEMO_PULSE_SUMMARY);
  for (const ch of ["①", "②", "③", "④", "⑤", "⑥", "⑦"]) {
    assert.ok(prompt.includes(ch), `Missing chapter marker ${ch}`);
  }
  assert.match(prompt, /4 張數據視覺化圖表/);
  assert.match(prompt, /水溫與寬度雙軌圖/);
  assert.match(prompt, /美股情境勝率圖/);
  assert.match(prompt, /次題材輪動熱度圖/);
  assert.match(prompt, /明日 09:00 純隔日沖風險分佈圖/);
  assert.match(prompt, /Claude Artifacts/);
  assert.match(prompt, /Gemini Canvas/);
  assert.match(prompt, /ChatGPT/);
  assert.match(prompt, /純文字環境/);
  assert.match(prompt, /#F6F5F1/);
  assert.match(prompt, /<svg>/);
  assert.match(prompt, /深／淺色主題切換鈕/);
  assert.match(prompt, /iframe 沙盒/);
  assert.match(prompt, /https:\/\/traderdreamk\.github\.io\/tw-fundamental-lab\/report-pdf\.html/);
});

test("buildMacroBriefingPrompt packs real verified hard data across all modules", () => {
  const { api } = loadAppSandbox();
  const sample = {
    trade_date: "2026-12-29",
    position_guide: { tier: "half", label: "🟡 先鋒試探", pct_label: "40%～60%", max_slots: 3, taiex_vs_ma20: 1.18, taiex_vs_ma60: -7.35, capitulation_override: true, override_note: "⚡ 極端斷頭反核觸發", reason: "試探" },
    playbook: { temperature: 58.2, temp_ema3: 55.4, temp_ema3_delta_5d: 3.1, stage_label: "🌱 啟動", bear_override: false, temp_breakdown: [{ label: "漲停動能", weight_pct: 20, raw_display: "32/2", score: 65, weighted_pts: 13 }] },
    latest: { pct_ma20: 59.4, lu: 32, ld: 2, broken: 11, lock_rate: 74.4, max_streak: 4, max_streak_raw: 5 },
    historical_twins: { summary: { count: 5, avg_t1_lu_ret: 2.08, avg_t3_lu_ret: 4.02, avg_t5_lu_ret: 5.03, t3_win_rate: 100.0 } },
    macro: {
      us_market: { symbols: [{ short: "SOX", changePct: 2.1 }, { short: "TSM", changePct: 4.3 }] },
      us_cond_matrix: { overnight_hint: { us_bars_accumulated: 2, sox_pct: 2.1, tsm_pct: 4.3, ixic_pct: 1.0, vix: 15.2, matched_2d_cell: { temp_label: "高檔", us_label: "拉積盤", n: 12, avg_gap: 0.9, black_k_rate: 48.0, prev_lu_stifle: 35.0 }, bleed_warning: { active: true, title: "拉積盤抽血", detail: "留意開高" } } },
      futures_slopes: { crosses_settlement: true, tmf_eq_share_pct: 38.7, metrics: { txForeignOiNet: { latest: -95000, raw_5d_chg: 1200, clean_post_settle_chg: -300 }, retailEqRatio: { latest: 22.1, raw_5d_chg: -1.5, clean_post_settle_chg: -0.8 } } },
      maint_regime: { latest_twse: 158.1, latest_otc: 155.2, latest_all: 157.4, buffer_to_call_pp: 38.1 },
      coverage: { fields: { twseMaintRatio: { pctile: 42 } } },
      sbl_summary: { latest_date: "2026-12-29", valid_days: 5, latest_balance_lots: 19000000, latest_chg_lots: -9900, streak_dir: "cover", streak_days: 1 },
    },
    mainline: { label: "🔥 主線明確", hhi: 1491.9, top3_share_pct: 57.0 },
    sectors: [{ name: "通信網路業", short5: { quad: "leading" }, lu_cnt: 5, turnover_share_pct: 12.1, turnover_share_delta_5d: 1.2, chip_tag_label: "🔹 籌碼共振", vip_smart_net_yi: 8.5 }],
    subthemes: [{ name: "CPO 矽光子／光通訊", short5: { quad: "improving" }, lu_cnt: 2, turnover_share_pct: 14.9, turnover_share_delta_5d: 1.57, chip_tag_label: "🔹 籌碼共振", vip_smart_net_yi: 15.7 }],
    microstructure: { high_board_nuke: { today_base: 2, today_nuke_cnt: 0, today_cont_cnt: 1, avg20_nuke_rate: 15.0 }, promotion_funnel: { latest: { p12: 20.0, p23: 33.3, p3p: 50.0 } }, loss_bleed_turnaround: { bleed_label: "虧錢收斂", today: { broken_repair_rate: 45.0, ld_antinuke_rate: 50.0 }, ma5: { broken_repair_rate: 37.9, ld_antinuke_rate: 34.0 } } },
    vip: { dump_watchlist: [{ code: "5353", name: "台林", risk_tier_label: "🔴 紅燈：孤軍高危", dt_pure_net_yi: 0.33, dt_pure_vol_share_pct: 10.8, amplitude_pct: 5.9, smart_net_yi: 0.0, nt: 1, dp: "release", dp_end: "12/30" }] },
    streak_leaders: [{ code: "3259", name: "鑫創", dp: "active", dp_end: "12/31", is_disposal: true }],
    events_upcoming: [{ date: "2027-01-01", trading_days: 1, title: "休市：元旦", note: "降槓桿" }],
  };
  const prompt = api.buildMacroBriefingPrompt(sample);
  for (const snippet of [
    "2026-12-29", "🟡 先鋒試探", "⚡ 極端斷頭反核觸發",
    "+4.02%", "拉積盤抽血", "-95,000 口", "38.7%",
    "158.10%", "19,000,000 張", "CPO 矽光子／光通訊",
    "5353 台林", "🔴 紅燈：孤軍高危", "3259 鑫創(~12/31)",
    "5353 台林(12/30出關)", "休市：元旦",
  ]) {
    assert.ok(prompt.includes(snippet), `Missing hard data snippet: ${snippet}`);
  }
});

test("buildMacroBriefingPrompt degrades gracefully to N/A on empty or null input", () => {
  const { api } = loadAppSandbox();
  for (const bad of [null, undefined, {}, { trade_date: "2026-12-31" }]) {
    const out = api.buildMacroBriefingPrompt(bad);
    assert.equal(typeof out, "string");
    assert.ok(out.length > 200);
    assert.ok(out.includes("N/A"));
    assert.ok(!out.includes("undefined"));
    assert.ok(!out.includes("NaN"));
  }
});

test("v2.3 security audit confirms zero inline onclick and zero alert/confirm/prompt", () => {
  assert.doesNotMatch(indexHtml, /\bonclick\s*=/i);
  assert.doesNotMatch(appJs, /\b(?:alert|confirm|prompt)\s*\(/);
});

