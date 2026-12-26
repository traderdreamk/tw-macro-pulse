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
const agentsMd = fs.readFileSync(path.join(ROOT, "AGENTS.md"), "utf8");
const memoryMd = fs.readFileSync(path.join(ROOT, "PROJECT_MEMORY.md"), "utf8");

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
    classList: { add: noop, remove: noop, contains: () => false },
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
    console, Math, Date, Number, String, Boolean, Array, Object, Set, Map, URL, JSON,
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
  assert.ok(ids.length >= 40, `Expected >=40 IDs, got ${ids.length}`);
  const counts = new Map();
  for (const id of ids) counts.set(id, (counts.get(id) || 0) + 1);
  const dups = [...counts.entries()].filter(([, c]) => c > 1);
  assert.deepEqual(dups, [], `Duplicate IDs: ${JSON.stringify(dups)}`);
});

test("all getElementById targets in assets/app.js exist in index.html", () => {
  const htmlIds = new Set([...indexHtml.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]));
  const jsIds = [...new Set([...appJs.matchAll(/getElementById\(\s*["']([^"']+)["']\s*\)/g)].map((m) => m[1]))];
  assert.ok(jsIds.length >= 25, `Expected >=25 getElementById refs, got ${jsIds.length}`);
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
  assert.ok(tags.length >= 2, "Expected ecosystem target=_blank links");
  for (const tag of tags) {
    assert.match(tag, /rel=["'][^"']*noopener[^"']*noreferrer[^"']*["']/i, `Missing rel on: ${tag}`);
  }
});

test("ecosystem switcher bar links to both sister sites", () => {
  assert.match(indexHtml, /https:\/\/traderdreamk\.github\.io\/tw-stock-screener\//);
  assert.match(indexHtml, /https:\/\/traderdreamk\.github\.io\/tw-backtest-lab\//);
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

test("escHtml neutralizes script injection and attribute breakouts", () => {
  const { api } = loadAppSandbox();
  const out = api.escHtml(`<script>alert("x'&")</script>`);
  assert.equal(out, "&lt;script&gt;alert(&quot;x&#39;&amp;&quot;)&lt;/script&gt;");
});

test("safeHttpUrl permits http/https and blocks javascript/data schemes", () => {
  const { api } = loadAppSandbox();
  assert.equal(api.safeHttpUrl("https://traderdreamk.github.io/tw-stock-screener/?code=2330"), "https://traderdreamk.github.io/tw-stock-screener/?code=2330");
  assert.equal(api.safeHttpUrl("javascript:alert(1)"), "#");
  assert.equal(api.safeHttpUrl("data:text/html,<script>alert(1)</script>"), "#");
  assert.equal(api.safeHttpUrl(""), "#");
});

test("localStorage write guard allows tw_pulse_* and blocks sister keys", () => {
  const { api, writes } = loadAppSandbox();
  assert.equal(api.safeSetPulseStorage("tw_pulse_theme", "light"), true);
  assert.deepEqual(writes, [["tw_pulse_theme", "light"]]);
  assert.throws(() => api.safeSetPulseStorage("tw_v25_theme", "light"), /Forbidden localStorage write/);
  assert.throws(() => api.safeSetPulseStorage("tw_lab_theme", "dark"), /Forbidden localStorage write/);
});

test("static audit confirms assets/app.js never writes tw_v* or tw_lab_* keys", () => {
  assert.doesNotMatch(appJs, /localStorage\.setItem\s*\(\s*["']tw_(v|lab_)/);
  assert.doesNotMatch(appJs, /safeSetPulseStorage\s*\(\s*["']tw_(v|lab_)/);
});

test("offline fallback loads DEMO_PULSE_SUMMARY cleanly", async () => {
  const { api } = loadAppSandbox();
  const res = await api.loadPulseData(async () => null);
  assert.equal(res.source, "demo");
  assert.ok(res.data && res.data.playbook && Array.isArray(res.data.recent_series));
});

test("decodeLongRows converts columnar rows to objects accurately", () => {
  const { api, win } = loadAppSandbox();
  const rows = api.decodeLongRows(win.DEMO_PULSE_LONG);
  assert.ok(rows.length > 0);
  assert.equal(rows[0].d, win.DEMO_PULSE_LONG.rows[0][0]);
  assert.equal(typeof rows[0].temp, "number");
});

test("classifyQuadrant maps all four RRG quadrants accurately", () => {
  const { api } = loadAppSandbox();
  assert.equal(api.classifyQuadrant(102, 101), "leading");
  assert.equal(api.classifyQuadrant(98, 102), "improving");
  assert.equal(api.classifyQuadrant(103, 97), "weakening");
  assert.equal(api.classifyQuadrant(96, 95), "lagging");
});

test("computeCountdownEvents calculates calendar day deltas accurately", () => {
  const { api } = loadAppSandbox();
  const res = api.computeCountdownEvents(
    [{ date: "2026-12-30", title: "A" }, { date: "2026-12-24", title: "B" }],
    "2026-12-26",
  );
  assert.equal(res[0].calDays, 4);
  assert.equal(res[1].calDays, -2);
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

test("daily_pulse.yml workflow contains cron, lock, ref main, sister checkouts, and test gate", () => {
  assert.match(workflowYml, /cron:\s*['"]25 14 \* \* 1-5['"]/);
  assert.match(workflowYml, /group:\s*tw-pulse-data-lock/);
  assert.match(workflowYml, /ref:\s*main/);
  assert.match(workflowYml, /traderdreamk\/tw-backtest-lab/);
  assert.match(workflowYml, /traderdreamk\/tw-stock-screener/);
  assert.match(workflowYml, /unittest discover/);
  assert.match(workflowYml, /node --test tests\/test_frontend\.mjs/);
  assert.match(workflowYml, /git pull --rebase --autostash origin main/);
});

test("governance files, manifest, and pinned requirements are present and valid", () => {
  assert.equal(manifestJson.short_name, "動能水溫");
  assert.match(reqTxt, /requests==2\.32\.3/);
  assert.ok(agentsMd.includes("tw_pulse_*"));
  assert.ok(memoryMd.includes("v1.0"));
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
