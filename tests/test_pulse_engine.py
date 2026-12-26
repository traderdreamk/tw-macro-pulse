#!/usr/bin/env python3
"""tw-macro-pulse v1.0 核心量化引擎單元測試（unittest）"""

from __future__ import annotations

import gzip
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_pulse as bp  # noqa: E402
import fetch_index_history as fih  # noqa: E402


class TestLimitUpAndTickFormula(unittest.TestCase):
    def test_tick_size_all_6_tiers(self):
        self.assertEqual(bp.tw_tick_size(9.99), 0.01)
        self.assertEqual(bp.tw_tick_size(10.0), 0.05)
        self.assertEqual(bp.tw_tick_size(49.95), 0.05)
        self.assertEqual(bp.tw_tick_size(50.0), 0.1)
        self.assertEqual(bp.tw_tick_size(99.9), 0.1)
        self.assertEqual(bp.tw_tick_size(100.0), 0.5)
        self.assertEqual(bp.tw_tick_size(499.5), 0.5)
        self.assertEqual(bp.tw_tick_size(500.0), 1.0)
        self.assertEqual(bp.tw_tick_size(999.0), 1.0)
        self.assertEqual(bp.tw_tick_size(1000.0), 5.0)
        self.assertEqual(bp.tw_tick_size(2500.0), 5.0)

    def test_limit_up_price_floors_to_tick(self):
        # <10: 8.5 * 1.1 = 9.35
        self.assertEqual(bp.tw_limit_up_price(8.5), 9.35)
        # 10..50: 44.5 * 1.1 = 48.95 (matches real 競國 6108 on 2026-12-24!)
        self.assertEqual(bp.tw_limit_up_price(44.5), 48.95)
        # 50..100: 51.0 * 1.1 = 56.1
        self.assertEqual(bp.tw_limit_up_price(51.0), 56.1)
        # 100..500: 103.0 * 1.1 = 113.3 -> floored to 0.5 = 113.0
        self.assertEqual(bp.tw_limit_up_price(103.0), 113.0)
        # 500..1000: 512.0 * 1.1 = 563.2 -> floored to 1.0 = 563.0
        self.assertEqual(bp.tw_limit_up_price(512.0), 563.0)
        # >=1000: 1000 * 1.1 = 1100.0; 1012 * 1.1 = 1113.2 -> 1110.0
        self.assertEqual(bp.tw_limit_up_price(1000.0), 1100.0)
        self.assertEqual(bp.tw_limit_up_price(1012.0), 1110.0)

    def test_limit_down_price_ceils_to_tick(self):
        self.assertEqual(bp.tw_limit_down_price(9.5), 8.55)
        self.assertEqual(bp.tw_limit_down_price(50.0), 45.0)
        self.assertEqual(bp.tw_limit_down_price(103.0), 92.7)
        self.assertEqual(bp.tw_limit_down_price(512.0), 461.0)
        self.assertEqual(bp.tw_limit_down_price(1012.0), 911.0)

    def test_classify_locked_limit_up(self):
        res = bp.classify_limit_status(45.25, 48.95, 43.9, 48.95, 44.5)
        self.assertTrue(res["valid"])
        self.assertTrue(res["limit_up"])
        self.assertFalse(res["one_word_up"])
        self.assertFalse(res["broken_board"])
        self.assertFalse(res["limit_down"])

    def test_classify_one_word_limit_up(self):
        res = bp.classify_limit_status(48.95, 48.95, 48.95, 48.95, 44.5)
        self.assertTrue(res["limit_up"])
        self.assertTrue(res["one_word_up"])
        self.assertFalse(res["broken_board"])

    def test_classify_broken_board(self):
        res = bp.classify_limit_status(45.5, 48.95, 45.0, 47.2, 44.5)
        self.assertTrue(res["valid"])
        self.assertFalse(res["limit_up"])
        self.assertTrue(res["broken_board"])

    def test_classify_limit_down(self):
        res = bp.classify_limit_status(44.0, 44.0, 40.05, 40.05, 44.5)
        self.assertTrue(res["valid"])
        self.assertTrue(res["limit_down"])
        self.assertFalse(res["limit_up"])

    def test_classify_rejects_abnormal_gap_over_10_5_pct(self):
        res = bp.classify_limit_status(12.0, 12.5, 11.5, 12.2, 10.0)
        self.assertFalse(res["valid"])
        self.assertFalse(res["limit_up"])

    def test_classify_rejects_zero_price_halted(self):
        res = bp.classify_limit_status(0, 0, 0, 0, 50.0)
        self.assertFalse(res["valid"])


