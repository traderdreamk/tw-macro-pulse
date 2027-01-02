#!/usr/bin/env python3
"""
tw-macro-pulse v2.0 — 總經期權、大小微台散戶、官方融資維持率與美股歷史回補引擎

資料來源（100% 免費公開端點，零 API Key）：
  1. FinMind 公開 API（--finmind-4y，僅限一次性／低頻歷史回補）：
     - TaiwanFuturesInstitutionalInvestors (TX / MTX / TMF；TMF 起日 2024-07-29)
     - TaiwanFuturesDaily (MTX / TMF 每日一般時段總 OI，分年查詢)
     - TaiwanOptionInstitutionalInvestors (TXO 外資 Call/Put 淨口數與淨金額)
     - TaiwanStockTotalInstitutionalInvestors (上市三大法人官方金額)
     - TaiwanStockTotalMarginPurchaseShortSale (上市融資餘額金額與張數)
  2. Yahoo Finance chart JSON API（--us-history，query1 / query2 雙節點備援）：
     - ^SOX, TSM, NVDA, ^IXIC, ^VIX, ^TNX, TWD=X（2020-09-01 至今）
  3. TWSE / TPEx 官方端點（--maint-ratio & --daily-incremental）：
     - TWSE MI_MARGN (selectType=ALL) + TPEx margin/balance 配對 tw-backtest-lab 收盤價計算精準融資維持率
     - TWSE BFI82U + TAIFEX OpenAPI v1（日常盤後增量 100% 不依賴 FinMind）
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import re
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

VERSION = "2.1"
SCHEMA_VERSION = "2.1"
TZ_TW = timezone(timedelta(hours=8))

DEFAULT_ARCHIVE = Path("data/macro_archive.json.gz")
DEFAULT_US_OUT = Path("data/us_history.json.gz")
FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
TWSE_MARGN_URL = "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN"
TWSE_BFI82U_URL = "https://www.twse.com.tw/rwd/zh/fund/BFI82U"
TPEX_MARGN_URL = "https://www.tpex.org.tw/www/zh-tw/margin/balance"

TAIFEX_OPENAPI_BASE = "https://openapi.taifex.com.tw/v1"
TAIFEX_FUT_INSTI_API = f"{TAIFEX_OPENAPI_BASE}/MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate"
TAIFEX_FUT_DAILY_API = f"{TAIFEX_OPENAPI_BASE}/DailyMarketReportFut"
TAIFEX_OPT_CP_API = f"{TAIFEX_OPENAPI_BASE}/MarketDataOfMajorInstitutionalTradersDetailsOfCallsAndPutsBytheDate"
TAIFEX_LARGE_API = f"{TAIFEX_OPENAPI_BASE}/OpenInterestOfLargeTradersFutures"
TAIFEX_PC_API = f"{TAIFEX_OPENAPI_BASE}/PutCallRatio"
TAIFEX_FX_API = f"{TAIFEX_OPENAPI_BASE}/DailyForeignExchangeRates"

US_SYMBOLS: list[str] = ["^SOX", "TSM", "NVDA", "^IXIC", "^VIX", "^TNX", "TWD=X"]
US_PERIOD1_2020_09 = 1598918400  # 2020-09-01T00:00:00Z
TMF_LAUNCH_DATE = "2024-07-29"
MAINT_REGIME_CHANGE_DATE = "2026-11-24"
MAINT_RATIO_MIN_BOUND = 80.0
MAINT_RATIO_MAX_BOUND = 300.0

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; tw-macro-pulse/2.1; +https://traderdreamk.github.io)",
    "Accept": "application/json, text/plain, */*",
}


# ── 共用工具函式 ─────────────────────────────────────────────────────────────
def to_float(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    s = str(val).strip().replace(",", "").replace("+", "").replace("%", "")
    if not s or s in ("--", "-", "—", "N/A", "null", "NaN", "X"):
        return None
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def parse_date_iso(raw: Any) -> str | None:
    if not raw:
        return None
    s = str(raw).strip()
    if re.fullmatch(r"\d{8}", s):
        yr, mo, dy = int(s[:4]), int(s[4:6]), int(s[6:8])
        if 1990 <= yr <= 2100 and 1 <= mo <= 12 and 1 <= dy <= 31:
            try:
                return datetime(yr, mo, dy).strftime("%Y-%m-%d")
            except ValueError:
                return None
        return None
    if re.fullmatch(r"\d{7}", s):
        yr, mo, dy = int(s[:3]) + 1911, int(s[3:5]), int(s[5:7])
        if 1990 <= yr <= 2100 and 1 <= mo <= 12 and 1 <= dy <= 31:
            try:
                return datetime(yr, mo, dy).strftime("%Y-%m-%d")
            except ValueError:
                return None
        return None
    m = re.match(r"^(\d{2,4})[/\-](\d{1,2})[/\-](\d{1,2})$", s)
    if not m:
        return None
    yr, mo, dy = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if yr < 1911:
        yr += 1911
    if not (1990 <= yr <= 2100 and 1 <= mo <= 12 and 1 <= dy <= 31):
        return None
    try:
        return datetime(yr, mo, dy).strftime("%Y-%m-%d")
    except ValueError:
        return None


def sanitize_json_obj(obj: Any) -> Any:
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: sanitize_json_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize_json_obj(v) for v in obj]
    return obj


def load_gz_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return dict(default)
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fp:
            obj = json.load(fp)
        return obj if isinstance(obj, dict) else dict(default)
    except Exception as exc:
        print(f"[WARN] Cannot read {path}: {exc}")
        return dict(default)


def atomic_write_gz_json(path: Path, obj: Any) -> int:
    """以強制 mtime=0 寫入確定性 .json.gz，避免重跑造成無實質變動的二進位 diff。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    clean = sanitize_json_obj(obj)
    raw = json.dumps(clean, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    with open(tmp, "wb") as raw_fp:
        with gzip.GzipFile(filename="", mode="wb", compresslevel=9, fileobj=raw_fp, mtime=0) as gz_fp:
            gz_fp.write(raw)
    os.replace(tmp, path)
    return path.stat().st_size


def merge_archive_days(
    days_map: dict[str, dict[str, Any]],
    patches: dict[str, dict[str, Any]],
    overwrite: bool = False,
) -> int:
    """將 patches 合併進 days_map；預設 overwrite=False 絕不覆寫已有非空值。"""
    updated = 0
    for dt, vals in patches.items():
        if not dt or not isinstance(vals, dict):
            continue
        dst = days_map.setdefault(dt, {"date": dt})
        row_changed = False
        for k, v in vals.items():
            if v is None:
                continue
            if overwrite or dst.get(k) is None:
                if dst.get(k) != v:
                    dst[k] = v
                    row_changed = True
        if row_changed:
            updated += 1
    return updated


def build_archive_payload(days_map: dict[str, dict[str, Any]], extra_meta: dict[str, Any] | None = None) -> dict[str, Any]:
    sorted_dates = sorted(days_map.keys())
    payload: dict[str, Any] = {
        "version": VERSION,
        "updated_at": datetime.now(TZ_TW).isoformat(timespec="seconds"),
        "tmf_launch_date": TMF_LAUNCH_DATE,
        "days_count": len(sorted_dates),
        "date_range": [sorted_dates[0], sorted_dates[-1]] if sorted_dates else [],
        "days": {dt: days_map[dt] for dt in sorted_dates},
    }
    if extra_meta:
        payload["meta"] = extra_meta
    return payload


def _http_get_json(
    session: requests.Session,
    url: str,
    params: dict[str, Any] | None = None,
    timeout: int = 25,
    retries: int = 2,
) -> Any | None:
    for attempt in range(retries):
        try:
            resp = session.get(url, params=params, headers=HEADERS, timeout=timeout)
            if resp.status_code == 200 and resp.content:
                return resp.json()
            if resp.status_code in (403, 429):
                print(f"[WARN] GET {url} returned HTTP {resp.status_code}")
                if attempt == retries - 1:
                    return None
                time.sleep(2.0 * (attempt + 1))
                continue
        except Exception as exc:
            if attempt == retries - 1:
                print(f"[WARN] GET {url} failed: {type(exc).__name__}: {exc}")
        time.sleep(0.8 * (attempt + 1))
    return None


# ── 純解析函式（供單元測試直接驗證）─────────────────────────────────────────
def parse_finmind_fut_insti(rows: list[dict[str, Any]], futures_id: str) -> dict[str, dict[str, Any]]:
    """解析 FinMind TaiwanFuturesInstitutionalInvestors。"""
    by_date: dict[str, dict[str, int]] = {}
    fid = futures_id.upper()
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        if str(r.get("futures_id") or "").upper() != fid:
            continue
        dt = parse_date_iso(r.get("date"))
        inv = str(r.get("institutional_investors") or "").strip()
        l_oi = to_float(r.get("long_open_interest_balance_volume"))
        s_oi = to_float(r.get("short_open_interest_balance_volume"))
        if not dt or l_oi is None or s_oi is None:
            continue
        net_oi = int(round(l_oi - s_oi))
        b = by_date.setdefault(dt, {})
        if "外資" in inv:
            b["foreign"] = net_oi
        elif "投信" in inv:
            b["trust"] = net_oi
        elif "自營" in inv:
            b["dealer"] = net_oi

    out: dict[str, dict[str, Any]] = {}
    for dt, b in by_date.items():
        if fid == "TX":
            rec: dict[str, Any] = {}
            if "foreign" in b:
                rec["txForeignOiNet"] = b["foreign"]
            if "trust" in b:
                rec["txTrustOiNet"] = b["trust"]
            if "dealer" in b:
                rec["txDealerOiNet"] = b["dealer"]
            if rec:
                out[dt] = rec
        elif fid in ("MTX", "TMF"):
            if len(b) == 3:
                insti_sum = b["foreign"] + b["trust"] + b["dealer"]
                key = "mtxRetailNet" if fid == "MTX" else "tmfRetailNet"
                out[dt] = {key: -insti_sum}
    return out


def parse_finmind_fut_daily_oi(rows: list[dict[str, Any]], futures_id: str) -> dict[str, int]:
    """解析 FinMind TaiwanFuturesDaily 一般盤（position）不含價差單（'/'）之總 OI。"""
    fid = futures_id.upper()
    totals: dict[str, int] = {}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        if str(r.get("futures_id") or "").upper() != fid:
            continue
        if str(r.get("trading_session") or "").strip() != "position":
            continue
        cm = str(r.get("contract_date") or "").strip()
        if not cm or "/" in cm:
            continue
        dt = parse_date_iso(r.get("date"))
        oi = to_float(r.get("open_interest"))
        if dt and oi is not None and oi > 0:
            totals[dt] = totals.get(dt, 0) + int(round(oi))
    return totals


def parse_finmind_opt_insti(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """解析 FinMind TaiwanOptionInstitutionalInvestors (TXO 外資 Call/Put)。"""
    out: dict[str, dict[str, Any]] = {}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        if str(r.get("option_id") or "").upper() != "TXO":
            continue
        inv = str(r.get("institutional_investors") or "").strip()
        if "外資" not in inv:
            continue
        dt = parse_date_iso(r.get("date"))
        cp = str(r.get("call_put") or "").strip()
        if not dt:
            continue
        l_oi = to_float(r.get("long_open_interest_balance_volume")) or 0.0
        s_oi = to_float(r.get("short_open_interest_balance_volume")) or 0.0
        l_amt = to_float(r.get("long_open_interest_balance_amount")) or 0.0
        s_amt = to_float(r.get("short_open_interest_balance_amount")) or 0.0
        net_oi = int(round(l_oi - s_oi))
        net_val_yi = round((l_amt - s_amt) / 1e5, 2)  # 千元 -> 億元
        rec = out.setdefault(dt, {})
        if "買權" in cp or cp.upper() == "CALL":
            rec["txoForeignCallOiNet"] = net_oi
            rec["txoForeignCallValYi"] = net_val_yi
        elif "賣權" in cp or cp.upper() == "PUT":
            rec["txoForeignPutOiNet"] = net_oi
            rec["txoForeignPutValYi"] = net_val_yi
    return out


def parse_finmind_insti_total(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """解析 FinMind TaiwanStockTotalInstitutionalInvestors（單位：元 → 億元）。"""
    by_date: dict[str, dict[str, float]] = {}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        dt = parse_date_iso(r.get("date"))
        nm = str(r.get("name") or "").strip()
        buy = to_float(r.get("buy"))
        sell = to_float(r.get("sell"))
        if not dt or buy is None or sell is None:
            continue
        net_yi = (buy - sell) / 1e8
        b = by_date.setdefault(dt, {"f": 0.0, "t": 0.0, "d": 0.0, "tot": None})
        if nm == "Foreign_Investor":
            b["f"] = round(net_yi, 2)
        elif nm == "Investment_Trust":
            b["t"] = round(net_yi, 2)
        elif nm in ("Dealer_self", "Dealer_Hedging"):
            b["d"] = round(b["d"] + net_yi, 2)
        elif nm == "total":
            b["tot"] = round(net_yi, 2)
    out: dict[str, dict[str, float]] = {}
    for dt, b in by_date.items():
        tot = b["tot"] if b["tot"] is not None else round(b["f"] + b["t"] + b["d"], 2)
        out[dt] = {
            "twseForeignYi": b["f"],
            "twseTrustYi": b["t"],
            "twseDealerYi": b["d"],
            "twseInstTotalYi": tot,
        }
    return out


def parse_finmind_margin_total(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """解析 FinMind TaiwanStockTotalMarginPurchaseShortSale。"""
    out: dict[str, dict[str, Any]] = {}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        dt = parse_date_iso(r.get("date"))
        nm = str(r.get("name") or "").strip()
        today = to_float(r.get("TodayBalance"))
        yes = to_float(r.get("YesBalance"))
        if not dt or today is None:
            continue
        rec = out.setdefault(dt, {})
        if nm == "MarginPurchase":
            rec["marginLots"] = int(round(today))
            if yes is not None:
                rec["marginLotsChg"] = int(round(today - yes))
        elif nm == "MarginPurchaseMoney":
            rec["marginBalYi"] = round(today / 1e8, 2)
            if yes is not None:
                rec["marginChgYi"] = round((today - yes) / 1e8, 2)
        elif nm == "ShortSale":
            rec["shortLots"] = int(round(today))
            if yes is not None:
                rec["shortLotsChg"] = int(round(today - yes))
    return out


def compute_margin_maint_ratio(
    stock_rows: list[list[Any]],
    close_map: dict[str, float],
    margin_amt_k: float,
    code_idx: int = 0,
    bal_lots_idx: int = 6,
    min_coverage_pct: float = 90.0,
    prev_close_map: dict[str, float] | None = None,
    cap_red_codes: set[str] | None = None,
    prev_ratio: float | None = None,
    max_single_day_jump_pp: float = 25.0,
) -> dict[str, Any]:
    """計算官方精準口徑融資維持率：sum(個股融資張數 * 1000 * 收盤價) / (融資金額仟元 * 1000) * 100%。
    v2.1 強化防呆：
      1. 單檔若非減資恢復買賣日卻出現 >±15% 極端價差（異常跳價／錯價），改用前日收盤防呆避免單檔拉爆全市場維持率。
      2. 整體維持率超合理邊界（<80% 或 >300%）或無大盤極端漲跌卻單日跳變 >25pp 時回傳 None 並標記 anomaly。
    """
    if margin_amt_k <= 0 or not stock_rows:
        return {"ratio": None, "mv_yi": None, "coverage_pct": 0.0, "clamped_stocks": 0, "anomaly": None}
    total_lots = 0.0
    matched_lots = 0.0
    mkt_val = 0.0
    clamped_stocks = 0
    cap_red_set = cap_red_codes or set()
    for row in stock_rows:
        if not isinstance(row, list) or len(row) <= max(code_idx, bal_lots_idx):
            continue
        code = str(row[code_idx]).strip()
        lots = to_float(row[bal_lots_idx]) or 0.0
        if not code or lots <= 0:
            continue
        total_lots += lots
        px = close_map.get(code)
        if px is not None and px > 0:
            if prev_close_map and code not in cap_red_set:
                p_px = prev_close_map.get(code)
                if p_px is not None and p_px > 0:
                    chg_ratio = abs(px - p_px) / p_px
                    if chg_ratio > 0.15:
                        px = p_px
                        clamped_stocks += 1
            matched_lots += lots
            mkt_val += lots * 1000.0 * px
    if total_lots <= 0:
        return {"ratio": None, "mv_yi": None, "coverage_pct": 0.0, "clamped_stocks": clamped_stocks, "anomaly": None}
    cov_pct = matched_lots / total_lots * 100.0
    if cov_pct < min_coverage_pct:
        return {"ratio": None, "mv_yi": round(mkt_val / 1e8, 2), "coverage_pct": round(cov_pct, 2), "clamped_stocks": clamped_stocks, "anomaly": "low_coverage"}
    ratio = mkt_val / (margin_amt_k * 1000.0) * 100.0
    if ratio < MAINT_RATIO_MIN_BOUND or ratio > MAINT_RATIO_MAX_BOUND:
        return {"ratio": None, "mv_yi": round(mkt_val / 1e8, 2), "coverage_pct": round(cov_pct, 2), "clamped_stocks": clamped_stocks, "anomaly": "out_of_bounds"}
    if prev_ratio is not None and abs(ratio - prev_ratio) > max_single_day_jump_pp:
        return {"ratio": None, "mv_yi": round(mkt_val / 1e8, 2), "coverage_pct": round(cov_pct, 2), "clamped_stocks": clamped_stocks, "anomaly": "single_day_spike"}
    return {"ratio": round(ratio, 2), "mv_yi": round(mkt_val / 1e8, 2), "coverage_pct": round(cov_pct, 2), "clamped_stocks": clamped_stocks, "anomaly": None}


def detect_maint_ratio_anomalies(
    days_map: dict[str, dict[str, Any]],
    index_pct_map: dict[str, float] | None = None,
    max_jump_pp: float = 22.0,
) -> list[dict[str, Any]]:
    """掃描維持率時間序列，偵測越界（<80% 或 >300%）或無大盤極端波動下的單日異常尖刺（>22pp）。"""
    anomalies: list[dict[str, Any]] = []
    idx_map = index_pct_map or {}
    for field in ("twseMaintRatio", "otcMaintRatio"):
        prev_dt: str | None = None
        prev_val: float | None = None
        for dt in sorted(days_map.keys()):
            val = to_float(days_map[dt].get(field))
            if val is None:
                continue
            if val < MAINT_RATIO_MIN_BOUND or val > MAINT_RATIO_MAX_BOUND:
                anomalies.append({"date": dt, "field": field, "value": val, "reason": "out_of_bounds"})
                continue
            if prev_val is not None:
                diff = val - prev_val
                idx_p = abs(idx_map.get(dt, 0.0))
                if abs(diff) > max_jump_pp and idx_p < 5.0:
                    anomalies.append({"date": dt, "field": field, "prev_date": prev_dt, "prev": prev_val, "value": val, "diff": round(diff, 2), "reason": "single_day_spike"})
            prev_dt, prev_val = dt, val
    return anomalies


def parse_yahoo_chart_payload(payload: Any) -> list[list[Any]]:
    """將 Yahoo Finance v8/finance/chart JSON 轉為 [[date, o, c, pct], ...]。"""
    if not isinstance(payload, dict):
        return []
    res = (payload.get("chart") or {}).get("result") or []
    if not res or not isinstance(res[0], dict):
        return []
    r0 = res[0]
    ts_list = r0.get("timestamp") or []
    q0 = ((r0.get("indicators") or {}).get("quote") or [{}])[0]
    opens = q0.get("open") or []
    closes = q0.get("close") or []
    by_date: dict[str, tuple[float | None, float]] = {}
    for t, o, c in zip(ts_list, opens, closes):
        cf = to_float(c)
        if t is None or cf is None or cf <= 0:
            continue
        of = to_float(o)
        d_str = datetime.fromtimestamp(float(t), tz=timezone.utc).strftime("%Y-%m-%d")
        by_date[d_str] = (round(of, 4) if (of is not None and of > 0) else None, round(cf, 4))

    rows: list[list[Any]] = []
    prev_c: float | None = None
    for dt in sorted(by_date.keys()):
        o_val, c_val = by_date[dt]
        pct = round((c_val - prev_c) / prev_c * 100.0, 3) if (prev_c and prev_c > 0) else None
        rows.append([dt, o_val, c_val, pct])
        prev_c = c_val
    return rows


def merge_us_history(
    existing: dict[str, Any],
    incoming_map: dict[str, list[list[Any]]],
) -> dict[str, Any]:
    """增量合併美股日線，保留既有歷史並重算 pct。"""
    data_map: dict[str, dict[str, tuple[float | None, float]]] = {}
    old_data = existing.get("data") or {}
    for sym, rows in old_data.items():
        if not isinstance(rows, list):
            continue
        m = data_map.setdefault(sym, {})
        for r in rows:
            if isinstance(r, list) and len(r) >= 3 and r[0] and to_float(r[2]):
                m[str(r[0])] = (to_float(r[1]), float(r[2]))

    for sym, rows in incoming_map.items():
        if not isinstance(rows, list):
            continue
        m = data_map.setdefault(sym, {})
        for r in rows:
            if isinstance(r, list) and len(r) >= 3 and r[0] and to_float(r[2]):
                m[str(r[0])] = (to_float(r[1]), float(r[2]))

    final_data: dict[str, list[list[Any]]] = {}
    for sym in sorted(data_map.keys()):
        m = data_map[sym]
        out_rows: list[list[Any]] = []
        prev_c: float | None = None
        for dt in sorted(m.keys()):
            o_val, c_val = m[dt]
            pct = round((c_val - prev_c) / prev_c * 100.0, 3) if (prev_c and prev_c > 0) else None
            out_rows.append([dt, round(o_val, 4) if o_val is not None else None, round(c_val, 4), pct])
            prev_c = c_val
        final_data[sym] = out_rows

    return {
        "version": VERSION,
        "updated_at": datetime.now(TZ_TW).isoformat(timespec="seconds"),
        "cols": ["d", "o", "c", "pct"],
        "symbols": sorted(final_data.keys()),
        "data": final_data,
    }


def _load_lab_closes_for_dates(lab_dir: Path, target_dates: set[str]) -> dict[str, dict[str, float]]:
    """從唯讀 tw-backtest-lab data/history/YYYY-MM.json.gz 載入指定日期收盤價。"""
    needed_ym = sorted({d[:7] for d in target_dates})
    out: dict[str, dict[str, float]] = {}
    hdir = lab_dir / "data" / "history"
    if not hdir.exists():
        return out
    for ym in needed_ym:
        p = hdir / f"{ym}.json.gz"
        if not p.exists():
            continue
        try:
            with gzip.open(p, "rt", encoding="utf-8") as fp:
                obj = json.load(fp)
            cols = obj.get("cols") or []
            i_code = cols.index("code") if "code" in cols else 0
            i_c = cols.index("c") if "c" in cols else 6
            for dt, rows in (obj.get("days") or {}).items():
                if dt not in target_dates:
                    continue
                cmap: dict[str, float] = {}
                for r in rows or []:
                    if len(r) > i_c:
                        code = str(r[i_code]).strip()
                        c = to_float(r[i_c])
                        if code and c is not None and c > 0:
                            cmap[code] = c
                if cmap:
                    out[dt] = cmap
        except Exception as exc:
            print(f"[WARN] Failed reading {p}: {exc}")
    return out


def _list_lab_trading_dates(lab_dir: Path, start_date: str = "2023-01-01") -> list[str]:
    hdir = lab_dir / "data" / "history"
    if not hdir.exists():
        return []
    dts: list[str] = []
    for p in sorted(hdir.glob("20*.json.gz")):
        ym = p.name.replace(".json.gz", "")
        if ym < start_date[:7]:
            continue
        try:
            with gzip.open(p, "rt", encoding="utf-8") as fp:
                obj = json.load(fp)
            for dt in (obj.get("days") or {}).keys():
                if dt >= start_date:
                    dts.append(str(dt))
        except Exception:
            pass
    return sorted(set(dts))


# ── 回補任務實作 ─────────────────────────────────────────────────────────────
def run_finmind_4y_backfill(
    session: requests.Session,
    days_map: dict[str, dict[str, Any]],
    start_date: str = "2023-01-01",
    sleep_sec: float = 0.5,
) -> dict[str, int]:
    end_date = datetime.now(TZ_TW).strftime("%Y-%m-%d")
    end_yr = int(end_date[:4])
    stats: dict[str, int] = {}

    def _fm(dataset: str, extra: dict[str, str]) -> list[dict[str, Any]]:
        obj = _http_get_json(session, FINMIND_URL, params={"dataset": dataset, **extra}, timeout=35)
        time.sleep(sleep_sec)
        if isinstance(obj, dict) and obj.get("status") == 200 and isinstance(obj.get("data"), list):
            return obj["data"]
        print(f"[WARN] FinMind {dataset} {extra} returned empty/error: {obj.get('msg') if isinstance(obj, dict) else obj}")
        return []

    # 1. TX / MTX / TMF institutional OI
    for fid in ("TX", "MTX", "TMF"):
        s_dt = max(start_date, TMF_LAUNCH_DATE) if fid == "TMF" else start_date
        rows = _fm("TaiwanFuturesInstitutionalInvestors", {"data_id": fid, "start_date": s_dt, "end_date": end_date})
        parsed = parse_finmind_fut_insti(rows, fid)
        stats[f"fm_insti_{fid}"] = merge_archive_days(days_map, parsed, overwrite=False)
        print(f"[INFO] FinMind FutInsti {fid}: {len(parsed)} dates parsed, {stats[f'fm_insti_{fid}']} patched")

    # 2. MTX / TMF daily total OI (year by year to keep response snappy)
    for fid, yr_from in (("MTX", int(start_date[:4])), ("TMF", 2024)):
        tot_oi_all: dict[str, int] = {}
        for yr in range(yr_from, end_yr + 1):
            y_start = max(start_date, TMF_LAUNCH_DATE) if (fid == "TMF" and yr == 2024) else f"{yr:04d}-01-01"
            y_end = min(end_date, f"{yr:04d}-12-31")
            if y_start > y_end:
                continue
            rows = _fm("TaiwanFuturesDaily", {"data_id": fid, "start_date": y_start, "end_date": y_end})
            oi_yr = parse_finmind_fut_daily_oi(rows, fid)
            tot_oi_all.update(oi_yr)
            print(f"[INFO] FinMind FutDaily {fid} {yr}: {len(oi_yr)} dates")

        oi_key = "mtxTotalOI" if fid == "MTX" else "tmfTotalOI"
        net_key = "mtxRetailNet" if fid == "MTX" else "tmfRetailNet"
        ratio_key = "mtxRetailRatio" if fid == "MTX" else "tmfRetailRatio"
        patches: dict[str, dict[str, Any]] = {}
        for dt, tot_oi in tot_oi_all.items():
            if tot_oi <= 0:
                continue
            patch: dict[str, Any] = {oi_key: tot_oi}
            rnet = (days_map.get(dt) or {}).get(net_key)
            if rnet is not None:
                patch[ratio_key] = round(float(rnet) / float(tot_oi) * 100.0, 2)
            patches[dt] = patch
        stats[f"fm_oi_{fid}"] = merge_archive_days(days_map, patches, overwrite=False)

    # 3. TXO institutional Call/Put
    rows_txo = _fm("TaiwanOptionInstitutionalInvestors", {"data_id": "TXO", "start_date": start_date, "end_date": end_date})
    parsed_txo = parse_finmind_opt_insti(rows_txo)
    stats["fm_txo"] = merge_archive_days(days_map, parsed_txo, overwrite=False)
    print(f"[INFO] FinMind OptInsti TXO: {len(parsed_txo)} dates parsed, {stats['fm_txo']} patched")

    # 4. TWSE official institutional totals
    rows_inst = _fm("TaiwanStockTotalInstitutionalInvestors", {"start_date": start_date, "end_date": end_date})
    parsed_inst = parse_finmind_insti_total(rows_inst)
    stats["fm_inst_total"] = merge_archive_days(days_map, parsed_inst, overwrite=False)
    print(f"[INFO] FinMind InstiTotal: {len(parsed_inst)} dates parsed, {stats['fm_inst_total']} patched")

    # 5. TWSE official margin totals
    rows_mg = _fm("TaiwanStockTotalMarginPurchaseShortSale", {"start_date": start_date, "end_date": end_date})
    parsed_mg = parse_finmind_margin_total(rows_mg)
    stats["fm_margin_total"] = merge_archive_days(days_map, parsed_mg, overwrite=False)
    print(f"[INFO] FinMind MarginTotal: {len(parsed_mg)} dates parsed, {stats['fm_margin_total']} patched")

    return stats


def run_us_history_fetch(
    session: requests.Session,
    us_out: Path,
    full_history: bool = True,
    sleep_sec: float = 0.25,
) -> dict[str, Any]:
    existing = load_gz_json(us_out, {"version": VERSION, "cols": ["d", "o", "c", "pct"], "data": {}})
    incoming: dict[str, list[list[Any]]] = {}
    period2 = int(time.time()) + 86400
    for sym in US_SYMBOLS:
        q = urllib.parse.quote(sym, safe="")
        query = f"period1={US_PERIOD1_2020_09}&period2={period2}&interval=1d" if full_history else "range=1mo&interval=1d"
        rows: list[list[Any]] = []
        for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
            url = f"https://{host}/v8/finance/chart/{q}?{query}"
            obj = _http_get_json(session, url, timeout=20, retries=2)
            rows = parse_yahoo_chart_payload(obj)
            if rows:
                break
        if rows:
            incoming[sym] = rows
            print(f"[INFO] Yahoo {sym}: {len(rows)} bars ({rows[0][0]}..{rows[-1][0]})")
        else:
            print(f"[WARN] Yahoo {sym}: empty/failed on both query1 and query2")
        time.sleep(sleep_sec)

    merged = merge_us_history(existing, incoming)
    sz = atomic_write_gz_json(us_out, merged)
    print(f"[OK] Saved {us_out}: {len(merged['symbols'])} symbols, {sz / 1024:.1f}KB gz")
    return merged


def _load_cap_reduction_codes_by_date(lab_dir: Path) -> dict[str, set[str]]:
    ca_path = lab_dir / "data" / "corp_actions.json"
    out: dict[str, set[str]] = {}
    if not ca_path.exists():
        return out
    try:
        obj = json.loads(ca_path.read_text(encoding="utf-8"))
        for ev in obj.get("events") or []:
            if isinstance(ev, dict) and ev.get("type") == "capital_reduction" and ev.get("date") and ev.get("code"):
                out.setdefault(str(ev["date"]), set()).add(str(ev["code"]).strip())
    except Exception as exc:
        print(f"[WARN] Cannot read {ca_path}: {exc}")
    return out


def run_maint_ratio_backfill(
    session: requests.Session,
    days_map: dict[str, dict[str, Any]],
    lab_dir: Path,
    start_date: str = "2023-01-01",
    max_days: int = 180,
    max_minutes: float = 5.0,
    sleep_sec: float = 0.45,
    overwrite: bool = False,
) -> dict[str, int]:
    """從最新交易日往回補官方 TWSE/TPEx 融資維持率（僅存精簡日指標，絕不存個股明細）。"""
    all_dates = _list_lab_trading_dates(lab_dir, start_date=start_date)
    if overwrite:
        missing = list(reversed(all_dates))
    else:
        missing = [
            d for d in reversed(all_dates)
            if (days_map.get(d) or {}).get("twseMaintRatio") is None or (days_map.get(d) or {}).get("otcMaintRatio") is None
        ]
    targets = missing[:max_days] if max_days > 0 else missing
    print(f"[INFO] Maint ratio backfill: {len(missing)} candidate dates since {start_date}, processing up to {len(targets)} (overwrite={overwrite})")
    if not targets:
        return {"fetched": 0, "skipped": 0, "remaining": 0}

    date_idx_map = {d: i for i, d in enumerate(all_dates)}
    need_close_dates = set(targets)
    for dt in targets:
        di = date_idx_map.get(dt, 0)
        if di > 0:
            need_close_dates.add(all_dates[di - 1])
    close_lookup = _load_lab_closes_for_dates(lab_dir, need_close_dates)
    cap_red_by_dt = _load_cap_reduction_codes_by_date(lab_dir)
    deadline = time.monotonic() + max(0.5, max_minutes) * 60.0
    fetched = 0
    consecutive_err = 0

    for dt in targets:
        if time.monotonic() >= deadline:
            print(f"[INFO] Maint ratio time budget ({max_minutes:.1f}m) hit at {dt}; saving progress.")
            break
        if consecutive_err >= 8:
            print(f"[WARN] Maint ratio circuit breaker tripped at {dt} after 8 consecutive failures.")
            break
        cmap = close_lookup.get(dt) or {}
        if len(cmap) < 500:
            continue
        di = date_idx_map.get(dt, 0)
        prev_dt = all_dates[di - 1] if di > 0 else None
        prev_cmap = close_lookup.get(prev_dt) if prev_dt else None
        cap_red_codes = cap_red_by_dt.get(dt) or set()

        ymd = dt.replace("-", "")
        tpex_d = dt.replace("-", "/")
        patch: dict[str, Any] = {}
        twse_mv = twse_amt_k = 0.0
        otc_mv = otc_amt_k = 0.0
        any_ok = False

        # 1. TWSE MI_MARGN (ALL)
        if overwrite or (days_map.get(dt) or {}).get("twseMaintRatio") is None:
            tw = _http_get_json(session, TWSE_MARGN_URL, {"response": "json", "date": ymd, "selectType": "ALL"}, timeout=20, retries=2)
            if isinstance(tw, dict) and tw.get("stat") == "OK":
                tables = tw.get("tables") or []
                if len(tables) >= 2:
                    sum_rows = tables[0].get("data") or []
                    stk_rows = tables[1].get("data") or []
                    if len(sum_rows) >= 3 and len(sum_rows[2]) >= 6:
                        amt_k = to_float(sum_rows[2][5]) or 0.0
                        prev_amt_k = to_float(sum_rows[2][4]) or 0.0
                        res = compute_margin_maint_ratio(
                            stk_rows, cmap, amt_k, code_idx=0, bal_lots_idx=6,
                            prev_close_map=prev_cmap, cap_red_codes=cap_red_codes,
                        )
                        if res["ratio"] is not None:
                            patch["twseMaintRatio"] = res["ratio"]
                            patch["marginBalYi"] = round(amt_k / 1e5, 2)
                            if prev_amt_k > 0:
                                patch["marginChgYi"] = round((amt_k - prev_amt_k) / 1e5, 2)
                            twse_mv = (res["mv_yi"] or 0.0) * 1e8
                            twse_amt_k = amt_k
                            any_ok = True
                        elif res.get("anomaly"):
                            print(f"[WARN] TWSE maint ratio skipped on {dt}: anomaly={res['anomaly']} cov={res['coverage_pct']}%")
            time.sleep(sleep_sec)

        # 2. TPEx margin/balance
        if overwrite or (days_map.get(dt) or {}).get("otcMaintRatio") is None:
            tp = _http_get_json(session, TPEX_MARGN_URL, {"date": tpex_d, "id": "", "response": "json"}, timeout=20, retries=2)
            if isinstance(tp, dict) and str(tp.get("stat") or "").lower() == "ok":
                tables = tp.get("tables") or []
                if tables and isinstance(tables[0], dict):
                    t0 = tables[0]
                    sum_rows = t0.get("summary") or []
                    stk_rows = t0.get("data") or []
                    if len(sum_rows) >= 2 and len(sum_rows[1]) >= 7:
                        amt_k = to_float(sum_rows[1][6]) or 0.0
                        prev_amt_k = to_float(sum_rows[1][2]) or 0.0
                        res = compute_margin_maint_ratio(
                            stk_rows, cmap, amt_k, code_idx=0, bal_lots_idx=6,
                            prev_close_map=prev_cmap, cap_red_codes=cap_red_codes,
                        )
                        if res["ratio"] is not None:
                            patch["otcMaintRatio"] = res["ratio"]
                            patch["otcMarginBalYi"] = round(amt_k / 1e5, 2)
                            if prev_amt_k > 0:
                                patch["otcMarginChgYi"] = round((amt_k - prev_amt_k) / 1e5, 2)
                            otc_mv = (res["mv_yi"] or 0.0) * 1e8
                            otc_amt_k = amt_k
                            any_ok = True
                        elif res.get("anomaly"):
                            print(f"[WARN] TPEx maint ratio skipped on {dt}: anomaly={res['anomaly']} cov={res['coverage_pct']}%")
            time.sleep(sleep_sec)

        if twse_amt_k > 0 and otc_amt_k > 0:
            patch["allMaintRatio"] = round((twse_mv + otc_mv) / ((twse_amt_k + otc_amt_k) * 1000.0) * 100.0, 2)

        if patch:
            merge_archive_days(days_map, {dt: patch}, overwrite=overwrite)
            fetched += 1
            consecutive_err = 0
            if fetched % 25 == 0 or fetched == 1:
                print(f"[INFO] Maint {dt}: twse={patch.get('twseMaintRatio')} otc={patch.get('otcMaintRatio')} all={patch.get('allMaintRatio')} ({fetched}/{len(targets)})")
        elif any_ok:
            consecutive_err = 0
        else:
            consecutive_err += 1

    remaining = max(0, len(missing) - fetched)
    print(f"[OK] Maint ratio finished: fetched={fetched}, remaining≈{remaining}")
    return {"fetched": fetched, "remaining": remaining}


def _fetch_twse_bfi82u_recent(
    session: requests.Session,
    days_map: dict[str, dict[str, Any]],
    dates: list[str],
    sleep_sec: float,
    overwrite: bool = False,
) -> int:
    patched = 0
    for dt in dates:
        if not overwrite and (days_map.get(dt) or {}).get("twseInstTotalYi") is not None:
            continue
        ymd = dt.replace("-", "")
        obj = _http_get_json(session, TWSE_BFI82U_URL, {"response": "json", "dayDate": ymd, "type": "day"}, timeout=15, retries=2)
        if isinstance(obj, dict) and obj.get("stat") == "OK":
            f_y = t_y = d_y = tot_y = None
            for row in obj.get("data") or []:
                if not isinstance(row, list) or len(row) < 4:
                    continue
                nm = str(row[0]).strip()
                net = (to_float(row[3]) or 0.0) / 1e8
                if "外資及陸資(不含外資自營商)" in nm:
                    f_y = round(net, 2)
                elif nm == "投信":
                    t_y = round(net, 2)
                elif "自營商" in nm:
                    d_y = round((d_y or 0.0) + net, 2)
                elif nm == "合計":
                    tot_y = round(net, 2)
            if tot_y is not None:
                patch = {"twseInstTotalYi": tot_y}
                if f_y is not None:
                    patch["twseForeignYi"] = f_y
                if t_y is not None:
                    patch["twseTrustYi"] = t_y
                if d_y is not None:
                    patch["twseDealerYi"] = d_y
                patched += merge_archive_days(days_map, {dt: patch}, overwrite=overwrite)
        time.sleep(sleep_sec)
    return patched


def _fetch_taifex_openapi_latest(
    session: requests.Session,
    days_map: dict[str, dict[str, Any]],
    sleep_sec: float,
    overwrite: bool = False,
) -> int:
    """每日盤後直接透過 TAIFEX OpenAPI v1（無 Cloudflare）補齊最新期權、十大特法與 P/C Ratio。"""
    patches: dict[str, dict[str, Any]] = {}

    # 1. Institutional futures OI (TX / MTX / TMF)
    fi = _http_get_json(session, TAIFEX_FUT_INSTI_API, timeout=15, retries=2)
    if isinstance(fi, list):
        tmp: dict[str, dict[str, dict[str, int]]] = {}
        for r in fi:
            if not isinstance(r, dict):
                continue
            dt = parse_date_iso(r.get("Date"))
            cc = str(r.get("ContractCode") or "").strip()
            inv = str(r.get("Item") or "").strip()
            net = to_float(r.get("OpenInterest(Net)"))
            if not dt or net is None:
                continue
            if cc == "臺股期貨":
                fk = "TX"
            elif cc == "小型臺指期貨":
                fk = "MTX"
            elif cc == "微型臺指期貨":
                fk = "TMF"
            else:
                continue
            b = tmp.setdefault(dt, {}).setdefault(fk, {})
            if "外資" in inv:
                b["foreign"] = int(round(net))
            elif "投信" in inv:
                b["trust"] = int(round(net))
            elif "自營" in inv:
                b["dealer"] = int(round(net))
        for dt, m in tmp.items():
            rec = patches.setdefault(dt, {})
            if "TX" in m:
                if "foreign" in m["TX"]:
                    rec["txForeignOiNet"] = m["TX"]["foreign"]
                if "trust" in m["TX"]:
                    rec["txTrustOiNet"] = m["TX"]["trust"]
                if "dealer" in m["TX"]:
                    rec["txDealerOiNet"] = m["TX"]["dealer"]
            for fk, nkey in (("MTX", "mtxRetailNet"), ("TMF", "tmfRetailNet")):
                if fk in m and len(m[fk]) == 3:
                    rec[nkey] = -(m[fk]["foreign"] + m[fk]["trust"] + m[fk]["dealer"])
    time.sleep(sleep_sec)

    # 2. Futures daily total OI for MTX / TMF
    df = _http_get_json(session, TAIFEX_FUT_DAILY_API, timeout=20, retries=2)
    if isinstance(df, list):
        ois: dict[str, dict[str, int]] = {}
        for r in df:
            if not isinstance(r, dict):
                continue
            c = str(r.get("Contract") or "").strip().upper()
            if c not in ("MTX", "TMF"):
                continue
            cm = str(r.get("ContractMonth(Week)") or "").strip()
            if not cm or "/" in cm:
                continue
            sess = str(r.get("TradingSession") or "").strip()
            if sess and sess != "一般":
                continue
            dt = parse_date_iso(r.get("Date"))
            oi = to_float(r.get("OpenInterest"))
            if dt and oi is not None and oi > 0:
                b = ois.setdefault(dt, {"MTX": 0, "TMF": 0})
                b[c] += int(round(oi))
        for dt, b in ois.items():
            rec = patches.setdefault(dt, {})
            for fk, okey, nkey, rkey in (
                ("MTX", "mtxTotalOI", "mtxRetailNet", "mtxRetailRatio"),
                ("TMF", "tmfTotalOI", "tmfRetailNet", "tmfRetailRatio"),
            ):
                if b[fk] > 0:
                    rec[okey] = b[fk]
                    rnet = rec.get(nkey)
                    if rnet is None:
                        rnet = (days_map.get(dt) or {}).get(nkey)
                    if rnet is not None:
                        rec[rkey] = round(float(rnet) / float(b[fk]) * 100.0, 2)
    time.sleep(sleep_sec)

    # 3. TXO institutional Call/Put
    ocp = _http_get_json(session, TAIFEX_OPT_CP_API, timeout=15, retries=2)
    if isinstance(ocp, list):
        for r in ocp:
            if not isinstance(r, dict):
                continue
            if str(r.get("ContractCode") or "").strip() != "臺指選擇權":
                continue
            if "外資" not in str(r.get("Item") or ""):
                continue
            dt = parse_date_iso(r.get("Date"))
            cp = str(r.get("CallPut") or "").upper()
            net_oi = to_float(r.get("OpenInterest(Net)"))
            net_val = to_float(r.get("ContractValueofOpenInterest(Net)(Thousands)"))
            if not dt or net_oi is None:
                continue
            rec = patches.setdefault(dt, {})
            if cp == "CALL":
                rec["txoForeignCallOiNet"] = int(round(net_oi))
                if net_val is not None:
                    rec["txoForeignCallValYi"] = round(net_val / 1e5, 2)
            elif cp == "PUT":
                rec["txoForeignPutOiNet"] = int(round(net_oi))
                if net_val is not None:
                    rec["txoForeignPutValYi"] = round(net_val / 1e5, 2)
    time.sleep(sleep_sec)

    # 4. Large trader (Top 10 spec near TX)
    lt = _http_get_json(session, TAIFEX_LARGE_API, timeout=20, retries=2)
    if isinstance(lt, list):
        near_by_dt: dict[str, list[tuple[str, int]]] = {}
        for r in lt:
            if not isinstance(r, dict):
                continue
            if str(r.get("Contract") or "").upper() != "TX":
                continue
            if str(r.get("TypeOfTraders") or "").strip() != "1":
                continue
            cm = str(r.get("SettlementMonth") or "").strip()
            if not re.fullmatch(r"20\d{4}", cm):
                continue
            dt = parse_date_iso(r.get("Date"))
            tb = to_float(r.get("Top10Buy"))
            ts = to_float(r.get("Top10Sell"))
            if dt and tb is not None and ts is not None:
                near_by_dt.setdefault(dt, []).append((cm, int(round(tb - ts))))
        for dt, arr in near_by_dt.items():
            arr.sort(key=lambda x: x[0])
            patches.setdefault(dt, {})["top10SpecNearNet"] = arr[0][1]
    time.sleep(sleep_sec)

    # 5. Put/Call Ratio
    pc = _http_get_json(session, TAIFEX_PC_API, timeout=15, retries=2)
    if isinstance(pc, list):
        for r in pc:
            if not isinstance(r, dict):
                continue
            dt = parse_date_iso(r.get("Date"))
            oi_r = to_float(r.get("PutCallOIRatio%"))
            if dt and oi_r is not None:
                patches.setdefault(dt, {})["pcOiRatio"] = round(oi_r, 2)
    time.sleep(sleep_sec)

    # 6. USD/TWD FX
    fx = _http_get_json(session, TAIFEX_FX_API, timeout=15, retries=2)
    if isinstance(fx, list):
        for r in fx:
            if not isinstance(r, dict):
                continue
            dt = parse_date_iso(r.get("Date"))
            usd = to_float(r.get("USD/NTD"))
            if dt and usd is not None and usd > 0:
                patches.setdefault(dt, {})["usdTwd"] = round(usd, 3)

    return merge_archive_days(days_map, patches, overwrite=overwrite)


def main() -> None:
    parser = argparse.ArgumentParser(description="tw-macro-pulse v2.1 macro, margin ratio & US history backfill")
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE, help="macro_archive.json.gz path")
    parser.add_argument("--us-out", type=Path, default=DEFAULT_US_OUT, help="us_history.json.gz path")
    parser.add_argument("--lab-dir", type=Path, default=None, help="Read-only tw-backtest-lab directory")
    parser.add_argument("--start-date", type=str, default="2023-01-01", help="Backfill start date YYYY-MM-DD")
    parser.add_argument("--finmind-4y", action="store_true", help="Backfill 4y TAIFEX/TWSE via FinMind free API")
    parser.add_argument("--us-history", action="store_true", help="Fetch 6+ yr US daily history via Yahoo Finance")
    parser.add_argument("--maint-ratio", action="store_true", help="Backfill TWSE/TPEx margin maintenance ratio")
    parser.add_argument("--daily-incremental", action="store_true", help="Daily official-API incremental sync (no FinMind)")
    parser.add_argument("--max-days", type=int, default=180, help="Max trading days for --maint-ratio")
    parser.add_argument("--max-minutes", type=float, default=5.0, help="Graceful time budget in minutes")
    parser.add_argument("--sleep", type=float, default=0.45, help="Delay between requests in seconds")
    args = parser.parse_args()

    session = requests.Session()
    archive = load_gz_json(args.archive, {"version": VERSION, "days": {}})
    days_map: dict[str, dict[str, Any]] = {
        str(k): dict(v) for k, v in (archive.get("days") or {}).items() if isinstance(v, dict)
    }
    archive_changed = False

    if args.finmind_4y:
        run_finmind_4y_backfill(session, days_map, start_date=args.start_date, sleep_sec=max(0.35, args.sleep))
        archive_changed = True

    if args.us_history:
        run_us_history_fetch(session, args.us_out, full_history=True, sleep_sec=0.25)

    if args.maint_ratio:
        if args.lab_dir is None:
            raise SystemExit("--maint-ratio requires --lab-dir")
        res = run_maint_ratio_backfill(
            session, days_map, args.lab_dir,
            start_date=args.start_date, max_days=args.max_days,
            max_minutes=args.max_minutes, sleep_sec=args.sleep,
        )
        if res["fetched"] > 0:
            archive_changed = True

    if args.daily_incremental:
        recent_dates: list[str] = []
        if args.lab_dir is not None:
            recent_dates = _list_lab_trading_dates(args.lab_dir, start_date="2026-01-01")[-3:]
            res_m = run_maint_ratio_backfill(
                session, days_map, args.lab_dir,
                start_date=recent_dates[0] if recent_dates else "2026-12-01",
                max_days=3, max_minutes=min(args.max_minutes, 3.0), sleep_sec=args.sleep,
                overwrite=True,
            )
            if res_m["fetched"] > 0:
                archive_changed = True
        if recent_dates:
            n_bfi = _fetch_twse_bfi82u_recent(session, days_map, recent_dates, sleep_sec=args.sleep, overwrite=True)
            if n_bfi > 0:
                archive_changed = True
        n_tf = _fetch_taifex_openapi_latest(session, days_map, sleep_sec=0.3, overwrite=True)
        if n_tf > 0:
            archive_changed = True
        run_us_history_fetch(session, args.us_out, full_history=not args.us_out.exists(), sleep_sec=0.25)

    if archive_changed:
        payload = build_archive_payload(days_map)
        sz = atomic_write_gz_json(args.archive, payload)
        print(f"[OK] Saved {args.archive}: {payload['days_count']} days {payload['date_range']}, {sz / 1024:.1f}KB gz")
    else:
        print("[INFO] No archive changes written.")


if __name__ == "__main__":
    main()
