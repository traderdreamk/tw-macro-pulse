#!/usr/bin/env python3
"""
tw-macro-pulse v1.0 — 台股動能水溫與資金輪動戰情室 核心量化計算引擎

功能模組：
  1. 精準台股 6 級距漲跌停／一字鎖／炸板／封板率／連板高度／1進2晉級率
     與「昨日漲停 → 今日賺錢效應」（開盤溢價、收盤報酬、紅盤勝率、悶殺率 ≤-3%），
     含官方除權息／減資 ref_price 校正、00* ETF／新股前 5 日／±10.5% 異常防呆，
     以及白箱 5 因子 0–100 動能水溫、5 階段狀態燈與 6 年歷史校準統計表。
  2. 上市（TWSE）vs 上櫃（OTC）雙軌市場寬度（前向還原 5/20/60MA、ADL、60 日新高/新低）、
     拉積盤／指數失真背離警報、量能脈動與當沖過熱（缺值跳過不補零＋歷史百分位）。
  3. 27 家 VIP 分點總體溫度計（權威三派系：外資 5、波段 3、隔日沖 19，正規化容錯連字號與舊標籤），
     排除 00* ETF，統計逐日買賣超億元與重押檔數（≥500 張）、明日早盤倒貨賣壓警報、
     以及「波段＋外資 vs 隔日沖」Top 5 產業砲火對照。
  4. 官方 35 產業 RRG 四象限（5 日短線 / 20 日波段，含近 5 期動態尾巴軌跡）、
     「主線明確 vs 電風扇亂轉」HHI 集中度指數、各產業領頭羊 Top 8，
     以及精簡 stock_lookup（供同網域唯讀自選／持股／自訂題材象限分析）。
  5. 永久累積 data/macro_archive.json.gz（誠實揭露各欄位有效交易日數、不足 60 日不算多年度百分位）、
     6 年全市場三大法人＆融資水位、美股隔夜快取、以及台股跳空開高歷史收黑／悶殺統計。
  6. 2026–2027 台股重大事件避雷日曆（國定休市、台指期第三個週三結算順延、10 日營收、
     季報死線、MSCI 季度調整生效日、美國 FOMC 利率決議日）與未來 14 天／3 交易日倒數提醒。

輸出檔案（嚴格禁止 NaN / Infinity）：
  - data/pulse_summary.json          （首頁必讀，< 400 KB raw）
  - data/pulse_history_long.json     （按需懶載入 6+ 年精簡陣列序列）
  - data/api/market_pulse_api.json   （跨站唯讀生態系 API，< 50 KB raw）
  - data/macro_archive.json.gz       （永久增量累積總經期權檔）
"""

from __future__ import annotations

import argparse
import calendar
import gzip
import json
import math
import os
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

VERSION = "1.0"
SCHEMA_VERSION = "1.0"
TZ_TW = timezone(timedelta(hours=8))

RAW_LAB_BASE = "https://raw.githubusercontent.com/traderdreamk/tw-backtest-lab/main"
RAW_SCREENER_BASE = "https://raw.githubusercontent.com/traderdreamk/tw-stock-screener/main"
MAX_SUMMARY_BYTES = 400 * 1024
MAX_API_BYTES = 50 * 1024

HEADERS = {
    "User-Agent": "tw-macro-pulse/1.0 (read-only ecosystem aggregator)",
    "Accept": "application/json, */*",
}

# ── 權威 27 家 VIP 分點角色表（對齊 tw-stock-screener/scripts/fetch_twse.py & sync_archive.py）──
def normalize_broker_name(name: str) -> str:
    """移除空白與各式連字號，容錯『凱基-信義』與『凱基信義』等寫法。"""
    return re.sub(r"[\s\-－—–_]+", "", str(name or "").strip())


AUTHORITATIVE_BROKERS: dict[str, str] = {
    # 外資券商 (5)
    "美林": "foreign",
    "大摩摩根士丹利": "foreign",
    "小摩摩根大通": "foreign",
    "高盛": "foreign",
    "瑞銀": "foreign",
    # 波段型分點 (3)
    "凱基信義": "swing",
    "富邦新店": "swing",
    "凱基三多": "swing",
    # 隔日沖 (19)
    "凱基台北": "daytrade",
    "凱基松山": "daytrade",
    "凱基市政": "daytrade",
    "凱基站前": "daytrade",
    "凱基永和": "daytrade",
    "凱基城中": "daytrade",
    "凱基": "daytrade",
    "元大土城永寧": "daytrade",
    "元大": "daytrade",
    "富邦建國": "daytrade",
    "富邦": "daytrade",
    "國票安和": "daytrade",
    "國票敦北法人": "daytrade",
    "永豐金敦北": "daytrade",
    "群益金鼎大安": "daytrade",
    "群益金鼎": "daytrade",
    "統一台中": "daytrade",
    "統一城中": "daytrade",
    "統一": "daytrade",
}

FACTION_LABEL_ZH: dict[str, str] = {
    "foreign": "外資券商",
    "swing": "波段主力",
    "daytrade": "隔日沖",
}

# 台灣證交所 2026–2027 國定休市日（對齊 tw-stock-screener/scripts/fetch_twse.py）
TW_MARKET_HOLIDAYS: set[str] = {
    "2026-01-01",
    "2026-02-12", "2026-02-13", "2026-02-16", "2026-02-17", "2026-02-18", "2026-02-19", "2026-02-20",
    "2026-02-27", "2026-02-28",
    "2026-04-03", "2026-04-06", "2026-05-01",
    "2026-06-19", "2026-09-25", "2026-10-09", "2026-10-10", "2026-12-25",
    "2027-01-01",
    "2027-02-04", "2027-02-05", "2027-02-08", "2027-02-09", "2027-02-10", "2027-02-11", "2027-02-12",
    "2027-02-26", "2027-03-01",
    "2027-04-02", "2027-04-05", "2027-04-30",
    "2027-06-09", "2027-09-15", "2027-10-11",
}

TW_HOLIDAY_NAMES: dict[str, str] = {
    "2026-01-01": "元旦開國紀念日",
    "2026-02-12": "春節休市（農曆年前）",
    "2026-02-13": "春節休市（農曆年前）",
    "2026-02-16": "春節連假（除夕）",
    "2026-02-17": "春節連假（初一）",
    "2026-02-18": "春節連假（初二）",
    "2026-02-19": "春節連假（初三）",
    "2026-02-20": "春節連假（初四）",
    "2026-02-27": "和平紀念日補假",
    "2026-02-28": "和平紀念日",
    "2026-04-03": "兒童節補假",
    "2026-04-06": "清明節補假",
    "2026-05-01": "勞動節休市",
    "2026-06-19": "端午節休市",
    "2026-09-25": "中秋節休市",
    "2026-10-09": "國慶日補假",
    "2026-10-10": "國慶日",
    "2026-12-25": "行憲紀念日休市",
    "2027-01-01": "元旦開國紀念日",
    "2027-02-04": "春節封關／休市",
    "2027-02-05": "春節連假（除夕）",
    "2027-02-08": "春節連假（初三補假）",
    "2027-02-09": "春節連假",
    "2027-02-10": "春節連假",
    "2027-02-11": "春節連假",
    "2027-02-12": "春節連假",
    "2027-02-26": "和平紀念日補假",
    "2027-03-01": "和平紀念日補假",
    "2027-04-02": "兒童節補假",
    "2027-04-05": "清明節休市",
    "2027-04-30": "勞動節補假",
    "2027-06-09": "端午節休市",
    "2027-09-15": "中秋節休市",
    "2027-10-11": "國慶日補假",
}

# 美國 FOMC 利率決議公告日（台灣時間凌晨約 02:00 / 03:00）
FOMC_DATES_TW: list[str] = [
    # 2026 (8 次)
    "2026-01-29", "2026-03-19", "2026-04-30", "2026-06-18",
    "2026-07-30", "2026-09-17", "2026-10-29", "2026-12-10",
    # 2027 (8 次，依 Fed 例行週期排定)
    "2027-01-28", "2027-03-18", "2027-04-29", "2027-06-10",
    "2027-07-29", "2027-09-16", "2027-10-28", "2027-12-09",
]

STAGE_META: dict[str, dict[str, str]] = {
    "ice": {"label": "🧊 冰點", "short": "冰點", "desc": "漲停稀少且虧錢效應擴散，嚴格控管曝險"},
    "startup": {"label": "🌱 啟動", "short": "啟動", "desc": "短線情緒自低檔回溫，聚焦改善區首板與低檔轉強股"},
    "main_rally": {"label": "🔥 主升", "short": "主升", "desc": "封板順暢且隔日有溢價，順勢盯緊主流族群與強勢大單"},
    "climax": {"label": "⚡ 高潮分歧", "short": "高潮分歧", "desc": "情緒過熱且炸板／悶殺升溫，嚴禁情緒追高、提防獲利了結"},
    "ebb": {"label": "🌊 退潮", "short": "退潮", "desc": "水溫快速回落、昨日漲停接力轉弱，縮小部位等待新主線"},
}


# ── 共用工具函式 ─────────────────────────────────────────────────────────────
def clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def safe_float(val: Any, default: float | None = None) -> float | None:
    if val is None or val == "":
        return default
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def safe_round(val: float | None, digits: int = 2) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    return round(val, digits)


def sanitize_json_obj(obj: Any) -> Any:
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: sanitize_json_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize_json_obj(v) for v in obj]
    return obj