class TestCorpActionsResolver(unittest.TestCase):
    def test_official_ref_price_used_first(self):
        evs = [{"type": "ex_dividend", "ref_price": 46.5, "cash_div": 3.0, "stock_div": 0.0}]
        self.assertEqual(bp.resolve_corp_action_ref(evs, allow_formula=False), 46.5)

    def test_missing_ref_price_returns_none_for_limit_check(self):
        evs = [{"type": "ex_dividend", "ref_price": 0, "cash_div": 3.0, "stock_div": 0.0}]
        self.assertIsNone(bp.resolve_corp_action_ref(evs, allow_formula=False))

    def test_formula_fallback_for_ma_adjustment_dividend_and_cap_reduction(self):
        evs_div = [{"type": "ex_dividend", "ref_price": None, "cash_div": 2.0, "stock_div": 0.1}]
        self.assertAlmostEqual(bp.resolve_corp_action_ref(evs_div, allow_formula=True, prev_c=57.0), 50.0, places=4)
        evs_cr = [{"type": "capital_reduction", "ref_price": None, "cash_div": 1.0, "exchange_ratio": 0.5}]
        self.assertAlmostEqual(bp.resolve_corp_action_ref(evs_cr, allow_formula=True, prev_c=21.0), 40.0, places=4)


class TestTemperatureAndStages(unittest.TestCase):
    def test_temperature_weights_sum_to_100_and_bounded(self):
        t, bd = bp.compute_temperature_and_breakdown(
            lu_cnt=80, ld_cnt=0, lock_rate_pct=92.0, prev_lu_close_ret=5.5,
            prev_lu_win_rate=85.0, prev_lu_stifle_rate=10.0,
            pct_ma20=90.0, pct_ma5=92.0, max_streak=6, vol_ratio_20d=1.9,
        )
        self.assertEqual(sum(x["weight_pct"] for x in bd), 100)
        self.assertGreaterEqual(t, 0.0)
        self.assertLessEqual(t, 100.0)
        self.assertGreater(t, 90.0)

    def test_temperature_penalty_when_limit_down_dominates(self):
        t_normal, _ = bp.compute_temperature_and_breakdown(
            lu_cnt=6, ld_cnt=0, lock_rate_pct=60.0, prev_lu_close_ret=0.0,
            prev_lu_win_rate=50.0, prev_lu_stifle_rate=25.0,
            pct_ma20=40.0, pct_ma5=40.0, max_streak=1, vol_ratio_20d=1.0,
        )
        t_panic, _ = bp.compute_temperature_and_breakdown(
            lu_cnt=6, ld_cnt=20, lock_rate_pct=60.0, prev_lu_close_ret=0.0,
            prev_lu_win_rate=50.0, prev_lu_stifle_rate=25.0,
            pct_ma20=40.0, pct_ma5=40.0, max_streak=1, vol_ratio_20d=1.0,
        )
        self.assertLess(t_panic, t_normal)

    def test_classify_all_5_stages(self):
        self.assertEqual(bp.classify_stage(22.0, -5.0, 2, 40.0, 30.0, -1.0), "ice")
        self.assertEqual(bp.classify_stage(86.0, 10.0, 5, 80.0, 20.0, 3.0), "climax")
        self.assertEqual(bp.classify_stage(78.0, 5.0, 20, 55.0, 45.0, 1.0), "climax")
        self.assertEqual(bp.classify_stage(48.0, -7.5, 10, 55.0, 35.0, -0.2), "ebb")
        self.assertEqual(bp.classify_stage(40.0, -2.0, 5, 60.0, 30.0, -1.2), "ebb")
        self.assertEqual(bp.classify_stage(65.0, 3.0, 6, 75.0, 20.0, 2.0), "main_rally")
        self.assertEqual(bp.classify_stage(46.0, 2.0, 5, 65.0, 25.0, 0.5), "startup")


