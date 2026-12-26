#!/usr/bin/env python3
"""tw-macro-pulse v1.1 核心量化引擎單元測試（unittest）"""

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
        self.assertEqual(bp.tw_limit_up_price(8.5), 9.35)
        self.assertEqual(bp.tw_limit_up_price(44.5), 48.95)
        self.assertEqual(bp.tw_limit_up_price(51.0), 56.1)
        self.assertEqual(bp.tw_limit_up_price(103.0), 113.0)
        self.assertEqual(bp.tw_limit_up_price(512.0), 563.0)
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


class TestTemperatureStagesAndBearOverride(unittest.TestCase):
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

    def test_classify_all_5_stages_v11_ema3(self):
        # ice: temp < 28 or ema3 < 30
        self.assertEqual(bp.classify_stage(25.0, 35.0, -4.0, 5, 2, 3, 62.0, 30.0, -0.2, 20.0), "ice")
        self.assertEqual(bp.classify_stage(32.0, 29.0, -4.0, 5, 2, 3, 62.0, 30.0, -0.2, 20.0), "ice")
        # climax: ema3 >= 78 or (temp >= 74 and weak lock/broken/stifle)
        self.assertEqual(bp.classify_stage(80.0, 79.0, 6.0, 65, 2, 10, 86.0, 20.0, 3.5, 78.0), "climax")
        self.assertEqual(bp.classify_stage(75.0, 72.0, 4.0, 60, 2, 24, 58.0, 44.0, 1.5, 62.0), "climax")
        # ebb: momentum drop or negative prev_lu_close_ret
        self.assertEqual(bp.classify_stage(50.0, 52.0, -6.0, 20, 5, 10, 66.0, 30.0, 0.2, 45.0), "ebb")
        self.assertEqual(bp.classify_stage(52.0, 56.0, -2.0, 20, 5, 10, 66.0, 30.0, -0.8, 45.0), "ebb")
        # main_rally: ema3 >= 60, pct_ma20 >= 42, prev_lu_close_ret >= 0.5
        self.assertEqual(bp.classify_stage(66.0, 63.0, 3.0, 45, 3, 12, 79.0, 22.0, 2.0, 55.0), "main_rally")
        # startup: fallback when healthy bounce or breadth < 42
        self.assertEqual(bp.classify_stage(56.0, 54.0, 2.0, 30, 5, 10, 75.0, 25.0, 1.2, 35.0), "startup")

    def test_classify_stage_limit_down_wave_forces_ebb(self):
        # Even if ema3 >= 60 and pct_ma20 >= 45, 2026-12-23 style ld=55 > lu=37 -> ebb
        self.assertEqual(bp.classify_stage(62.0, 64.0, -1.0, 37, 55, 21, 63.8, 43.8, 1.08, 45.3), "ebb")
        # ld >= 40 alone also forces ebb
        self.assertEqual(bp.classify_stage(65.0, 66.0, 0.0, 50, 42, 15, 76.9, 30.0, 1.5, 50.0), "ebb")

    def test_classify_stage_big_broken_board_stifle_forces_ebb(self):
        # 2026-12-18 style: broken=51, lock_rate=49.5, stifle=52.5 -> ebb
        self.assertEqual(bp.classify_stage(57.7, 64.0, 1.0, 50, 6, 51, 49.5, 52.5, 1.12, 47.5), "ebb")

    def test_classify_stage_low_breadth_blocks_main_rally(self):
        # 2026-12-15 style: temp=59, ema3=55.4, pct_ma20=24.1 -> startup (never main_rally)
        self.assertEqual(bp.classify_stage(59.0, 55.4, 2.0, 33, 10, 16, 67.3, 21.9, 4.33, 24.1), "startup")
        # Even if ema3=62, pct_ma20=39 (<42) still blocks main_rally
        self.assertEqual(bp.classify_stage(62.0, 62.0, 2.0, 40, 3, 10, 80.0, 20.0, 2.5, 39.0), "startup")

    def test_compute_bear_override_rules(self):
        # Low breadth triggers bear_override in main_rally/climax
        self.assertTrue(bp.compute_bear_override("main_rally", 36.0, 38000, 37000, 300, 290, "bull"))
        # Dual index < MA20 + bear lab regime triggers bear_override (2026-12-24 case)
        self.assertTrue(bp.compute_bear_override("main_rally", 48.4, 38040.02, 38930.89, 290.22, 300.96, "bear"))
        # Healthy bull environment -> False
        self.assertFalse(bp.compute_bear_override("main_rally", 58.0, 39500, 38000, 310, 300, "bull"))
        # Startup/ebb never carry bear_override
        self.assertFalse(bp.compute_bear_override("ebb", 25.0, 35000, 38000, 280, 300, "bear"))