def atomic_write_json(path: Path, obj: Any) -> int:
    """原子寫入 JSON（allow_nan=False），回傳寫入位元組數。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    text = json.dumps(sanitize_json_obj(obj), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    data = text.encode("utf-8")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return len(data)


def atomic_write_gz_json(path: Path, obj: Any) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    clean = sanitize_json_obj(obj)
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=9) as fp:
        json.dump(clean, fp, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    os.replace(tmp, path)
    return path.stat().st_size


def percentile_rank(values: list[float], target: float) -> float | None:
    """回傳 target 在 values 中之百分位（0–100，<= target 比例）；空陣列回傳 None。"""
    valid = [v for v in values if v is not None and math.isfinite(v)]
    if not valid or target is None or not math.isfinite(target):
        return None
    le_cnt = sum(1 for v in valid if v <= target)
    return round(le_cnt / len(valid) * 100.0, 1)


def resolve_broker_faction(name: str, fallback_role: str = "") -> str:
    """以權威 27 家正規化分點表為最優先，避免歷史舊標籤污染三派系。"""
    norm = normalize_broker_name(name)
    if norm in AUTHORITATIVE_BROKERS:
        return AUTHORITATIVE_BROKERS[norm]
    role = str(fallback_role or "")
    if "外資" in role:
        return "foreign"
    if "波段" in role:
        return "swing"
    return "daytrade"


# ── 台股 6 級距升降單位與精準漲跌停公式 ──────────────────────────────────────
def tw_tick_size(price: float) -> float:
    """證交所／櫃買中心普通股標準 6 級距升降單位（Tick Size）。"""
    if price < 10.0:
        return 0.01
    if price < 50.0:
        return 0.05
    if price < 100.0:
        return 0.1
    if price < 500.0:
        return 0.5
    if price < 1000.0:
        return 1.0
    return 5.0


def tw_limit_up_price(ref_price: float) -> float:
    """依台股 +10% 與升降單位無條件捨去計算普通股理論漲停價。"""
    if ref_price <= 0 or not math.isfinite(ref_price):
        return 0.0
    raw = ref_price * 1.10
    tick = tw_tick_size(raw)
    return round(math.floor((raw + 1e-9) / tick) * tick, 2)


def tw_limit_down_price(ref_price: float) -> float:
    """依台股 -10% 與升降單位無條件進位計算普通股理論跌停價。"""
    if ref_price <= 0 or not math.isfinite(ref_price):
        return 0.0
    raw = ref_price * 0.90
    tick = tw_tick_size(raw)
    return round(math.ceil((raw - 1e-9) / tick) * tick, 2)


def classify_limit_status(
    o: float,
    h: float,
    l: float,
    c: float,
    ref_price: float,
    eps: float = 1e-6,
) -> dict[str, Any]:
    """
    判定單日漲停鎖死／一字鎖／盤中炸板／跌停鎖死。
    若價格異常或振幅超過 ±10.5% 則標記 valid=False（防新股或未收錄公司行動誤判）。
    """
    if ref_price <= 0 or o <= 0 or h <= 0 or l <= 0 or c <= 0:
        return {"valid": False, "limit_up": False, "one_word_up": False, "broken_board": False, "limit_down": False, "pct": None}
    pct = (c - ref_price) / ref_price * 100.0
    high_pct = (h - ref_price) / ref_price * 100.0
    low_pct = (l - ref_price) / ref_price * 100.0
    if abs(pct) > 10.5 or high_pct > 10.5 or low_pct < -10.5:
        return {"valid": False, "limit_up": False, "one_word_up": False, "broken_board": False, "limit_down": False, "pct": pct}
    lu_px = tw_limit_up_price(ref_price)
    ld_px = tw_limit_down_price(ref_price)
    is_lu = lu_px > 0 and abs(c - lu_px) <= eps and pct >= 9.0
    is_one_word = is_lu and abs(o - lu_px) <= eps and abs(h - lu_px) <= eps and abs(l - lu_px) <= eps
    is_broken = (not is_lu) and lu_px > 0 and abs(h - lu_px) <= eps and c < lu_px - eps and high_pct >= 9.0
    is_ld = ld_px > 0 and abs(c - ld_px) <= eps and pct <= -9.0
    return {
        "valid": True,
        "limit_up": is_lu,
        "one_word_up": is_one_word,
        "broken_board": is_broken,
        "limit_down": is_ld,
        "pct": pct,
        "lu_px": lu_px,
        "ld_px": ld_px,
    }


def resolve_corp_action_ref(day_events: list[dict[str, Any]] | None, allow_formula: bool = True, prev_c: float = 0.0) -> float | None:
    """
    取得當日官方除權息／減資平盤參考價：
      - 漲跌停判定時 allow_formula=False：若事件存在但無官方 ref_price > 0，回傳 None（直接跳過當日判定）。
      - 前向還原計算均線時 allow_formula=True：優先官方 ref_price，否則以現金／股票股利或換股比率公式推導。
    """
    if not day_events:
        return None
    eff_ref: float | None = None
    for ev in day_events:
        if not isinstance(ev, dict):
            continue
        rp = safe_float(ev.get("ref_price"))
        if rp is not None and rp > 0:
            eff_ref = rp
        elif allow_formula and prev_c > 0:
            ev_type = str(ev.get("type") or "")
            c_div = max(0.0, safe_float(ev.get("cash_div"), 0.0) or 0.0)
            if ev_type == "ex_dividend":
                denom = 1.0 + max(0.0, safe_float(ev.get("stock_div"), 0.0) or 0.0)
                if prev_c > c_div and denom > 0:
                    eff_ref = (prev_c - c_div) / denom
            elif ev_type == "capital_reduction":
                ex_r = safe_float(ev.get("exchange_ratio"), 1.0) or 1.0
                if prev_c > c_div and ex_r > 0:
                    eff_ref = (prev_c - c_div) / ex_r
    return eff_ref


# ── 白箱動能水溫（0–100）與 5 階段狀態機 ────────────────────────────────────
def _piecewise_linear(x: float, points: list[tuple[float, float]]) -> float:
    if x <= points[0][0]:
        return points[0][1]
    if x >= points[-1][0]:
        return points[-1][1]
    for i in range(len(points) - 1):
        x0, y0 = points[i]
        x1, y1 = points[i + 1]
        if x0 <= x <= x1:
            t = (x - x0) / (x1 - x0) if x1 != x0 else 0.0
            return y0 + t * (y1 - y0)
    return points[-1][1]


def compute_temperature_and_breakdown(
    lu_cnt: int,
    ld_cnt: int,
    lock_rate_pct: float | None,
    prev_lu_close_ret: float | None,
    prev_lu_win_rate: float | None,
    prev_lu_stifle_rate: float | None,
    pct_ma20: float,
    pct_ma5: float,
    max_streak: int,
    vol_ratio_20d: float | None,
) -> tuple[float, list[dict[str, Any]]]:
    """白箱 5 因子計算動能水溫（0–100），權重總和 100%。"""
    # 1. 漲停家數動能 (20%)
    lu_base = _piecewise_linear(float(lu_cnt), [(0, 0), (10, 30), (25, 60), (45, 85), (70, 100)])
    ld_penalty = 15.0 if (ld_cnt >= lu_cnt and ld_cnt >= 5) else 0.0
    s_lu = clamp(lu_base - ld_penalty, 0.0, 100.0)

    # 2. 封板成功率 (20%)
    if lock_rate_pct is None:
        s_lock = 50.0
        lock_disp = "無樣本(計50)"
    else:
        s_lock = clamp((lock_rate_pct - 35.0) / 50.0 * 100.0, 0.0, 100.0)
        lock_disp = f"{lock_rate_pct:.1f}%"

    # 3. 昨日漲停賺錢效應 (25%)
    if prev_lu_close_ret is None or prev_lu_win_rate is None:
        s_profit = 50.0
        profit_disp = "無樣本(計50)"
    else:
        stifle = prev_lu_stifle_rate or 0.0
        ret_sc = clamp((prev_lu_close_ret + 4.0) / 10.0 * 100.0, 0.0, 100.0)
        win_sc = clamp((prev_lu_win_rate - 25.0) / 55.0 * 100.0, 0.0, 100.0)
        stifle_pen = max(0.0, (stifle - 35.0) * 0.8)
        s_profit = clamp(0.55 * ret_sc + 0.45 * win_sc - stifle_pen, 0.0, 100.0)
        profit_disp = f"均報 {prev_lu_close_ret:+.2f}% / 勝率 {prev_lu_win_rate:.1f}% / 悶殺 {stifle:.1f}%"

    # 4. 市場均線寬度 (20%)
    breadth_blend = 0.55 * pct_ma20 + 0.45 * pct_ma5
    s_breadth = clamp((breadth_blend - 15.0) / 70.0 * 100.0, 0.0, 100.0)

    # 5. 連板空間與量能 (15%)
    streak_sc = _piecewise_linear(float(max_streak), [(0, 0), (1, 25), (2, 50), (3, 75), (4, 90), (5, 100)])
    if vol_ratio_20d is None:
        vol_sc = 50.0
        vol_disp = "N/A"
    else:
        vol_sc = _piecewise_linear(vol_ratio_20d, [(0.6, 15), (1.0, 60), (1.3, 95), (1.8, 100)])
        vol_disp = f"{vol_ratio_20d:.2f}x"
    s_space = clamp(0.60 * streak_sc + 0.40 * vol_sc, 0.0, 100.0)

    specs = [
        ("limit_up_momentum", "漲停動能", 20, f"漲停 {lu_cnt} / 跌停 {ld_cnt}" + (" (扣15)" if ld_penalty else ""), s_lu),
        ("lock_rate_quality", "封板成功率", 20, lock_disp, s_lock),
        ("profit_effect", "昨漲停賺錢效應", 25, profit_disp, s_profit),
        ("market_breadth", "均線寬度", 20, f"20MA {pct_ma20:.1f}% / 5MA {pct_ma5:.1f}%", s_breadth),
        ("space_and_volume", "空間高度與量能", 15, f"最高 {max_streak} 板 / 量比 {vol_disp}", s_space),
    ]
    breakdown: list[dict[str, Any]] = []
    total = 0.0
    for key, label, wt, raw_disp, sc in specs:
        pts = round(sc * wt / 100.0, 2)
        total += sc * wt / 100.0
        breakdown.append({
            "key": key,
            "label": label,
            "weight_pct": wt,
            "raw_display": raw_disp,
            "score": round(sc, 1),
            "weighted_pts": pts,
        })
    return round(clamp(total, 0.0, 100.0), 1), breakdown


def classify_stage(
    temp: float,
    temp_delta_5d: float,
    broken_cnt: int,
    lock_rate_pct: float | None,
    prev_lu_stifle_rate: float | None,
    prev_lu_close_ret: float | None,
) -> str:
    """5 階段短線情緒週期判定：ice / startup / main_rally / climax / ebb。"""
    if temp < 28.0:
        return "ice"
    if temp >= 85.0 or (
        temp >= 76.0
        and (
            broken_cnt >= 18
            or (prev_lu_stifle_rate is not None and prev_lu_stifle_rate >= 42.0)
            or (lock_rate_pct is not None and lock_rate_pct < 62.0)
        )
    ):
        return "climax"
    if (temp < 52.0 and temp_delta_5d <= -6.0) or (
        temp < 45.0 and prev_lu_close_ret is not None and prev_lu_close_ret < -0.5
    ):
        return "ebb"
    if temp >= 58.0:
        return "main_rally"
    return "startup"


# ── 拉積盤／指數失真背離偵測 ────────────────────────────────────────────────
def detect_divergence(
    taiex_c: float | None,
    taiex_ma20: float | None,
    taiex_high20: float | None,
    taiex_5d_pct: float | None,
    otc_c: float | None,
    otc_ma20: float | None,
    pct_ma20: float,
    pct_ma20_5d_ago: float | None,
) -> tuple[bool, list[str]]:
    """當加權指數高檔或站上 20MA，但櫃買或市場寬度轉弱／背離時觸發警報。"""
    if taiex_c is None or taiex_ma20 is None:
        return False, []
    idx_strong = (taiex_c >= taiex_ma20) or (taiex_high20 is not None and taiex_high20 > 0 and taiex_c >= 0.985 * taiex_high20)
    if not idx_strong:
        return False, []
    reasons: list[str] = []
    if otc_c is not None and otc_ma20 is not None and otc_c < otc_ma20:
        reasons.append(f"加權站穩月線/高檔，但櫃買 {otc_c:.2f} 跌破月線 {otc_ma20:.2f}")
    if pct_ma20 < 45.0:
        reasons.append(f"全市場站上 20MA 僅 {pct_ma20:.1f}%（< 45%）")
    if taiex_5d_pct is not None and pct_ma20_5d_ago is not None:
        delta = pct_ma20 - pct_ma20_5d_ago
        if taiex_5d_pct >= 1.5 and delta <= -5.0:
            reasons.append(f"近 5 日加權漲 {taiex_5d_pct:+.2f}%，但月線寬度逆勢降 {delta:.1f}pp")
    return bool(reasons), reasons


# ── RRG 與主線集中度（HHI / 電風扇指數）─────────────────────────────────────
def classify_rrg_quadrant(x: float, y: float) -> str:
    if x >= 100.0 and y >= 100.0:
        return "leading"
    if x < 100.0 and y >= 100.0:
        return "improving"
    if x >= 100.0 and y < 100.0:
        return "weakening"
    return "lagging"


def compute_mainline_concentration(
    sector_lu_counts: dict[str, int],
    sector_strong_turnover: dict[str, float],
) -> dict[str, Any]:
    """
    計算『主線明確 vs 電風扇亂轉』指標：
      - 當日漲停家數 >= 5 檔時，以 55% 漲停分佈 ＋ 45% 強勢股（≥+3%）成交額分佈混合
      - 否則以 100% 強勢股成交額分佈計算
    """
    sectors = sorted(set(sector_lu_counts.keys()) | set(sector_strong_turnover.keys()))
    tot_lu = sum(max(0, v) for v in sector_lu_counts.values())
    tot_tv = sum(max(0.0, v) for v in sector_strong_turnover.values())

    if not sectors or (tot_lu == 0 and tot_tv <= 0):
        return {"mode": "fan", "label": "🌀 電風扇亂轉", "hhi": 0.0, "top3_share_pct": 0.0, "top3_sectors": [], "basis": "無顯著強勢族群"}

    use_lu = tot_lu >= 5
    shares: list[tuple[str, float]] = []
    for sec in sectors:
        lu_s = (max(0, sector_lu_counts.get(sec, 0)) / tot_lu) if tot_lu > 0 else 0.0
        tv_s = (max(0.0, sector_strong_turnover.get(sec, 0.0)) / tot_tv) if tot_tv > 0 else 0.0
        if use_lu and tot_tv > 0:
            w = 0.55 * lu_s + 0.45 * tv_s
        elif use_lu:
            w = lu_s
        else:
            w = tv_s
        if w > 0:
            shares.append((sec, w))

    shares.sort(key=lambda kv: -kv[1])
    hhi = round(sum((w * 100.0) ** 2 for _, w in shares), 1)
    top3_share = round(sum(w for _, w in shares[:3]) * 100.0, 1)
    top3_sectors = [{"name": s, "share_pct": round(w * 100.0, 1)} for s, w in shares[:3]]

    if top3_share >= 55.0 or hhi >= 1500.0:
        mode, label = "mainline", "🔥 主線明確"
    elif top3_share >= 40.0:
        mode, label = "dual", "⚖️ 雙軌輪動"
    else:
        mode, label = "fan", "🌀 電風扇亂轉"

    return {
        "mode": mode,
        "label": label,
        "hhi": hhi,
        "top3_share_pct": top3_share,
        "top3_sectors": top3_sectors,
        "basis": "漲停55%+強勢成交額45%" if use_lu else "強勢股(≥+3%)成交額100%",
    }


def compute_rrg_snapshot(
    dates: list[str],
    sector_indices: dict[str, list[float]],
    bench_index: list[float],
    window: int,
    trail_len: int = 5,
) -> dict[str, dict[str, Any]]:
    """
    計算 JdK 風格 RRG（RS-Ratio / RS-Momentum）與近 5 期軌跡。
    window=5（短線）或 20（波段）；使用截面 z-score 映射至 100 + 2.5*z，夾限 [88, 112]。
    """
    n = len(dates)
    if n < window * 2 + trail_len + 2 or len(bench_index) != n:
        return {}
    sectors = sorted(sector_indices.keys())
    if not sectors:
        return {}

    mom_win = max(3, window // 2) if window >= 6 else 3
    rel_map: dict[str, list[float]] = {}
    for sec in sectors:
        arr = sector_indices[sec]
        if len(arr) != n:
            continue
        rel_map[sec] = [(arr[i] / bench_index[i] * 100.0) if bench_index[i] > 0 else 100.0 for i in range(n)]

    # 對過去 trail_len 個時間點計算截面正規化 RS-Ratio & RS-Momentum
    eval_indices = list(range(n - trail_len, n))
    trails: dict[str, list[dict[str, Any]]] = {s: [] for s in rel_map}

    for idx in eval_indices:
        raw_ratio: dict[str, float] = {}
        raw_mom: dict[str, float] = {}
        for sec, rel in rel_map.items():
            ma_short = sum(rel[max(0, idx - window + 1) : idx + 1]) / min(window, idx + 1)
            ma_base = sum(rel[max(0, idx - window * 2 + 1) : idx + 1]) / min(window * 2, idx + 1)
            ratio = (ma_short / ma_base * 100.0) if ma_base > 0 else 100.0
            raw_ratio[sec] = ratio

            prev_idx = max(0, idx - mom_win)
            p_short = sum(rel[max(0, prev_idx - window + 1) : prev_idx + 1]) / min(window, prev_idx + 1)
            p_base = sum(rel[max(0, prev_idx - window * 2 + 1) : prev_idx + 1]) / min(window * 2, prev_idx + 1)
            p_ratio = (p_short / p_base * 100.0) if p_base > 0 else 100.0
            raw_mom[sec] = (ratio / p_ratio * 100.0) if p_ratio > 0 else 100.0

        def _zscore_map(d: dict[str, float]) -> dict[str, float]:
            vals = list(d.values())
            mean = sum(vals) / len(vals)
            var = sum((v - mean) ** 2 for v in vals) / max(1, len(vals))
            sd = math.sqrt(var)
            if sd <= 1e-9:
                return {k: 100.0 for k in d}
            return {k: round(clamp(100.0 + 2.5 * (v - mean) / sd, 88.0, 112.0), 2) for k, v in d.items()}

        zr = _zscore_map(raw_ratio)
        zm = _zscore_map(raw_mom)
        dt = dates[idx]
        for sec in rel_map:
            trails[sec].append({"d": dt, "x": zr[sec], "y": zm[sec]})

    out: dict[str, dict[str, Any]] = {}
    for sec, tr in trails.items():
        if not tr:
            continue
        cur = tr[-1]
        out[sec] = {
            "x": cur["x"],
            "y": cur["y"],
            "quad": classify_rrg_quadrant(cur["x"], cur["y"]),
            "trail": [[pt["x"], pt["y"]] for pt in tr],
        }
    return out


# ── VIP 分點三派系總體溫度計 ─────────────────────────────────────────────────
def aggregate_vip_brokers(
    merged_broker_days: dict[str, dict[str, Any]],
    price_lookup: dict[str, dict[str, float]],
    fallback_prices: dict[str, float],
    code_to_sector: dict[str, str],
) -> dict[str, Any]:
    """
    聚合 27 家 VIP 分點逐日三大派系（外資5 / 波段3 / 隔日沖19）動向。
    嚴格排除 00* ETF；重押門檻為單一分點對單一個股淨買 >= 500 張。
    """
    dates = sorted(merged_broker_days.keys())
    series: list[dict[str, Any]] = []
    latest_sector_smart: dict[str, dict[str, Any]] = defaultdict(lambda: {"net_yi": 0.0, "buy_yi": 0.0, "heavy_cnt": 0, "stocks": defaultdict(float)})
    latest_sector_dt: dict[str, dict[str, Any]] = defaultdict(lambda: {"net_yi": 0.0, "buy_yi": 0.0, "heavy_cnt": 0, "stocks": defaultdict(float)})
    latest_dt = dates[-1] if dates else None

    for dt in dates:
        day_obj = merged_broker_days[dt]
        day_prices = price_lookup.get(dt, {})
        factions: dict[str, dict[str, Any]] = {
            "foreign": {"buy_yi": 0.0, "sell_yi": 0.0, "net_yi": 0.0, "heavy_cnt": 0},
            "swing": {"buy_yi": 0.0, "sell_yi": 0.0, "net_yi": 0.0, "heavy_cnt": 0},
            "daytrade": {"buy_yi": 0.0, "sell_yi": 0.0, "net_yi": 0.0, "heavy_cnt": 0},
        }
        for br in day_obj.get("branches") or []:
            if not isinstance(br, dict):
                continue
            fac = resolve_broker_faction(br.get("name", ""), br.get("role", ""))
            # 以 code 去重（避免同一檔同時出現在 buy/sell 榜單重複計入）
            seen_codes: set[str] = set()
            for bucket_name in ("buy", "sell"):
                for item in br.get(bucket_name) or []:
                    if not isinstance(item, dict):
                        continue
                    code = str(item.get("code") or "").strip()
                    if not code or code.startswith("00") or code in seen_codes:
                        continue
                    seen_codes.add(code)
                    px = safe_float(day_prices.get(code)) or safe_float(fallback_prices.get(code)) or 0.0
                    if px <= 0:
                        continue
                    buy_lots = max(0.0, safe_float(item.get("buy"), 0.0) or 0.0)
                    sell_lots = max(0.0, safe_float(item.get("sell"), 0.0) or 0.0)
                    net_lots = safe_float(item.get("net"))
                    if net_lots is None:
                        net_lots = buy_lots - sell_lots

                    buy_yi = buy_lots * 1000.0 * px / 1e8
                    sell_yi = sell_lots * 1000.0 * px / 1e8
                    net_yi = net_lots * 1000.0 * px / 1e8

                    factions[fac]["buy_yi"] += buy_yi
                    factions[fac]["sell_yi"] += sell_yi
                    factions[fac]["net_yi"] += net_yi
                    if net_lots >= 500.0:
                        factions[fac]["heavy_cnt"] += 1

                    if dt == latest_dt:
                        sec = code_to_sector.get(code)
                        if sec and sec != "ETF":
                            target = latest_sector_dt if fac == "daytrade" else latest_sector_smart
                            target[sec]["net_yi"] += net_yi
                            target[sec]["buy_yi"] += buy_yi
                            if net_lots >= 500.0:
                                target[sec]["heavy_cnt"] += 1
                            if net_yi > 0:
                                sname = str(item.get("name") or code).strip()
                                target[sec]["stocks"][f"{code} {sname}"] += net_yi

        row: dict[str, Any] = {"d": dt}
        for fac in ("foreign", "swing", "daytrade"):
            row[f"{fac}_buy"] = round(factions[fac]["buy_yi"], 2)
            row[f"{fac}_sell"] = round(factions[fac]["sell_yi"], 2)
            row[f"{fac}_net"] = round(factions[fac]["net_yi"], 2)
            row[f"{fac}_heavy"] = int(factions[fac]["heavy_cnt"])
        row["smart_net"] = round(factions["foreign"]["net_yi"] + factions["swing"]["net_yi"], 2)
        series.append(row)

    vip_days = len(series)
    latest_row = series[-1] if series else None
    dt_dump_alert = False
    dt_dump_reason = ""
    dt_buy_pctile: float | None = None
    dt_heavy_pctile: float | None = None
    smart_net_pctile: float | None = None

    if latest_row and vip_days >= 10:
        dt_buy_pctile = percentile_rank([r["daytrade_buy"] for r in series], latest_row["daytrade_buy"])
        dt_heavy_pctile = percentile_rank([float(r["daytrade_heavy"]) for r in series], float(latest_row["daytrade_heavy"]))
        smart_net_pctile = percentile_rank([r["smart_net"] for r in series], latest_row["smart_net"])
        dt_hot = (dt_buy_pctile is not None and dt_buy_pctile >= 80.0) or (dt_heavy_pctile is not None and dt_heavy_pctile >= 80.0)
        smart_weak = (smart_net_pctile is not None and smart_net_pctile < 75.0) or (latest_row["smart_net"] <= 0.0)
        if dt_hot and smart_weak:
            dt_dump_alert = True
            dt_dump_reason = (
                f"隔日沖19家買進 {latest_row['daytrade_buy']:.1f}億（前 {100.0 - (dt_buy_pctile or 0):.0f}% 高檔）"
                f"、重押 {latest_row['daytrade_heavy']} 檔，但波段＋外資淨買 {latest_row['smart_net']:+.1f}億未同步大買；"
                "明日 09:00–09:30 嚴防開高集體倒貨！"
            )

    def _top_sectors(bucket: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        ranked = sorted(bucket.items(), key=lambda kv: -kv[1]["net_yi"])
        out_list = []
        for sec, val in ranked[:5]:
            if val["net_yi"] <= 0 and len(out_list) >= 3:
                continue
            top_st = [
                {"label": lbl, "net_yi": round(nv, 2)}
                for lbl, nv in sorted(val["stocks"].items(), key=lambda kv: -kv[1])[:3]
            ]
            out_list.append({
                "sector": sec,
                "net_yi": round(val["net_yi"], 2),
                "buy_yi": round(val["buy_yi"], 2),
                "heavy_cnt": int(val["heavy_cnt"]),
                "top_stocks": top_st,
            })
        return out_list

    return {
        "days_count": vip_days,
        "date_range": [dates[0], dates[-1]] if dates else [],
        "latest": latest_row,
        "dt_buy_pctile": dt_buy_pctile,
        "dt_heavy_pctile": dt_heavy_pctile,
        "smart_net_pctile": smart_net_pctile,
        "dt_dump_alert": dt_dump_alert,
        "dt_dump_reason": dt_dump_reason,
        "sector_battle": {
            "smart_top5": _top_sectors(latest_sector_smart),
            "daytrade_top5": _top_sectors(latest_sector_dt),
        },
        "series": series,
        "latest_sector_flows": {
            sec: {
                "smart_net_yi": round(latest_sector_smart[sec]["net_yi"], 2) if sec in latest_sector_smart else 0.0,
                "dt_net_yi": round(latest_sector_dt[sec]["net_yi"], 2) if sec in latest_sector_dt else 0.0,
            }
            for sec in set(latest_sector_smart.keys()) | set(latest_sector_dt.keys())
        },
    }


# ── 總經期權永久增量累積與缺值誠實揭露 ───────────────────────────────────────
def merge_macro_archive(existing_path: Path, incoming_macro: dict[str, Any] | None) -> dict[str, Any]:
    """增量合併 screener/data/macro.json['history']，永不刪除舊有期權／散戶資料。"""
    days_map: dict[str, dict[str, Any]] = {}
    if existing_path.exists():
        try:
            with gzip.open(existing_path, "rt", encoding="utf-8") as fp:
                old = json.load(fp)
            if isinstance(old.get("days"), dict):
                for dt, row in old["days"].items():
                    if isinstance(row, dict):
                        days_map[str(dt)] = dict(row)
        except Exception as exc:
            print(f"[WARN] Existing macro archive unreadable: {exc}")

    if isinstance(incoming_macro, dict):
        for row in incoming_macro.get("history") or []:
            if not isinstance(row, dict):
                continue
            dt = str(row.get("date") or "").strip()
            if not dt:
                continue
            dst = days_map.setdefault(dt, {"date": dt})
            for k, v in row.items():
                if v is not None:
                    dst[k] = v
        latest = incoming_macro.get("latest")
        if isinstance(latest, dict) and latest.get("date"):
            dt = str(latest["date"]).strip()
            dst = days_map.setdefault(dt, {"date": dt})
            for k, v in latest.items():
                if v is not None:
                    dst[k] = v

    sorted_dates = sorted(days_map.keys())
    return {
        "version": VERSION,
        "updated_at": datetime.now(TZ_TW).isoformat(timespec="seconds"),
        "days_count": len(sorted_dates),
        "date_range": [sorted_dates[0], sorted_dates[-1]] if sorted_dates else [],
        "days": {dt: days_map[dt] for dt in sorted_dates},
    }


def summarize_macro_coverage(archive: dict[str, Any]) -> dict[str, Any]:
    """誠實計算每個總經衍生品欄位有效非空交易日數；<60 天不偽造多年度百分位。"""
    days_map = archive.get("days") or {}
    sorted_dates = sorted(days_map.keys())
    tracked = [
        ("taiex", "加權指數"),
        ("otc", "櫃買指數"),
        ("twseInstTotalYi", "上市三大法人金額"),
        ("txForeignOiNet", "外資台指期未平倉"),
        ("top10SpecNearNet", "十大特定法人近月"),
        ("txoForeignCallValYi", "外資選擇權 Call/Put"),
        ("mtxRetailRatio", "小台散戶多空比"),
        ("tmfRetailRatio", "微台散戶多空比"),
        ("marginBalYi", "大盤融資餘額"),
    ]
    coverage: dict[str, dict[str, Any]] = {}
    for field, label in tracked:
        vals = [safe_float(days_map[dt].get(field)) for dt in sorted_dates]
        valid = [v for v in vals if v is not None]
        latest_val = valid[-1] if valid else None
        pctile = percentile_rank(valid, latest_val) if (len(valid) >= 60 and latest_val is not None) else None
        coverage[field] = {
            "label": label,
            "valid_days": len(valid),
            "latest": safe_round(latest_val, 2),
            "pctile_ready": len(valid) >= 60,
            "pctile": pctile,
        }
    return {
        "total_days": len(sorted_dates),
        "date_range": archive.get("date_range", []),
        "fields": coverage,
    }


# ── 台股跳空開高歷史統計（供盤前 60 秒美股對照）──────────────────────────────
def compute_open_gap_stats(index_rows: list[dict[str, Any]], source_label: str) -> dict[str, Any]:
    """統計大盤跳空開高 >=+1.0%、>=+1.5% 與開低 <=-1.0% 當日收黑／悶殺比率。"""
    buckets: dict[str, list[tuple[float, float]]] = {
        "gap_up_10": [],
        "gap_up_15": [],
        "gap_dn_10": [],
    }
    for i in range(1, len(index_rows)):
        prev_c = safe_float(index_rows[i - 1].get("c"))
        o = safe_float(index_rows[i].get("o"))
        c = safe_float(index_rows[i].get("c"))
        if not prev_c or not o or not c or prev_c <= 0 or o <= 0:
            continue
        gap_pct = (o - prev_c) / prev_c * 100.0
        intraday_pct = (c - o) / o * 100.0
        close_pct = (c - prev_c) / prev_c * 100.0
        if gap_pct >= 1.0:
            buckets["gap_up_10"].append((intraday_pct, close_pct))
        if gap_pct >= 1.5:
            buckets["gap_up_15"].append((intraday_pct, close_pct))
        if gap_pct <= -1.0:
            buckets["gap_dn_10"].append((intraday_pct, close_pct))

    def _agg(pairs: list[tuple[float, float]]) -> dict[str, Any]:
        n = len(pairs)
        if n == 0:
            return {"n": 0, "black_k_rate": None, "red_k_rate": None, "fade_1pct_rate": None, "avg_intraday_ret": None, "avg_close_ret": None}
        black = sum(1 for intra, _ in pairs if intra < 0) / n * 100.0
        red = sum(1 for intra, _ in pairs if intra > 0) / n * 100.0
        fade1 = sum(1 for intra, _ in pairs if intra <= -1.0) / n * 100.0
        return {
            "n": n,
            "black_k_rate": round(black, 1),
            "red_k_rate": round(red, 1),
            "fade_1pct_rate": round(fade1, 1),
            "avg_intraday_ret": round(sum(x for x, _ in pairs) / n, 2),
            "avg_close_ret": round(sum(y for _, y in pairs) / n, 2),
        }

    return {
        "source": source_label,
        "span": [index_rows[0]["d"], index_rows[-1]["d"]] if index_rows else [],
        "gap_up_10": _agg(buckets["gap_up_10"]),
        "gap_up_15": _agg(buckets["gap_up_15"]),
        "gap_dn_10": _agg(buckets["gap_dn_10"]),
    }


# ── 2026–2027 台股重大事件避雷日曆 ──────────────────────────────────────────
def _is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in TW_MARKET_HOLIDAYS


def _next_trading_day(d: date) -> date:
    cur = d
    while not _is_trading_day(cur):
        cur += timedelta(days=1)
    return cur


def _last_trading_day_of_month(yr: int, mo: int) -> date:
    last_day = calendar.monthrange(yr, mo)[1]
    cur = date(yr, mo, last_day)
    while not _is_trading_day(cur):
        cur -= timedelta(days=1)
    return cur


def _third_wednesday(yr: int, mo: int) -> date:
    first = date(yr, mo, 1)
    # Wednesday is weekday() == 2
    offset = (2 - first.weekday()) % 7
    return first + timedelta(days=offset + 14)


def trading_days_between(start_iso: str, end_iso: str) -> int:
    """計算 (start_iso, end_iso] 之交易日數（含負值表示已過）。"""
    d0 = date.fromisoformat(start_iso)
    d1 = date.fromisoformat(end_iso)
    if d0 == d1:
        return 0
    step = 1 if d1 > d0 else -1
    cur = d0
    cnt = 0
    while cur != d1:
        cur += timedelta(days=step)
        if _is_trading_day(cur):
            cnt += step
    return cnt


def build_event_calendar(years: tuple[int, ...] = (2026, 2027)) -> list[dict[str, str]]:
    events: list[dict[str, str]] = []
    for yr in years:
        for mo in range(1, 13):
            # 1. 台指期結算（第三個週三，遇假日自動順延）
            raw_settle = _third_wednesday(yr, mo)
            settle = _next_trading_day(raw_settle)
            note = "當日 13:30 結算震盪加劇" + ("（遇假日順延）" if settle != raw_settle else "")
            events.append({
                "date": settle.isoformat(),
                "type": "futures_settlement",
                "title": f"{mo} 月台指期結算日",
                "note": note,
                "severity": "high",
            })
            # 2. 月營收公告截止（每月 10 日，遇假日順延）
            rev_dt = _next_trading_day(date(yr, mo, 10))
            prev_mo = 12 if mo == 1 else mo - 1
            events.append({
                "date": rev_dt.isoformat(),
                "type": "revenue",
                "title": f"{prev_mo} 月營收公告截止",
                "note": "績優題材與營收爆雷分化加劇",
                "severity": "medium",
            })
            # 3. 季報公告死線（3/31、5/15、8/14、11/14）
            q_deadlines = {
                3: (31, f"{yr - 1} 年報公告截止"),
                5: (15, f"{yr} Q1 財報截止"),
                8: (14, f"{yr} Q2 財報截止"),
                11: (14, f"{yr} Q3 財報截止"),
            }
            if mo in q_deadlines:
                dd, title = q_deadlines[mo]
                qdt = _next_trading_day(date(yr, mo, dd))
                events.append({
                    "date": qdt.isoformat(),
                    "type": "earnings",
                    "title": title,
                    "note": "留意毛利三率爆雷股與財報空窗變化",
                    "severity": "high",
                })
            # 4. MSCI 季度調整生效日（2/5/8/11 月最後交易日尾盤）
            if mo in (2, 5, 8, 11):
                mdt = _last_trading_day_of_month(yr, mo)
                events.append({
                    "date": mdt.isoformat(),
                    "type": "msci",
                    "title": f"MSCI {mo} 月季度調整生效",
                    "note": "最後一盤 13:25–13:30 被動資金爆量甩尾",
                    "severity": "high",
                })

    # 5. FOMC 利率決議（台灣時間）
    for fdt in FOMC_DATES_TW:
        if int(fdt[:4]) in years:
            events.append({
                "date": fdt,
                "type": "fomc",
                "title": "美國 FOMC 利率決議",
                "note": "台灣凌晨公布，留意外資與美債殖利率劇烈波動",
                "severity": "high",
            })

    # 6. 台灣國定休市日
    for hdt in sorted(TW_MARKET_HOLIDAYS):
        if int(hdt[:4]) in years:
            events.append({
                "date": hdt,
                "type": "holiday",
                "title": f"台股休市：{TW_HOLIDAY_NAMES.get(hdt, '國定假日')}",
                "note": "連假前留意丙種與隔日沖降槓桿賣壓",
                "severity": "info",
            })

    events.sort(key=lambda e: (e["date"], {"high": 0, "medium": 1, "info": 2}.get(e["severity"], 3)))
    return events


# ── 資料讀取層（支援本地目錄與 raw GitHub URL 優雅回退）────────────────────
def _read_json_local_or_raw(local_path: Path | None, raw_url: str, is_gzip: bool = False) -> Any | None:
    if local_path is not None and local_path.exists():
        try:
            if is_gzip:
                with gzip.open(local_path, "rt", encoding="utf-8") as fp:
                    return json.load(fp)
            return json.loads(local_path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[WARN] Failed reading local {local_path}: {exc}")
    try:
        resp = requests.get(raw_url, headers=HEADERS, timeout=30)
        if resp.status_code == 200 and resp.content:
            if is_gzip:
                return json.loads(gzip.decompress(resp.content).decode("utf-8"))
            return resp.json()
    except Exception as exc:
        print(f"[WARN] Raw fallback failed {raw_url}: {exc}")
    return None


def load_lab_history(lab_dir: Path | None) -> tuple[list[str], dict[str, list[list[Any]]], list[str]]:
    """載入 tw-backtest-lab 6–8 年全部月檔 YYYY-MM.json.gz。"""
    days_raw: dict[str, list[list[Any]]] = {}
    cols: list[str] = [
        "code", "name", "market", "o", "h", "l", "c", "vol",
        "f", "t", "d", "inst", "mb_chg", "sb_chg", "dt_lots", "dt_ratio",
    ]
    hdir = (lab_dir / "data" / "history") if lab_dir else None
    if hdir and hdir.exists():
        files = sorted(hdir.glob("20*.json.gz"))
        for f in files:
            try:
                with gzip.open(f, "rt", encoding="utf-8") as fp:
                    obj = json.load(fp)
                if isinstance(obj.get("cols"), list):
                    cols = obj["cols"]
                for dt, rows in (obj.get("days") or {}).items():
                    if isinstance(rows, list) and rows:
                        days_raw[str(dt)] = rows
            except Exception as exc:
                print(f"[WARN] Failed reading {f}: {exc}")
        return sorted(days_raw.keys()), days_raw, cols

    # Raw URL fallback: probe YYYY-MM from 2020-11 to current month
    now = datetime.now(TZ_TW)
    yr, mo = 2020, 11
    session = requests.Session()
    while (yr, mo) <= (now.year, now.month):
        ym = f"{yr:04d}-{mo:02d}"
        url = f"{RAW_LAB_BASE}/data/history/{ym}.json.gz"
        try:
            r = session.get(url, headers=HEADERS, timeout=20)
            if r.status_code == 200 and r.content:
                obj = json.loads(gzip.decompress(r.content).decode("utf-8"))
                if isinstance(obj.get("cols"), list):
                    cols = obj["cols"]
                for dt, rows in (obj.get("days") or {}).items():
                    if isinstance(rows, list) and rows:
                        days_raw[str(dt)] = rows
        except Exception:
            pass
        mo += 1
        if mo > 12:
            mo = 1
            yr += 1
    return sorted(days_raw.keys()), days_raw, cols


def load_corp_actions_map(lab_dir: Path | None) -> tuple[dict[tuple[str, str], list[dict[str, Any]]], int]:
    obj = _read_json_local_or_raw(
        (lab_dir / "data" / "corp_actions.json") if lab_dir else None,
        f"{RAW_LAB_BASE}/data/corp_actions.json",
    )
    ca_map: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    events = (obj or {}).get("events") or []
    for ev in events:
        if isinstance(ev, dict) and ev.get("date") and ev.get("code"):
            ca_map[(str(ev["date"]), str(ev["code"]).strip())].append(ev)
    return ca_map, len(events)


def load_merged_brokers(lab_dir: Path | None, screener_dir: Path | None) -> dict[str, dict[str, Any]]:
    """合併 broker_history.json.gz、daily_cache.json.gz 與最新 brokers.json（以最新來源為優先）。"""
    merged: dict[str, dict[str, Any]] = {}
    bh = _read_json_local_or_raw(
        (lab_dir / "data" / "archive_sync" / "broker_history.json.gz") if lab_dir else None,
        f"{RAW_LAB_BASE}/data/archive_sync/broker_history.json.gz",
        is_gzip=True,
    )
    for dt, val in ((bh or {}).get("days") or {}).items():
        if isinstance(val, dict) and val.get("branches"):
            merged[str(dt)] = val

    dc = _read_json_local_or_raw(
        (lab_dir / "data" / "archive_sync" / "daily_cache.json.gz") if lab_dir else None,
        f"{RAW_LAB_BASE}/data/archive_sync/daily_cache.json.gz",
        is_gzip=True,
    )
    for dt, val in ((dc or {}).get("days") or {}).items():
        if isinstance(val, dict) and val.get("branches"):
            merged[str(dt)] = val

    sc_br = _read_json_local_or_raw(
        (screener_dir / "data" / "brokers.json") if screener_dir else None,
        f"{RAW_SCREENER_BASE}/data/brokers.json",
    )
    if isinstance(sc_br, dict) and sc_br.get("trade_date") and sc_br.get("branches"):
        merged[str(sc_br["trade_date"])] = {
            "trade_date": str(sc_br["trade_date"]),
            "branches": sc_br["branches"],
        }
    return merged


def splice_index_series(
    dates: list[str],
    official_days: dict[str, dict[str, Any]],
    macro_days: dict[str, dict[str, Any]],
    eqw_all: list[float],
    eqw_twse: list[float],
    eqw_otc: list[float],
) -> tuple[list[dict[str, Any]], str]:
    """
    對齊真實加權/櫃買指數日線；缺漏日以 macro_archive 補齊，
    若歷史前段仍缺官方指數（例如離線環境），以等權合成指數連續銜接並誠實標記來源。
    """
    rows: list[dict[str, Any]] = []
    real_taiex_cnt = 0
    real_otc_cnt = 0
    for i, dt in enumerate(dates):
        off = official_days.get(dt) or {}
        mac = macro_days.get(dt) or {}
        t_c = safe_float(off.get("taiex_c")) or safe_float(mac.get("taiex"))
        t_o = safe_float(off.get("taiex_o"))
        t_h = safe_float(off.get("taiex_h"))
        t_l = safe_float(off.get("taiex_l"))
        t_pct = safe_float(off.get("taiex_pct")) or safe_float(mac.get("taiexPct"))
        t_turn = safe_float(off.get("twse_turnover_yi")) or safe_float(mac.get("taiexTurnoverYi"))
        o_c = safe_float(off.get("otc_c")) or safe_float(mac.get("otc"))
        o_o = safe_float(off.get("otc_o"))
        o_h = safe_float(off.get("otc_h"))
        o_l = safe_float(off.get("otc_l"))
        o_pct = safe_float(off.get("otc_pct")) or safe_float(mac.get("otcPct"))
        if t_c is not None and t_c > 0:
            real_taiex_cnt += 1
        if o_c is not None and o_c > 0:
            real_otc_cnt += 1
        rows.append({
            "d": dt, "o": t_o, "h": t_h, "l": t_l, "c": t_c, "pct": t_pct,
            "twse_turnover_yi": t_turn,
            "otc_o": o_o, "otc_h": o_h, "otc_l": o_l, "otc_c": o_c, "otc_pct": o_pct,
            "real_t": t_c is not None and t_c > 0,
            "real_o": o_c is not None and o_c > 0,
        })

    # 若缺真實值，以最早真實日之比率將等權合成指數連續銜接
    first_t_idx = next((i for i, r in enumerate(rows) if r["real_t"]), None)
    if first_t_idx is not None and eqw_twse[first_t_idx] > 0:
        t_scale = rows[first_t_idx]["c"] / eqw_twse[first_t_idx]
        for i, r in enumerate(rows):
            if r["c"] is None:
                r["c"] = round(eqw_twse[i] * t_scale, 2)
    elif first_t_idx is None:
        for i, r in enumerate(rows):
            r["c"] = round(eqw_twse[i], 2)

    first_o_idx = next((i for i, r in enumerate(rows) if r["real_o"]), None)
    if first_o_idx is not None and eqw_otc[first_o_idx] > 0:
        o_scale = rows[first_o_idx]["otc_c"] / eqw_otc[first_o_idx]
        for i, r in enumerate(rows):
            if r["otc_c"] is None:
                r["otc_c"] = round(eqw_otc[i] * o_scale, 2)
    elif first_o_idx is None:
        for i, r in enumerate(rows):
            r["otc_c"] = round(eqw_otc[i], 2)

    # 計算缺漏日漲跌幅
    for i, r in enumerate(rows):
        if r["pct"] is None and i > 0 and rows[i - 1]["c"] and rows[i - 1]["c"] > 0:
            r["pct"] = round((r["c"] - rows[i - 1]["c"]) / rows[i - 1]["c"] * 100.0, 2)
        if r["otc_pct"] is None and i > 0 and rows[i - 1]["otc_c"] and rows[i - 1]["otc_c"] > 0:
            r["otc_pct"] = round((r["otc_c"] - rows[i - 1]["otc_c"]) / rows[i - 1]["otc_c"] * 100.0, 2)

    n = len(dates)
    if n > 0 and real_taiex_cnt >= n * 0.95 and real_otc_cnt >= n * 0.95:
        src = "official_twse_tpex"
    elif real_taiex_cnt > 0 or real_otc_cnt > 0:
        src = "hybrid_macro_eqw"
    else:
        src = "synthetic_eqw"
    return rows, src


# ── 主建置流程 ───────────────────────────────────────────────────────────────
def build_pulse(
    lab_dir: Path | None,
    screener_dir: Path | None,
    index_file: Path,
    out_dir: Path,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    print("[INFO] Loading sister datasets...")
    dates, days_raw, cols = load_lab_history(lab_dir)
    if len(dates) < 30:
        raise RuntimeError(f"Insufficient lab history trading days: {len(dates)}")
    col_idx = {name: i for i, name in enumerate(cols)}
    i_code = col_idx.get("code", 0)
    i_name = col_idx.get("name", 1)
    i_mkt = col_idx.get("market", 2)
    i_o, i_h, i_l, i_c = col_idx.get("o", 3), col_idx.get("h", 4), col_idx.get("l", 5), col_idx.get("c", 6)
    i_vol = col_idx.get("vol", 7)
    i_f, i_t, i_d, i_inst = col_idx.get("f", 8), col_idx.get("t", 9), col_idx.get("d", 10), col_idx.get("inst", 11)
    i_mb = col_idx.get("mb_chg", 12)
    i_dt_ratio = col_idx.get("dt_ratio", 15)

    ca_map, ca_total_events = load_corp_actions_map(lab_dir)
    scorecard = _read_json_local_or_raw(
        (lab_dir / "data" / "api" / "strategy_scorecard_api.json") if lab_dir else None,
        f"{RAW_LAB_BASE}/data/api/strategy_scorecard_api.json",
    ) or {}
    stocks_obj = _read_json_local_or_raw(
        (screener_dir / "data" / "stocks.json") if screener_dir else None,
        f"{RAW_SCREENER_BASE}/data/stocks.json",
    ) or {}
    screener_stocks = stocks_obj.get("stocks") or []
    macro_raw = _read_json_local_or_raw(
        (screener_dir / "data" / "macro.json") if screener_dir else None,
        f"{RAW_SCREENER_BASE}/data/macro.json",
    ) or {}
    merged_brokers = load_merged_brokers(lab_dir, screener_dir)

    # 永久累積總經期權檔
    macro_archive_path = out_dir / "macro_archive.json.gz"
    macro_archive = merge_macro_archive(macro_archive_path, macro_raw)
    macro_cov = summarize_macro_coverage(macro_archive)

    # 讀取官方大盤歷史指數
    official_index_days: dict[str, dict[str, Any]] = {}
    index_source_status: dict[str, Any] = {}
    if index_file.exists():
        try:
            idx_obj = json.loads(index_file.read_text(encoding="utf-8"))
            if isinstance(idx_obj.get("days"), dict):
                official_index_days = idx_obj["days"]
            index_source_status = idx_obj.get("source_status") or {}
        except Exception as exc:
            print(f"[WARN] Failed reading {index_file}: {exc}")

    # 產業對照表 & 最新個股 metadata
    code_to_sector: dict[str, str] = {}
    screener_meta: dict[str, dict[str, Any]] = {}
    fallback_prices: dict[str, float] = {}
    for st in screener_stocks:
        if not isinstance(st, dict):
            continue
        code = str(st.get("code") or "").strip()
        if not code:
            continue
        sec = str(st.get("sector") or "").strip()
        if sec:
            code_to_sector[code] = sec
        screener_meta[code] = st
        cl = safe_float(st.get("close"))
        if cl is not None and cl > 0:
            fallback_prices[code] = cl

    # ── 逐日解析行情、前向還原均線、漲跌停／炸板／連板與等權指數 ──
    print(f"[INFO] Computing 6+ year daily metrics across {len(dates)} trading days...")
    n_days = len(dates)
    first_seen_idx: dict[str, int] = {}
    prev_raw_close: dict[str, float] = {}
    prev_d_idx: dict[str, int] = {}
    cum_adj_factor: dict[str, float] = {}
    adj_close_hist: dict[str, list[float]] = {}
    streak_map: dict[str, int] = {}
    prev_lu_codes: set[str] = set()
    prev_lu_info: dict[str, str] = {}

    adl_all = 0
    adl_twse = 0
    adl_otc = 0
    eqw_all_val = 100.0
    eqw_twse_val = 100.0
    eqw_otc_val = 100.0
    eqw_all_series: list[float] = []
    eqw_twse_series: list[float] = []
    eqw_otc_series: list[float] = []

    daily_records: list[dict[str, Any]] = []
    lu_codes_by_idx: list[list[str]] = []
    # 僅保存最新 250 日個股收盤＆產業漲幅以節省記憶體
    rrg_start_idx = max(0, n_days - 260)
    sector_daily_rets: dict[str, list[list[float]]] = defaultdict(lambda: [[] for _ in range(n_days - rrg_start_idx)])
    all_ord_daily_rets: list[float] = [0.0] * (n_days - rrg_start_idx)
    all_ord_daily_cnt: list[int] = [0] * (n_days - rrg_start_idx)
    sector_stock_counts: dict[str, set[str]] = defaultdict(set)

    # 供 T+3 歷史校準使用之精簡收盤還原表：{d_idx: {code: (o, c, adj_factor, ref_px)}}
    # 為控制記憶體，改用前向回填：先記錄每日漲停清單與每日個股必要資料（僅保留前 4 日滾動緩衝）
    # 直接在迴圈中記錄每檔漲停股於 d+1 / d+3 之還原報酬！
    pending_t1: dict[int, list[tuple[int, str]]] = defaultdict(list)  # target_d_idx -> [(sig_d_idx, code)]
    pending_t3: dict[int, list[tuple[int, str, float]]] = defaultdict(list)  # target_d_idx -> [(sig_d_idx, code, entry_adj_c)]
    sig_t1_obs: dict[int, list[tuple[float, float, bool, bool]]] = defaultdict(list)  # sig_d_idx -> [(open_prem, close_ret, win, stifle)]
    sig_t3_obs: dict[int, list[tuple[float, bool]]] = defaultdict(list)  # sig_d_idx -> [(t3_ret, win)]

    # 供 VIP 分點換算金額之精簡價格表（僅需 VIP 日期）
    vip_date_set = set(merged_brokers.keys())
    vip_price_lookup: dict[str, dict[str, float]] = {}

    latest_idx = n_days - 1
    latest_sector_stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "stock_count": 0, "turnover_yi": 0.0, "sum_pct": 0.0, "pct_cnt": 0,
            "lu_cnt": 0, "broken_cnt": 0, "inst_net_yi": 0.0, "candidates": [],
        }
    )
    latest_sector_lu: dict[str, int] = defaultdict(int)
    latest_sector_strong_tv: dict[str, float] = defaultdict(float)
    latest_streak_leaders: list[dict[str, Any]] = []
    latest_stock_lookup_raw: dict[str, tuple[str, float, str, int]] = {}
    turnover_hist: list[float] = []
    dt_ratio_hist: list[float | None] = []
    dt_high_hist: list[float | None] = []

    for d_idx, dt in enumerate(dates):
        rows = days_raw[dt]
        lu_cnt = 0
        ld_cnt = 0
        broken_cnt = 0
        one_word_cnt = 0
        cur_lu_codes: set[str] = set()
        cur_lu_info: dict[str, str] = {}
        new_streak_map: dict[str, int] = {}

        # 昨日漲停 -> 今日賺錢效應
        prev_lu_open_prems: list[float] = []
        prev_lu_close_rets: list[float] = []
        prev_lu_wins = 0
        prev_lu_stifles = 0

        # 1 進 2 晉級率（昨日首板 -> 今日仍鎖漲停）
        prev_first_board_codes = {c for c in prev_lu_codes if streak_map.get(c, 0) == 1}
        promo_1to2_base = 0
        promo_1to2_hit = 0

        # 寬度統計
        b_all = {"ma5_n": 0, "ma5_d": 0, "ma20_n": 0, "ma20_d": 0, "ma60_n": 0, "ma60_d": 0, "adv": 0, "dec": 0, "flat": 0, "nh60": 0, "nl60": 0}
        b_twse = {"ma5_n": 0, "ma5_d": 0, "ma20_n": 0, "ma20_d": 0, "ma60_n": 0, "ma60_d": 0, "adv": 0, "dec": 0, "flat": 0, "nh60": 0, "nl60": 0}
        b_otc = {"ma5_n": 0, "ma5_d": 0, "ma20_n": 0, "ma20_d": 0, "ma60_n": 0, "ma60_d": 0, "adv": 0, "dec": 0, "flat": 0, "nh60": 0, "nl60": 0}

        rets_all: list[float] = []
        rets_twse: list[float] = []
        rets_otc: list[float] = []
        turnover_yi = 0.0
        inst_f_yi = 0.0
        inst_t_yi = 0.0
        inst_d_yi = 0.0
        inst_tot_yi = 0.0
        margin_lots_chg = 0.0
        dt_vals: list[float] = []
        dt_high_cnt = 0

        if dt in vip_date_set:
            vip_price_lookup[dt] = {}

        t1_targets = {code: sig_i for sig_i, code in pending_t1.pop(d_idx, [])}
        t3_targets_list = pending_t3.pop(d_idx, [])
        t3_targets: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for sig_i, code, entry_adj in t3_targets_list:
            t3_targets[code].append((sig_i, entry_adj))

        for r in rows:
            if len(r) < 8:
                continue
            code = str(r[i_code]).strip()
            if not code:
                continue
            name = str(r[i_name]).strip() if len(r) > i_name else code
            mkt = str(r[i_mkt]).strip().upper() if len(r) > i_mkt else "TWSE"
            o = safe_float(r[i_o], 0.0) or 0.0
            h = safe_float(r[i_h], 0.0) or 0.0
            l = safe_float(r[i_l], 0.0) or 0.0
            c = safe_float(r[i_c], 0.0) or 0.0
            vol = safe_float(r[i_vol], 0.0) or 0.0
            if c <= 0 or vol <= 0:
                continue

            if dt in vip_date_set:
                vip_price_lookup[dt][code] = c

            tv_yi = c * vol * 1000.0 / 1e8
            turnover_yi += tv_yi

            # 以下統計嚴格排除 00* ETF
            if code.startswith("00"):
                continue

            if o <= 0 or h <= 0 or l <= 0:
                continue

            # 記錄首次出現交易日（用以排除新上市櫃前 5 日無漲跌幅）
            is_new_listing = False
            if code not in first_seen_idx:
                first_seen_idx[code] = d_idx
                is_new_listing = d_idx > 0
            elif first_seen_idx[code] > 0 and (d_idx - first_seen_idx[code]) < 5:
                is_new_listing = True

            # 三大法人與融資（張 * 1000 * 收盤價 / 1e8 = 近似億元）
            f_lots = safe_float(r[i_f], 0.0) or 0.0 if len(r) > i_f else 0.0
            t_lots = safe_float(r[i_t], 0.0) or 0.0 if len(r) > i_t else 0.0
            d_lots = safe_float(r[i_d], 0.0) or 0.0 if len(r) > i_d else 0.0
            inst_lots = safe_float(r[i_inst], 0.0) or 0.0 if len(r) > i_inst else 0.0
            mb_lots = safe_float(r[i_mb], 0.0) or 0.0 if len(r) > i_mb else 0.0
            inst_f_yi += f_lots * 1000.0 * c / 1e8
            inst_t_yi += t_lots * 1000.0 * c / 1e8
            inst_d_yi += d_lots * 1000.0 * c / 1e8
            inst_tot_yi += inst_lots * 1000.0 * c / 1e8
            margin_lots_chg += mb_lots

            # 當沖比（缺值跳過不補零）
            if len(r) > i_dt_ratio and r[i_dt_ratio] is not None and vol >= 50:
                dtr = safe_float(r[i_dt_ratio])
                if dtr is not None and 0.0 <= dtr <= 100.0:
                    dt_vals.append(dtr)
                    if dtr >= 50.0:
                        dt_high_cnt += 1

            # 判斷昨日收盤 & 官方除權息／減資
            had_prev_yesterday = (code in prev_raw_close) and (prev_d_idx.get(code) == d_idx - 1)
            prev_c = prev_raw_close.get(code, 0.0)
            ca_events = ca_map.get((dt, code))

            # 前向還原因子（MA / 60日高低 / T+3 校準）
            if code not in cum_adj_factor:
                cum_adj_factor[code] = 1.0
            elif ca_events and prev_c > 0:
                adj_ref = resolve_corp_action_ref(ca_events, allow_formula=True, prev_c=prev_c)
                if adj_ref and adj_ref > 0:
                    cum_adj_factor[code] *= (prev_c / adj_ref)
            adj_c = c * cum_adj_factor[code]
            hist_list = adj_close_hist.get(code)
            if hist_list is None:
                hist_list = []
                adj_close_hist[code] = hist_list
            hist_list.append(adj_c)
            if len(hist_list) > 65:
                del hist_list[:-65]

            # 漲跌停判定專用參考價：若有除權息/減資事件但無官方 ref_price -> 直接跳過當日判定！
            lim_ref: float | None = None
            if ca_events:
                lim_ref = resolve_corp_action_ref(ca_events, allow_formula=False)
            elif had_prev_yesterday and not is_new_listing and prev_c > 0:
                lim_ref = prev_c

            pct_for_broad: float | None = None
            status = None
            if lim_ref is not None and lim_ref > 0:
                status = classify_limit_status(o, h, l, c, lim_ref)
                if status["valid"]:
                    pct_for_broad = status["pct"]
                    if status["limit_up"]:
                        lu_cnt += 1
                        cur_lu_codes.add(code)
                        cur_lu_info[code] = name
                        new_streak_map[code] = (streak_map.get(code, 0) + 1) if (code in prev_lu_codes) else 1
                        if status["one_word_up"]:
                            one_word_cnt += 1
                    elif status["broken_board"]:
                        broken_cnt += 1
                    if status["limit_down"]:
                        ld_cnt += 1

                    # 昨日漲停 -> 今日賺錢效應
                    if code in prev_lu_codes:
                        open_prem = (o - lim_ref) / lim_ref * 100.0
                        close_ret = (c - lim_ref) / lim_ref * 100.0
                        if abs(open_prem) <= 10.5 and abs(close_ret) <= 10.5:
                            prev_lu_open_prems.append(open_prem)
                            prev_lu_close_rets.append(close_ret)
                            if close_ret > 0:
                                prev_lu_wins += 1
                            if (c - o) / o * 100.0 <= -3.0:
                                prev_lu_stifles += 1
                            if code in t1_targets:
                                sig_t1_obs[t1_targets[code]].append((open_prem, close_ret, close_ret > 0, (c - o) / o * 100.0 <= -3.0))
                        if code in prev_first_board_codes:
                            promo_1to2_base += 1
                            if status["limit_up"]:
                                promo_1to2_hit += 1

            # 記錄 T+3 前向還原報酬
            if code in t3_targets:
                for sig_i, entry_adj in t3_targets[code]:
                    if entry_adj > 0:
                        t3_ret = (adj_c - entry_adj) / entry_adj * 100.0
                        if abs(t3_ret) <= 45.0:
                            sig_t3_obs[sig_i].append((t3_ret, t3_ret > 0))

            # 等權指數 & 市場寬度（排除異常跳空）
            if pct_for_broad is not None and abs(pct_for_broad) <= 10.5:
                rets_all.append(pct_for_broad / 100.0)
                if mkt == "TWSE":
                    rets_twse.append(pct_for_broad / 100.0)
                else:
                    rets_otc.append(pct_for_broad / 100.0)

                tgt_m = b_twse if mkt == "TWSE" else b_otc
                if pct_for_broad > 0.0:
                    b_all["adv"] += 1
                    tgt_m["adv"] += 1
                elif pct_for_broad < 0.0:
                    b_all["dec"] += 1
                    tgt_m["dec"] += 1
                else:
                    b_all["flat"] += 1
                    tgt_m["flat"] += 1

                if d_idx >= rrg_start_idx:
                    ri = d_idx - rrg_start_idx
                    if vol >= 10:
                        all_ord_daily_rets[ri] += pct_for_broad / 100.0
                        all_ord_daily_cnt[ri] += 1
                        sec = code_to_sector.get(code)
                        if sec and sec != "ETF":
                            sector_daily_rets[sec][ri].append(pct_for_broad / 100.0)

            # 均線 & 60 日新高/新低（採前向還原收盤價）
            hl = len(hist_list)
            tgt_m = b_twse if mkt == "TWSE" else b_otc
            if hl >= 5:
                ma5 = sum(hist_list[-5:]) / 5.0
                b_all["ma5_d"] += 1
                tgt_m["ma5_d"] += 1
                if adj_c >= ma5:
                    b_all["ma5_n"] += 1
                    tgt_m["ma5_n"] += 1
            if hl >= 20:
                ma20 = sum(hist_list[-20:]) / 20.0
                b_all["ma20_d"] += 1
                tgt_m["ma20_d"] += 1
                if adj_c >= ma20:
                    b_all["ma20_n"] += 1
                    tgt_m["ma20_n"] += 1
            if hl >= 60:
                ma60 = sum(hist_list[-60:]) / 60.0
                b_all["ma60_d"] += 1
                tgt_m["ma60_d"] += 1
                if adj_c >= ma60:
                    b_all["ma60_n"] += 1
                    tgt_m["ma60_n"] += 1
                hi60 = max(hist_list[-60:])
                lo60 = min(hist_list[-60:])
                if adj_c >= hi60 - 1e-9:
                    b_all["nh60"] += 1
                    tgt_m["nh60"] += 1
                if adj_c <= lo60 + 1e-9:
                    b_all["nl60"] += 1
                    tgt_m["nl60"] += 1

            # 最新交易日：產業彙總、領頭羊與 stock_lookup
            if d_idx == latest_idx:
                sec = code_to_sector.get(code)
                is_lu_now = bool(status and status["limit_up"])
                is_br_now = bool(status and status["broken_board"])
                pct_show = pct_for_broad if pct_for_broad is not None else ((c - prev_c) / prev_c * 100.0 if prev_c > 0 else 0.0)
                if sec and sec != "ETF":
                    sector_stock_counts[sec].add(code)
                    sd = latest_sector_stats[sec]
                    sd["stock_count"] += 1
                    sd["turnover_yi"] += tv_yi
                    sd["sum_pct"] += pct_show
                    sd["pct_cnt"] += 1
                    sd["inst_net_yi"] += inst_lots * 1000.0 * c / 1e8
                    if is_lu_now:
                        sd["lu_cnt"] += 1
                        latest_sector_lu[sec] += 1
                    if is_br_now:
                        sd["broken_cnt"] += 1
                    if pct_show >= 3.0:
                        latest_sector_strong_tv[sec] += tv_yi
                    sm = screener_meta.get(code) or {}
                    sd["candidates"].append({
                        "code": code,
                        "name": name,
                        "close": round(c, 2),
                        "pct": round(pct_show, 2),
                        "turnover_yi": round(tv_yi, 2),
                        "vol": int(round(vol)),
                        "is_lu": is_lu_now,
                        "is_broken": is_br_now,
                        "streak": new_streak_map.get(code, 0),
                        "rs": int(sm["rsRating"]) if sm.get("rsRating") is not None else None,
                        "is_disposal": bool(sm.get("isDisposal")),
                        "is_notice": bool(sm.get("isNotice")),
                    })
                    latest_stock_lookup_raw[code] = (name, round(pct_show, 2), sec, 1 if is_lu_now else 0)
                if is_lu_now:
                    sm = screener_meta.get(code) or {}
                    latest_streak_leaders.append({
                        "code": code,
                        "name": name,
                        "sector": sec or "未分類",
                        "close": round(c, 2),
                        "pct": round(pct_show, 2),
                        "streak": new_streak_map.get(code, 1),
                        "one_word": bool(status and status["one_word_up"]),
                        "turnover_yi": round(tv_yi, 2),
                        "rs": int(sm["rsRating"]) if sm.get("rsRating") is not None else None,
                    })

            # 更新昨日收盤與交易日索引
            prev_raw_close[code] = c
            prev_d_idx[code] = d_idx

        # 排入未來 T+1 / T+3 觀察清單（供 6 年階段校準統計表）
        if 20 <= d_idx <= n_days - 4:
            for code in cur_lu_codes:
                pending_t1[d_idx + 1].append((d_idx, code))
                pending_t3[d_idx + 3].append((d_idx, code, adj_close_hist[code][-1]))

        # 更新等權合成指數與騰落線
        eqw_all_val *= (1.0 + (sum(rets_all) / len(rets_all) if rets_all else 0.0))
        eqw_twse_val *= (1.0 + (sum(rets_twse) / len(rets_twse) if rets_twse else 0.0))
        eqw_otc_val *= (1.0 + (sum(rets_otc) / len(rets_otc) if rets_otc else 0.0))
        eqw_all_series.append(eqw_all_val)
        eqw_twse_series.append(eqw_twse_val)
        eqw_otc_series.append(eqw_otc_val)

        adl_all += b_all["adv"] - b_all["dec"]
        adl_twse += b_twse["adv"] - b_twse["dec"]
        adl_otc += b_otc["adv"] - b_otc["dec"]

        # 計算封板率、一字鎖佔比、昨漲停表現
        attempts = lu_cnt + broken_cnt
        lock_rate_pct = round(lu_cnt / attempts * 100.0, 1) if attempts > 0 else None
        one_word_ratio = round(one_word_cnt / lu_cnt * 100.0, 1) if lu_cnt > 0 else None

        prev_lu_n = len(prev_lu_close_rets)
        prev_lu_open_prem = round(sum(prev_lu_open_prems) / len(prev_lu_open_prems), 2) if prev_lu_open_prems else None
        prev_lu_close_ret = round(sum(prev_lu_close_rets) / prev_lu_n, 2) if prev_lu_n > 0 else None
        prev_lu_win_rate = round(prev_lu_wins / prev_lu_n * 100.0, 1) if prev_lu_n > 0 else None
        prev_lu_stifle_rate = round(prev_lu_stifles / prev_lu_n * 100.0, 1) if prev_lu_n > 0 else None

        max_streak = max(new_streak_map.values()) if new_streak_map else 0
        promo_1to2_rate = round(promo_1to2_hit / promo_1to2_base * 100.0, 1) if promo_1to2_base > 0 else None

        turnover_hist.append(turnover_yi)
        ma20_tv = sum(turnover_hist[-20:]) / min(20, len(turnover_hist))
        vol_ratio_20d = round(turnover_yi / ma20_tv, 2) if ma20_tv > 0 else None

        # 當沖比缺值不補零（當日有效樣本 < 100 檔回傳 None）
        if len(dt_vals) >= 100:
            dt_avg = round(sum(dt_vals) / len(dt_vals), 1)
            dt_high_pct = round(dt_high_cnt / len(dt_vals) * 100.0, 1)
        else:
            dt_avg = None
            dt_high_pct = None
        dt_ratio_hist.append(dt_avg)
        dt_high_hist.append(dt_high_pct)

        def _pct(num: int, den: int) -> float:
            return round(num / den * 100.0, 1) if den > 0 else 0.0

        pct_ma5_all = _pct(b_all["ma5_n"], b_all["ma5_d"])
        pct_ma20_all = _pct(b_all["ma20_n"], b_all["ma20_d"])
        pct_ma60_all = _pct(b_all["ma60_n"], b_all["ma60_d"])

        temp, breakdown = compute_temperature_and_breakdown(
            lu_cnt=lu_cnt,
            ld_cnt=ld_cnt,
            lock_rate_pct=lock_rate_pct,
            prev_lu_close_ret=prev_lu_close_ret,
            prev_lu_win_rate=prev_lu_win_rate,
            prev_lu_stifle_rate=prev_lu_stifle_rate,
            pct_ma20=pct_ma20_all,
            pct_ma5=pct_ma5_all,
            max_streak=max_streak,
            vol_ratio_20d=vol_ratio_20d,
        )

        daily_records.append({
            "d": dt,
            "lu": lu_cnt,
            "ld": ld_cnt,
            "broken": broken_cnt,
            "one_word": one_word_cnt,
            "one_word_ratio": one_word_ratio,
            "lock_rate": lock_rate_pct,
            "max_streak": max_streak,
            "promo_1to2_hit": promo_1to2_hit,
            "promo_1to2_base": promo_1to2_base,
            "promo_1to2_rate": promo_1to2_rate,
            "prev_lu_n": prev_lu_n,
            "prev_lu_open_prem": prev_lu_open_prem,
            "prev_lu_close_ret": prev_lu_close_ret,
            "prev_lu_win_rate": prev_lu_win_rate,
            "prev_lu_stifle_rate": prev_lu_stifle_rate,
            "temp": temp,
            "temp_breakdown": breakdown,
            "pct_ma5": pct_ma5_all,
            "pct_ma20": pct_ma20_all,
            "pct_ma60": pct_ma60_all,
            "twse_ma5": _pct(b_twse["ma5_n"], b_twse["ma5_d"]),
            "twse_ma20": _pct(b_twse["ma20_n"], b_twse["ma20_d"]),
            "twse_ma60": _pct(b_twse["ma60_n"], b_twse["ma60_d"]),
            "otc_ma5": _pct(b_otc["ma5_n"], b_otc["ma5_d"]),
            "otc_ma20": _pct(b_otc["ma20_n"], b_otc["ma20_d"]),
            "otc_ma60": _pct(b_otc["ma60_n"], b_otc["ma60_d"]),
            "adv": b_all["adv"],
            "dec": b_all["dec"],
            "adl_all": adl_all,
            "adl_twse": adl_twse,
            "adl_otc": adl_otc,
            "nh60": b_all["nh60"],
            "nl60": b_all["nl60"],
            "nh_nl_ratio": round(b_all["nh60"] / b_all["nl60"], 2) if b_all["nl60"] > 0 else (float(b_all["nh60"]) if b_all["nh60"] > 0 else None),
            "turnover_yi": round(turnover_yi, 1),
            "vol_ratio_20d": vol_ratio_20d,
            "dt_ratio": dt_avg,
            "dt_high_pct": dt_high_pct,
            "inst_f_yi": round(inst_f_yi, 1),
            "inst_t_yi": round(inst_t_yi, 1),
            "inst_d_yi": round(inst_d_yi, 1),
            "inst_tot_yi": round(inst_tot_yi, 1),
            "margin_lots_chg": int(round(margin_lots_chg)),
        })

        lu_codes_by_idx.append(sorted(cur_lu_codes))
        prev_lu_codes = cur_lu_codes
        prev_lu_info = cur_lu_info
        streak_map = new_streak_map

    # ── 補充指數序列、5 日平滑線、情緒階段、拉積盤背離警報 ──
    idx_rows, index_source = splice_index_series(
        dates, official_index_days, macro_archive.get("days") or {}, eqw_all_series, eqw_twse_series, eqw_otc_series
    )

    stage_buckets: dict[str, dict[str, Any]] = {
        k: {"days": 0, "t1_open": [], "t1_close": [], "t1_wins": 0, "t1_stifles": 0, "t3_ret": [], "t3_wins": 0}
        for k in STAGE_META
    }

    for i, rec in enumerate(daily_records):
        # 昨漲停 5 日平滑線（跳過 None）
        op5 = [daily_records[j]["prev_lu_open_prem"] for j in range(max(0, i - 4), i + 1) if daily_records[j]["prev_lu_open_prem"] is not None]
        cl5 = [daily_records[j]["prev_lu_close_ret"] for j in range(max(0, i - 4), i + 1) if daily_records[j]["prev_lu_close_ret"] is not None]
        rec["prev_lu_open_prem_ma5"] = round(sum(op5) / len(op5), 2) if op5 else None
        rec["prev_lu_close_ret_ma5"] = round(sum(cl5) / len(cl5), 2) if cl5 else None

        temp_delta_5d = rec["temp"] - daily_records[i - 5]["temp"] if i >= 5 else 0.0
        rec["temp_delta_5d"] = round(temp_delta_5d, 1)
        stage = classify_stage(
            temp=rec["temp"],
            temp_delta_5d=temp_delta_5d,
            broken_cnt=rec["broken"],
            lock_rate_pct=rec["lock_rate"],
            prev_lu_stifle_rate=rec["prev_lu_stifle_rate"],
            prev_lu_close_ret=rec["prev_lu_close_ret"],
        )
        rec["stage"] = stage

        # 指數與背離警報
        tc = idx_rows[i]["c"]
        oc = idx_rows[i]["otc_c"]
        t_win = [idx_rows[j]["c"] for j in range(max(0, i - 19), i + 1) if idx_rows[j]["c"]]
        o_win = [idx_rows[j]["otc_c"] for j in range(max(0, i - 19), i + 1) if idx_rows[j]["otc_c"]]
        t_ma20 = sum(t_win) / len(t_win) if len(t_win) >= 20 else None
        t_hi20 = max(t_win) if len(t_win) >= 20 else None
        o_ma20 = sum(o_win) / len(o_win) if len(o_win) >= 20 else None
        t_5d_pct = ((tc / idx_rows[i - 5]["c"] - 1.0) * 100.0) if (i >= 5 and idx_rows[i - 5]["c"]) else None
        pm20_5d = daily_records[i - 5]["pct_ma20"] if i >= 5 else None
        div_alert, div_reasons = detect_divergence(tc, t_ma20, t_hi20, t_5d_pct, oc, o_ma20, rec["pct_ma20"], pm20_5d)

        rec["taiex"] = safe_round(tc, 2)
        rec["taiex_pct"] = safe_round(idx_rows[i]["pct"], 2)
        rec["taiex_ma20"] = safe_round(t_ma20, 2)
        rec["otc"] = safe_round(oc, 2)
        rec["otc_pct"] = safe_round(idx_rows[i]["otc_pct"], 2)
        rec["otc_idx_ma20"] = safe_round(o_ma20, 2)
        rec["twse_turnover_yi"] = safe_round(idx_rows[i]["twse_turnover_yi"], 1)
        rec["div_alert"] = div_alert
        rec["div_reasons"] = div_reasons

        # 6 年階段校準統計表累積
        if 20 <= i <= n_days - 4 and i in sig_t1_obs:
            sb = stage_buckets[stage]
            sb["days"] += 1
            for op, cl, win, stifle in sig_t1_obs[i]:
                sb["t1_open"].append(op)
                sb["t1_close"].append(cl)
                if win:
                    sb["t1_wins"] += 1
                if stifle:
                    sb["t1_stifles"] += 1
            for r3, w3 in sig_t3_obs.get(i, []):
                sb["t3_ret"].append(r3)
                if w3:
                    sb["t3_wins"] += 1

    total_calib_days = sum(b["days"] for b in stage_buckets.values())
    stage_calibration = []
    for sk in ("ice", "startup", "main_rally", "climax", "ebb"):
        sb = stage_buckets[sk]
        n1 = len(sb["t1_close"])
        n3 = len(sb["t3_ret"])
        stage_calibration.append({
            "stage": sk,
            "label": STAGE_META[sk]["label"],
            "days": sb["days"],
            "day_share_pct": round(sb["days"] / total_calib_days * 100.0, 1) if total_calib_days > 0 else 0.0,
            "sample_stocks": n1,
            "t1_open_prem": round(sum(sb["t1_open"]) / n1, 2) if n1 > 0 else None,
            "t1_close_ret": round(sum(sb["t1_close"]) / n1, 2) if n1 > 0 else None,
            "t1_win_rate": round(sb["t1_wins"] / n1 * 100.0, 1) if n1 > 0 else None,
            "t1_stifle_rate": round(sb["t1_stifles"] / n1 * 100.0, 1) if n1 > 0 else None,
            "t3_ret": round(sum(sb["t3_ret"]) / n3, 2) if n3 > 0 else None,
            "t3_win_rate": round(sb["t3_wins"] / n3 * 100.0, 1) if n3 > 0 else None,
        })

    # ── VIP 27 家分點三派系溫度計 ──
    print("[INFO] Aggregating 27 VIP brokers...")
    vip_data = aggregate_vip_brokers(merged_brokers, vip_price_lookup, fallback_prices, code_to_sector)

    # ── 35 官方產業 RRG 四象限 & 主線 vs 電風扇指數 ──
    print("[INFO] Computing 35-sector RRG & mainline HHI...")
    rrg_dates = dates[rrg_start_idx:]
    m_len = len(rrg_dates)
    bench_idx_arr: list[float] = []
    b_val = 100.0
    for ri in range(m_len):
        avg_r = (all_ord_daily_rets[ri] / all_ord_daily_cnt[ri]) if all_ord_daily_cnt[ri] > 0 else 0.0
        b_val *= (1.0 + avg_r)
        bench_idx_arr.append(b_val)

    sec_idx_map: dict[str, list[float]] = {}
    for sec, day_rets in sector_daily_rets.items():
        if len(sector_stock_counts.get(sec, set())) == 0:
            continue
        arr = []
        v = 100.0
        for rets in day_rets:
            avg_r = (sum(rets) / len(rets)) if rets else 0.0
            v *= (1.0 + avg_r)
            arr.append(v)
        sec_idx_map[sec] = arr

    rrg_short5 = compute_rrg_snapshot(rrg_dates, sec_idx_map, bench_idx_arr, window=5, trail_len=5)
    rrg_swing20 = compute_rrg_snapshot(rrg_dates, sec_idx_map, bench_idx_arr, window=20, trail_len=5)
    mainline = compute_mainline_concentration(dict(latest_sector_lu), dict(latest_sector_strong_tv))

    latest_tot_tv = sum(sd["turnover_yi"] for sd in latest_sector_stats.values()) or 1.0
    sector_names_sorted = sorted(latest_sector_stats.keys())
    sector_id_map = {sec: i for i, sec in enumerate(sector_names_sorted)}
    sectors_payload: list[dict[str, Any]] = []
    vip_sec_flows = vip_data.get("latest_sector_flows") or {}

    for sec in sector_names_sorted:
        sd = latest_sector_stats[sec]
        # Top 8 領頭羊排序：漲停與連板優先，其次 RS 與漲幅
        cands = sd["candidates"]
        cands.sort(key=lambda x: (1 if x["is_lu"] else 0, x["streak"], x["pct"], x["turnover_yi"]), reverse=True)
        vf = vip_sec_flows.get(sec) or {"smart_net_yi": 0.0, "dt_net_yi": 0.0}
        sectors_payload.append({
            "id": sector_id_map[sec],
            "name": sec,
            "stock_count": sd["stock_count"],
            "is_small": sd["stock_count"] < 5,
            "turnover_yi": round(sd["turnover_yi"], 2),
            "turnover_share_pct": round(sd["turnover_yi"] / latest_tot_tv * 100.0, 2),
            "avg_pct": round(sd["sum_pct"] / sd["pct_cnt"], 2) if sd["pct_cnt"] > 0 else 0.0,
            "lu_cnt": sd["lu_cnt"],
            "broken_cnt": sd["broken_cnt"],
            "inst_net_yi": round(sd["inst_net_yi"], 2),
            "vip_smart_net_yi": vf["smart_net_yi"],
            "vip_dt_net_yi": vf["dt_net_yi"],
            "short5": rrg_short5.get(sec),
            "swing20": rrg_swing20.get(sec),
            "leaders": cands[:8],
        })

    # 精簡 stock_lookup 供同網域唯讀自選／持股／自訂題材象限分析
    stock_lookup: dict[str, list[Any]] = {
        code: [nm, pct, sector_id_map[sec], is_lu]
        for code, (nm, pct, sec, is_lu) in latest_stock_lookup_raw.items()
        if sec in sector_id_map
    }

    # ── 歷史跳空開高統計 ──
    real_ohlc_rows = [r for r in idx_rows if r.get("o") and r.get("c") and r["o"] > 0 and r["c"] > 0]
    if len(real_ohlc_rows) >= 60:
        open_gap_stats = compute_open_gap_stats(real_ohlc_rows, "TWSE 官方加權指數 OHLC")
    else:
        open_gap_stats = compute_open_gap_stats(
            [{"d": dates[i], "o": eqw_twse_series[i], "c": eqw_twse_series[i]} for i in range(n_days)],
            "合成指數（尚無足夠官方 OHLC）",
        )

    # ── 2026–2027 重大事件日曆 & 近期倒數 ──
    events_calendar = build_event_calendar((2026, 2027))
    latest_dt = dates[-1]
    upcoming_14d = []
    near_3td_alerts = []
    for ev in events_calendar:
        cal_days = (date.fromisoformat(ev["date"]) - date.fromisoformat(latest_dt)).days
        if 0 <= cal_days <= 14:
            td_left = trading_days_between(latest_dt, ev["date"])
            ev_item = {**ev, "cal_days": cal_days, "trading_days": td_left}
            upcoming_14d.append(ev_item)
            if ev["severity"] == "high" and 0 <= td_left <= 3:
                near_3td_alerts.append(ev_item)

    # ── 最新一日作戰劇本卡 ──
    latest = daily_records[-1]
    stage_key = latest["stage"]
    stage_info = STAGE_META[stage_key]
    vr = latest["vol_ratio_20d"]
    if vr is None:
        vol_label = "N/A"
    elif vr >= 1.25:
        vol_label = "攻擊增量"
    elif vr >= 0.85:
        vol_label = "健康量能"
    elif vr >= 0.70:
        vol_label = "退潮縮量"
    else:
        vol_label = "窒息量"

    # 明日必盯 Top 3 主流族群（優先 RRG 領先／改善 × VIP 波段外資 × 漲停/漲幅；不足 3 個才補其他象限）
    focus_candidates = []
    for sp in sectors_payload:
        if sp["is_small"]:
            continue
        r5 = sp.get("short5") or {}
        r20 = sp.get("swing20") or {}
        q5 = r5.get("quad", "lagging")
        in_focus_quad = 1 if q5 in ("leading", "improving") else 0
        quad_bonus = 25 if q5 == "leading" else (18 if q5 == "improving" else 0)
        if r20.get("quad") in ("leading", "improving"):
            quad_bonus += 10
        vip_bonus = clamp(max(0.0, sp["vip_smart_net_yi"]) * 0.4, 0.0, 20.0)
        score = quad_bonus + sp["lu_cnt"] * 4.0 + vip_bonus + sp["avg_pct"] * 2.5
        focus_candidates.append((in_focus_quad, score, sp))
    focus_candidates.sort(key=lambda kv: (-kv[0], -kv[1]))
    top3_focus = [
        {
            "id": sp["id"],
            "name": sp["name"],
            "quad": (sp.get("short5") or {}).get("quad", "lagging"),
            "avg_pct": sp["avg_pct"],
            "lu_cnt": sp["lu_cnt"],
            "vip_smart_net_yi": sp["vip_smart_net_yi"],
            "turnover_share_pct": sp["turnover_share_pct"],
        }
        for _, _, sp in focus_candidates[:3]
    ]

    # 當沖歷史百分位（提前計算供排雷紅燈彙整使用）
    dt_pctile_latest = percentile_rank(
        [v for v in dt_ratio_hist if v is not None],
        latest["dt_ratio"],
    ) if latest["dt_ratio"] is not None else None
    dt_high_pctile_latest = percentile_rank(
        [v for v in dt_high_hist if v is not None],
        latest["dt_high_pct"],
    ) if latest["dt_high_pct"] is not None else None

    # 彙整所有排雷紅燈警報
    alerts: list[dict[str, str]] = []
    if latest["div_alert"]:
        alerts.append({"level": "danger", "title": "拉積盤／指數失真背離", "detail": "；".join(latest["div_reasons"])})
    if vip_data["dt_dump_alert"]:
        alerts.append({"level": "danger", "title": "明日早盤隔日沖倒貨警報", "detail": vip_data["dt_dump_reason"]})
    if latest["prev_lu_stifle_rate"] is not None and latest["prev_lu_stifle_rate"] >= 40.0:
        alerts.append({"level": "warning", "title": "昨日漲停悶殺率偏高", "detail": f"昨日鎖漲停股今日開高走低跌 ≥3% 達 {latest['prev_lu_stifle_rate']:.1f}%，慎防追高接刀。"})
    if latest["lock_rate"] is not None and latest["lock_rate"] < 60.0 and (latest["lu"] + latest["broken"]) >= 10:
        alerts.append({"level": "warning", "title": "盤中封板率轉弱", "detail": f"今日鎖板率僅 {latest['lock_rate']:.1f}%（炸板 {latest['broken']} 檔），隔日追價風險高。"})
    if dt_high_pctile_latest is not None and dt_high_pctile_latest >= 85.0:
        alerts.append({"level": "warning", "title": "當沖過熱警戒", "detail": f"高當沖（≥50%）家數佔比達 {latest['dt_high_pct']:.1f}%（歷史第 {dt_high_pctile_latest:.1f} 百分位），盤中假突破洗盤風險升溫。"})
    if mainline["mode"] == "fan":
        alerts.append({"level": "warning", "title": "電風扇快速輪動", "detail": f"前 3 大產業集中度僅 {mainline['top3_share_pct']:.1f}%（HHI {mainline['hhi']:.0f}），資金分散輪動、嚴控追高。"})
    for ev in near_3td_alerts[:3]:
        alerts.append({"level": "info", "title": f"近 3 交易日事件：{ev['title']}", "detail": f"{ev['date']}（剩 {ev['trading_days']} 交易日）— {ev['note']}"})

    # 白話行動建議
    advice_parts = []
    if stage_key == "main_rally" and mainline["mode"] == "mainline":
        advice_parts.append("主升段＋主線集中：積極盯緊 Top 3 主流族群的盤中量價與大單鎖板")
    elif stage_key == "main_rally":
        advice_parts.append("主升段但輪動偏快：鎖定領先/改善象限強勢股，嚴控追高節奏")
    elif stage_key == "startup":
        advice_parts.append("情緒剛啟動：優先觀察改善區首板與波段＋外資 VIP 同步卡位族群")
    elif stage_key == "climax":
        advice_parts.append("高潮分歧：留意炸板與悶殺升溫，勿情緒化追高、適時分批落袋")
    elif stage_key == "ebb":
        advice_parts.append("退潮修正：縮減出手頻率與部位，等待虧錢效應收斂與新主線浮現")
    else:
        advice_parts.append("情緒冰點：管住手多看少做，僅關注逆勢抗跌與法人低接核心族群")

    if latest["div_alert"]:
        advice_parts.append("出現拉積盤背離，勿被加權漲幅迷惑")
    if vip_data["dt_dump_alert"]:
        advice_parts.append("明日 09:00–09:30 避開隔日沖重押股開高急追")
    action_advice = "；".join(advice_parts) + "。"

    # 連板領頭羊（>=2 板優先，否則展示漲幅/成交額前 8 檔漲停股）
    multi_streak = [x for x in latest_streak_leaders if x["streak"] >= 2]
    if multi_streak:
        multi_streak.sort(key=lambda x: (-x["streak"], -x["turnover_yi"]))
        streak_leaders_out = multi_streak[:15]
    else:
        latest_streak_leaders.sort(key=lambda x: (-x["turnover_yi"], -x["pct"]))
        streak_leaders_out = latest_streak_leaders[:8]

    # 準備近 120 日精簡序列（首頁必讀）
    tail_120 = daily_records[-120:]
    recent_series = [
        {
            "d": r["d"],
            "lu": r["lu"], "ld": r["ld"], "broken": r["broken"], "one_word": r["one_word"],
            "lock_rate": r["lock_rate"], "max_streak": r["max_streak"], "promo_1to2_rate": r["promo_1to2_rate"],
            "prev_lu_open_prem": r["prev_lu_open_prem"], "prev_lu_close_ret": r["prev_lu_close_ret"],
            "prev_lu_win_rate": r["prev_lu_win_rate"], "prev_lu_stifle_rate": r["prev_lu_stifle_rate"],
            "prev_lu_open_prem_ma5": r["prev_lu_open_prem_ma5"], "prev_lu_close_ret_ma5": r["prev_lu_close_ret_ma5"],
            "temp": r["temp"], "stage": r["stage"],
            "pct_ma5": r["pct_ma5"], "pct_ma20": r["pct_ma20"], "pct_ma60": r["pct_ma60"],
            "twse_ma20": r["twse_ma20"], "otc_ma20": r["otc_ma20"],
            "adl_all": r["adl_all"], "adl_twse": r["adl_twse"], "adl_otc": r["adl_otc"],
            "nh60": r["nh60"], "nl60": r["nl60"],
            "turnover_yi": r["turnover_yi"], "vol_ratio_20d": r["vol_ratio_20d"],
            "dt_ratio": r["dt_ratio"], "dt_high_pct": r["dt_high_pct"],
            "taiex": r["taiex"], "otc": r["otc"], "div_alert": 1 if r["div_alert"] else 0,
            "inst_f_yi": r["inst_f_yi"], "inst_t_yi": r["inst_t_yi"], "inst_d_yi": r["inst_d_yi"], "inst_tot_yi": r["inst_tot_yi"],
            "margin_lots_chg": r["margin_lots_chg"],
        }
        for r in tail_120
    ]

    # 總經衍生品近 90 日曲線（不補零，保留 null）
    mac_dates_all = sorted((macro_archive.get("days") or {}).keys())
    mac_tail = mac_dates_all[-120:]
    mac_fields_out = [
        "taiex", "otc", "txForeignOiNet", "txTrustOiNet", "top10SpecNearNet",
        "txoForeignCallValYi", "txoForeignPutValYi", "mtxRetailRatio", "tmfRetailRatio",
        "pcOiRatio", "marginBalYi", "marginChgYi", "usdTwd",
    ]
    macro_series = []
    for dt in mac_tail:
        row_m = macro_archive["days"][dt]
        item: dict[str, Any] = {"d": dt}
        for fk in mac_fields_out:
            item[fk] = safe_round(safe_float(row_m.get(fk)), 3 if fk == "usdTwd" else 2)
        macro_series.append(item)

    # 6 年長週期陣列壓縮格式（按需懶載入）
    long_cols = [
        "d", "taiex", "otc", "temp", "stage", "lu", "ld", "broken", "lock_rate",
        "prev_lu_open_prem", "prev_lu_close_ret", "prev_lu_win_rate", "prev_lu_stifle_rate",
        "max_streak", "pct_ma20", "pct_ma5", "twse_ma20", "otc_ma20", "adl_all",
        "nh60", "nl60", "turnover_yi", "vol_ratio_20d", "dt_ratio", "div_alert",
        "inst_tot_yi", "inst_f_yi", "inst_t_yi", "margin_lots_chg",
    ]
    long_rows = [
        [
            r["d"], r["taiex"], r["otc"], r["temp"], r["stage"], r["lu"], r["ld"], r["broken"], r["lock_rate"],
            r["prev_lu_open_prem"], r["prev_lu_close_ret"], r["prev_lu_win_rate"], r["prev_lu_stifle_rate"],
            r["max_streak"], r["pct_ma20"], r["pct_ma5"], r["twse_ma20"], r["otc_ma20"], r["adl_all"],
            r["nh60"], r["nl60"], r["turnover_yi"], r["vol_ratio_20d"], r["dt_ratio"], 1 if r["div_alert"] else 0,
            r["inst_tot_yi"], r["inst_f_yi"], r["inst_t_yi"], r["margin_lots_chg"],
        ]
        for r in daily_records
    ]
    pulse_long = {
        "version": VERSION,
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(TZ_TW).isoformat(timespec="seconds"),
        "days_count": len(long_rows),
        "date_range": [dates[0], dates[-1]],
        "cols": long_cols,
        "rows": long_rows,
    }

    span_years = scorecard.get("span_years") or round(n_days / 245.0, 1)
    generated_at = datetime.now(TZ_TW).isoformat(timespec="seconds")

    # ── 組裝首頁 pulse_summary.json（嚴格 < 400 KB raw）──
    pulse_summary: dict[str, Any] = {
        "version": VERSION,
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "trade_date": latest_dt,
        "span_years": span_years,
        "history_days": n_days,
        "history_range": [dates[0], dates[-1]],
        "playbook": {
            "temperature": latest["temp"],
            "temp_delta_5d": latest["temp_delta_5d"],
            "stage": stage_key,
            "stage_label": stage_info["label"],
            "stage_short": stage_info["short"],
            "stage_desc": stage_info["desc"],
            "action_advice": action_advice,
            "temp_breakdown": latest["temp_breakdown"],
            "top3_focus": top3_focus,
            "alerts": alerts,
            "vol_label": vol_label,
            "lab_regime": scorecard.get("current_regime"),
            "lab_regime_zh": scorecard.get("current_regime_zh"),
            "lab_span_years": scorecard.get("span_years"),
        },
        "latest": {
            "d": latest_dt,
            "taiex": latest["taiex"],
            "taiex_pct": latest["taiex_pct"],
            "taiex_ma20": latest["taiex_ma20"],
            "otc": latest["otc"],
            "otc_pct": latest["otc_pct"],
            "otc_idx_ma20": latest["otc_idx_ma20"],
            "twse_turnover_yi": latest["twse_turnover_yi"],
            "lu": latest["lu"],
            "ld": latest["ld"],
            "broken": latest["broken"],
            "one_word": latest["one_word"],
            "one_word_ratio": latest["one_word_ratio"],
            "lock_rate": latest["lock_rate"],
            "max_streak": latest["max_streak"],
            "promo_1to2_hit": latest["promo_1to2_hit"],
            "promo_1to2_base": latest["promo_1to2_base"],
            "promo_1to2_rate": latest["promo_1to2_rate"],
            "prev_lu_n": latest["prev_lu_n"],
            "prev_lu_open_prem": latest["prev_lu_open_prem"],
            "prev_lu_close_ret": latest["prev_lu_close_ret"],
            "prev_lu_win_rate": latest["prev_lu_win_rate"],
            "prev_lu_stifle_rate": latest["prev_lu_stifle_rate"],
            "pct_ma5": latest["pct_ma5"],
            "pct_ma20": latest["pct_ma20"],
            "pct_ma60": latest["pct_ma60"],
            "twse_ma5": latest["twse_ma5"],
            "twse_ma20": latest["twse_ma20"],
            "twse_ma60": latest["twse_ma60"],
            "otc_ma5": latest["otc_ma5"],
            "otc_ma20": latest["otc_ma20"],
            "otc_ma60": latest["otc_ma60"],
            "adv": latest["adv"],
            "dec": latest["dec"],
            "nh60": latest["nh60"],
            "nl60": latest["nl60"],
            "nh_nl_ratio": latest["nh_nl_ratio"],
            "div_alert": latest["div_alert"],
            "div_reasons": latest["div_reasons"],
            "turnover_yi": latest["turnover_yi"],
            "vol_ratio_20d": latest["vol_ratio_20d"],
            "vol_label": vol_label,
            "dt_ratio": latest["dt_ratio"],
            "dt_pctile": dt_pctile_latest,
            "dt_high_pct": latest["dt_high_pct"],
            "dt_high_pctile": dt_high_pctile_latest,
            "inst_tot_yi": latest["inst_tot_yi"],
            "margin_lots_chg": latest["margin_lots_chg"],
        },
        "streak_leaders": streak_leaders_out,
        "stage_calibration": stage_calibration,
        "recent_series": recent_series,
        "vip": vip_data,
        "mainline": mainline,
        "sectors": sectors_payload,
        "stock_lookup": stock_lookup,
        "macro": {
            "coverage": macro_cov,
            "series": macro_series,
            "us_market": macro_raw.get("us_market") or None,
            "open_gap_stats": open_gap_stats,
            "long_inst_margin_tail": [
                {"d": r["d"], "inst_tot_yi": r["inst_tot_yi"], "inst_f_yi": r["inst_f_yi"], "inst_t_yi": r["inst_t_yi"], "margin_lots_chg": r["margin_lots_chg"]}
                for r in daily_records[-240:]
            ],
        },
        "events_upcoming": upcoming_14d,
        "events_calendar": events_calendar,
        "data_quality": {
            "index_source": index_source,
            "index_status": index_source_status,
            "index_official_days": len(official_index_days),
            "corp_actions_events": ca_total_events,
            "vip_days": vip_data["days_count"],
            "macro_days": macro_cov["total_days"],
            "sectors_count": len(sectors_payload),
            "screener_trade_date": stocks_obj.get("trade_date"),
        },
    }

    # ── 跨站唯讀生態系 API（嚴格 < 50 KB raw）──
    market_pulse_api: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "version": VERSION,
        "generated_at": generated_at,
        "trade_date": latest_dt,
        "temperature": latest["temp"],
        "temp_delta_5d": latest["temp_delta_5d"],
        "stage": stage_key,
        "stage_label": stage_info["label"],
        "action_advice": action_advice,
        "lab_regime": scorecard.get("current_regime"),
        "lab_regime_zh": scorecard.get("current_regime_zh"),
        "sentiment": {
            "lu": latest["lu"],
            "ld": latest["ld"],
            "broken": latest["broken"],
            "lock_rate": latest["lock_rate"],
            "max_streak": latest["max_streak"],
            "promo_1to2_rate": latest["promo_1to2_rate"],
            "prev_lu_open_prem": latest["prev_lu_open_prem"],
            "prev_lu_close_ret": latest["prev_lu_close_ret"],
            "prev_lu_win_rate": latest["prev_lu_win_rate"],
            "prev_lu_stifle_rate": latest["prev_lu_stifle_rate"],
        },
        "breadth": {
            "pct_ma20": latest["pct_ma20"],
            "twse_ma20": latest["twse_ma20"],
            "otc_ma20": latest["otc_ma20"],
            "div_alert": latest["div_alert"],
            "vol_ratio_20d": latest["vol_ratio_20d"],
            "dt_ratio": latest["dt_ratio"],
        },
        "vip": {
            "days_count": vip_data["days_count"],
            "dt_dump_alert": vip_data["dt_dump_alert"],
            "latest": vip_data["latest"],
        },
        "mainline": mainline,
        "top3_focus_sectors": top3_focus,
        "alerts": alerts,
        "upcoming_high_events": [e for e in upcoming_14d if e["severity"] == "high"][:5],
        "index_source": index_source,
    }

    # ── 原子寫入與大小預算防護 ──
    atomic_write_gz_json(macro_archive_path, macro_archive)
    long_bytes = atomic_write_json(out_dir / "pulse_history_long.json", pulse_long)
    api_bytes = atomic_write_json(out_dir / "api" / "market_pulse_api.json", market_pulse_api)

    # 若首頁 JSON 超出預算上限，自動瘦身次要欄位以嚴守 < 400 KB
    summary_bytes = atomic_write_json(out_dir / "pulse_summary.json", pulse_summary)
    if summary_bytes >= MAX_SUMMARY_BYTES:
        print(f"[INFO] pulse_summary.json ({summary_bytes} B) near limit; trimming long_inst_margin_tail & recent_series...")
        pulse_summary["macro"]["long_inst_margin_tail"] = pulse_summary["macro"]["long_inst_margin_tail"][-120:]
        pulse_summary["sectors"] = [
            {**sp, "leaders": sp["leaders"][:6]} for sp in pulse_summary["sectors"]
        ]
        summary_bytes = atomic_write_json(out_dir / "pulse_summary.json", pulse_summary)
    if summary_bytes >= MAX_SUMMARY_BYTES:
        # 再次瘦身：省略 stock_lookup 中文名，只留 [pct, sec_id, is_lu]
        pulse_summary["stock_lookup"] = {k: [v[1], v[2], v[3]] for k, v in pulse_summary["stock_lookup"].items()}
        summary_bytes = atomic_write_json(out_dir / "pulse_summary.json", pulse_summary)

    print(
        f"[OK] Built tw-macro-pulse v{VERSION} for {latest_dt}: "
        f"summary={summary_bytes / 1024:.1f}KB, long={long_bytes / 1024:.1f}KB, api={api_bytes / 1024:.1f}KB"
    )
    if summary_bytes >= MAX_SUMMARY_BYTES:
        raise RuntimeError(f"pulse_summary.json exceeds 400 KB limit: {summary_bytes} bytes")
    if api_bytes >= MAX_API_BYTES:
        raise RuntimeError(f"market_pulse_api.json exceeds 50 KB limit: {api_bytes} bytes")
    return pulse_summary, pulse_long, market_pulse_api


def main() -> None:
    parser = argparse.ArgumentParser(description="Build tw-macro-pulse static data JSON files")
    parser.add_argument("--lab-dir", type=Path, default=None, help="Path to tw-backtest-lab checkout")
    parser.add_argument("--screener-dir", type=Path, default=None, help="Path to tw-stock-screener checkout")
    parser.add_argument("--index-file", type=Path, default=Path("data/index_history.json"), help="Official index history JSON")
    parser.add_argument("--out-dir", type=Path, default=Path("data"), help="Output data directory")
    args = parser.parse_args()

    build_pulse(
        lab_dir=args.lab_dir,
        screener_dir=args.screener_dir,
        index_file=args.index_file,
        out_dir=args.out_dir,
    )


if __name__ == "__main__":
    main()
