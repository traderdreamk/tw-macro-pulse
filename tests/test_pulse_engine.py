#!/usr/bin/env python3
"""tw-macro-pulse v2.0 核心量化與回補引擎單元測試（unittest）"""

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

import backfill_macro as bm  # noqa: E402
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

    def test_vip_pure_vs_hq_overnight_excludes_hq_only_from_dump_watchlist(self):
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
            "2359": {"name": "所羅門", "sector": "其他電子業", "close": 100.0, "pct": 9.9, "is_lu": True, "is_broken": False, "turnover_yi": 10.0},
            "6669": {"name": "緯穎", "sector": "電腦及週邊設備業", "close": 1000.0, "pct": 8.0, "is_lu": False, "is_broken": False, "turnover_yi": 20.0},
        }
        res = bp.aggregate_vip_brokers(
            merged, prices, {}, {"2359": "其他電子業", "6669": "電腦及週邊設備業"},
            {"2026-12-24": {"2359"}}, latest_stocks,
        )
        lat = res["latest"]
        self.assertAlmostEqual(lat["dt_pure_overnight_yi"], 1.5, places=2)
        self.assertAlmostEqual(lat["dt_hq_overnight_yi"], 4.0, places=2)
        self.assertAlmostEqual(lat["dt_overnight_yi"], 5.5, places=2)
        self.assertAlmostEqual(lat["dt_lu_overnight_yi"], 1.5, places=2)
        self.assertAlmostEqual(lat["dt_pure_lu_overnight_yi"], 1.5, places=2)
        wl = {x["code"]: x for x in res["dump_watchlist"]}
        self.assertIn("2359", wl)
        self.assertEqual(wl["2359"]["risk_tag"], "pure_dt")
        self.assertIn("純隔日沖孤軍", wl["2359"]["risk_label"])
        # v2.0: HQ-only stocks MUST be excluded from dump_watchlist and sector_battle.daytrade_top5
        self.assertNotIn("6669", wl)
        dt_battle_secs = [s["sector"] for s in res["sector_battle"]["daytrade_top5"]]
        self.assertNotIn("電腦及週邊設備業", dt_battle_secs)
        self.assertIn("其他電子業", dt_battle_secs)

    def test_vip_single_branch_outlier_guard_excludes_hedged_heavyweight(self):
        dt = "2026-12-24"
        branches = [
            {"name": "凱基-台北", "role": "隔日沖", "buy": [{"code": "2317", "name": "鴻海", "buy": 2000, "sell": 0, "net": 2000}], "sell": []},
        ]
        for nm in ("摩根", "富邦-建國", "凱基-松山", "永豐金-松山", "群益金鼎-大安"):
            if nm == "摩根":
                continue
            branches.append({"name": nm, "role": "隔日沖", "buy": [], "sell": [{"code": "2317", "name": "鴻海", "buy": 0, "sell": 100, "net": -100}]})
        # Also test a valid limit-up stock with same single buyer -> must remain
        branches.append({"name": "凱基-台北", "role": "隔日沖", "buy": [{"code": "3333", "name": "鎖漲股", "buy": 500, "sell": 0, "net": 500}], "sell": []})
        prices = {dt: {"2317": 200.0, "3333": 100.0}}
        st = {
            "2317": {"name": "鴻海", "sector": "其他電子業", "close": 200.0, "pct": 3.5, "is_lu": False, "is_broken": False, "turnover_yi": 50.0},
            "3333": {"name": "鎖漲股", "sector": "半導體業", "close": 100.0, "pct": 9.9, "is_lu": True, "is_broken": False, "turnover_yi": 4.0},
        }
        res = bp.aggregate_vip_brokers({dt: {"branches": branches}}, prices, {}, {"2317": "其他電子業", "3333": "半導體業"}, {dt: {"3333"}}, st)
        wl_codes = [x["code"] for x in res["dump_watchlist"]]
        self.assertNotIn("2317", wl_codes)
        self.assertIn("3333", wl_codes)

    def test_vip_dump_alert_ignores_hq_only_surge(self):
        merged = {}
        prices = {}
        for i in range(12):
            dt = f"2026-12-{i + 1:02d}"
            is_last = i == 11
            pure_net = 100 if is_last else 300 + i * 20
            merged[dt] = {
                "branches": [
                    {"name": "元大", "role": "總公司/法人", "buy": [{"code": "2330", "name": "台積電", "buy": 5000 if is_last else 100, "sell": 0, "net": 5000 if is_last else 100}], "sell": []},
                    {"name": "凱基-台北", "role": "隔日沖", "buy": [{"code": "2359", "name": "所羅門", "buy": pure_net + 100, "sell": 100, "net": pure_net}], "sell": []},
                ]
            }
            prices[dt] = {"2330": 1000.0, "2359": 100.0}
        res = bp.aggregate_vip_brokers(merged, prices, {}, {"2330": "半導體業", "2359": "其他電子業"})
        self.assertFalse(res["dt_dump_alert"])

    def test_vip_dump_watchlist_log_score_prefers_high_share_and_lu(self):
        dt = "2026-12-24"
        merged = {dt: {"branches": [
            {"name": "凱基-台北", "role": "隔日沖", "buy": [
                {"code": "1111", "name": "小鎖漲", "buy": 1000, "sell": 0, "net": 1000},  # 1.0 yi, 20% share, LU
                {"code": "2222", "name": "大未鎖", "buy": 1500, "sell": 0, "net": 1500},  # 1.5 yi, 1.5% share, not LU
            ], "sell": []},
            {"name": "凱基-松山", "role": "隔日沖", "buy": [
                {"code": "1111", "name": "小鎖漲", "buy": 300, "sell": 0, "net": 300},
            ], "sell": []},
        ]}}
        prices = {dt: {"1111": 100.0, "2222": 100.0}}
        st = {
            "1111": {"name": "小鎖漲", "sector": "電子零組件業", "close": 100.0, "pct": 9.9, "is_lu": True, "is_broken": False, "turnover_yi": 5.0},
            "2222": {"name": "大未鎖", "sector": "半導體業", "close": 100.0, "pct": 5.5, "is_lu": False, "is_broken": False, "turnover_yi": 100.0},
        }
        res = bp.aggregate_vip_brokers(merged, prices, {}, {"1111": "電子零組件業", "2222": "半導體業"}, {dt: {"1111"}}, st)
        self.assertEqual(res["dump_watchlist"][0]["code"], "1111")

    def test_vip_lu_premium_compare_separates_orphan_and_smart_led(self):
        lu_fac = {"2026-12-23": {
            "A": {"smart_net_yi": -0.2, "dt_pure_net_yi": 0.4},
            "B": {"smart_net_yi": 0.6, "dt_pure_net_yi": -0.1},
            "C": {"smart_net_yi": 0.5, "dt_pure_net_yi": 0.3},
        }}
        lu_obs = {"2026-12-23": {
            "A": (2.0, -1.0, False, True, False),
            "B": (3.0, 4.0, True, False, True),
            "C": (1.5, 2.0, True, False, False),
        }}
        out = {x["key"]: x for x in bp.compute_vip_lu_premium_compare(lu_fac, lu_obs)}
        self.assertEqual(out["pure_dt_orphan"]["n"], 1)
        self.assertEqual(out["pure_dt_orphan"]["stifle_rate"], 100.0)
        self.assertEqual(out["smart_led"]["n"], 1)
        self.assertEqual(out["smart_led"]["cont_lu_rate"], 100.0)
        self.assertEqual(out["resonance"]["n"], 1)