class TestDivergenceAndRRG(unittest.TestCase):
    def test_divergence_triggers_when_taiex_strong_and_breadth_weak(self):
        alert, reasons = bp.detect_divergence(
            taiex_c=38000, taiex_ma20=37200, taiex_high20=38200, taiex_5d_pct=2.5,
            otc_c=288, otc_ma20=292, pct_ma20=39.0, pct_ma20_5d_ago=46.0,
        )
        self.assertTrue(alert)
        self.assertGreaterEqual(len(reasons), 2)

    def test_divergence_false_when_broad_rally(self):
        alert, reasons = bp.detect_divergence(
            taiex_c=38000, taiex_ma20=37200, taiex_high20=38200, taiex_5d_pct=2.0,
            otc_c=300, otc_ma20=292, pct_ma20=62.0, pct_ma20_5d_ago=58.0,
        )
        self.assertFalse(alert)
        self.assertEqual(reasons, [])

    def test_rrg_quadrants_and_5pt_trails(self):
        dates = [f"2026-01-{i + 1:02d}" for i in range(60)]
        bench = [100.0 * (1.001 ** i) for i in range(60)]
        sec_idx = {
            "強勢": [100.0 * (1.008 ** i) for i in range(60)],
            "改善": [100.0 * (0.995 ** i if i < 40 else (0.995 ** 40) * (1.014 ** (i - 40))) for i in range(60)],
            "轉弱": [100.0 * (1.012 ** i if i < 50 else (1.012 ** 50) * (0.996 ** (i - 50))) for i in range(60)],
            "落後": [100.0 * (0.994 ** i if i < 50 else (0.994 ** 50) * (0.985 ** (i - 50))) for i in range(60)],
            "中性1": [100.0 * (1.001 ** i) for i in range(60)],
            "中性2": [100.0 * (1.001 ** i) for i in range(60)],
        }
        snap = bp.compute_rrg_snapshot(dates, sec_idx, bench, window=5, trail_len=5)
        self.assertEqual(len(snap), 6)
        self.assertEqual(snap["強勢"]["quad"], "leading")
        self.assertEqual(snap["落後"]["quad"], "lagging")
        self.assertEqual(len(snap["強勢"]["trail"]), 5)

    def test_mainline_hhi_vs_electric_fan(self):
        ml = bp.compute_mainline_concentration(
            {"半導體業": 10, "電子零組件業": 5, "光電業": 3, "生技": 1},
            {"半導體業": 500, "電子零組件業": 200, "光電業": 100, "生技": 50},
        )
        self.assertEqual(ml["mode"], "mainline")
        self.assertGreater(ml["top3_share_pct"], 55.0)

        fan = bp.compute_mainline_concentration(
            {f"S{i}": 1 for i in range(12)},
            {f"S{i}": 10.0 for i in range(12)},
        )
        self.assertEqual(fan["mode"], "fan")
        self.assertLess(fan["top3_share_pct"], 40.0)