class TestDivergenceRRGAndTop3(unittest.TestCase):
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

    def test_classify_sector_chip_tag_all_4_categories(self):
        self.assertEqual(bp.classify_sector_chip_tag(1.2, 5.5, 6.0, 2.0)["key"], "resonance")
        self.assertEqual(bp.classify_sector_chip_tag(0.9, -20.15, 2.0, 10.0)["key"], "smart_dump")
        self.assertEqual(bp.classify_sector_chip_tag(0.2, -1.0, 3.0, 8.0)["key"], "dt_driven")
        self.assertEqual(bp.classify_sector_chip_tag(0.3, 1.0, 2.0, 2.0)["key"], "neutral")

    def test_select_top3_two_way_vip_scoring_and_hard_exclusion(self):
        sectors = [
            {"id": 1, "name": "電機機械", "is_small": False, "short5": {"quad": "leading"}, "swing20": {"quad": "leading"}, "lu_cnt": 5, "avg_pct": 1.5, "vip_smart_net_yi": -20.15, "turnover_share_pct": 4.0},
            {"id": 2, "name": "通信網路業", "is_small": False, "short5": {"quad": "leading"}, "swing20": {"quad": "leading"}, "lu_cnt": 4, "avg_pct": 0.8, "vip_smart_net_yi": 18.0, "turnover_share_pct": 9.0},
            {"id": 3, "name": "電子零組件業", "is_small": False, "short5": {"quad": "improving"}, "swing20": {"quad": "lagging"}, "lu_cnt": 3, "avg_pct": 0.9, "vip_smart_net_yi": 10.0, "turnover_share_pct": 18.0},
            {"id": 4, "name": "數位雲端", "is_small": False, "short5": {"quad": "leading"}, "swing20": {"quad": "lagging"}, "lu_cnt": 4, "avg_pct": 0.5, "vip_smart_net_yi": -0.2, "turnover_share_pct": 2.5},
        ]
        top3 = bp.select_top3_focus_sectors(sectors)
        names = [x["name"] for x in top3]
        self.assertNotIn("電機機械", names)
        self.assertEqual(len(top3), 3)
        # Fallback warning test when fewer than 3 non-dump sectors exist
        scarce = [sectors[0], sectors[1]]
        top_fb = bp.select_top3_focus_sectors(scarce)
        self.assertEqual(len(top_fb), 2)
        fb_dump = [x for x in top_fb if x["name"] == "電機機械"][0]
        self.assertIn("warning", fb_dump)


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
                            {"code": "0050", "name": "台灣50", "buy": 99999, "sell": 0, "net": 99999},
                        ],
                        "sell": [],
                    },
                    {
                        "name": "凱基-三多", "role": "隔日沖",
                        "buy": [{"code": "2454", "name": "聯發科", "buy": 100, "sell": 300, "net": -200 if is_last else 300}],
                        "sell": [],
                    },
                ]
            }
            prices[dt] = {"2330": 1000.0, "2454": 1000.0, "0050": 200.0}
        res = bp.aggregate_vip_brokers(merged, prices, {}, {"2330": "半導體業", "2454": "半導體業", "0050": "ETF"})
        self.assertEqual(res["days_count"], 12)
        self.assertTrue(res["dt_dump_alert"])
        self.assertAlmostEqual(res["latest"]["daytrade_buy"], 20.0, places=2)
        self.assertAlmostEqual(res["latest"]["swing_net"], -2.0, places=2)

    def test_vip_pure_vs_hq_overnight_and_dump_watchlist_honest_labels(self):
        dt = "2026-12-24"
        merged = {
            dt: {
                "branches": [
                    {
                        "name": "凱基-台北", "role": "隔日沖",  # pure daytrade (14)
                        "buy": [
                            {"code": "2359", "name": "所羅門", "buy": 2000, "sell": 500, "net": 1500},  # 1.5 yi net
                        ],
                        "sell": [],
                    },
                    {
                        "name": "元大", "role": "總公司/法人",  # HQ broker (5)
                        "buy": [
                            {"code": "6669", "name": "緯穎", "buy": 500, "sell": 100, "net": 400},  # 4.0 yi net HQ only
                        ],
                        "sell": [],
                    },
                    {
                        "name": "高盛", "role": "外資券商",
                        "buy": [
                            {"code": "2359", "name": "所羅門", "buy": 100, "sell": 300, "net": -200},
                        ],
                        "sell": [],
                    },
                ]
            }
        }
        prices = {dt: {"2359": 100.0, "6669": 1000.0}}
        latest_stocks = {
            "2359": {"name": "所羅門", "sector": "其他電子業", "close": 100.0, "pct": 9.9, "is_lu": True, "turnover_yi": 10.0},
            "6669": {"name": "緯穎", "sector": "電腦及週邊設備業", "close": 1000.0, "pct": 8.0, "is_lu": False, "turnover_yi": 20.0},
        }
        res = bp.aggregate_vip_brokers(
            merged, prices, {}, {"2359": "其他電子業", "6669": "電腦及週邊設備業"},
            {"2026-12-24": {"2359"}}, latest_stocks,
        )
        lat = res["latest"]
        # 2359 pure overnight = 1500 * 100 * 1000 / 1e8 = 1.50 yi; 6669 HQ overnight = 4.00 yi
        self.assertAlmostEqual(lat["dt_pure_overnight_yi"], 1.5, places=2)
        self.assertAlmostEqual(lat["dt_hq_overnight_yi"], 4.0, places=2)
        self.assertAlmostEqual(lat["dt_overnight_yi"], 5.5, places=2)
        self.assertAlmostEqual(lat["dt_lu_overnight_yi"], 1.5, places=2)
        self.assertAlmostEqual(lat["dt_pure_lu_overnight_yi"], 1.5, places=2)
        wl = {x["code"]: x for x in res["dump_watchlist"]}
        self.assertEqual(wl["2359"]["risk_tag"], "pure_dt")
        self.assertIn("純隔日沖孤軍", wl["2359"]["risk_label"])
        # HQ-only must NOT be mislabeled as pure_dt!
        self.assertNotEqual(wl["6669"]["risk_tag"], "pure_dt")
        self.assertIn("總公司", wl["6669"]["risk_label"])
        # Pure daytrade limit-up stock must rank above HQ-only stock
        self.assertEqual(res["dump_watchlist"][0]["code"], "2359")