class TestV2TemperatureAndStages(unittest.TestCase):
    def test_crash_zero_lu_sets_lock_and_profit_to_zero_not_50(self):
        # 2025-04-07 style: lu=0, ld=1695, lock_rate=None, prev_lu_close_ret=None
        t, bd = bp.compute_temperature_and_breakdown(
            lu_cnt=0, ld_cnt=1695, lock_rate_pct=None, prev_lu_close_ret=None,
            prev_lu_win_rate=None, prev_lu_stifle_rate=None, pct_ma20=1.7, pct_ma5=1.0,
            max_streak=0, vol_ratio_20d=0.7, prev_lu_cnt=10,
        )
        by_k = {x["key"]: x for x in bd}
        self.assertEqual(by_k["lock_rate_quality"]["score"], 0.0)
        self.assertEqual(by_k["profit_effect"]["score"], 0.0)
        self.assertLess(t, 10.0)

    def test_classify_stage_sharp_drop_gates_force_ebb(self):
        # Single-day temp drop <= -12
        self.assertEqual(bp.classify_stage(55.0, 62.0, 0.0, 30, 5, 10, 75.0, 20.0, 1.5, 50.0, prev_temp=68.0), "ebb")
        # taiex_pct <= -2.5
        self.assertEqual(bp.classify_stage(60.0, 62.0, 1.0, 30, 5, 10, 75.0, 20.0, 1.5, 50.0, taiex_pct=-2.8), "ebb")
        # ld > lu and pct_ma20 < 25
        self.assertEqual(bp.classify_stage(50.0, 55.0, 1.0, 10, 14, 5, 70.0, 20.0, 1.5, 19.8), "ebb")

    def test_classify_stage_climax_requires_breadth_ge_30(self):
        # 2025-04-15 style: temp=85.6, ema3=71.1, pct_ma20=8.3 -> must NOT jump to climax!
        self.assertNotEqual(bp.classify_stage(85.6, 71.1, 20.0, 124, 2, 25, 83.0, 18.0, 5.0, 8.3), "climax")
        self.assertEqual(bp.classify_stage(85.6, 80.0, 20.0, 124, 2, 25, 83.0, 18.0, 5.0, 55.0), "climax")

    def test_classify_stage_mild_hysteresis(self):
        # main_rally holds at ema3=58.5, pct_ma20=41.0, prev_lu_close_ret=0.2
        self.assertEqual(bp.classify_stage(58.0, 58.5, 0.0, 30, 3, 10, 70.0, 25.0, 0.2, 41.0, prev_stage="main_rally"), "main_rally")
        # Without prev_stage="main_rally", it would be startup
        self.assertEqual(bp.classify_stage(58.0, 58.5, 0.0, 30, 3, 10, 70.0, 25.0, 0.2, 41.0, prev_stage="startup"), "startup")
        # ebb holds when temp_ema3 < 52 and temp < 52
        self.assertEqual(bp.classify_stage(50.0, 49.0, 1.0, 20, 4, 8, 70.0, 20.0, 1.0, 35.0, prev_stage="ebb"), "ebb")

    def test_unified_bear_override_independent_of_lab_regime(self):
        self.assertTrue(bp.compute_bear_override("main_rally", 48.4, 38040.0, 38930.0, 290.0, 300.0, lab_regime="bull"))
        self.assertTrue(bp.compute_bear_override("climax", 37.5, 39000.0, 38000.0, 310.0, 300.0, lab_regime="bull"))
        self.assertFalse(bp.compute_bear_override("main_rally", 50.0, 39000.0, 38000.0, 310.0, 300.0, lab_regime="bear"))