class TestVipBrokers(unittest.TestCase):
    def test_authoritative_normalization_overrides_legacy_roles(self):
        self.assertEqual(bp.resolve_broker_faction("凱基-信義", "主力分點"), "swing")
        self.assertEqual(bp.resolve_broker_faction("凱基信義", "隔日沖"), "swing")
        self.assertEqual(bp.resolve_broker_faction("凱基-三多", "隔日沖"), "swing")
        self.assertEqual(bp.resolve_broker_faction("富邦新店", "波段主力"), "swing")
        self.assertEqual(bp.resolve_broker_faction("元大", "總公司/法人"), "daytrade")
        self.assertEqual(bp.resolve_broker_faction("國票-敦北法人", "外資/法人"), "daytrade")
        self.assertEqual(bp.resolve_broker_faction("大摩-摩根士丹利", "外資券商"), "foreign")

    def test_vip_aggregation_excludes_etf_and_triggers_dump_alert(self):
        merged = {}
        prices = {}
        for i in range(12):
            dt = f"2026-12-{i + 1:02d}"
            is_last = i == 11
            merged[dt] = {
                "branches": [
                    {
                        "name": "凱基-台北", "role": "隔日沖",
                        "buy": [
                            {"code": "2330", "name": "台積電", "buy": 2000 if is_last else 200, "sell": 100, "net": 1900 if is_last else 100},
                            {"code": "0050", "name": "台灣50", "buy": 99999, "sell": 0, "net": 99999},  # ETF excluded!
                        ],
                        "sell": [],
                    },
                    {
                        "name": "凱基-三多", "role": "隔日沖",  # Legacy wrong role must become swing!
                        "buy": [{"code": "2454", "name": "聯發科", "buy": 100, "sell": 300, "net": -200 if is_last else 300}],
                        "sell": [],
                    },
                ]
            }
            prices[dt] = {"2330": 1000.0, "2454": 1000.0, "0050": 200.0}
        res = bp.aggregate_vip_brokers(merged, prices, {}, {"2330": "半導體業", "2454": "半導體業", "0050": "ETF"})
        self.assertEqual(res["days_count"], 12)
        self.assertTrue(res["dt_dump_alert"])
        # Verify 0050 ETF was excluded (daytrade buy = 2000 * 1000 * 1000 / 1e8 = 20.0 yi)
        self.assertAlmostEqual(res["latest"]["daytrade_buy"], 20.0, places=2)
        # Verify 凱基-三多 was reclassified to swing (-2.0 yi)
        self.assertAlmostEqual(res["latest"]["swing_net"], -2.0, places=2)