class TestHistoricalTwins(unittest.TestCase):
    def test_historical_twins_excludes_recent_20_days_and_spaces_results(self):
        recs = []
        sig_t1, sig_t3, sig_t5 = {}, {}, {}
        for i in range(120):
            # Make days 105..118 nearly identical to last day 119 -> must be EXCLUDED by 20-day leak guard!
            is_near = i >= 100
            recs.append({
                "d": f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
                "stage": "main_rally",
                "temp_ema3": 65.0 if (is_near or i in (30, 50, 70)) else 40.0 + (i % 15),
                "lock_rate": 70.0 if (is_near or i in (30, 50, 70)) else 48.0 + (i % 10),
                "prev_lu_close_ret": 2.0 if (is_near or i in (30, 50, 70)) else -0.5 + (i % 5) * 0.3,
                "pct_ma20": 50.0 if (is_near or i in (30, 50, 70)) else 25.0 + (i % 20),
                "vol_ratio_20d": 1.0 if (is_near or i in (30, 50, 70)) else 0.7 + (i % 6) * 0.1,
                "taiex": 30000.0 + i * 10.0,
            })
            sig_t1[i] = [(2.0, 1.5, True, False)]
            sig_t3[i] = [(3.0, True)]
            sig_t5[i] = [(4.0, True)]
        res = bp.compute_historical_twins(recs, sig_t1, sig_t3, sig_t5, exclude_recent_days=20, top_k=5)
        self.assertEqual(res["summary"]["count"], 5)
        recent_dates = {r["d"] for r in recs[-20:]}
        for tw in res["twins"]:
            self.assertNotIn(tw["date"], recent_dates)
        # First 3 twins should be exact matches (indices 30, 50, 70)
        self.assertGreaterEqual(res["twins"][0]["sim_pct"], 99.0)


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

    def test_macro_coverage_merges_official_index_history(self):
        archive = {"days": {"2026-12-24": {"date": "2026-12-24", "taiex": 38040.02, "otc": 290.22}}, "date_range": ["2026-12-24", "2026-12-24"]}
        off_idx = {f"2026-{(i // 25) + 1:02d}-{(i % 25) + 1:02d}": {"taiex_c": 30000.0 + i * 50, "otc_c": 250.0 + i * 0.5} for i in range(80)}
        cov = bp.summarize_macro_coverage(archive, off_idx)
        self.assertGreaterEqual(cov["fields"]["taiex"]["valid_days"], 80)
        self.assertTrue(cov["fields"]["taiex"]["pctile_ready"])
        self.assertTrue(cov["fields"]["otc"]["pctile_ready"])
        self.assertIsNotNone(cov["fields"]["otc"]["pctile"])

    def test_event_calendar_2026_2027_settlement_msci_and_us_macro(self):
        cal = bp.build_event_calendar((2026, 2027))
        feb26_settle = [e for e in cal if e["type"] == "futures_settlement" and e["title"].startswith("2月") and e["date"].startswith("2026")]
        self.assertEqual(len(feb26_settle), 1)
        self.assertEqual(feb26_settle[0]["date"], "2026-02-23")
        self.assertIn("順延", feb26_settle[0]["note"])
        msci_feb = [e for e in cal if e["type"] == "msci" and e["date"].startswith("2026-02")]
        self.assertEqual(msci_feb[0]["date"], "2026-02-26")
        self.assertEqual(len([e for e in cal if e["type"] == "fomc"]), 16)
        self.assertEqual(len([e for e in cal if e["type"] == "us_cpi"]), 24)
        self.assertEqual(len([e for e in cal if e["type"] == "us_nfp"]), 24)
        self.assertEqual(len([e for e in cal if e["type"] == "us_quad_witching"]), 8)

    def test_open_gap_stats(self):
        rows = [
            {"d": "2026-01-01", "o": 100.0, "c": 100.0},
            {"d": "2026-01-02", "o": 102.0, "c": 100.5},
            {"d": "2026-01-03", "o": 99.0, "c": 100.0},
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
    def test_synthetic_build_liquid_streak_zombie_filter_and_api_v11(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab_dir = root / "lab"
            sc_dir = root / "screener"
            out_dir = root / "out"
            (lab_dir / "data" / "history").mkdir(parents=True)
            (lab_dir / "data" / "archive_sync").mkdir(parents=True)
            (lab_dir / "data" / "api").mkdir(parents=True)
            (sc_dir / "data").mkdir(parents=True)

            days_map = {}
            zombie_prev = 10.0
            liquid_prev = 50.0
            for i in range(40):
                dt = f"2026-10-{(i % 28) + 1:02d}" if i < 28 else f"2026-11-{i - 27:02d}"
                rows = []
                # ETF 0050 (must be excluded)
                rows.append(["0050", "台灣50", "TWSE", 100, 110, 100, 110, 5000, 100, 0, 0, 100, 0, 0, 0, None])
                for j in range(10):
                    code = f"{2300 + j}"
                    base_c = 50.0 + i * 0.2
                    o, h, l, c = base_c, base_c + 0.5, base_c - 0.5, base_c + 0.2
                    vol = 2000
                    if j == 0 and i in (38, 39):
                        # Liquid 2-board leader (turnover > 1 yi)
                        lu = bp.tw_limit_up_price(liquid_prev)
                        o, h, l, c = round(lu - 0.5, 2), lu, round(lu - 0.5, 2), lu
                        liquid_prev = lu
                        vol = 3000
                    elif j == 0 and i == 37:
                        liquid_prev = c
                    if j == 2 and 36 <= i <= 39:
                        # Low-turnover 0.01 yi zombie one-word 4-board stock!
                        lu = bp.tw_limit_up_price(zombie_prev)
                        o, h, l, c = lu, lu, lu, lu
                        zombie_prev = lu
                        vol = 10  # 10 lots * ~13 * 1000 = 0.0013 yi
                    elif j == 2 and i == 35:
                        zombie_prev = c
                    rows.append([code, f"測試股{j}", "TWSE" if j < 6 else "TPEx", o, h, l, c, vol, 50, 10, 0, 60, 10, 0, 0, None])
                if i >= 37:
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
                "current_regime": "bear", "current_regime_zh": "空頭", "span_years": 0.2
            }), encoding="utf-8")
            (sc_dir / "data" / "stocks.json").write_text(json.dumps({
                "trade_date": "2026-11-12",
                "stocks": [{"code": f"{2300 + j}", "name": f"測試股{j}", "sector": "半導體業" if j < 5 else "光電業", "close": 58.0, "rsRating": 80} for j in range(10)],
            }), encoding="utf-8")
            (sc_dir / "data" / "macro.json").write_text(json.dumps({"history": [], "us_market": {"symbols": []}}), encoding="utf-8")
            (sc_dir / "data" / "brokers.json").write_text(json.dumps({"trade_date": "2026-11-12", "branches": []}), encoding="utf-8")

            summary, long_obj, api = bp.build_pulse(lab_dir, sc_dir, root / "missing_idx.json", out_dir)
            self.assertIsNone(summary["latest"]["dt_ratio"])
            self.assertEqual(summary["latest"]["max_streak_raw"], 4)
            self.assertEqual(summary["latest"]["max_streak"], 2)  # zombie excluded!
            self.assertIn("temp_ema3", summary["latest"])
            self.assertIn("first_board_top15", summary)
            self.assertIn("broken_board_top15", summary)
            self.assertIn("turnover_share_delta_5d", summary["sectors"][0])
            self.assertEqual(api["schema_version"], "1.1")
            self.assertEqual(api["effective_max_streak"], 2)
            self.assertEqual(api["max_streak_raw"], 4)
            self.assertLess((out_dir / "pulse_summary.json").stat().st_size, 400 * 1024)
            self.assertLess((out_dir / "api" / "market_pulse_api.json").stat().st_size, 50 * 1024)
            json.loads((out_dir / "pulse_summary.json").read_text(encoding="utf-8"), parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
            self.assertEqual(long_obj["days_count"], 40)


class TestRealBuiltDataIfPresent(unittest.TestCase):
    def test_repo_data_budgets_and_v11_schema(self):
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
        for key in (
            "trade_date", "playbook", "latest", "stage_calibration", "recent_series",
            "vip", "mainline", "sectors", "macro", "events_calendar", "data_quality",
            "streak_leaders", "first_board_top15", "broken_board_top15", "historical_twins",
        ):
            self.assertIn(key, s)
        # v1.0 + v1.1 API backward compatibility checks
        for key in (
            "schema_version", "trade_date", "temperature", "stage", "sentiment",
            "breadth", "vip", "mainline", "top3_focus_sectors",
            "temp_ema3", "bear_override", "effective_max_streak", "max_streak_raw",
            "rrg_improving_top3", "historical_twins_summary",
        ):
            self.assertIn(key, a)
        self.assertEqual(a["schema_version"], "1.1")
        self.assertIn("dt_pure_overnight_yi", a["vip"])
        self.assertIn("dt_lu_overnight_yi", a["vip"])
        self.assertIn("dump_watchlist_top5", a["vip"])
        self.assertFalse(math.isnan(a["temperature"]))
        self.assertGreaterEqual(a["temperature"], 0.0)
        self.assertLessEqual(a["temperature"], 100.0)
        self.assertIn("otc_idx_ma20", s["latest"])
        self.assertGreaterEqual(s["latest"]["otc_ma20"], 0.0)
        self.assertLessEqual(s["latest"]["otc_ma20"], 100.0)
        # Verify 6Y main_rally share is calibrated below 45%
        mr = [x for x in s["stage_calibration"] if x["stage"] == "main_rally"][0]
        self.assertLess(mr["day_share_pct"], 45.0)
        # Verify Top 3 focus excludes severe smart-money dump sectors (unless fallback warning)
        for item in s["playbook"]["top3_focus"]:
            if "warning" not in item:
                self.assertGreater(item["vip_smart_net_yi"], -5.0)
        # Verify broken_board_top15 never labels heavy smart-money dump as absorb
        for b in s["broken_board_top15"]:
            if (b.get("smart_net_yi") or 0.0) <= -0.5:
                self.assertNotEqual(b.get("absorb_tag"), "absorb")
        # Verify dump_watchlist never labels HQ-only as pure_dt
        for w in s["vip"]["dump_watchlist"]:
            if w.get("risk_tag") == "pure_dt":
                self.assertGreater(w.get("dt_pure_net_yi", 0.0), 0.0)
        # Verify taiex & otc official coverage >= 60 days
        self.assertTrue(s["macro"]["coverage"]["fields"]["taiex"]["pctile_ready"])
        self.assertTrue(s["macro"]["coverage"]["fields"]["otc"]["pctile_ready"])


if __name__ == "__main__":
    unittest.main()
