#!/usr/bin/env python3
"""
tw-macro-pulse v2.0 — 官方免費大盤指數歷史回補腳本（2019–至今）

資料來源（100% 免費官方公開端點，零 API Key）：
  1. TWSE FMTQIK        : 加權指數收盤、漲跌點數、集中市場成交金額（億元）
  2. TWSE MI_5MINS_HIST : 加權指數日線 OHLC（開/高/低/收）
  3. TPEx indexInfo/inx : 櫃買指數（OTC）月查詢日線 OHLC 與漲跌點數

特性：
  - 增量快取（--incremental）：非春節月須 >=18 筆、1–2 月須 >=11 筆完整 TAIEX OHLC + OTC 收盤才略過，
    永遠重抓當月與前一個月。
  - 時間預算（--max-minutes）與連續失敗熔斷（>=8 次連續失敗自動安全存檔退出 0並輸出明確 stale_warning 告警）。
  - 原子寫入並嚴格禁絕 NaN / Infinity。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

VERSION = "2.0"
SCHEMA_VERSION = "2.0"
TZ_TW = timezone(timedelta(hours=8))
DEFAULT_OUT = Path("data/index_history.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; tw-macro-pulse/2.0; +https://traderdreamk.github.io)",
    "Accept": "application/json, */*",
}

TWSE_FMTQIK_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK"
TWSE_OHLC_URL = "https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST"
TPEX_INX_URL = "https://www.tpex.org.tw/www/zh-tw/indexInfo/inx"


def to_float(val: Any) -> float | None:
    """安全轉換含逗號與符號之數值字串；無法解析或非有限數值回傳 None。"""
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


def parse_roc_or_iso_date(raw: Any) -> str | None:
    """將民國年 (115/12/01、1160104) 或西元年 (2026/12/01、2027-01-04、20270104) 轉為 YYYY-MM-DD。"""
    if not raw:
        return None
    s = str(raw).strip()
    if re.fullmatch(r"\d{8}", s):
        yr, mo, dy = int(s[:4]), int(s[4:6]), int(s[6:8])
    elif re.fullmatch(r"\d{7}", s):
        yr, mo, dy = int(s[:3]) + 1911, int(s[3:5]), int(s[5:7])
    else:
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
    """遞迴將 NaN / Infinity 轉換為 None，確保輸出合法嚴格 JSON。"""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: sanitize_json_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize_json_obj(v) for v in obj]
    return obj


def atomic_write_json(path: Path, obj: Any) -> None:
    """原子寫入 JSON（allow_nan=False）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    clean = sanitize_json_obj(obj)
    payload = json.dumps(clean, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    tmp_path.write_text(payload, encoding="utf-8")
    os.replace(tmp_path, path)


def parse_fmtqik_payload(payload: Any) -> dict[str, dict[str, float | None]]:
    """解析 TWSE FMTQIK 月報：回傳 {date: {taiex_c, taiex_chg, taiex_pct, twse_turnover_yi}}。"""
    out: dict[str, dict[str, float | None]] = {}
    if not isinstance(payload, dict) or payload.get("stat") != "OK":
        return out
    for row in payload.get("data") or []:
        if not isinstance(row, list) or len(row) < 6:
            continue
        iso = parse_roc_or_iso_date(row[0])
        if not iso:
            continue
        turn_raw = to_float(row[2])
        idx_c = to_float(row[4])
        idx_chg = to_float(row[5])
        if idx_c is None or idx_c <= 0:
            continue
        entry: dict[str, float | None] = {
            "taiex_c": round(idx_c, 2),
        }
        if turn_raw is not None and turn_raw >= 0:
            entry["twse_turnover_yi"] = round(turn_raw / 1e8, 1)
        if idx_chg is not None:
            entry["taiex_chg"] = round(idx_chg, 2)
            prev_c = idx_c - idx_chg
            if prev_c > 0:
                entry["taiex_pct"] = round(idx_chg / prev_c * 100.0, 2)
        out[iso] = entry
    return out


def parse_twse_ohlc_payload(payload: Any) -> dict[str, dict[str, float]]:
    """解析 TWSE MI_5MINS_HIST：回傳 {date: {taiex_o, taiex_h, taiex_l, taiex_c}}。"""
    out: dict[str, dict[str, float]] = {}
    if not isinstance(payload, dict) or payload.get("stat") != "OK":
        return out
    for row in payload.get("data") or []:
        if not isinstance(row, list) or len(row) < 5:
            continue
        iso = parse_roc_or_iso_date(row[0])
        if not iso:
            continue
        o, h, l, c = to_float(row[1]), to_float(row[2]), to_float(row[3]), to_float(row[4])
        if o is None or h is None or l is None or c is None or c <= 0 or o <= 0:
            continue
        out[iso] = {
            "taiex_o": round(o, 2),
            "taiex_h": round(h, 2),
            "taiex_l": round(l, 2),
            "taiex_c": round(c, 2),
        }
    return out


def parse_tpex_inx_payload(payload: Any) -> dict[str, dict[str, float]]:
    """解析 TPEx 櫃買指數月查詢：回傳 {date: {otc_o, otc_h, otc_l, otc_c, otc_chg, otc_pct}}。"""
    out: dict[str, dict[str, float]] = {}
    if not isinstance(payload, dict):
        return out
    tables = payload.get("tables") or []
    rows = []
    if tables and isinstance(tables[0], dict):
        rows = tables[0].get("data") or []
    elif isinstance(payload.get("data"), list):
        rows = payload["data"]
    for row in rows:
        if not isinstance(row, list) or len(row) < 5:
            continue
        iso = parse_roc_or_iso_date(row[0])
        if not iso:
            continue
        o, h, l, c = to_float(row[1]), to_float(row[2]), to_float(row[3]), to_float(row[4])
        chg = to_float(row[5]) if len(row) >= 6 else None
        if c is None or c <= 0:
            continue
        entry: dict[str, float] = {"otc_c": round(c, 2)}
        if o is not None and o > 0:
            entry["otc_o"] = round(o, 2)
        if h is not None and h > 0:
            entry["otc_h"] = round(h, 2)
        if l is not None and l > 0:
            entry["otc_l"] = round(l, 2)
        if chg is not None:
            entry["otc_chg"] = round(chg, 2)
            prev_c = c - chg
            if prev_c > 0:
                entry["otc_pct"] = round(chg / prev_c * 100.0, 2)
        out[iso] = entry
    return out


def iter_months(start_year: int, end_dt: datetime) -> list[tuple[int, int]]:
    months: list[tuple[int, int]] = []
    yr, mo = start_year, 1
    while (yr, mo) <= (end_dt.year, end_dt.month):
        months.append((yr, mo))
        mo += 1
        if mo > 12:
            mo = 1
            yr += 1
    return months


def month_is_complete(days_map: dict[str, dict[str, Any]], yr: int, mo: int) -> bool:
    prefix = f"{yr:04d}-{mo:02d}-"
    complete = 0
    for dt, row in days_map.items():
        if not dt.startswith(prefix):
            continue
        if (
            row.get("taiex_o") is not None
            and row.get("taiex_c") is not None
            and row.get("twse_turnover_yi") is not None
            and row.get("otc_c") is not None
        ):
            complete += 1
    min_required = 11 if mo in (1, 2) else 18
    return complete >= min_required


def fetch_json_polite(
    session: requests.Session,
    url: str,
    params: dict[str, Any],
    timeout: int = 15,
    retries: int = 2,
) -> Any | None:
    for attempt in range(retries):
        try:
            resp = session.get(url, params=params, headers=HEADERS, timeout=timeout)
            if resp.status_code == 200 and resp.content:
                return resp.json()
        except Exception as exc:
            if attempt == retries - 1:
                print(f"[WARN] GET {url} {params} failed: {type(exc).__name__}: {exc}")
        time.sleep(0.5 * (attempt + 1))
    return None


def load_existing(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        days = obj.get("days")
        if isinstance(days, dict):
            return {str(k): dict(v) for k, v in days.items() if isinstance(v, dict)}
    except Exception as exc:
        print(f"[WARN] Existing index cache unreadable ({path}): {exc}")
    return {}


def build_payload(days_map: dict[str, dict[str, Any]], source_status: dict[str, str]) -> dict[str, Any]:
    sorted_dates = sorted(days_map.keys())
    clean_days = {dt: days_map[dt] for dt in sorted_dates}
    return {
        "version": VERSION,
        "schema_version": SCHEMA_VERSION,
        "updated_at": datetime.now(TZ_TW).isoformat(timespec="seconds"),
        "source_status": source_status,
        "day_count": len(sorted_dates),
        "date_range": [sorted_dates[0], sorted_dates[-1]] if sorted_dates else [],
        "days": clean_days,
    }


def fetch_index_history(
    out_path: Path,
    start_year: int = 2019,
    incremental: bool = True,
    max_minutes: float = 6.0,
    sleep_sec: float = 0.25,
) -> dict[str, Any]:
    now_tw = datetime.now(TZ_TW)
    days_map = load_existing(out_path) if incremental else {}
    all_months = iter_months(start_year, now_tw)
    always_refresh = set(all_months[-2:]) if all_months else set()

    deadline = time.monotonic() + max(0.5, max_minutes) * 60.0
    consecutive_errors = 0
    circuit_tripped = False
    budget_hit = False

    stats = {
        "fmtqik_ok": 0,
        "ohlc_ok": 0,
        "tpex_ok": 0,
        "skipped_months": 0,
        "fetched_months": 0,
    }

    session = requests.Session()
    for yr, mo in all_months:
        if incremental and (yr, mo) not in always_refresh and month_is_complete(days_map, yr, mo):
            stats["skipped_months"] += 1
            continue
        if time.monotonic() >= deadline:
            budget_hit = True
            print(f"[INFO] Time budget ({max_minutes:.1f}m) reached at {yr:04d}-{mo:02d}; saving partial cache.")
            break
        if consecutive_errors >= 8:
            circuit_tripped = True
            print(f"[WARN] Circuit breaker tripped after {consecutive_errors} consecutive failures at {yr:04d}-{mo:02d}.")
            break

        ymd = f"{yr:04d}{mo:02d}01"
        tpex_date = f"{yr:04d}/{mo:02d}/01"
        month_any_ok = False

        # 1. TWSE FMTQIK
        res_fmt = fetch_json_polite(session, TWSE_FMTQIK_URL, {"response": "json", "date": ymd})
        parsed_fmt = parse_fmtqik_payload(res_fmt)
        if parsed_fmt:
            stats["fmtqik_ok"] += 1
            month_any_ok = True
            for dt, vals in parsed_fmt.items():
                days_map.setdefault(dt, {}).update(vals)
        time.sleep(sleep_sec)

        # 2. TWSE MI_5MINS_HIST (OHLC)
        res_ohlc = fetch_json_polite(session, TWSE_OHLC_URL, {"response": "json", "date": ymd})
        parsed_ohlc = parse_twse_ohlc_payload(res_ohlc)
        if parsed_ohlc:
            stats["ohlc_ok"] += 1
            month_any_ok = True
            for dt, vals in parsed_ohlc.items():
                days_map.setdefault(dt, {}).update(vals)
        time.sleep(sleep_sec)

        # 3. TPEx OTC monthly index
        res_tpex = fetch_json_polite(session, TPEX_INX_URL, {"date": tpex_date, "id": "", "response": "json"})
        parsed_tpex = parse_tpex_inx_payload(res_tpex)
        if parsed_tpex:
            stats["tpex_ok"] += 1
            month_any_ok = True
            for dt, vals in parsed_tpex.items():
                days_map.setdefault(dt, {}).update(vals)
        time.sleep(sleep_sec)

        stats["fetched_months"] += 1
        if month_any_ok:
            consecutive_errors = 0
        else:
            consecutive_errors += 1

    def _status_label(ok_cnt: int) -> str:
        if stats["fetched_months"] == 0 and days_map:
            return "cached"
        if ok_cnt == 0:
            return "fallback_empty" if not days_map else "cached_partial"
        if circuit_tripped or budget_hit:
            return "partial"
        return "ok"

    stale_warning = ""
    if stats["fetched_months"] > 0 and stats["fmtqik_ok"] == 0 and stats["ohlc_ok"] == 0 and stats["tpex_ok"] == 0:
        stale_warning = "所有官方指數端點本次抓取皆失敗，沿用既有快取資料"
        print(f"[ALERT] {stale_warning}")
    elif circuit_tripped:
        stale_warning = "官方指數抓取觸發連續失敗熔斷，部分月份尚未補齊"
        print(f"[ALERT] {stale_warning}")

    source_status: dict[str, Any] = {
        "twse_fmtqik": _status_label(stats["fmtqik_ok"]),
        "twse_ohlc": _status_label(stats["ohlc_ok"]),
        "tpex_inx": _status_label(stats["tpex_ok"]),
        "stats": f"fetched={stats['fetched_months']},skipped={stats['skipped_months']},fmt={stats['fmtqik_ok']},ohlc={stats['ohlc_ok']},tpex={stats['tpex_ok']}",
    }
    if stale_warning:
        source_status["stale_warning"] = stale_warning
    payload = build_payload(days_map, source_status)
    atomic_write_json(out_path, payload)
    print(
        f"[OK] Saved {out_path}: {payload['day_count']} days "
        f"{payload['date_range']} ({source_status['stats']})"
    )
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch official TWSE/TPEx index history (2019–present)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output JSON path")
    parser.add_argument("--start-year", type=int, default=2019, help="Start year (default: 2019)")
    parser.add_argument("--full", action="store_true", help="Re-fetch all months instead of incremental")
    parser.add_argument("--incremental", action="store_true", help="Incremental cache mode (default)")
    parser.add_argument("--max-minutes", type=float, default=6.0, help="Graceful time budget in minutes")
    parser.add_argument("--sleep", type=float, default=0.25, help="Delay between requests in seconds")
    args = parser.parse_args()

    use_incremental = not args.full
    fetch_index_history(
        out_path=args.out,
        start_year=args.start_year,
        incremental=use_incremental,
        max_minutes=args.max_minutes,
        sleep_sec=args.sleep,
    )


if __name__ == "__main__":
    main()