class TestMacroArchiveAndEvents(unittest.TestCase):
    def test_macro_archive_preserves_older_dates_and_suppresses_pctile_under_60d(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "macro_archive.json.gz"
            old = {"days": {"2025-01-02": {"date": "2025-01-02", "txForeignOiNet": -15000}}}
            with gzip.open(p, "wt", encoding="utf-8") as fp:
                json.dump(old, fp)
            incoming = {"history": [{"date": "2026-12-24", "txForeignOiNet": -99484, "top10SpecNearNet": None}]}
            merged = bp.merge_macro_archive(p, incoming)
            self.assertEqual(merged["days_count"], 2)
            self.assertIn("2025-01-02", merged["days"])
            cov = bp.summarize_macro_coverage(merged)
            self.assertEqual(cov["fields"]["txForeignOiNet"]["valid_days"], 2)
            self.assertFalse(cov["fields"]["txForeignOiNet"]["pctile_ready"])
            self.assertIsNone(cov["fields"]["txForeignOiNet"]["pctile"])
            self.assertEqual(cov["fields"]["top10SpecNearNet"]["valid_days"], 0)

    def test_event_calendar_2026_2027_settlement_and_msci(self):
        cal = bp.build_event_calendar((2026, 2027))
        # 2026-02-18 is 3rd Wednesday (Spring Festival holiday!) -> postponed to 2026-02-23
        feb26_settle = [e for e in cal if e["type"] == "futures_settlement" and e["title"].startswith("2 月") and e["date"].startswith("2026")]
        self.assertEqual(len(feb26_settle), 1)
        self.assertEqual(feb26_settle[0]["date"], "2026-02-23")
        self.assertIn("順延", feb26_settle[0]["note"])
        # MSCI Feb 2026: last day 2026-02-28 (Sat), 2026-02-27 (holiday) -> 2026-02-26
        msci_feb = [e for e in cal if e["type"] == "msci" and e["date"].startswith("2026-02")]
        self.assertEqual(msci_feb[0]["date"], "2026-02-26")
        fomc = [e for e in cal if e["type"] == "fomc"]
        self.assertEqual(len(fomc), 16)

    def test_open_gap_stats(self):
        rows = [
            {"d": "2026-01-01", "o": 100.0, "c": 100.0},
            {"d": "2026-01-02", "o": 102.0, "c": 100.5},  # gap +2.0%, intraday -1.47%
            {"d": "2026-01-03", "o": 99.0, "c": 100.0},   # gap -1.49%, intraday +1.01%
        ]
        st = bp.compute_open_gap_stats(rows, "unit-test")
        self.assertEqual(st["gap_up_15"]["n"], 1)
        self.assertEqual(st["gap_up_15"]["black_k_rate"], 100.0)
        self.assertEqual(st["gap_up_15"]["fade_1pct_rate"], 100.0)
        self.assertEqual(st["gap_dn_10"]["red_k_rate"], 100.0)


class TestIndexFetcherParsers(unittest.TestCase):
    def test_parse_fmtqik_and_ohlc_and_tpex(self):
        self.assertEqual(fih.parse_roc_or_iso_date("115/12/24"), "2026-12-24")
        self.assertEqual(fih.parse_roc_or_iso_date("2026/12/24"), "2026-12-24")
        fmt = fih.parse_fmtqik_payload({
            "stat": "OK",
            "data": [["115/12/24", "1,000,000", "588,290,000,000", "200,000", "38,040.02", "+768.89"]],
        })
        self.assertEqual(fmt["2026-12-24"]["taiex_c"], 38040.02)
        self.assertEqual(fmt["2026-12-24"]["twse_turnover_yi"], 5882.9)

        ohlc = fih.parse_twse_ohlc_payload({
            "stat": "OK",
            "data": [["115/12/24", "37,500.00", "38,100.00", "37,400.00", "38,040.02"]],
        })
        self.assertEqual(ohlc["2026-12-24"]["taiex_o"], 37500.0)

        tpex = fih.parse_tpex_inx_payload({
            "tables": [{"data": [["2026/12/24", "289.90", "291.00", "288.50", "290.22", "0.28"]]}],
        })
        self.assertEqual(tpex["2026-12-24"]["otc_c"], 290.22)
        self.assertAlmostEqual(tpex["2026-12-24"]["otc_pct"], 0.1, places=2)


class TestEndToEndSyntheticBuild(unittest.TestCase):
    def test_synthetic_build_produces_valid_budgeted_json_and_skips_missing_dt_and_ipo(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab_dir = root / "lab"
            sc_dir = root / "screener"
            out_dir = root / "out"
            (lab_dir / "data" / "history").mkdir(parents=True)
            (lab_dir / "data" / "archive_sync").mkdir(parents=True)
            (lab_dir / "data" / "api").mkdir(parents=True)
            (sc_dir / "data").mkdir(parents=True)

            # Build 40 trading days with 10 stocks (including 1 ETF, 1 IPO on day 38, 1 corp action lacking ref_price)
            days_map = {}
            for i in range(40):
                dt = f"2026-10-{(i % 28) + 1:02d}" if i < 28 else f"2026-11-{i - 27:02d}"
                rows = []
                # ETF 0050 (must be excluded from limit-up)
                rows.append(["0050", "台灣50", "TWSE", 100, 110, 100, 110, 5000, 100, 0, 0, 100, 0, 0, 0, None])
                for j in range(10):
                    code = f"{2300 + j}"
                    base_c = 50.0 + i * 0.2
                    o, h, l, c = base_c, base_c + 0.5, base_c - 0.5, base_c + 0.2
                    if i == 38 and j == 0:
                        # Yesterday locked limit-up (day 37 close = 50.0 + 37*0.2 + 0.2 = 57.6 -> lu_px = 63.3)
                        prev = round(50.0 + 37 * 0.2 + 0.2, 2)
                        lu = bp.tw_limit_up_price(prev)
                        o, h, l, c = round(lu - 0.5, 2), lu, round(lu - 0.5, 2), lu
                    elif i == 39 and j == 0:
                        # Today opens high and drops >=3% (stifle!)
                        prev = bp.tw_limit_up_price(round(50.0 + 37 * 0.2 + 0.2, 2))
                        o, h, l, c = round(prev * 1.04, 2), round(prev * 1.05, 2), round(prev * 0.99, 2), round(prev * 0.99, 2)
                    rows.append([code, f"測試股{j}", "TWSE" if j < 6 else "TPEx", o, h, l, c, 2000, 50, 10, 0, 60, 10, 0, 0, None])
                if i >= 37:
                    # IPO stock first seen on day 37 -> must be excluded from limit-up on day 39
                    rows.append(["6999", "新股IPO", "TPEx", 20.0, 28.0, 20.0, 28.0, 3000, 0, 0, 0, 0, 0, 0, 0, None])
                days_map[dt] = rows

            with gzip.open(lab_dir / "data" / "history" / "2026-11.json.gz", "wt", encoding="utf-8") as fp:
                json.dump({"cols": ["code", "name", "market", "o", "h", "l", "c", "vol", "f", "t", "d", "inst", "mb_chg", "sb_chg", "dt_lots", "dt_ratio"], "days": days_map}, fp)
            (lab_dir / "data" / "corp_actions.json").write_text(json.dumps({
                "events": [{"date": "2026-11-12", "code": "2301", "type": "ex_dividend", "ref_price": None, "cash_div": 2.0}]
            }), encoding="utf-8")
            with gzip.open(lab_dir / "data" / "archive_sync" / "broker_history.json.gz", "wt", encoding="utf-8") as fp:
                json.dump({"days": {}}, fp)
            with gzip.open(lab_dir / "data" / "archive_sync" / "daily_cache.json.gz", "wt", encoding="utf-8") as fp:
                json.dump({"days": {}}, fp)
            (lab_dir / "data" / "api" / "strategy_scorecard_api.json").write_text(json.dumps({
                "current_regime": "bull", "current_regime_zh": "多頭", "span_years": 0.2
            }), encoding="utf-8")
            (sc_dir / "data" / "stocks.json").write_text(json.dumps({
                "trade_date": "2026-11-12",
                "stocks": [{"code": f"{2300 + j}", "name": f"測試股{j}", "sector": "半導體業" if j < 5 else "光電業", "close": 58.0, "rsRating": 80} for j in range(10)],
            }), encoding="utf-8")
            (sc_dir / "data" / "macro.json").write_text(json.dumps({"history": [], "us_market": {"symbols": []}}), encoding="utf-8")
            (sc_dir / "data" / "brokers.json").write_text(json.dumps({"trade_date": "2026-11-12", "branches": []}), encoding="utf-8")

            summary, long_obj, api = bp.build_pulse(lab_dir, sc_dir, root / "missing_idx.json", out_dir)
            self.assertIsNone(summary["latest"]["dt_ratio"])  # missing day-trade must stay None!
            self.assertEqual(summary["latest"]["prev_lu_stifle_rate"], 100.0)
            self.assertEqual(summary["latest"]["lu"], 0)  # ETF & IPO excluded!
            self.assertLess((out_dir / "pulse_summary.json").stat().st_size, 400 * 1024)
            self.assertLess((out_dir / "api" / "market_pulse_api.json").stat().st_size, 50 * 1024)
            # Ensure zero NaN/Inf anywhere
            json.loads((out_dir / "pulse_summary.json").read_text(encoding="utf-8"), parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
            self.assertEqual(long_obj["days_count"], 40)
            self.assertEqual(api["schema_version"], "1.0")


class TestRealBuiltDataIfPresent(unittest.TestCase):
    def test_repo_data_budgets_and_schema(self):
        sum_path = ROOT / "data" / "pulse_summary.json"
        api_path = ROOT / "data" / "api" / "market_pulse_api.json"
        if not sum_path.exists() or not api_path.exists():
            self.skipTest("data/ not built yet")
        self.assertLess(sum_path.stat().st_size, 400 * 1024)
        self.assertLess(api_path.stat().st_size, 50 * 1024)
        def _reject_const(x):
            raise AssertionError(f"Illegal JSON constant: {x}")
        s = json.loads(sum_path.read_text(encoding="utf-8"), parse_constant=_reject_const)
        a = json.loads(api_path.read_text(encoding="utf-8"), parse_constant=_reject_const)
        for key in ("trade_date", "playbook", "latest", "stage_calibration", "recent_series", "vip", "mainline", "sectors", "macro", "events_calendar", "data_quality"):
            self.assertIn(key, s)
        for key in ("schema_version", "trade_date", "temperature", "stage", "sentiment", "breadth", "vip", "mainline", "top3_focus_sectors"):
            self.assertIn(key, a)
        self.assertFalse(math.isnan(a["temperature"]))
        self.assertGreaterEqual(a["temperature"], 0.0)
        self.assertLessEqual(a["temperature"], 100.0)
        self.assertIn("otc_idx_ma20", s["latest"])
        self.assertGreaterEqual(s["latest"]["otc_ma20"], 0.0)
        self.assertLessEqual(s["latest"]["otc_ma20"], 100.0)


if __name__ == "__main__":
    unittest.main()