class TestHistoricalTwins(unittest.TestCase):
    def test_historical_twins_excludes_recent_20_days_and_spaces_results(self):
        recs = []
        sig_t1, sig_t3, sig_t5 = {}, {}, {}
        for i in range(120):
            is_near = i >= 100
            recs.append({
                "d": f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
                "stage": "main_rally",
                "temp_ema3": 65.0 if (is_near or i in (30, 50, 70)) else 40.0 + (i % 15),
                "temp_ema3_delta_5d": 2.0 if (is_near or i in (30, 50, 70)) else -4.0 + (i % 7),
                "lock_rate": 70.0 if (is_near or i in (30, 50, 70)) else 48.0 + (i % 10),
                "prev_lu_close_ret": 2.0 if (is_near or i in (30, 50, 70)) else -0.5 + (i % 5) * 0.3,
                "pct_ma20": 50.0 if (is_near or i in (30, 50, 70)) else 25.0 + (i % 20),
                "vol_ratio_20d": 1.0 if (is_near or i in (30, 50, 70)) else 0.7 + (i % 6) * 0.1,
                "taiex_vs_ma20_pct": 1.5 if (is_near or i in (30, 50, 70)) else -3.0 + (i % 5),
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
        self.assertGreaterEqual(res["twins"][0]["sim_pct"], 99.0)

    def test_historical_twins_ice_day_with_none_lock_rate_returns_non_empty(self):
        recs = []
        sig_t1, sig_t3, sig_t5 = {}, {}, {}
        for i in range(80):
            recs.append({
                "d": f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
                "stage": "ice" if i in (25, 45) else "ebb",
                "temp_ema3": 18.0 if i in (25, 45, 79) else 45.0,
                "temp_ema3_delta_5d": -15.0 if i in (25, 45, 79) else 1.0,
                "lock_rate": None if i == 79 else 50.0,
                "prev_lu_close_ret": -2.0,
                "pct_ma20": 5.0 if i in (25, 45, 79) else 40.0,
                "vol_ratio_20d": 0.9,
                "taiex_vs_ma20_pct": -8.0 if i in (25, 45, 79) else 0.0,
                "taiex": 20000.0 + i * 20.0,
            })
            sig_t1[i] = [(0.5, -1.0, False, True)]
            sig_t3[i] = [(1.0, True)]
            sig_t5[i] = [(2.0, True)]
        res = bp.compute_historical_twins(recs, sig_t1, sig_t3, sig_t5, exclude_recent_days=20, top_k=5)
        self.assertGreater(res["summary"]["count"], 0)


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
        # v2.0 Fed 2026/11 revised schedule -> 15 FOMC meetings in 2026-2027
        fomc_dates = [e["date"] for e in cal if e["type"] == "fomc"]
        self.assertEqual(len(fomc_dates), 15)
        self.assertIn("2027-11-18", fomc_dates)
        self.assertNotIn("2027-10-28", fomc_dates)
        self.assertNotIn("2027-12-09", fomc_dates)
        self.assertEqual(len([e for e in cal if e["type"] == "us_cpi"]), 24)
        self.assertEqual(len([e for e in cal if e["type"] == "us_nfp"]), 24)
        self.assertEqual(len([e for e in cal if e["type"] == "us_quad_witching"]), 8)

    def test_event_calendar_v2_18_official_corrections(self):
        cal = bp.build_event_calendar((2026, 2027))
        holidays = {e["date"] for e in cal if e["type"] == "holiday"}
        # 2027 Lunar New Year: 2/2 & 2/3 settlement-only, reopen 2/11 (not holiday)
        self.assertIn("2027-02-02", holidays)
        self.assertIn("2027-02-03", holidays)
        self.assertNotIn("2027-02-11", holidays)
        self.assertNotIn("2027-02-12", holidays)
        # 2027 Jan revenue deadline moves to reopen day 2027-02-11
        rev_jan27 = [e for e in cal if e["type"] == "revenue" and e["title"] == "1月營收截止" and e["date"].startswith("2027")]
        self.assertEqual(rev_jan27[0]["date"], "2027-02-11")
        # 2027 Peace Memorial Day: only 2027-03-01 holiday, 2027-02-26 is open for MSCI
        self.assertNotIn("2027-02-26", holidays)
        self.assertIn("2027-03-01", holidays)
        msci_feb27 = [e for e in cal if e["type"] == "msci" and e["date"].startswith("2027-02")]
        self.assertEqual(msci_feb27[0]["date"], "2027-02-26")
        # Taiwan new national holidays
        for dt in ("2026-09-28", "2026-10-26", "2027-09-28", "2027-10-25", "2027-12-24"):
            self.assertIn(dt, holidays, f"Missing holiday {dt}")
        # Official US NFP overrides (no 2027-01-01 New Year's Day!)
        nfp_dates = {e["date"] for e in cal if e["type"] == "us_nfp"}
        self.assertNotIn("2027-01-01", nfp_dates)
        for dt in ("2026-01-09", "2026-02-11", "2026-05-08", "2026-07-02", "2027-01-08"):
            self.assertIn(dt, nfp_dates, f"Missing official NFP {dt}")
        # Quad witching shifted before Juneteenth
        qw_dates = {e["date"] for e in cal if e["type"] == "us_quad_witching"}
        self.assertIn("2026-06-18", qw_dates)
        self.assertIn("2027-06-17", qw_dates)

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


class TestBackfillMacroParsers(unittest.TestCase):
    def test_parse_finmind_fut_insti_tx_and_mtx(self):
        tx_rows = [
            {"date": "2026-12-24", "futures_id": "TX", "institutional_investors": "外資及陸資", "long_open_interest_balance_volume": 10000, "short_open_interest_balance_volume": 109484},
            {"date": "2026-12-24", "futures_id": "TX", "institutional_investors": "投信", "long_open_interest_balance_volume": 5000, "short_open_interest_balance_volume": 3000},
        ]
        tx = bm.parse_finmind_fut_insti(tx_rows, "TX")
        self.assertEqual(tx["2026-12-24"]["txForeignOiNet"], -99484)
        self.assertEqual(tx["2026-12-24"]["txTrustOiNet"], 2000)

        mtx_rows = [
            {"date": "2026-12-24", "futures_id": "MTX", "institutional_investors": "外資", "long_open_interest_balance_volume": 100, "short_open_interest_balance_volume": 500},
            {"date": "2026-12-24", "futures_id": "MTX", "institutional_investors": "投信", "long_open_interest_balance_volume": 50, "short_open_interest_balance_volume": 0},
            {"date": "2026-12-24", "futures_id": "MTX", "institutional_investors": "自營商", "long_open_interest_balance_volume": 100, "short_open_interest_balance_volume": 200},
        ]
        mtx = bm.parse_finmind_fut_insti(mtx_rows, "MTX")
        # insti sum = -400 + 50 - 100 = -450 -> retail net = +450
        self.assertEqual(mtx["2026-12-24"]["mtxRetailNet"], 450)

    def test_parse_finmind_fut_daily_oi_filters_spread_and_afterhours(self):
        rows = [
            {"date": "2026-12-24", "futures_id": "MTX", "trading_session": "position", "contract_date": "202701", "open_interest": 30000},
            {"date": "2026-12-24", "futures_id": "MTX", "trading_session": "position", "contract_date": "202701/202702", "open_interest": 9999},
            {"date": "2026-12-24", "futures_id": "MTX", "trading_session": "after_market", "contract_date": "202701", "open_interest": 5000},
            {"date": "2026-12-24", "futures_id": "MTX", "trading_session": "position", "contract_date": "202702", "open_interest": 5000},
        ]
        oi = bm.parse_finmind_fut_daily_oi(rows, "MTX")
        self.assertEqual(oi["2026-12-24"], 35000)

    def test_parse_finmind_opt_insti_txo(self):
        rows = [
            {"date": "2026-12-24", "option_id": "TXO", "institutional_investors": "外資", "call_put": "買權", "long_open_interest_balance_volume": 1000, "short_open_interest_balance_volume": 400, "long_open_interest_balance_amount": 800000, "short_open_interest_balance_amount": 113000},
            {"date": "2026-12-24", "option_id": "TXO", "institutional_investors": "外資", "call_put": "賣權", "long_open_interest_balance_volume": 200, "short_open_interest_balance_volume": 500, "long_open_interest_balance_amount": 100000, "short_open_interest_balance_amount": 250000},
        ]
        opt = bm.parse_finmind_opt_insti(rows)
        self.assertEqual(opt["2026-12-24"]["txoForeignCallOiNet"], 600)
        self.assertAlmostEqual(opt["2026-12-24"]["txoForeignCallValYi"], 6.87, places=2)
        self.assertAlmostEqual(opt["2026-12-24"]["txoForeignPutValYi"], -1.5, places=2)

    def test_parse_finmind_insti_and_margin_totals(self):
        insti = bm.parse_finmind_insti_total([
            {"date": "2026-12-24", "name": "Foreign_Investor", "buy": 500e8, "sell": 300e8},
            {"date": "2026-12-24", "name": "Investment_Trust", "buy": 100e8, "sell": 80e8},
            {"date": "2026-12-24", "name": "Dealer_self", "buy": 10e8, "sell": 5e8},
            {"date": "2026-12-24", "name": "Dealer_Hedging", "buy": 5e8, "sell": 6.21e8},
        ])
        self.assertAlmostEqual(insti["2026-12-24"]["twseInstTotalYi"], 223.79, places=2)

        mg = bm.parse_finmind_margin_total([
            {"date": "2026-12-24", "name": "MarginPurchaseMoney", "TodayBalance": 4203.95e8, "YesBalance": 4190.0e8},
            {"date": "2026-12-24", "name": "MarginPurchase", "TodayBalance": 800000, "YesBalance": 795000},
        ])
        self.assertAlmostEqual(mg["2026-12-24"]["marginBalYi"], 4203.95, places=2)
        self.assertEqual(mg["2026-12-24"]["marginLotsChg"], 5000)

    def test_compute_margin_maint_ratio_formula_and_coverage_guard(self):
        rows = [["2330", "", "", "", "", "", "1,000"], ["2317", "", "", "", "", "", "500"]]
        closes = {"2330": 1000.0, "2317": 200.0}
        # MV = 1000*1000*1000 + 500*1000*200 = 1.1e9 = 1,100,000 k; amt_k = 700,000 k -> 157.14%
        ok = bm.compute_margin_maint_ratio(rows, closes, margin_amt_k=700000.0)
        self.assertAlmostEqual(ok["ratio"], 157.14, places=2)
        self.assertEqual(ok["coverage_pct"], 100.0)
        # Missing closes drops coverage below 90% -> returns None (no fake number)
        bad = bm.compute_margin_maint_ratio(rows, {"2317": 200.0}, margin_amt_k=700000.0)
        self.assertIsNone(bad["ratio"])

    def test_parse_yahoo_chart_payload_and_merge_us_history(self):
        payload = {"chart": {"result": [{
            "timestamp": [1704153600, 1704240000],
            "indicators": {"quote": [{"open": [100.0, 102.0], "close": [100.0, 105.0]}]},
        }]}}
        bars = bm.parse_yahoo_chart_payload(payload)
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[1][3], 5.0)
        merged = bm.merge_us_history({}, {"^SOX": bars})
        self.assertEqual(merged["symbols"], ["^SOX"])
        self.assertEqual(len(merged["data"]["^SOX"]), 2)

    def test_merge_archive_days_preserves_existing_values_by_default(self):
        days = {"2026-12-24": {"date": "2026-12-24", "txForeignOiNet": -100}}
        bm.merge_archive_days(days, {"2026-12-24": {"txForeignOiNet": -999, "twseMaintRatio": 154.45}}, overwrite=False)
        self.assertEqual(days["2026-12-24"]["txForeignOiNet"], -100)
        self.assertEqual(days["2026-12-24"]["twseMaintRatio"], 154.45)


class TestV2NewModules(unittest.TestCase):
    def test_load_fundamental_api_and_attach_tags(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "data" / "api"
            p.mkdir(parents=True)
            (p / "fundamental_api.json").write_text(json.dumps({
                "trade_date": "2026-12-24",
                "cols": ["vm", "vp", "rm", "ry"],
                "s": {"2330": [10, 5, 0, 28.4], "4174": [52, 1, 21, -12.3]},
            }), encoding="utf-8")
            fmap, meta = bp.load_fundamental_api(Path(td))
            self.assertEqual(meta["stocks"], 2)
            items = bp.attach_fundamental_tags([{"code": "2330"}, {"code": "4174"}, {"code": "9999"}], fmap)
            self.assertEqual((items[0]["fv"], items[0]["frm"], items[0]["fry"]), (1, 0, 28.4))
            self.assertEqual((items[1]["fv"], items[1]["frm"], items[1]["fry"]), (5, 21, -12.3))
            self.assertNotIn("fv", items[2])

    def test_load_sbl_daily_totals_and_streak(self):
        with tempfile.TemporaryDirectory() as td:
            sdir = Path(td) / "data" / "archive_sync"
            sdir.mkdir(parents=True)
            fake_days = {}
            for dt, bal, chg in [("2026-12-22", 1000, -10), ("2026-12-23", 990, -20), ("2026-12-24", 970, -30)]:
                fake_days[dt] = {str(1100 + i): [f"S{i}", bal, chg, 5, 10] for i in range(510)}
            with gzip.open(sdir / "sbl_history.json.gz", "wt", encoding="utf-8") as fp:
                json.dump({"cols": ["name", "sblBalance", "sblChg", "sblSell", "sblReturn"], "days": fake_days}, fp)
            tots = bp.load_sbl_daily_totals(Path(td))
            self.assertEqual(len(tots), 3)
            self.assertEqual(tots["2026-12-24"]["sblChgLots"], -30 * 510)
            s = bp.summarize_sbl_streak(tots)
            self.assertEqual(s["streak_dir"], "cover")
            self.assertEqual(s["streak_days"], 3)
            self.assertFalse(s["pctile_ready"])
            self.assertIsNone(s["pctile"])

    def test_compute_us_conditional_matrix_buckets_and_hint(self):
        us_rows_sox = []
        us_rows_tsm = []
        us_rows_vix = []
        tw_recs = []
        idx_rows = []
        from datetime import date as _d, timedelta as _td
        cur = _d(2025, 1, 2)
        for i in range(80):
            while cur.weekday() >= 5:
                cur += _td(days=1)
            ds = cur.isoformat()
            prev_us = (cur - _td(days=1)).isoformat()
            sox_p = 3.0 if i % 4 == 0 else (-3.0 if i % 4 == 1 else 0.2)
            vix_c = 28.0 if i % 4 == 1 else 14.0
            us_rows_sox.append([prev_us, 100, 100 + sox_p, sox_p])
            us_rows_tsm.append([prev_us, 100, 100 + sox_p, sox_p])
            us_rows_vix.append([prev_us, vix_c, vix_c, 0.0])
            o_px = 20000.0 + i * 10
            c_px = o_px + (120 if sox_p > 0 else -120)
            tw_recs.append({"d": ds, "lu": 30, "prev_lu_close_ret": 1.2, "prev_lu_stifle_rate": 25.0, "prev_lu_win_rate": 58.0})
            idx_rows.append({"d": ds, "o": o_px, "c": c_px})
            cur += _td(days=1)
        us_obj = {"data": {"^SOX": us_rows_sox, "TSM": us_rows_tsm, "^VIX": us_rows_vix}}
        mat = bp.compute_us_conditional_matrix(us_obj, tw_recs, idx_rows, {"updated_at": "2025-05-01", "symbols": [{"symbol": "^SOX", "changePct": -2.8}, {"symbol": "^VIX", "price": 27.5}]})
        self.assertTrue(mat["available"])
        self.assertEqual(len(mat["buckets"]), 13)
        self.assertEqual(mat["overnight_hint"]["bucket_key"], "sox_dn2_vix_hi25")
        self.assertEqual(mat["overnight_hint"]["severity"], "danger")

    def test_compute_subthemes_payload_returns_editorial_note_and_leaders(self):
        rrg_dates = [f"2026-01-{i + 1:02d}" for i in range(40)]
        bench = [100.0 * (1.001 ** i) for i in range(40)]
        sub_rets = {tid: [[0.005] for _ in range(40)] for tid, _, _, _ in bp.SUBTHEMES_SPEC}
        sub_tv = [{tid: 10.0 for tid, _, _, _ in bp.SUBTHEMES_SPEC} for _ in range(10)]
        latest_st = {
            tid: {
                "stock_count": 6, "turnover_yi": 50.0, "sum_pct": 12.0, "pct_cnt": 6,
                "lu_cnt": 1, "broken_cnt": 0, "inst_net_yi": 5.0,
                "candidates": [{"code": codes[0], "name": "指標", "close": 100.0, "pct": 9.9, "turnover_yi": 10.0, "is_lu": True, "streak": 1, "rs": 90, "vol": 1000}],
            }
            for tid, _, _, codes in bp.SUBTHEMES_SPEC
        }
        payload, meta = bp.compute_subthemes_payload(rrg_dates, bench, sub_rets, sub_tv, latest_st, 1250.0, {}, {})
        self.assertEqual(len(payload), 25)
        self.assertIn("編輯參考分類", meta["editorial_note"])
        self.assertLessEqual(len(payload[0]["leaders"]), 5)
        self.assertNotIn("vol", payload[0]["leaders"][0])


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
    def test_synthetic_build_v20_microstructure_and_api_v20(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab_dir = root / "lab"
            sc_dir = root / "screener"
            fund_dir = root / "fund"
            out_dir = root / "out"
            (lab_dir / "data" / "history").mkdir(parents=True)
            (lab_dir / "data" / "archive_sync").mkdir(parents=True)
            (lab_dir / "data" / "api").mkdir(parents=True)
            (sc_dir / "data").mkdir(parents=True)
            (fund_dir / "data" / "api").mkdir(parents=True)

            days_map = {}
            zombie_prev = 10.0
            liquid_prev = 50.0
            for i in range(40):
                dt = f"2026-10-{(i % 28) + 1:02d}" if i < 28 else f"2026-11-{i - 27:02d}"
                rows = [["0050", "台灣50", "TWSE", 100, 110, 100, 110, 5000, 100, 0, 0, 100, 0, 0, 0, None]]
                for j in range(10):
                    code = f"{2300 + j}"
                    base_c = 50.0 + i * 0.2
                    o, h, l, c = base_c, base_c + 0.5, base_c - 0.5, base_c + 0.2
                    vol = 2000
                    if j == 0 and i in (38, 39):
                        lu = bp.tw_limit_up_price(liquid_prev)
                        o, h, l, c = round(lu - 0.5, 2), lu, round(lu - 0.5, 2), lu
                        liquid_prev = lu
                        vol = 3000
                    elif j == 0 and i == 37:
                        liquid_prev = c
                    if j == 2 and 36 <= i <= 39:
                        lu = bp.tw_limit_up_price(zombie_prev)
                        o, h, l, c = lu, lu, lu, lu
                        zombie_prev = lu
                        vol = 10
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
            (fund_dir / "data" / "api" / "fundamental_api.json").write_text(json.dumps({
                "trade_date": "2026-11-12", "cols": ["vm", "vp", "rm", "ry"], "s": {"2300": [10, 5, 0, 12.5]},
            }), encoding="utf-8")

            summary, long_obj, api = bp.build_pulse(
                lab_dir, sc_dir, root / "missing_idx.json", out_dir, fund_dir=fund_dir, live_notice_fetch=False
            )
            self.assertIsNone(summary["latest"]["dt_ratio"])
            self.assertEqual(summary["latest"]["max_streak_raw"], 4)
            self.assertEqual(summary["latest"]["max_streak"], 2)
            self.assertIn("microstructure", summary)
            self.assertIn("loss_bleed_turnaround", summary["microstructure"])
            self.assertIn("stage_calibration_bear_split", summary)
            self.assertNotIn("long_inst_margin_tail", summary["macro"])
            self.assertIn("futures_slopes", summary["macro"])
            self.assertIn("maint_regime", summary["macro"])
            self.assertIn("bear_override", long_obj["cols"])
            self.assertIn("broken_repair_rate", long_obj["cols"])
            self.assertIn("ld_antinuke_rate", long_obj["cols"])
            self.assertEqual(api["schema_version"], "2.2")
            self.assertIn("position_guide", api)
            self.assertIn("position_guide", summary)
            self.assertIn("margin_maint_ratio", api)
            self.assertIn("high_board_nuke", api)
            self.assertIn("loss_bleed_turnaround", api)
            self.assertIn("futures_slopes", api)
            self.assertIn("top3_subthemes", api)
            self.assertIn("us_overnight_hint", api)
            self.assertIn("sbl_streak", api)
            self.assertLess((out_dir / "pulse_summary.json").stat().st_size, 370 * 1024)
            self.assertLess((out_dir / "api" / "market_pulse_api.json").stat().st_size, 50 * 1024)


class TestV21Upgrades(unittest.TestCase):
    def test_atomic_write_gz_json_forces_mtime_zero(self):
        import struct
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "bp.json.gz"
            p2 = Path(td) / "bm.json.gz"
            bp.atomic_write_gz_json(p1, {"ok": True})
            bm.atomic_write_gz_json(p2, {"ok": True})
            for p in (p1, p2):
                raw = p.read_bytes()
                self.assertEqual(raw[:2], b"\x1f\x8b")
                self.assertEqual(struct.unpack("<I", raw[4:8])[0], 0)

    def test_merge_macro_archive_guards_stale_field_dates_and_preserves_existing(self):
        with tempfile.TemporaryDirectory() as td:
            arch_p = Path(td) / "macro_archive.json.gz"
            bp.atomic_write_gz_json(arch_p, {
                "version": "2.1",
                "days": {
                    "2026-12-28": {
                        "date": "2026-12-28",
                        "txForeignOiNet": -98632,
                        "mtxTotalOI": 24708,
                        "marginBalYi": 4177.34,
                    }
                },
            })
            # Screener macro.json carries forward 2026-12-24 TAIFEX under latest.date=2026-12-28
            incoming = {
                "field_dates": {"txForeignOiNet": "2026-12-24", "mtxRetailRatio": "2026-12-24", "marginBalYi": "2026-12-28"},
                "latest": {
                    "date": "2026-12-28",
                    "txForeignOiNet": -24000,   # stale 12-24 -> MUST be blocked
                    "mtxRetailRatio": 11.1,     # stale 12-24 -> MUST be blocked
                    "mtxTotalOI": 24333,        # already present -> MUST NOT clobber 24708
                    "marginBalYi": 4203.95,     # already present -> MUST NOT clobber 4177.34
                    "pcOiRatio": 118.5,         # no stale field_date -> allowed to fill missing
                },
            }
            merged = bp.merge_macro_archive(arch_p, incoming)
            d28 = merged["days"]["2026-12-28"]
            self.assertEqual(d28["txForeignOiNet"], -98632)
            self.assertEqual(d28["mtxTotalOI"], 24708)
            self.assertEqual(d28["marginBalYi"], 4177.34)
            self.assertNotIn("mtxRetailRatio", d28)
            self.assertEqual(d28["pcOiRatio"], 118.5)

    def test_us_lunar_new_year_cumulative_return_and_us_holiday_skip(self):
        # Simulate Lunar New Year: TW closes 2025-01-22, reopens 2025-02-03.
        # US trades 6 sessions during TW closure: 5 days of -1.5%, then final bar +0.5%.
        # Old single-bar bug saw +0.5%; true geometric cumulative return is ~ -6.83%!
        # Also include a US holiday on 2025-02-04 (0 US bars in [2025-02-03, 2025-02-04)) which must be skipped.
        from datetime import date, timedelta
        pad_dates = []
        d0 = date(2024, 9, 1)
        while len(pad_dates) < 60:
            if d0.weekday() < 5:
                pad_dates.append(d0.isoformat())
            d0 += timedelta(days=1)

        lny_sox = [
            ["2025-01-21", 100.0, 100.0, 0.0],
            ["2025-01-22", 100.0, 98.5, -1.5],
            ["2025-01-23", 98.5, 97.0225, -1.5],
            ["2025-01-24", 97.0225, 95.5672, -1.5],
            ["2025-01-27", 95.5672, 94.1337, -1.5],
            ["2025-01-28", 94.1337, 92.7217, -1.5],
            ["2025-01-31", 92.7217, 93.1853, 0.5],  # last bar is positive, cumulative is deeply negative!
        ]
        us_sox = [[d, 100.0, 100.0, 0.0] for d in pad_dates] + lny_sox
        us_tsm = [[r[0], r[1], r[2], r[3]] for r in us_sox]
        us_ixic = [[r[0], 100.0, 100.0, 0.0] for r in us_sox]
        us_vix = [[r[0], 18.0, 18.0, 0.0] for r in us_sox]
        us_obj = {"data": {"^SOX": us_sox, "TSM": us_tsm, "^IXIC": us_ixic, "^VIX": us_vix}}

        # Check pure geometric window helper directly
        sox_map = {r[0]: (r[1], r[2], r[3]) for r in lny_sox}
        win_ret = bp.compute_us_window_return(sox_map, [r[0] for r in lny_sox[1:]])
        expected = (((1 - 0.015) ** 5) * 1.005 - 1.0) * 100.0
        self.assertAlmostEqual(win_ret, expected, places=2)
        self.assertLess(win_ret, -6.5)

        daily_records = [
            {"d": "2025-01-22", "stage": "main_rally", "lu": 30, "prev_lu_close_ret": 1.0, "prev_lu_stifle_rate": 20.0, "otc_pct": 0.5},
            {"d": "2025-02-03", "stage": "ebb", "lu": 5, "prev_lu_close_ret": -4.0, "prev_lu_stifle_rate": 60.0, "otc_pct": -3.5},
            {"d": "2025-02-04", "stage": "ice", "lu": 8, "prev_lu_close_ret": -1.0, "prev_lu_stifle_rate": 30.0, "otc_pct": 0.2},
        ]
        idx_rows = [
            {"d": "2025-01-22", "o": 23000.0, "c": 23000.0, "pct": 0.2},
            {"d": "2025-02-03", "o": 22300.0, "c": 22100.0, "pct": -3.91},
            {"d": "2025-02-04", "o": 22150.0, "c": 22200.0, "pct": 0.45},
        ]
        # Under 60 US trading days must honestly return available=False
        short_mat = bp.compute_us_conditional_matrix({"data": {"^SOX": lny_sox}}, daily_records, idx_rows)
        self.assertFalse(short_mat["available"])

        mat = bp.compute_us_conditional_matrix(us_obj, daily_records, idx_rows)
        self.assertTrue(mat["available"])
        self.assertEqual(mat["alignment_mode"], "cumulative_holiday_window")
        self.assertEqual(mat["matched_tw_days"], 1)  # 2025-02-03 matched; 2025-02-04 skipped (0 US bars)
        self.assertEqual(mat["multi_bar_holiday_days"], 1)
        self.assertEqual(mat["skipped_us_holiday_days"], 1)
        # 2025-02-03 must land in sox_dn_25 (cumulative ~ -6.8%), NOT sox_flat!
        b_map = {b["key"]: b for b in mat["buckets"]}
        self.assertEqual(b_map["sox_dn_25"]["n"], 1)
        self.assertTrue(b_map["sox_dn_25"]["low_sample"])
        self.assertEqual(b_map["sox_flat"]["n"], 0)
        # 2D matrix must use prev day (2025-01-22 stage=main_rally -> mid), zero lookahead!
        cells = {(c["temp_state"], c["us_scenario"]): c for c in mat["temp_x_us_matrix"]["cells"]}
        self.assertEqual(cells[("mid", "us_drop")]["n"], 1)
        self.assertTrue(cells[("mid", "us_drop")]["low_sample"])
        self.assertEqual(cells[("high", "us_drop")]["n"], 0)

    def test_evaluate_premarket_bleed_warning_high_temp_and_tsm_outperform(self):
        # High temp + TSM outperforming Nasdaq -> danger
        w1 = bp.evaluate_premarket_bleed_warning("high", 2.2, 4.1, 1.2)
        self.assertTrue(w1["active"])
        self.assertEqual(w1["level"], "danger")
        self.assertTrue(w1["tsm_outperform"])
        self.assertIn("拉積盤抽血", w1["title"])
        # High temp + broad SOX surge without TSM bleed -> warning
        w2 = bp.evaluate_premarket_bleed_warning("high", 2.1, 1.2, 1.8)
        self.assertTrue(w2["active"])
        self.assertEqual(w2["level"], "warning")
        # Low/Mid temp + TSM surge -> inactive
        self.assertFalse(bp.evaluate_premarket_bleed_warning("low", 2.5, 4.5, 1.0)["active"])
        self.assertFalse(bp.evaluate_premarket_bleed_warning("mid", 2.5, 4.5, 1.0)["active"])

    def test_taifex_settlement_date_and_holiday_postponement(self):
        # 2026-12: 1st is Tue, 3rd Wed is 2026-12-16
        self.assertTrue(bp.is_taifex_settlement_date("2026-12-16"))
        self.assertFalse(bp.is_taifex_settlement_date("2026-12-17"))
        # 2026-02: 3rd Wed is 2026-02-18 (Lunar New Year holiday!) -> postpones to 2026-02-23
        self.assertFalse(bp.is_taifex_settlement_date("2026-02-18"))
        self.assertTrue(bp.is_taifex_settlement_date("2026-02-23"))

    def test_retail_eq_metrics_and_futures_slopes_across_settlement(self):
        row = {"mtxRetailNet": 5000, "mtxTotalOI": 25000, "tmfRetailNet": 15000, "tmfTotalOI": 75000}
        eq = bp.compute_retail_eq_metrics(row)
        # (5000 + 3000) / (25000 + 15000) = 8000 / 40000 = 20.0%, tmf share = 15000/40000 = 37.5%
        self.assertEqual(eq["retailEqRatio"], 20.0)
        self.assertEqual(eq["tmfEqSharePct"], 37.5)
        # Missing TMF must return None, never zero
        self.assertIsNone(bp.compute_retail_eq_metrics({"mtxRetailNet": 5000, "mtxTotalOI": 25000})["retailEqRatio"])

        days_map = {
            "2026-12-14": {"txForeignOiNet": -40000, "mtxRetailNet": 2000, "mtxTotalOI": 20000, "tmfRetailNet": 5000, "tmfTotalOI": 50000, "mtxRetailRatio": 10.0, "tmfRetailRatio": 10.0},
            "2026-12-15": {"txForeignOiNet": -42000, "mtxRetailNet": 2200, "mtxTotalOI": 20000, "tmfRetailNet": 5500, "tmfTotalOI": 50000, "mtxRetailRatio": 11.0, "tmfRetailRatio": 11.0},
            "2026-12-16": {"txForeignOiNet": -30000, "mtxRetailNet": 1000, "mtxTotalOI": 10000, "tmfRetailNet": 2500, "tmfTotalOI": 25000, "mtxRetailRatio": 10.0, "tmfRetailRatio": 10.0},
            "2026-12-17": {"txForeignOiNet": -32000, "mtxRetailNet": 1500, "mtxTotalOI": 12000, "tmfRetailNet": 3000, "tmfTotalOI": 30000, "mtxRetailRatio": 12.5, "tmfRetailRatio": 10.0},
            "2026-12-18": {"txForeignOiNet": -33000, "mtxRetailNet": 1800, "mtxTotalOI": 12000, "tmfRetailNet": 3600, "tmfTotalOI": 30000, "mtxRetailRatio": 15.0, "tmfRetailRatio": 12.0},
        }
        slopes = bp.compute_futures_slopes(days_map, sorted(days_map.keys()), {"2026-12-16"}, window=5)
        self.assertTrue(slopes["crosses_settlement"])
        self.assertEqual(slopes["settlement_dates_in_win"], ["2026-12-16"])
        # Raw 5d looks like +7000 cover due to settlement rollover, whereas clean post-settlement is -3000 shorting!
        self.assertEqual(slopes["metrics"]["txForeignOiNet"]["raw_5d_chg"], 7000.0)
        self.assertEqual(slopes["metrics"]["txForeignOiNet"]["clean_post_settle_chg"], -3000.0)
        self.assertEqual(slopes["metrics"]["txForeignOiNet"]["clean_base_date"], "2026-12-16")

    def test_margin_maint_ratio_spike_clamp_bounds_and_anomaly_detector(self):
        # Non-cap-reduction stock with corrupted 3x price glitch gets clamped to prev_close
        rows_ok = [
            ["2330", "TSMC", 0, 0, 0, 0, 1000],
            ["2317", "HH", 0, 0, 0, 0, 1000],
        ]
        res = bm.compute_margin_maint_ratio(
            stock_rows=rows_ok,
            close_map={"2330": 100.0, "2317": 300.0},
            margin_amt_k=125000.0,
            prev_close_map={"2330": 100.0, "2317": 100.0},
            cap_red_codes=set(),
        )
        self.assertEqual(res["clamped_stocks"], 1)
        self.assertAlmostEqual(res["ratio"], 160.0, places=1)

        # Out-of-bounds ratio (>300%) rejected honestly as None
        bad = bm.compute_margin_maint_ratio([["2330", "TSMC", 0, 0, 0, 0, 1000]], {"2330": 500.0}, 100000.0)
        self.assertIsNone(bad["ratio"])
        self.assertEqual(bad["anomaly"], "out_of_bounds")

        # Anomaly detector flags unexplained 27pp spike on flat TAIEX, ignores crash day
        days = {
            "2026-11-01": {"twseMaintRatio": 155.0},
            "2026-11-02": {"twseMaintRatio": 182.0},  # +27pp on flat market -> anomaly!
            "2026-11-03": {"twseMaintRatio": 158.0},  # -24pp on -8% crash -> legitimate!
        }
        anoms = bm.detect_maint_ratio_anomalies(days, index_pct_map={"2026-11-02": 0.4, "2026-11-03": -8.2})
        self.assertEqual(len(anoms), 1)
        self.assertEqual(anoms[0]["date"], "2026-11-02")

    def test_notice_disposal_parsing_classification_and_offline_fallback(self):
        self.assertEqual(bp.parse_roc_date_to_iso("115/12/28"), "2026-12-28")
        self.assertEqual(bp.parse_roc_date_to_iso("1151228"), "2026-12-28")
        self.assertEqual(bp.parse_disposal_period("115/12/21～115/12/30"), ("2026-12-21", "2026-12-30"))
        self.assertEqual(bp.parse_disposal_period("1151221~1151228｜連續3日"), ("2026-12-21", "2026-12-28"))
        self.assertEqual(bp.classify_disposal_state("2026-12-21", "2026-12-28", "2026-12-28"), "release")
        self.assertEqual(bp.classify_disposal_state("2026-12-21", "2026-12-31", "2026-12-28"), "active")
        self.assertEqual(bp.classify_disposal_state("2026-12-29", "2027-01-05", "2026-12-28"), "enter")
        self.assertIsNone(bp.classify_disposal_state("2026-12-01", "2026-12-15", "2026-12-28"))

        # Offline fallback reads screener_meta without network calls
        nd_map, status = bp.fetch_notice_disposal_map(
            "2026-12-28",
            screener_meta={
                "3259": {"isNotice": True, "isDisposal": True, "disposalInfo": "1151221~1151231"},
                "8932": {"isNotice": False, "isDisposal": True, "disposalInfo": "1151221~1151228"},
            },
            live_fetch=False,
        )
        self.assertTrue(status["fallback_used"])
        self.assertEqual(nd_map["3259"]["nt"], 1)
        self.assertEqual(nd_map["3259"]["dp"], "active")
        self.assertEqual(nd_map["8932"]["dp"], "release")
        items = [{"code": "3259"}, {"code": "8932"}, {"code": "2330"}]
        bp.attach_notice_disposal_tags(items, nd_map)
        self.assertEqual(items[0]["dp"], "active")
        self.assertEqual(items[1]["dp"], "release")
        self.assertNotIn("dp", items[2])

    def test_classify_dump_risk_tier_red_orphan_vs_yellow_relay(self):
        # Orphan pure-DT with 10.5% vol share & negative smart money -> red
        r_red = bp.classify_dump_risk_tier(10.5, -0.3, 1.2, True, False, 5.0)
        self.assertEqual(r_red["risk_tier"], "red")
        self.assertIn("紅燈", r_red["risk_tier_label"])
        # Strong wave/foreign backing (>0.35x DT & >=0.2億) & moderate vol share -> yellow
        r_yel = bp.classify_dump_risk_tier(5.5, 2.0, 1.0, True, False, 4.2)
        self.assertEqual(r_yel["risk_tier"], "yellow")
        self.assertIn("黃燈", r_yel["risk_tier_label"])
        # Broken board orphan with weak smart money -> red
        r_brk = bp.classify_dump_risk_tier(6.2, 0.0, 0.8, False, True, 11.4)
        self.assertEqual(r_brk["risk_tier"], "red")
        # High intraday amplitude (>=8% relay turnover) without tight lock & share <8% -> yellow
        r_amp = bp.classify_dump_risk_tier(6.2, 0.1, 0.8, True, False, 9.5)
        self.assertEqual(r_amp["risk_tier"], "yellow")

    def test_compute_loss_bleed_turnaround_states_and_ice_to_startup(self):
        recs = []
        for i in range(30):
            stage = "ice" if i % 5 == 0 else ("startup" if i % 5 == 1 else "ebb")
            is_turn = (i > 0 and i % 5 == 1)
            recs.append({
                "d": f"2026-01-{i+1:02d}" if i < 28 else f"2026-02-{i-27:02d}",
                "stage": stage,
                "prev_broken_n": 10,
                "prev_broken_repair_cnt": 7 if is_turn else 3,
                "broken_repair_rate": 70.0 if is_turn else 30.0,
                "broken_repair_ret": 2.5 if is_turn else -1.5,
                "prev_ld_n": 5,
                "prev_ld_antinuke_cnt": 4 if is_turn else 1,
                "ld_antinuke_rate": 80.0 if is_turn else 20.0,
                "ld_antinuke_ret": 1.0 if is_turn else -3.5,
            })
        # Make last 5 days strongly stopped
        for r in recs[-5:]:
            r["prev_broken_repair_cnt"], r["broken_repair_rate"], r["broken_repair_ret"] = 7, 70.0, 2.0
            r["prev_ld_antinuke_cnt"], r["ld_antinuke_rate"], r["ld_antinuke_ret"] = 3, 60.0, 0.5
        out = bp.compute_loss_bleed_turnaround(recs)
        self.assertEqual(out["bleed_state"], "stopped")
        self.assertEqual(out["ma5"]["broken_repair_rate"], 70.0)
        self.assertTrue(out["ice_to_startup_avg"]["low_sample"])  # n < 15 -> low_sample True
        self.assertGreaterEqual(out["ice_to_startup_avg"]["broken_repair_rate"], 60.0)


class TestRealBuiltDataIfPresent(unittest.TestCase):
    def test_repo_data_budgets_and_v21_schema(self):
        import struct
        sum_path = ROOT / "data" / "pulse_summary.json"
        api_path = ROOT / "data" / "api" / "market_pulse_api.json"
        long_path = ROOT / "data" / "pulse_history_long.json"
        if not sum_path.exists() or not api_path.exists():
            self.skipTest("data/ not built yet")
        self.assertLess(sum_path.stat().st_size, 370 * 1024)
        self.assertLess(api_path.stat().st_size, 50 * 1024)

        # Verify all data/*.json.gz enforce mtime=0
        for gz_p in sorted((ROOT / "data").glob("*.json.gz")):
            raw = gz_p.read_bytes()
            self.assertEqual(struct.unpack("<I", raw[4:8])[0], 0, f"Non-zero gzip mtime on {gz_p}")

        def _reject_const(x):
            raise AssertionError(f"Illegal JSON constant: {x}")

        s = json.loads(sum_path.read_text(encoding="utf-8"), parse_constant=_reject_const)
        a = json.loads(api_path.read_text(encoding="utf-8"), parse_constant=_reject_const)
        l = json.loads(long_path.read_text(encoding="utf-8"), parse_constant=_reject_const)

        for key in (
            "trade_date", "playbook", "latest", "stage_calibration", "stage_calibration_bear_split",
            "recent_series", "vip", "mainline", "sectors", "subthemes", "subthemes_meta",
            "microstructure", "macro", "events_calendar", "data_quality",
            "streak_leaders", "first_board_top15", "broken_board_top15", "historical_twins",
        ):
            self.assertIn(key, s)
        self.assertNotIn("long_inst_margin_tail", s["macro"])
        self.assertEqual(s["data_quality"]["subthemes_count"], 25)
        self.assertGreaterEqual(s["data_quality"]["us_history_days"], 1500)
        self.assertGreaterEqual(s["data_quality"]["maint_ratio_days"], 150)
        self.assertGreaterEqual(s["macro"]["coverage"]["fields"]["txForeignOiNet"]["valid_days"], 900)
        self.assertGreaterEqual(s["macro"]["coverage"]["fields"]["retailEqRatio"]["valid_days"], 500)
        self.assertTrue(s["macro"]["coverage"]["fields"]["twseMaintRatio"]["pctile_ready"])

        # v2.2 schema checks
        self.assertEqual(s["schema_version"], "2.2")
        self.assertIn("position_guide", s)
        for pgk in ("tier", "label", "pct_label", "max_slots", "reason", "taiex_vs_ma20", "taiex_vs_ma60", "br_5d", "capitulation_override", "override_note"):
            self.assertIn(pgk, s["position_guide"])
        self.assertIn(s["position_guide"]["tier"], ("full", "half", "probe", "stop"))
        self.assertEqual(s["macro"]["us_cond_matrix"]["alignment_mode"], "cumulative_holiday_window")
        self.assertEqual(len(s["macro"]["us_cond_matrix"]["temp_x_us_matrix"]["cells"]), 12)
        self.assertEqual(s["macro"]["maint_regime"]["change_date"], "2026-11-24")
        self.assertEqual(s["macro"]["maint_regime"]["capitulation_low_pct"], 130.0)
        self.assertEqual(s["macro"]["maint_regime"]["capitulation_high_pct"], 138.0)
        self.assertEqual(s["macro"]["maint_regime"]["anomaly_count"], 0)
        self.assertIn("loss_bleed_turnaround", s["microstructure"])
        self.assertIn("today_high_board_watch", s["microstructure"]["high_board_nuke"])
        self.assertIn("futures_slopes", s["macro"])

        # API v2.2 + backward compat checks
        for key in (
            "schema_version", "trade_date", "temperature", "stage", "sentiment",
            "breadth", "vip", "mainline", "top3_focus_sectors",
            "temp_ema3", "bear_override", "effective_max_streak", "max_streak_raw",
            "rrg_improving_top3", "historical_twins_summary",
            "margin_maint_ratio", "high_board_nuke", "loss_bleed_turnaround", "futures_slopes",
            "top3_subthemes", "us_overnight_hint", "sbl_streak", "position_guide",
        ):
            self.assertIn(key, a)
        self.assertEqual(a["schema_version"], "2.2")
        self.assertFalse(math.isnan(a["temperature"]))

        # Verify pure-14 dump_watchlist excludes HQ-only giants 2330/2382/6669 and includes v2.1 dual-tier fields
        dw_codes = {w["code"] for w in s["vip"]["dump_watchlist"]}
        for excluded in ("2330", "2382", "6669"):
            self.assertNotIn(excluded, dw_codes)
        for w in s["vip"]["dump_watchlist"]:
            self.assertGreaterEqual(w.get("dt_pure_cnt", 0), 1)
            self.assertGreaterEqual(w.get("dt_pure_net_yi", 0.0), 0.15)
            self.assertIn(w.get("risk_tier"), ("red", "yellow"))
            self.assertIn("dt_pure_vol_share_pct", w)

        # Verify historical crash/sharp-drop days in long JSON
        self.assertIn("bear_override", l["cols"])
        self.assertIn("broken_repair_rate", l["cols"])
        self.assertIn("ld_antinuke_rate", l["cols"])
        rmap = {r[0]: dict(zip(l["cols"], r)) for r in l["rows"]}
        if "2025-04-07" in rmap:
            self.assertEqual(rmap["2025-04-07"]["stage"], "ice")
        if "2025-04-08" in rmap:
            self.assertEqual(rmap["2025-04-08"]["stage"], "ice")
        if "2025-04-15" in rmap:
            self.assertNotEqual(rmap["2025-04-15"]["stage"], "climax")
        if "2024-08-02" in rmap:
            self.assertEqual(rmap["2024-08-02"]["stage"], "ebb")
        if "2022-06-13" in rmap:
            self.assertEqual(rmap["2022-06-13"]["stage"], "ebb")

        # Verify Top 3 focus excludes severe smart-money dump sectors (unless fallback warning)
        for item in s["playbook"]["top3_focus"]:
            if "warning" not in item:
                self.assertGreater(item["vip_smart_net_yi"], -5.0)
        for b in s["broken_board_top15"]:
            if (b.get("smart_net_yi") or 0.0) <= -0.5:
                self.assertNotEqual(b.get("absorb_tag"), "absorb")


class TestV22PositionGuide(unittest.TestCase):
    def test_stop_tier_ice_and_below_ma60_ebb_low_breadth(self):
        r_ice = bp.compute_position_guide(28000, 27800, 27000, 50.0, "ice", 30.0, 150.0)
        self.assertEqual(r_ice["tier"], "stop")
        self.assertEqual(r_ice["pct_label"], "0%")
        self.assertEqual(r_ice["max_slots"], 0)
        self.assertFalse(r_ice["capitulation_override"])

        r_ebb = bp.compute_position_guide(20000, 20500, 21000, 31.2, "ebb", 28.0, 145.0)
        self.assertEqual(r_ebb["tier"], "stop")
        self.assertEqual(r_ebb["pct_label"], "0%")
        self.assertEqual(r_ebb["max_slots"], 0)
        self.assertLess(r_ebb["taiex_vs_ma60"], 0)

    def test_full_tier_normal_and_climax_control(self):
        r_full = bp.compute_position_guide(28500, 28000, 27500, 55.0, "main_rally", 52.0, 156.0)
        self.assertEqual(r_full["tier"], "full")
        self.assertEqual(r_full["pct_label"], "100%")
        self.assertEqual(r_full["max_slots"], 5)
        self.assertGreater(r_full["taiex_vs_ma60"], 0)

        r_climax = bp.compute_position_guide(29200, 28500, 27800, 62.0, "climax", 48.0, 168.0)
        self.assertEqual(r_climax["tier"], "full")
        self.assertEqual(r_climax["pct_label"], "80%（高潮控倉）")
        self.assertEqual(r_climax["max_slots"], 4)
        self.assertIn("不追高", r_climax["reason"])

    def test_half_tier_below_ma60_above_ma20_breadth_ge_50(self):
        r_ok = bp.compute_position_guide(21500, 21000, 22000, 52.5, "startup", 42.0, 146.0)
        self.assertEqual(r_ok["tier"], "half")
        self.assertEqual(r_ok["pct_label"], "40%～60%")
        self.assertEqual(r_ok["max_slots"], 3)
        self.assertIn("未潰散", r_ok["reason"])

        r_weak_br = bp.compute_position_guide(21500, 21000, 22000, 52.5, "startup", 34.0, 146.0)
        self.assertEqual(r_weak_br["tier"], "half")
        self.assertIn("<38%", r_weak_br["reason"])

    def test_probe_tier_slow_bear_dead_cat_warning(self):
        r_probe = bp.compute_position_guide(16000, 15900, 16800, 39.0, "startup", 36.0, 142.0)
        self.assertEqual(r_probe["tier"], "probe")
        self.assertEqual(r_probe["pct_label"], "0%～20%")
        self.assertEqual(r_probe["max_slots"], 1)
        self.assertIn("2022 慢熊假反彈高危區", r_probe["reason"])
        self.assertIn("0～1 檔", r_probe["reason"])

    def test_capitulation_override_under_120_new_regime(self):
        # all_maint_ratio < 138% + startup -> True
        r_start = bp.compute_position_guide(19000, 19500, 21000, 28.0, "startup", 44.0, 134.5, ld_antinuke_rate=30.0)
        self.assertTrue(r_start["capitulation_override"])
        self.assertIn("極端斷頭反核觸發", r_start["override_note"])

        # all_maint_ratio < 138% + ld_antinuke_rate >= 45% even in ice -> True
        r_anti = bp.compute_position_guide(18800, 19500, 21000, 18.0, "ice", 40.0, 136.0, ld_antinuke_rate=48.0)
        self.assertEqual(r_anti["tier"], "stop")
        self.assertTrue(r_anti["capitulation_override"])
        self.assertIn("40%～60%", r_anti["override_note"])

        # all_maint_ratio >= 138% -> False even with startup and high antinuke
        r_high = bp.compute_position_guide(19000, 19500, 21000, 28.0, "startup", 44.0, 138.0, ld_antinuke_rate=60.0)
        self.assertFalse(r_high["capitulation_override"])
        self.assertEqual(r_high["override_note"], "")


class TestWorkflowGuards(unittest.TestCase):
    def test_workflows_anti_collision_and_self_heal_guards(self):
        wf_dir = ROOT / ".github" / "workflows"
        backfill = (wf_dir / "backfill_macro.yml").read_text(encoding="utf-8")
        daily = (wf_dir / "daily_pulse.yml").read_text(encoding="utf-8")

        # backfill_macro.yml must run weekly Sunday 03:40 TW and exclude today_tw + latest 3 trading days
        self.assertIn("cron: '40 19 * * 0'", backfill)
        self.assertNotIn("40 */6 * * *", backfill)
        self.assertIn("sorted(lab_dates)[:-3]", backfill)
        self.assertIn("dt < today_tw", backfill)
        self.assertIn("v2.3", backfill)

        # daily_pulse.yml must self-heal when archive core fields or futures_slopes latest are None
        self.assertIn("cron: '25 14 * * 1-5'", daily)
        self.assertIn("txForeignOiNet", daily)
        self.assertIn("mtxRetailRatio", daily)
        self.assertIn("twseMaintRatio", daily)
        self.assertIn("futures_slopes", daily)
        self.assertIn("self-heal", daily)
        self.assertIn("v2.3", daily)

        # Ensure embedded python blocks compile cleanly (indentation check without PyYAML)
        for text, marker in ((backfill, "python - <<'PY'"), (daily, "python - <<'PY'")):
            parts = text.split(marker)[1:]
            self.assertGreaterEqual(len(parts), 1)
            for part in parts:
                code_lines = []
                for ln in part.splitlines()[1:]:
                    if ln.strip() == "PY":
                        break
                    code_lines.append(ln)
                dedented = "\n".join(line[10:] if line.startswith(" " * 10) else line for line in code_lines)
                compile(dedented, "<workflow-py>", "exec")


class TestCrossYear2027Boundaries(unittest.TestCase):
    def test_roc_116_and_2027_date_parsing_across_all_scripts(self):
        for raw, expected in (
            ("116/01/04", "2027-01-04"),
            ("116/1/4", "2027-01-04"),
            ("1160104", "2027-01-04"),
            ("2027-01-04", "2027-01-04"),
            ("2027/01/04", "2027-01-04"),
            ("20270104", "2027-01-04"),
        ):
            self.assertEqual(fih.parse_roc_or_iso_date(raw), expected, f"fih failed on {raw}")
            self.assertEqual(bm.parse_date_iso(raw), expected, f"bm failed on {raw}")
            self.assertEqual(bp.parse_roc_date_to_iso(raw), expected, f"bp failed on {raw}")

        # Invalid leap day rejected cleanly
        self.assertIsNone(fih.parse_roc_or_iso_date("20270229"))
        self.assertIsNone(bm.parse_date_iso("1160229"))
        self.assertIsNone(bp.parse_roc_date_to_iso("1160229"))

    def test_cross_year_2026_to_2027_disposal_period_and_iter_months(self):
        s, e = bp.parse_disposal_period("115/12/28～116/01/08")
        self.assertEqual((s, e), ("2026-12-28", "2027-01-08"))
        self.assertEqual(bp.classify_disposal_state(s, e, "2027-01-04"), "active")
        self.assertEqual(bp.classify_disposal_state(s, e, "2027-01-08"), "release")

        from datetime import datetime
        months = fih.iter_months(2026, datetime(2027, 1, 2, 16, 0, tzinfo=fih.TZ_TW))
        self.assertEqual(months[-2:], [(2026, 12), (2027, 1)])

    def test_2027_settlement_dates_and_event_calendar(self):
        # 2027-01 & 2027-02 3rd Wednesdays are normal trading days
        self.assertTrue(bp.is_taifex_settlement_date("2027-01-20"))
        self.assertTrue(bp.is_taifex_settlement_date("2027-02-17"))
        # 2027-09-15 is Mid-Autumn Festival -> postpones to 2027-09-16
        self.assertFalse(bp.is_taifex_settlement_date("2027-09-15"))
        self.assertTrue(bp.is_taifex_settlement_date("2027-09-16"))

        evs = bp.build_event_calendar((2026, 2027))
        rev_jan = [e for e in evs if e["type"] == "revenue" and e["date"].startswith("2027-01")]
        rev_feb = [e for e in evs if e["type"] == "revenue" and e["date"].startswith("2027-02")]
        self.assertEqual(rev_jan[0]["date"], "2027-01-11")  # Sun 1/10 -> Mon 1/11
        self.assertEqual(rev_feb[0]["date"], "2027-02-11")  # LNY 2/10 -> open 2/11

    def test_cross_year_futures_5d_slopes_2026_to_2027(self):
        days_map = {
            "2026-12-28": {"txForeignOiNet": -98000, "mtxRetailNet": 5000, "mtxTotalOI": 25000, "tmfRetailNet": 15000, "tmfTotalOI": 75000, "mtxRetailRatio": 20.0, "tmfRetailRatio": 20.0},
            "2026-12-29": {"txForeignOiNet": -99000, "mtxRetailNet": 5200, "mtxTotalOI": 26000, "tmfRetailNet": 15200, "tmfTotalOI": 76000, "mtxRetailRatio": 20.0, "tmfRetailRatio": 20.0},
            "2026-12-30": {"txForeignOiNet": -100000, "mtxRetailNet": 5400, "mtxTotalOI": 27000, "tmfRetailNet": 15400, "tmfTotalOI": 77000, "mtxRetailRatio": 20.0, "tmfRetailRatio": 20.0},
            "2026-12-31": {"txForeignOiNet": -101000, "mtxRetailNet": 5600, "mtxTotalOI": 28000, "tmfRetailNet": 15600, "tmfTotalOI": 78000, "mtxRetailRatio": 20.0, "tmfRetailRatio": 20.0},
            "2027-01-04": {"txForeignOiNet": -96000, "mtxRetailNet": 4800, "mtxTotalOI": 24000, "tmfRetailNet": 12000, "tmfTotalOI": 60000, "mtxRetailRatio": 20.0, "tmfRetailRatio": 20.0},
            "2027-01-05": {"txForeignOiNet": -93000, "mtxRetailNet": 4500, "mtxTotalOI": 25000, "tmfRetailNet": 12500, "tmfTotalOI": 62500, "mtxRetailRatio": 18.0, "tmfRetailRatio": 20.0},
        }
        slopes = bp.compute_futures_slopes(days_map, sorted(days_map.keys()), set(), window=5)
        self.assertEqual(slopes["latest_date"], "2027-01-05")
        self.assertFalse(slopes["crosses_settlement"])
        self.assertEqual(slopes["metrics"]["txForeignOiNet"]["raw_5d_chg"], 5000.0)
        self.assertEqual(slopes["metrics"]["retailEqRatio"]["clean_base_date"], "2026-12-28")
        self.assertIsNotNone(slopes["metrics"]["retailEqRatio"]["raw_5d_chg"])


if __name__ == "__main__":
    unittest.main()

