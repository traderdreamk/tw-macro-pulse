#!/usr/bin/env python3
"""
tw-macro-pulse v2.0 — 台股動能水溫與資金輪動戰情室 核心量化計算引擎
"""

from __future__ import annotations

import argparse
import bisect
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

try:
    import requests
except ImportError:
    requests = None  # type: ignore[assignment]

VERSION = "2.2"
SCHEMA_VERSION = "2.2"
TZ_TW = timezone(timedelta(hours=8))

RAW_LAB_BASE = "https://raw.githubusercontent.com/traderdreamk/tw-backtest-lab/main"
RAW_SCREENER_BASE = "https://raw.githubusercontent.com/traderdreamk/tw-stock-screener/main"
RAW_FUND_BASE = "https://raw.githubusercontent.com/traderdreamk/tw-fundamental-lab/main"
MAX_SUMMARY_BYTES = 370 * 1024
MAX_API_BYTES = 50 * 1024
LOW_SAMPLE_THRESHOLD = 15
MAINT_REGIME_CHANGE_DATE = "2026-11-24"
MAINT_CALL_OLD = 130.0
MAINT_CALL_NEW = 120.0
MAINT_CAPIT_LOW_NEW = 130.0
MAINT_CAPIT_HIGH_NEW = 138.0
MAINT_CAPIT_LOW_OLD = 140.0
MAINT_CAPIT_HIGH_OLD = 148.0
TMF_LAUNCH_DATE = "2024-07-29"

TWSE_NOTICE_RWD_URL = "https://www.twse.com.tw/rwd/zh/announcement/notice"
TWSE_PUNISH_RWD_URL = "https://www.twse.com.tw/rwd/zh/announcement/punish"
TWSE_NOTICE_OPENAPI_URL = "https://openapi.twse.com.tw/v1/announcement/notice"
TWSE_PUNISH_OPENAPI_URL = "https://openapi.twse.com.tw/v1/announcement/punish"
TPEX_NOTICE_OPENAPI_URL = "https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information"
TPEX_PUNISH_OPENAPI_URL = "https://www.tpex.org.tw/openapi/v1/tpex_disposal_information"

HEADERS = {
    "User-Agent": "tw-macro-pulse/2.2 (read-only ecosystem aggregator)",
    "Accept": "application/json, */*",
}


def normalize_broker_name(name: str) -> str:
    """移除空白與各式連字號，容錯『凱基-信義』與『凱基信義』等寫法。"""
    return re.sub(r"[\s\-－—–_]+", "", str(name or "").strip())


# 權威 27 家 VIP 分點（外資 5、波段 3、隔日沖 19）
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
    # 純隔日沖經典分點 (14)
    "凱基台北": "daytrade",
    "凱基松山": "daytrade",
    "凱基市政": "daytrade",
    "凱基站前": "daytrade",
    "凱基永和": "daytrade",
    "凱基城中": "daytrade",
    "元大土城永寧": "daytrade",
    "富邦建國": "daytrade",
    "國票安和": "daytrade",
    "國票敦北法人": "daytrade",
    "永豐金敦北": "daytrade",
    "群益金鼎大安": "daytrade",
    "統一台中": "daytrade",
    "統一城中": "daytrade",
    # 券商總公司 (5)
    "凱基": "daytrade",
    "元大": "daytrade",
    "富邦": "daytrade",
    "統一": "daytrade",
    "群益金鼎": "daytrade",
}

HQ_DAYTRADE_BROKERS: set[str] = {"凱基", "元大", "富邦", "統一", "群益金鼎"}

FACTION_LABEL_ZH: dict[str, str] = {
    "foreign": "外資券商",
    "swing": "波段主力",
    "daytrade": "隔日沖",
}

# 2026–2027 台股休市日（依證交所官方公告與 2026 實際開休市核對；不含純週末）
TW_MARKET_HOLIDAYS: set[str] = {
    "2026-01-01",
    "2026-02-12", "2026-02-13", "2026-02-16", "2026-02-17", "2026-02-18", "2026-02-19", "2026-02-20",
    "2026-02-27",
    "2026-04-03", "2026-04-06", "2026-05-01",
    "2026-06-19", "2026-09-25", "2026-09-28", "2026-10-09", "2026-10-26", "2026-12-25",
    "2027-01-01",
    "2027-02-02", "2027-02-03",  # 無交易，僅辦理結算交割作業（2027-02-01 封關）
    "2027-02-04", "2027-02-05", "2027-02-08", "2027-02-09", "2027-02-10",  # 2027-02-11(四) 開紅盤
    "2027-03-01",
    "2027-04-02", "2027-04-05", "2027-04-30",
    "2027-06-09", "2027-09-15", "2027-09-28", "2027-10-11", "2027-10-25", "2027-12-24",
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
    "2026-04-03": "兒童節補假",
    "2026-04-06": "清明節補假",
    "2026-05-01": "勞動節休市",
    "2026-06-19": "端午節休市",
    "2026-09-25": "中秋節休市",
    "2026-09-28": "孔子誕辰紀念日（教師節）",
    "2026-10-09": "國慶日補假",
    "2026-10-26": "臺灣光復節補假",
    "2026-12-25": "行憲紀念日休市",
    "2027-01-01": "元旦開國紀念日",
    "2027-02-02": "春節休市（僅結算交割，2/1已封關）",
    "2027-02-03": "春節休市（僅結算交割）",
    "2027-02-04": "春節連假（小年夜）",
    "2027-02-05": "春節連假（除夕）",
    "2027-02-08": "春節連假（初三補假）",
    "2027-02-09": "春節連假（初四）",
    "2027-02-10": "春節連假（初五，2/11開紅盤）",
    "2027-03-01": "和平紀念日補假",
    "2027-04-02": "兒童節補假",
    "2027-04-05": "清明節休市",
    "2027-04-30": "勞動節補假",
    "2027-06-09": "端午節休市",
    "2027-09-15": "中秋節休市",
    "2027-09-28": "孔子誕辰紀念日（教師節）",
    "2027-10-11": "國慶日補假",
    "2027-10-25": "臺灣光復節休市",
    "2027-12-24": "行憲紀念日補假",
}

# Fed 官方 FOMC 利率決議日（台灣時間凌晨；2027 依 2026-11-12 修訂公告：取消 12/9、10/28 非決議、改為 11/18）
FOMC_DATES_TW: list[str] = [
    "2026-01-29", "2026-03-19", "2026-04-30", "2026-06-18",
    "2026-07-30", "2026-09-17", "2026-10-29", "2026-12-10",
    "2027-01-28", "2027-03-18", "2027-04-29", "2027-06-10",
    "2027-07-29", "2027-09-16", "2027-11-18",
]

# 美國 CPI 公布日（台灣時間晚間約 20:30 / 21:30）
US_CPI_DATES_TW: list[str] = [
    "2026-01-13", "2026-02-11", "2026-03-11", "2026-04-10",
    "2026-05-12", "2026-06-10", "2026-07-14", "2026-08-12",
    "2026-09-11", "2026-10-14", "2026-11-12", "2026-12-10",
    "2027-01-13", "2027-02-11", "2027-03-10", "2027-04-13",
    "2027-05-12", "2027-06-10", "2027-07-14", "2027-08-11",
    "2027-09-14", "2027-10-13", "2027-11-10", "2027-12-14",
]

# 美國非農就業報告（NFP，BLS 官方實際排程表，取代錯誤的「第一週五」公式）
US_NFP_DATES_TW: list[tuple[str, str]] = [
    ("2026-01-09", "美股開盤前波動放大"),
    ("2026-02-11", "週三發布（年度基準修正順延）"),
    ("2026-03-06", "美股開盤前波動放大"),
    ("2026-04-03", "BLS 照常發布（當日美股耶穌受難日休市）"),
    ("2026-05-08", "美股開盤前波動放大（第二週五）"),
    ("2026-06-05", "美股開盤前波動放大"),
    ("2026-07-02", "週四提前發布（避開 7/3 國慶補假）"),
    ("2026-08-07", "美股開盤前波動放大"),
    ("2026-09-04", "美股開盤前波動放大"),
    ("2026-10-02", "美股開盤前波動放大"),
    ("2026-11-06", "美股開盤前波動放大"),
    ("2026-12-04", "美股開盤前波動放大"),
    ("2027-01-08", "美股開盤前波動放大（避開 1/1 元旦休市）"),
    ("2027-02-05", "美股開盤前波動放大"),
    ("2027-03-05", "美股開盤前波動放大"),
    ("2027-04-02", "美股開盤前波動放大"),
    ("2027-05-07", "美股開盤前波動放大"),
    ("2027-06-04", "美股開盤前波動放大"),
    ("2027-07-02", "美股開盤前波動放大"),
    ("2027-08-06", "美股開盤前波動放大"),
    ("2027-09-03", "美股開盤前波動放大"),
    ("2027-10-01", "美股開盤前波動放大"),
    ("2027-11-05", "美股開盤前波動放大"),
    ("2027-12-03", "美股開盤前波動放大"),
]

# 美股四巫日（6 月撞六月節休市提前至週四）
US_QUAD_WITCHING_DATES: list[tuple[str, str, str]] = [
    ("2026-03-20", "美股3月四巫日", "尾盤爆量與隔日台股跳空"),
    ("2026-06-18", "美股6月四巫日", "提前至週四（避開 6/19 六月節休市）"),
    ("2026-09-18", "美股9月四巫日", "尾盤爆量與隔日台股跳空"),
    ("2026-12-18", "美股12月四巫日", "尾盤爆量與隔日台股跳空"),
    ("2027-03-19", "美股3月四巫日", "尾盤爆量與隔日台股跳空"),
    ("2027-06-17", "美股6月四巫日", "提前至週四（避開 6/18 六月節補假）"),
    ("2027-09-17", "美股9月四巫日", "尾盤爆量與隔日台股跳空"),
    ("2027-12-17", "美股12月四巫日", "尾盤爆量與隔日台股跳空"),
]

# 25 條台股動能細分次題材（編輯參考分類，非交易所官方分類；前 13 條對齊 tw-stock-screener）
SUBTHEMES_EDITORIAL_NOTE = "編輯參考分類（非交易所官方分類）；前 13 條對齊主站題材並擴充 12 條動能主線"
SUBTHEMES_SPEC: list[tuple[str, str, str, list[str]]] = [
    ("th_cpo", "CPO 矽光子／光通訊", "光收發模組、磊晶、光纖陣列、高速交換器與封測",
     ["2330", "3711", "3363", "4979", "3163", "6442", "3081", "2455", "4971", "4991", "3105", "4908", "3234", "2345", "6451", "3265", "6257", "6223", "6515"]),
    ("th_cowos", "CoWoS 先進封裝設備", "濕製程、點膠植晶、檢測、廠務工程、封測與載板",
     ["2330", "3711", "3131", "3583", "6187", "6640", "5443", "2467", "8027", "6223", "2449", "6239", "6257", "3264", "2441", "2329", "2404", "6196", "3037", "3189", "8046"]),
    ("th_aisrv", "AI 伺服器／機櫃", "整機組裝代工、滑軌與 AI 機櫃機構件",
     ["2317", "2382", "3231", "6669", "2356", "2357", "4938", "2059", "8210", "3013"]),
    ("th_thermal", "AI 散熱／液冷", "水冷板、均熱片、CDU 分歧管與熱交換器",
     ["3017", "3324", "3653", "8996", "2486", "6805"]),
    ("th_bbu", "BBU 備援電池／電源", "AI 資料中心電池備援模組與高瓦數電源供應",
     ["6781", "3211", "4931", "3323", "6558", "3625", "6121", "5309", "2308", "2301"]),
    ("th_pcb", "PCB／CCL／ABF載板", "高階銅箔基板、伺服器多層板與 IC 載板",
     ["2383", "6213", "6274", "2368", "4958", "3037", "3189", "8046", "2313", "2355", "2367", "1303"]),
    ("th_robot", "AI 機器人／自動化", "3D 視覺、減速機、滾珠螺桿、協作手臂與工控",
     ["2359", "2049", "4576", "4583", "4585", "6188", "2464", "8374", "6215", "8234", "2395", "6166", "3019", "2374", "2233", "4571", "4540", "1597", "1504", "2308", "2317"]),
    ("th_leo", "低軌衛星／太空通訊", "衛星 PCB、毫米波元件、地面終端與射頻封測",
     ["2313", "3491", "6285", "2383", "6274", "3105", "2312", "2419", "5388", "4912", "6271", "6568", "2355", "2367", "2485", "3138", "4916", "3178"]),
    ("th_drone", "軍工／無人機", "航太製造、軍用無人機、光學影像與艦艇維修",
     ["2634", "8033", "2645", "3718", "2630", "5314", "7402", "3019", "2417", "4919", "2208"]),
    ("th_power", "重電／電力儲能", "變壓器、GIS 氣體絕緣開關與強韌電網概念",
     ["1519", "1513", "1503", "1514", "1504", "3708", "2371"]),
    ("th_mem", "記憶體族群", "DRAM、NOR/NAND Flash 與工控記憶體模組",
     ["2408", "2344", "2337", "3260", "8299", "4967", "5289", "8271", "8088", "2451", "5386", "8277"]),
    ("th_ship", "航運（貨櫃散裝航空）", "貨櫃三雄、散裝航運與航空客貨運指標",
     ["2603", "2609", "2615", "2606", "2607", "5608", "2646", "6757", "2601"]),
    ("th_fin", "13 家上市金控", "台灣 13 家上市金融控股（存股／權值資金流向）",
     ["2881", "2882", "2887", "2891", "2885", "2883", "2890", "2886", "2884", "2892", "2880", "5880", "2889"]),
    ("th_netcom", "網通／Wi-Fi 7", "800G 資料中心交換器、Wi-Fi 7 與寬頻 CPE",
     ["2345", "6285", "5388", "3596", "2332", "3704", "2419", "6426", "3380", "4906"]),
    ("th_security_sw", "資安軟體／雲端AI", "資安防禦、雲端 SaaS、數位支付與系統整合",
     ["7765", "6690", "6870", "6865", "6763", "5212", "3029", "6214", "2468", "2453", "6112", "5203", "6140"]),
    ("th_silicon_wafer", "矽晶圓／第三代半導體", "12 吋矽晶圓、SiC/GaN 化合物半導體與磊晶",
     ["6488", "5483", "3532", "6182", "3707", "3016", "2455", "3105", "8086"]),
    ("th_optics", "光學鏡頭／AI眼鏡", "手機車用鏡頭、AR/VR 光學與機器視覺感測",
     ["3008", "3406", "3019", "3504", "6209", "3428", "3630", "4976", "6789"]),
    ("th_ic_design", "IC 設計／矽智財IP", "高階 ASIC、IP 授權、高速傳輸與邊緣 AI 晶片",
     ["2454", "3661", "3443", "3035", "3529", "6533", "5274", "6643", "3034", "2379", "4966", "3227", "5269", "6531", "3588", "6138"]),
    ("th_spec_chem", "特用化學／半導體材料", "先進製程化學品、光阻、濕製程材料與特化",
     ["4772", "4749", "1773", "1727", "4755", "4770", "1717", "1711", "5234", "4768", "4722", "1722"]),
    ("th_biotech", "生技新藥／CDMO醫材", "新藥臨床授權、CDMO 代工與高階醫材",
     ["6446", "6472", "1795", "4743", "4174", "6547", "4162", "4123", "6589", "1784", "6838", "4105", "4147"]),
    ("th_machine_tool", "工具機／精密傳動", "線性滑軌、氣動元件、CNC 與工業機械",
     ["2049", "1590", "1597", "4540", "4526", "4533", "4510", "1540", "1583", "1528", "4576", "4562"]),
    ("th_const_asset", "營建／都更資產", "指標建商、廠辦營造與都更資產題材",
     ["2542", "2520", "2501", "2548", "5522", "2534", "2504", "5534", "2515", "2545"]),
    ("th_auto_ev", "車用電子／電動車鏈", "車用連接器、IGBT 模組、車燈與充電樁",
     ["2308", "2317", "3665", "3023", "1536", "6279", "1319", "1522", "3346", "2231", "3552"]),
    ("th_green_energy", "電力綠能／太陽能", "風電鋼構、太陽能電池模組與儲能電廠",
     ["6869", "6873", "9958", "3708", "6443", "3576", "6244", "6477", "3691"]),
    ("th_panel_led", "面板／MicroLED／FOPLP", "面板扇出型封裝(FOPLP)、MicroLED 與電子紙",
     ["2409", "3481", "6116", "8069", "3714", "2393", "6168", "6706"]),
]

STAGE_META: dict[str, dict[str, str]] = {
    "ice": {"label": "🧊 冰點", "short": "冰點", "desc": "漲停稀少且虧錢效應擴散，嚴格控管曝險"},
    "startup": {"label": "🌱 啟動", "short": "啟動", "desc": "短線情緒自低檔回溫或跌深反彈，聚焦改善區首板與低檔轉強股"},
    "main_rally": {"label": "🔥 主升", "short": "主升", "desc": "封板順暢、寬度健康且隔日有溢價，順勢盯緊主流族群"},
    "climax": {"label": "⚡ 高潮分歧", "short": "高潮分歧", "desc": "情緒過熱且炸板／悶殺升溫，嚴禁情緒追高、提防獲利了結"},
    "ebb": {"label": "🌊 退潮", "short": "退潮", "desc": "跌停潮、大炸板悶殺或急跌退潮，縮小部位等待新主線"},
}

CHIP_TAG_META: dict[str, dict[str, str]] = {
    "resonance": {"key": "resonance", "label": "🔹 籌碼共振"},
    "dt_driven": {"key": "dt_driven", "label": "⚠️ 隔日沖主導"},
    "smart_dump": {"key": "smart_dump", "label": "🔴 主力逢高倒貨"},
    "neutral": {"key": "neutral", "label": "一般"},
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
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    text = json.dumps(sanitize_json_obj(obj), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    data = text.encode("utf-8")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return len(data)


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


def percentile_rank(values: list[float], target: float) -> float | None:
    valid = [v for v in values if v is not None and math.isfinite(v)]
    if not valid or target is None or not math.isfinite(target):
        return None
    le_cnt = sum(1 for v in valid if v <= target)
    return round(le_cnt / len(valid) * 100.0, 1)


def resolve_broker_faction(name: str, fallback_role: str = "") -> str:
    norm = normalize_broker_name(name)
    if norm in AUTHORITATIVE_BROKERS:
        return AUTHORITATIVE_BROKERS[norm]
    role = str(fallback_role or "")
    if "外資" in role:
        return "foreign"
    if "波段" in role:
        return "swing"
    return "daytrade"


def is_hq_daytrade_broker(name: str) -> bool:
    return normalize_broker_name(name) in HQ_DAYTRADE_BROKERS


# ── 台股 6 級距升降單位與精準漲跌停公式 ──────────────────────────────────────
def tw_tick_size(price: float) -> float:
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
    if ref_price <= 0 or not math.isfinite(ref_price):
        return 0.0
    raw = ref_price * 1.10
    tick = tw_tick_size(raw)
    return round(math.floor((raw + 1e-9) / tick) * tick, 2)


def tw_limit_down_price(ref_price: float) -> float:
    if ref_price <= 0 or not math.isfinite(ref_price):
        return 0.0
    raw = ref_price * 0.90
    tick = tw_tick_size(raw)
    return round(math.ceil((raw - 1e-9) / tick) * tick, 2)


def classify_limit_status(
    o: float, h: float, l: float, c: float, ref_price: float, eps: float = 1e-6,
) -> dict[str, Any]:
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


# ── 白箱動能水溫（0–100）、3 日 EMA 平滑與 5 階段硬性閘門 ───────────────────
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
    max_streak_raw: int | None = None,
    prev_lu_cnt: int | None = None,
) -> tuple[float, list[dict[str, Any]]]:
    lu_base = _piecewise_linear(float(lu_cnt), [(0, 0), (10, 30), (25, 60), (45, 85), (70, 100)])
    ld_penalty = 15.0 if (ld_cnt >= lu_cnt and ld_cnt >= 5) else 0.0
    s_lu = clamp(lu_base - ld_penalty, 0.0, 100.0)

    if lock_rate_pct is None:
        if lu_cnt == 0 and ld_cnt >= 20:
            s_lock = 0.0
            lock_disp = "崩盤無封板(計0)"
        else:
            s_lock = 50.0
            lock_disp = "無樣本(計50)"
    else:
        s_lock = clamp((lock_rate_pct - 35.0) / 50.0 * 100.0, 0.0, 100.0)
        lock_disp = f"{lock_rate_pct:.1f}%"

    if prev_lu_close_ret is None or prev_lu_win_rate is None:
        if ld_cnt >= 20 or (prev_lu_cnt == 0 and ld_cnt >= 10):
            s_profit = 0.0
            profit_disp = "崩盤無昨日漲停(計0)"
        else:
            s_profit = 50.0
            profit_disp = "無樣本(計50)"
    else:
        stifle = prev_lu_stifle_rate or 0.0
        ret_sc = clamp((prev_lu_close_ret + 4.0) / 10.0 * 100.0, 0.0, 100.0)
        win_sc = clamp((prev_lu_win_rate - 25.0) / 55.0 * 100.0, 0.0, 100.0)
        stifle_pen = max(0.0, (stifle - 35.0) * 0.8)
        s_profit = clamp(0.55 * ret_sc + 0.45 * win_sc - stifle_pen, 0.0, 100.0)
        profit_disp = f"均報 {prev_lu_close_ret:+.2f}% / 勝率 {prev_lu_win_rate:.1f}% / 悶殺 {stifle:.1f}%"

    breadth_blend = 0.55 * pct_ma20 + 0.45 * pct_ma5
    s_breadth = clamp((breadth_blend - 15.0) / 70.0 * 100.0, 0.0, 100.0)

    streak_sc = _piecewise_linear(float(max_streak), [(0, 0), (1, 25), (2, 50), (3, 75), (4, 90), (5, 100)])
    if vol_ratio_20d is None:
        vol_sc = 50.0
        vol_disp = "N/A"
    else:
        vol_sc = _piecewise_linear(vol_ratio_20d, [(0.6, 15), (1.0, 60), (1.3, 95), (1.8, 100)])
        vol_disp = f"{vol_ratio_20d:.2f}x"
    s_space = clamp(0.60 * streak_sc + 0.40 * vol_sc, 0.0, 100.0)

    streak_disp = (
        f"有效 {max_streak} 板(名義 {max_streak_raw} 板)"
        if (max_streak_raw is not None and max_streak_raw > max_streak)
        else f"最高 {max_streak} 板"
    )
    specs = [
        ("limit_up_momentum", "漲停動能", 20, f"漲停 {lu_cnt} / 跌停 {ld_cnt}" + (" (扣15)" if ld_penalty else ""), s_lu),
        ("lock_rate_quality", "封板成功率", 20, lock_disp, s_lock),
        ("profit_effect", "昨漲停賺錢效應", 25, profit_disp, s_profit),
        ("market_breadth", "均線寬度", 20, f"20MA {pct_ma20:.1f}% / 5MA {pct_ma5:.1f}%", s_breadth),
        ("space_and_volume", "空間高度與量能", 15, f"{streak_disp} / 量比 {vol_disp}", s_space),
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
    temp_ema3: float,
    temp_ema3_delta_5d: float,
    lu_cnt: int,
    ld_cnt: int,
    broken_cnt: int,
    lock_rate_pct: float | None,
    prev_lu_stifle_rate: float | None,
    prev_lu_close_ret: float | None,
    pct_ma20: float,
    prev_temp: float | None = None,
    taiex_pct: float | None = None,
    prev_stage: str | None = None,
) -> str:
    """v2.0 校準版 5 階段判定（硬性退潮急殺閘門、高潮寬度檢核與輕微遲滯緩衝）。"""
    if temp < 28.0 or temp_ema3 < 30.0:
        return "ice"
    ld_wave = (ld_cnt >= lu_cnt and ld_cnt >= 15) or (ld_cnt >= 40)
    big_broken = (
        broken_cnt >= 30
        and lock_rate_pct is not None and lock_rate_pct < 55.0
        and prev_lu_stifle_rate is not None and prev_lu_stifle_rate >= 45.0
    )
    sharp_drop = (
        (prev_temp is not None and (temp - prev_temp) <= -12.0)
        or (taiex_pct is not None and taiex_pct <= -2.5)
        or (ld_cnt > lu_cnt and pct_ma20 < 25.0)
    )
    if ld_wave or big_broken or sharp_drop:
        return "ebb"
    if (temp_ema3 < 55.0 and temp_ema3_delta_5d <= -5.0) or (
        prev_lu_close_ret is not None and prev_lu_close_ret < -0.5 and temp < 58.0
    ):
        return "ebb"
    if pct_ma20 >= 30.0 and (
        temp_ema3 >= 78.0
        or (
            temp >= 74.0
            and (
                broken_cnt >= 22
                or (prev_lu_stifle_rate is not None and prev_lu_stifle_rate >= 42.0)
                or (lock_rate_pct is not None and lock_rate_pct < 60.0)
            )
        )
    ):
        return "climax"
    if (
        temp_ema3 >= 60.0
        and pct_ma20 >= 42.0
        and (prev_lu_close_ret is None or prev_lu_close_ret >= 0.5)
        and not ld_wave
    ):
        return "main_rally"
    # 輕微遲滯緩衝：降低非極端日 A→B→A 單日反覆跳燈
    if (
        prev_stage == "main_rally"
        and temp_ema3 >= 58.0
        and pct_ma20 >= 40.0
        and (prev_lu_close_ret is None or prev_lu_close_ret >= 0.0)
    ):
        return "main_rally"
    if prev_stage == "ebb" and temp_ema3 < 52.0 and temp < 52.0:
        return "ebb"
    return "startup"


def compute_bear_override(
    stage: str,
    pct_ma20: float,
    taiex: float | None,
    taiex_ma20: float | None,
    otc: float | None,
    otc_idx_ma20: float | None,
    lab_regime: str | None = None,
) -> bool:
    """v2.0 統一空頭大環境降階保護：歷史與今日皆同採寬度<38% 或雙指數同步破月線。"""
    if stage not in ("main_rally", "climax"):
        return False
    if pct_ma20 < 38.0:
        return True
    if (
        taiex is not None and taiex_ma20 is not None and taiex < taiex_ma20
        and otc is not None and otc_idx_ma20 is not None and otc < otc_idx_ma20
    ):
        return True
    return False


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


# ── RRG、籌碼標籤、主線集中度與 Top 3 雙向評分 ───────────────────────────────
def classify_rrg_quadrant(x: float, y: float) -> str:
    if x >= 100.0 and y >= 100.0:
        return "leading"
    if x < 100.0 and y >= 100.0:
        return "improving"
    if x >= 100.0 and y < 100.0:
        return "weakening"
    return "lagging"


def classify_sector_chip_tag(
    avg_pct: float,
    vip_smart_net_yi: float,
    vip_smart_pos_yi: float,
    vip_dt_pos_yi: float,
) -> dict[str, str]:
    if avg_pct >= 0.5 and vip_smart_net_yi <= -5.0:
        return CHIP_TAG_META["smart_dump"]
    if vip_smart_net_yi >= 3.0 and avg_pct > 0.0:
        return CHIP_TAG_META["resonance"]
    if vip_dt_pos_yi > max(5.0, vip_smart_pos_yi * 1.5) and vip_smart_net_yi <= 0.0:
        return CHIP_TAG_META["dt_driven"]
    return CHIP_TAG_META["neutral"]


def select_top3_focus_sectors(sectors_payload: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """雙向 VIP 評分（-20 ~ +20），主力淨賣超 <= -5 億禁止進入主要推薦名單。"""
    def _build_entry(sp: dict[str, Any], warning: str = "") -> dict[str, Any]:
        item = {
            "id": sp["id"],
            "name": sp["name"],
            "quad": (sp.get("short5") or {}).get("quad", "lagging"),
            "avg_pct": sp["avg_pct"],
            "lu_cnt": sp["lu_cnt"],
            "vip_smart_net_yi": sp["vip_smart_net_yi"],
            "turnover_share_pct": sp["turnover_share_pct"],
            "turnover_share_delta_5d": sp.get("turnover_share_delta_5d", 0.0),
            "chip_tag": sp.get("chip_tag", "neutral"),
            "chip_tag_label": sp.get("chip_tag_label", "一般"),
        }
        if warning:
            item["warning"] = warning
        return item

    primary: list[tuple[int, float, dict[str, Any]]] = []
    fallback: list[tuple[int, float, dict[str, Any]]] = []

    for sp in sectors_payload:
        if sp.get("is_small"):
            continue
        r5 = sp.get("short5") or {}
        r20 = sp.get("swing20") or {}
        q5 = r5.get("quad", "lagging")
        in_focus_quad = 1 if q5 in ("leading", "improving") else 0
        quad_bonus = 25.0 if q5 == "leading" else (18.0 if q5 == "improving" else 0.0)
        if r20.get("quad") in ("leading", "improving"):
            quad_bonus += 10.0
        vip_smart = float(sp.get("vip_smart_net_yi") or 0.0)
        vip_score = clamp(vip_smart * 0.5, -20.0, 20.0)
        score = quad_bonus + float(sp.get("lu_cnt") or 0) * 4.0 + vip_score + float(sp.get("avg_pct") or 0.0) * 2.5
        if vip_smart <= -5.0:
            fallback.append((in_focus_quad, score, sp))
        else:
            primary.append((in_focus_quad, score, sp))

    primary.sort(key=lambda kv: (-kv[0], -kv[1]))
    chosen = [_build_entry(sp) for _, _, sp in primary[:3]]
    if len(chosen) < 3:
        fallback.sort(key=lambda kv: (-kv[0], -kv[1]))
        for _, _, sp in fallback[: 3 - len(chosen)]:
            chosen.append(_build_entry(sp, warning="主力淨賣超"))
    return chosen


def compute_mainline_concentration(
    sector_lu_counts: dict[str, int],
    sector_strong_turnover: dict[str, float],
) -> dict[str, Any]:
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


# ── VIP 27 家分點：留倉鎖碼、純隔日沖(14) vs 總公司(5)、雙級高危倒貨 Top 10 ───
def classify_dump_risk_tier(
    dt_pure_vol_share_pct: float,
    smart_net_yi: float,
    dt_pure_net_yi: float,
    is_lu: bool,
    is_broken: bool,
    amplitude_pct: float | None = None,
) -> dict[str, str]:
    """v2.1 純淨隔日沖雷達「籌碼佔比% × 封板壓力」雙級分層：
      - 紅燈（孤軍高危）：無波段/外資同買護盤，且純 14 家佔成交量高（≥8%）或低振幅硬鎖（漲停+振幅≤6.5%+佔比≥5%）或孤軍炸板。
      - 黃燈（接力換手）：波段/外資同買承接，或高振幅充分換手／籌碼佔比相對分散。
    """
    has_smart_backing = smart_net_yi >= max(0.2, 0.35 * max(0.0, dt_pure_net_yi))
    tight_lock = is_lu and dt_pure_vol_share_pct >= 5.0 and (amplitude_pct is None or amplitude_pct <= 6.5)
    high_share_orphan = (not has_smart_backing) and dt_pure_vol_share_pct >= 8.0
    broken_orphan = is_broken and smart_net_yi <= 0.0

    if (not has_smart_backing) and (high_share_orphan or tight_lock or broken_orphan):
        if broken_orphan:
            reason = f"炸板孤軍被套（佔量 {dt_pure_vol_share_pct:.1f}%）"
        elif tight_lock:
            amp_s = f"振幅 {amplitude_pct:.1f}% " if amplitude_pct is not None else ""
            reason = f"孤軍{amp_s}鎖板（佔量 {dt_pure_vol_share_pct:.1f}%）"
        else:
            reason = f"純14佔量 {dt_pure_vol_share_pct:.1f}%・無波段外資同買"
        return {
            "risk_tier": "red",
            "risk_tier_label": "🔴 紅燈：孤軍高危",
            "tier_reason": reason,
        }

    if has_smart_backing:
        reason = f"波段/外資同買 {smart_net_yi:+.2f}億（佔量 {dt_pure_vol_share_pct:.1f}%）"
    elif amplitude_pct is not None and amplitude_pct > 6.5:
        reason = f"振幅 {amplitude_pct:.1f}% 充分換手（佔量 {dt_pure_vol_share_pct:.1f}%）"
    else:
        reason = f"純14佔量 {dt_pure_vol_share_pct:.1f}%・尚屬接力換手"
    return {
        "risk_tier": "yellow",
        "risk_tier_label": "🟡 黃燈：接力換手",
        "tier_reason": reason,
    }


def aggregate_vip_brokers(
    merged_broker_days: dict[str, dict[str, Any]],
    price_lookup: dict[str, dict[str, float]],
    fallback_prices: dict[str, float],
    code_to_sector: dict[str, str],
    lu_codes_by_date: dict[str, set[str]] | None = None,
    latest_day_stock_stats: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    dates = sorted(merged_broker_days.keys())
    series: list[dict[str, Any]] = []
    lu_by_dt = lu_codes_by_date or {}
    st_latest = latest_day_stock_stats or {}

    latest_sector_smart: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"net_yi": 0.0, "buy_yi": 0.0, "pos_yi": 0.0, "heavy_cnt": 0, "stocks": defaultdict(float)}
    )
    latest_sector_dt: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"net_yi": 0.0, "buy_yi": 0.0, "pos_yi": 0.0, "heavy_cnt": 0, "stocks": defaultdict(float)}
    )
    latest_stock_agg: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "name": "", "foreign_net_yi": 0.0, "swing_net_yi": 0.0, "smart_pos_yi": 0.0,
            "dt_net_yi": 0.0, "dt_net_lots": 0.0, "dt_cnt": 0,
            "dt_pure_net_yi": 0.0, "dt_pure_net_lots": 0.0, "dt_pure_cnt": 0,
            "dt_pure_sell_cnt": 0, "dt_pure_pos_yi": 0.0, "dt_hq_net_yi": 0.0,
            "dt_pure_branches": [],
        }
    )
    lu_stock_factions: dict[str, dict[str, dict[str, Any]]] = {}
    latest_dt = dates[-1] if dates else None

    for dt in dates:
        day_obj = merged_broker_days[dt]
        day_prices = price_lookup.get(dt, {})
        day_lu = lu_by_dt.get(dt, set())
        factions: dict[str, dict[str, Any]] = {
            "foreign": {"buy_yi": 0.0, "sell_yi": 0.0, "net_yi": 0.0, "heavy_cnt": 0},
            "swing": {"buy_yi": 0.0, "sell_yi": 0.0, "net_yi": 0.0, "heavy_cnt": 0},
            "daytrade": {"buy_yi": 0.0, "sell_yi": 0.0, "net_yi": 0.0, "heavy_cnt": 0},
        }
        dt_overnight_yi = 0.0
        dt_pure_overnight_yi = 0.0
        dt_lu_overnight_yi = 0.0
        dt_pure_lu_overnight_yi = 0.0
        dt_pure_heavy_cnt = 0
        day_lu_f: dict[str, dict[str, Any]] = {}

        for br in day_obj.get("branches") or []:
            if not isinstance(br, dict):
                continue
            bname = br.get("name", "")
            bname_norm = normalize_broker_name(bname)
            fac = resolve_broker_faction(bname, br.get("role", ""))
            is_hq = (fac == "daytrade") and is_hq_daytrade_broker(bname)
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
                        if fac == "daytrade" and not is_hq:
                            dt_pure_heavy_cnt += 1

                    if fac == "daytrade" and net_lots > 0:
                        dt_overnight_yi += net_yi
                        if not is_hq:
                            dt_pure_overnight_yi += net_yi
                        if code in day_lu:
                            dt_lu_overnight_yi += net_yi
                            if not is_hq:
                                dt_pure_lu_overnight_yi += net_yi

                    if code in day_lu:
                        lf = day_lu_f.setdefault(code, {"smart_net_yi": 0.0, "dt_pure_net_yi": 0.0, "dt_pure_cnt": 0})
                        if fac in ("foreign", "swing"):
                            lf["smart_net_yi"] += net_yi
                        elif not is_hq:
                            lf["dt_pure_net_yi"] += net_yi
                            if net_lots > 0:
                                lf["dt_pure_cnt"] += 1

                    if dt == latest_dt:
                        sname = str(item.get("name") or code).strip()
                        sa = latest_stock_agg[code]
                        if not sa["name"]:
                            sa["name"] = sname
                        if fac == "foreign":
                            sa["foreign_net_yi"] += net_yi
                            if net_yi > 0:
                                sa["smart_pos_yi"] += net_yi
                        elif fac == "swing":
                            sa["swing_net_yi"] += net_yi
                            if net_yi > 0:
                                sa["smart_pos_yi"] += net_yi
                        else:
                            sa["dt_net_yi"] += net_yi
                            sa["dt_net_lots"] += net_lots
                            if net_lots > 0:
                                sa["dt_cnt"] += 1
                            if is_hq:
                                sa["dt_hq_net_yi"] += net_yi
                            else:
                                sa["dt_pure_net_yi"] += net_yi
                                sa["dt_pure_net_lots"] += net_lots
                                if net_lots > 0:
                                    sa["dt_pure_cnt"] += 1
                                    sa["dt_pure_pos_yi"] += net_yi
                                    sa["dt_pure_branches"].append((net_yi, bname_norm, int(round(net_lots))))
                                elif net_lots < 0:
                                    sa["dt_pure_sell_cnt"] += 1

                        sec = code_to_sector.get(code)
                        if sec and sec != "ETF":
                            if fac != "daytrade":
                                target = latest_sector_smart
                                target[sec]["net_yi"] += net_yi
                                target[sec]["buy_yi"] += buy_yi
                                if net_yi > 0:
                                    target[sec]["pos_yi"] += net_yi
                                    target[sec]["stocks"][f"{code} {sname}"] += net_yi
                                if net_lots >= 500.0:
                                    target[sec]["heavy_cnt"] += 1
                            elif not is_hq:
                                # v2.0: 產業隔日沖對決與籌碼標籤嚴格採純 14 家口徑（排除 5 家總公司避險單）
                                target = latest_sector_dt
                                target[sec]["net_yi"] += net_yi
                                target[sec]["buy_yi"] += buy_yi
                                if net_yi > 0:
                                    target[sec]["pos_yi"] += net_yi
                                    target[sec]["stocks"][f"{code} {sname}"] += net_yi
                                if net_lots >= 500.0:
                                    target[sec]["heavy_cnt"] += 1

        if day_lu_f:
            lu_stock_factions[dt] = day_lu_f

        row: dict[str, Any] = {"d": dt}
        for fac in ("foreign", "swing", "daytrade"):
            row[f"{fac}_buy"] = round(factions[fac]["buy_yi"], 2)
            row[f"{fac}_sell"] = round(factions[fac]["sell_yi"], 2)
            row[f"{fac}_net"] = round(factions[fac]["net_yi"], 2)
            row[f"{fac}_heavy"] = int(factions[fac]["heavy_cnt"])
        row["daytrade_pure_heavy"] = int(dt_pure_heavy_cnt)
        row["smart_net"] = round(factions["foreign"]["net_yi"] + factions["swing"]["net_yi"], 2)
        row["dt_overnight_yi"] = round(dt_overnight_yi, 2)
        row["dt_pure_overnight_yi"] = round(dt_pure_overnight_yi, 2)
        row["dt_hq_overnight_yi"] = round(dt_overnight_yi - dt_pure_overnight_yi, 2)
        row["dt_lu_overnight_yi"] = round(dt_lu_overnight_yi, 2)
        row["dt_pure_lu_overnight_yi"] = round(dt_pure_lu_overnight_yi, 2)
        series.append(row)

    vip_days = len(series)
    latest_row = series[-1] if series else None
    dt_dump_alert = False
    dt_dump_reason = ""
    dt_buy_pctile: float | None = None
    dt_heavy_pctile: float | None = None
    dt_pure_heavy_pctile: float | None = None
    dt_pure_ov_pctile: float | None = None
    dt_lu_ov_pctile: float | None = None
    dt_pure_lu_ov_pctile: float | None = None
    smart_net_pctile: float | None = None

    if latest_row and vip_days >= 10:
        dt_buy_pctile = percentile_rank([r["daytrade_buy"] for r in series], latest_row["daytrade_buy"])
        dt_heavy_pctile = percentile_rank([float(r["daytrade_heavy"]) for r in series], float(latest_row["daytrade_heavy"]))
        dt_pure_heavy_pctile = percentile_rank([float(r["daytrade_pure_heavy"]) for r in series], float(latest_row["daytrade_pure_heavy"]))
        dt_pure_ov_pctile = percentile_rank([r["dt_pure_overnight_yi"] for r in series], latest_row["dt_pure_overnight_yi"])
        dt_lu_ov_pctile = percentile_rank([r["dt_lu_overnight_yi"] for r in series], latest_row["dt_lu_overnight_yi"])
        dt_pure_lu_ov_pctile = percentile_rank([r["dt_pure_lu_overnight_yi"] for r in series], latest_row["dt_pure_lu_overnight_yi"])
        smart_net_pctile = percentile_rank([r["smart_net"] for r in series], latest_row["smart_net"])

        # v2.0: 早盤倒貨警報 100% 採純 14 家口徑，杜絕總公司 ETF/權證避險與全零平手百分位誤報
        dt_hot = (
            (latest_row["dt_pure_overnight_yi"] > 0.0 and dt_pure_ov_pctile is not None and dt_pure_ov_pctile >= 80.0)
            or (latest_row["dt_pure_lu_overnight_yi"] > 0.0 and dt_pure_lu_ov_pctile is not None and dt_pure_lu_ov_pctile >= 80.0)
            or (latest_row["daytrade_pure_heavy"] > 0 and dt_pure_heavy_pctile is not None and dt_pure_heavy_pctile >= 80.0)
        )
        smart_weak = (smart_net_pctile is not None and smart_net_pctile < 75.0) or (latest_row["smart_net"] <= 0.0)
        if dt_hot and smart_weak:
            dt_dump_alert = True
            dt_dump_reason = (
                f"純隔日沖14家留倉 {latest_row['dt_pure_overnight_yi']:.1f}億（第 {dt_pure_ov_pctile or 0:.0f} 百分位）、"
                f"純隔日沖漲停股留倉 {latest_row['dt_pure_lu_overnight_yi']:.1f}億（第 {dt_pure_lu_ov_pctile or 0:.0f} 百分位），"
                f"波段＋外資淨額 {latest_row['smart_net']:+.1f}億未同步大買；明日 09:00–09:30 嚴防開高集體倒貨！"
            )

    # 明日 09:00 隔日沖重押倒貨高危 Top 10 名單（v2.0 嚴格純 14 家口徑）
    dump_cands: list[tuple[float, float, dict[str, Any]]] = []
    latest_stock_vip_tags: dict[str, dict[str, Any]] = {}
    for code, sa in latest_stock_agg.items():
        smart_net = round(sa["foreign_net_yi"] + sa["swing_net_yi"], 2)
        dt_net = round(sa["dt_net_yi"], 2)
        dt_pure = round(sa["dt_pure_net_yi"], 2)
        dt_hq = round(sa["dt_hq_net_yi"], 2)
        if sa["swing_net_yi"] >= 0.3:
            vtag, vlbl = "swing_buy", "波段買"
        elif sa["foreign_net_yi"] >= 0.5:
            vtag, vlbl = "foreign_buy", "外資買"
        elif dt_pure >= 0.5 and smart_net <= 0.0:
            vtag, vlbl = "dt_heavy", "隔日沖重押⚠️"
        elif smart_net <= -0.5:
            vtag, vlbl = "smart_sell", "主力賣"
        else:
            vtag, vlbl = "", ""
        latest_stock_vip_tags[code] = {
            "vip_tag": vtag,
            "vip_label": vlbl,
            "smart_net_yi": smart_net,
            "smart_pos_yi": round(sa["smart_pos_yi"], 2),
            "foreign_net_yi": round(sa["foreign_net_yi"], 2),
            "swing_net_yi": round(sa["swing_net_yi"], 2),
            "dt_net_yi": dt_net,
            "dt_pure_net_yi": dt_pure,
            "dt_pure_pos_yi": round(sa["dt_pure_pos_yi"], 2),
            "dt_hq_net_yi": dt_hq,
        }

        meta = st_latest.get(code)
        if not meta:
            continue
        # 硬性閘門：必須至少 1 家純隔日沖分點淨買、純額 >= 0.15 億、成交額 >= 0.5 億
        dt_pure_cnt = int(sa["dt_pure_cnt"])
        dt_pure_sell_cnt = int(sa["dt_pure_sell_cnt"])
        if dt_pure_cnt < 1 or dt_pure < 0.15:
            continue
        tv_yi = float(meta.get("turnover_yi") or 0.0)
        if tv_yi < 0.5:
            continue
        pct = float(meta.get("pct") or 0.0)
        is_lu = bool(meta.get("is_lu"))
        is_broken = bool(meta.get("is_broken"))
        vol_lots = float(meta.get("vol") or 0.0)
        amp_pct = safe_round(safe_float(meta.get("amplitude_pct")), 1)
        dt_pure_share = round(dt_pure / tv_yi * 100.0, 1)
        dt_pure_vol_share = round(sa["dt_pure_net_lots"] / vol_lots * 100.0, 1) if vol_lots > 0 else dt_pure_share
        if not (is_lu or is_broken or pct >= 3.0 or (dt_pure_vol_share >= 8.0 and pct >= 1.5)):
            continue
        # 單點法人異常防呆：非漲停且僅 1 家純分點買進，但 >= 4 家純分點反向賣超（如大型權值對敲）
        if not is_lu and dt_pure_cnt == 1 and dt_pure_sell_cnt >= 4:
            continue

        if smart_net <= 0.0:
            rkey, rlbl = "pure_dt", "💣 純隔日沖孤軍"
            m_smart = 1.25
        elif smart_net >= max(0.3, 0.5 * dt_pure):
            rkey, rlbl = "backed", "🛡️ 波段外資有跟"
            m_smart = 0.75
        else:
            rkey, rlbl = "dt_heavy", "⚠️ 隔日沖偏重"
            m_smart = 1.05

        tier_info = classify_dump_risk_tier(
            dt_pure_vol_share_pct=dt_pure_vol_share,
            smart_net_yi=smart_net,
            dt_pure_net_yi=dt_pure,
            is_lu=is_lu,
            is_broken=is_broken,
            amplitude_pct=amp_pct,
        )

        b_status = 2.8 if is_lu else (1.5 if is_broken else (1.0 if pct >= 5.0 else 0.0))
        rank_score = (
            2.2 * math.log1p(2.5 * dt_pure)
            + 0.22 * min(dt_pure_vol_share, 25.0)
            + b_status
            + 0.65 * min(dt_pure_cnt - 1, 4)
        ) * m_smart

        top_brs = sorted(sa["dt_pure_branches"], key=lambda x: -x[0])[:3]
        dump_cands.append((rank_score, dt_pure_vol_share, {
            "code": code,
            "name": meta.get("name") or sa["name"] or code,
            "sector": meta.get("sector") or code_to_sector.get(code) or "未分類",
            "close": round(float(meta.get("close") or 0.0), 2),
            "pct": round(pct, 2),
            "amplitude_pct": amp_pct,
            "is_lu": is_lu,
            "is_broken": is_broken,
            "turnover_yi": round(tv_yi, 2),
            "dt_cnt": int(sa["dt_cnt"]),
            "dt_pure_cnt": dt_pure_cnt,
            "dt_pure_sell_cnt": dt_pure_sell_cnt,
            "dt_net_lots": int(round(sa["dt_net_lots"])),
            "dt_pure_net_lots": int(round(sa["dt_pure_net_lots"])),
            "dt_net_yi": dt_net,
            "dt_pure_net_yi": dt_pure,
            "dt_hq_net_yi": dt_hq,
            "dt_share_pct": dt_pure_share,
            "dt_pure_share_pct": dt_pure_share,
            "dt_pure_vol_share_pct": dt_pure_vol_share,
            "smart_net_yi": smart_net,
            "risk_tag": rkey,
            "risk_label": rlbl,
            "risk_tier": tier_info["risk_tier"],
            "risk_tier_label": tier_info["risk_tier_label"],
            "tier_reason": tier_info["tier_reason"],
            "score": round(rank_score, 2),
            "top_pure_branches": [f"{b[1]}({b[0]:+.2f}億)" for b in top_brs],
        }))
    dump_cands.sort(key=lambda x: (-x[0], -x[1]))
    dump_watchlist = [x[2] for x in dump_cands[:10]]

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
        "dt_pure_heavy_pctile": dt_pure_heavy_pctile,
        "dt_pure_ov_pctile": dt_pure_ov_pctile,
        "dt_lu_ov_pctile": dt_lu_ov_pctile,
        "dt_pure_lu_ov_pctile": dt_pure_lu_ov_pctile,
        "smart_net_pctile": smart_net_pctile,
        "dt_dump_alert": dt_dump_alert,
        "dt_dump_reason": dt_dump_reason,
        "dump_watchlist": dump_watchlist,
        "sector_battle": {
            "smart_top5": _top_sectors(latest_sector_smart),
            "daytrade_top5": _top_sectors(latest_sector_dt),
        },
        "series": series,
        "latest_sector_flows": {
            sec: {
                "smart_net_yi": round(latest_sector_smart[sec]["net_yi"], 2) if sec in latest_sector_smart else 0.0,
                "smart_pos_yi": round(latest_sector_smart[sec]["pos_yi"], 2) if sec in latest_sector_smart else 0.0,
                "dt_net_yi": round(latest_sector_dt[sec]["net_yi"], 2) if sec in latest_sector_dt else 0.0,
                "dt_pos_yi": round(latest_sector_dt[sec]["pos_yi"], 2) if sec in latest_sector_dt else 0.0,
            }
            for sec in set(latest_sector_smart.keys()) | set(latest_sector_dt.keys())
        },
        "latest_stock_vip_tags": latest_stock_vip_tags,
        "lu_stock_factions": lu_stock_factions,
    }


# ── 6 年歷史相似盤勢鏡像（Historical Twin v2.0：7 維動態子集距離，冰點不空陣列）──
def compute_historical_twins(
    daily_records: list[dict[str, Any]],
    sig_t1_obs: dict[int, list[tuple[float, float, bool, bool]]],
    sig_t3_obs: dict[int, list[tuple[float, bool]]],
    sig_t5_obs: dict[int, list[tuple[float, bool]]],
    exclude_recent_days: int = 20,
    top_k: int = 5,
) -> dict[str, Any]:
    empty_sum = {"count": 0, "avg_t1_lu_ret": None, "avg_t3_lu_ret": None, "avg_t5_lu_ret": None, "t3_win_rate": None, "avg_t3_taiex_pct": None}
    n = len(daily_records)
    last_i = n - 1
    eligible_end = last_i - max(5, exclude_recent_days)
    if eligible_end < 25:
        return {"twins": [], "summary": empty_sum}

    feat_keys = (
        "temp_ema3",
        "temp_ema3_delta_5d",
        "lock_rate",
        "prev_lu_close_ret",
        "pct_ma20",
        "vol_ratio_20d",
        "taiex_vs_ma20_pct",
    )
    target_raw = [safe_float(daily_records[last_i].get(k)) for k in feat_keys]
    active_dims = [d for d, v in enumerate(target_raw) if v is not None]
    if len(active_dims) < 3:
        return {"twins": [], "summary": empty_sum}

    pool: list[tuple[int, list[float | None]]] = []
    for i in range(20, eligible_end + 1):
        vals = [safe_float(daily_records[i].get(k)) for k in feat_keys]
        non_null_overlap = sum(1 for d in active_dims if vals[d] is not None)
        if non_null_overlap >= max(3, len(active_dims) - 1) and i in sig_t3_obs and sig_t3_obs[i]:
            pool.append((i, vals))
    if not pool:
        # 冰點日可能無漲停 T+3 觀察值：放寬為僅看指數後續
        for i in range(20, eligible_end + 1):
            vals = [safe_float(daily_records[i].get(k)) for k in feat_keys]
            if sum(1 for d in active_dims if vals[d] is not None) >= 3:
                pool.append((i, vals))
    if not pool:
        return {"twins": [], "summary": empty_sum}

    means: list[float] = []
    sds: list[float] = []
    for d in range(len(feat_keys)):
        col = [float(v[d]) for _, v in pool if v[d] is not None]
        if col:
            m = sum(col) / len(col)
            sd = math.sqrt(sum((x - m) ** 2 for x in col) / len(col))
            means.append(m)
            sds.append(sd if sd > 1e-6 else 1.0)
        else:
            means.append(0.0)
            sds.append(1.0)

    t_norm = {d: (float(target_raw[d]) - means[d]) / sds[d] for d in active_dims if target_raw[d] is not None}
    scored: list[tuple[float, int]] = []
    for i, v in pool:
        diffs = [((float(v[d]) - means[d]) / sds[d] - t_norm[d]) ** 2 for d in active_dims if v[d] is not None]
        if len(diffs) < 3:
            continue
        # 以平均維度誤差縮放回 sqrt(7) 口徑，確保缺維度日相似度可比
        dist = math.sqrt(sum(diffs) / len(diffs) * len(feat_keys))
        scored.append((dist, i))
    scored.sort(key=lambda kv: kv[0])

    selected: list[tuple[float, int]] = []
    for dist, i in scored:
        if any(abs(i - si) < 5 for _, si in selected):
            continue
        selected.append((dist, i))
        if len(selected) >= top_k:
            break

    twins: list[dict[str, Any]] = []
    t1_list, t3_list, t5_list, t3_idx_list = [], [], [], []
    t3_pos = 0
    for dist, i in selected:
        rec = daily_records[i]
        o1 = sig_t1_obs.get(i, [])
        o3 = sig_t3_obs.get(i, [])
        o5 = sig_t5_obs.get(i, [])
        r1 = round(sum(x[1] for x in o1) / len(o1), 2) if o1 else None
        r3 = round(sum(x[0] for x in o3) / len(o3), 2) if o3 else None
        r5 = round(sum(x[0] for x in o5) / len(o5), 2) if o5 else None
        tc0 = safe_float(rec.get("taiex"))
        tc3 = safe_float(daily_records[i + 3].get("taiex")) if i + 3 < n else None
        tc5 = safe_float(daily_records[i + 5].get("taiex")) if i + 5 < n else None
        idx_t3 = round((tc3 / tc0 - 1.0) * 100.0, 2) if (tc0 and tc3 and tc0 > 0) else None
        idx_t5 = round((tc5 / tc0 - 1.0) * 100.0, 2) if (tc0 and tc5 and tc0 > 0) else None
        if r1 is not None:
            t1_list.append(r1)
        if r3 is not None:
            t3_list.append(r3)
            if r3 > 0:
                t3_pos += 1
        if r5 is not None:
            t5_list.append(r5)
        if idx_t3 is not None:
            t3_idx_list.append(idx_t3)
        twins.append({
            "date": rec["d"],
            "sim_pct": round(100.0 / (1.0 + dist / 2.6), 1),
            "stage": rec["stage"],
            "stage_label": STAGE_META.get(rec["stage"], {}).get("label", rec["stage"]),
            "temp_ema3": rec["temp_ema3"],
            "temp_ema3_delta_5d": rec.get("temp_ema3_delta_5d"),
            "lock_rate": rec["lock_rate"],
            "pct_ma20": rec["pct_ma20"],
            "taiex_vs_ma20_pct": rec.get("taiex_vs_ma20_pct"),
            "t1_lu_ret": r1,
            "t3_lu_ret": r3,
            "t5_lu_ret": r5,
            "t3_taiex_pct": idx_t3,
            "t5_taiex_pct": idx_t5,
        })

    summary = {
        "count": len(twins),
        "avg_t1_lu_ret": round(sum(t1_list) / len(t1_list), 2) if t1_list else None,
        "avg_t3_lu_ret": round(sum(t3_list) / len(t3_list), 2) if t3_list else None,
        "avg_t5_lu_ret": round(sum(t5_list) / len(t5_list), 2) if t5_list else None,
        "t3_win_rate": round(t3_pos / len(t3_list) * 100.0, 1) if t3_list else None,
        "avg_t3_taiex_pct": round(sum(t3_idx_list) / len(t3_idx_list), 2) if t3_idx_list else None,
    }
    return {"twins": twins, "summary": summary}


# ── 總經期權永久增量累積與覆蓋天數（整合官方 index_history）─────────────────
_MACRO_FIELD_DATE_GROUP: dict[str, str] = {
    "taiex": "taiex", "taiexChg": "taiex", "taiexPct": "taiex", "taiexTurnoverYi": "taiex",
    "otc": "otc", "otcChg": "otc", "otcPct": "otc",
    "twseForeignYi": "twseInstTotalYi", "twseTrustYi": "twseInstTotalYi",
    "twseDealerYi": "twseInstTotalYi", "twseDealerSelfYi": "twseInstTotalYi",
    "twseDealerHedgeYi": "twseInstTotalYi", "twseInstTotalYi": "twseInstTotalYi",
    "otcForeignYi": "otcInstTotalYi", "otcTrustYi": "otcInstTotalYi",
    "otcDealerYi": "otcInstTotalYi", "otcDealerSelfYi": "otcInstTotalYi",
    "otcDealerHedgeYi": "otcInstTotalYi", "otcInstTotalYi": "otcInstTotalYi",
    "marginBalYi": "marginBalYi", "marginChgYi": "marginBalYi",
    "marginLots": "marginBalYi", "marginLotsChg": "marginBalYi",
    "shortLots": "marginBalYi", "shortLotsChg": "marginBalYi",
    "txForeignOiNet": "txForeignOiNet", "txTrustOiNet": "txForeignOiNet",
    "txDealerOiNet": "txForeignOiNet", "txForeignOiChg": "txForeignOiNet",
    "txForeignTradeNet": "txForeignOiNet", "txTotalOI": "txForeignOiNet",
    "mtxRetailNet": "mtxRetailRatio", "mtxTotalOI": "mtxRetailRatio", "mtxRetailRatio": "mtxRetailRatio",
    "tmfRetailNet": "mtxRetailRatio", "tmfTotalOI": "mtxRetailRatio", "tmfRetailRatio": "mtxRetailRatio",
    "txoForeignCallOiNet": "txoForeignCallOiNet", "txoForeignCallValYi": "txoForeignCallOiNet",
    "txoForeignPutOiNet": "txoForeignCallOiNet", "txoForeignPutValYi": "txoForeignCallOiNet",
    "pcOiRatio": "pcOiRatio", "pcVolRatio": "pcOiRatio", "callOI": "pcOiRatio", "putOI": "pcOiRatio",
    "top10SpecNearNet": "top10SpecNearNet", "top10SpecNearBuy": "top10SpecNearNet",
    "top10SpecNearSell": "top10SpecNearNet", "top10SpecAllNet": "top10SpecNearNet",
    "top5SpecNearNet": "top10SpecNearNet",
    "usdTwd": "usdTwd", "usdTwdChg": "usdTwd",
}


def merge_macro_archive(existing_path: Path, incoming_macro: dict[str, Any] | None) -> dict[str, Any]:
    """增量合併總經歷史。v2.1 修復：
      1. 不以姊妹站覆蓋既有官方 OpenAPI 精準欄位（僅填補缺值 None）。
      2. 檢核 incoming_macro.field_dates，嚴禁將 latest 中過期沿用（carry-forward）的舊日欄位汙染寫入新交易日。
    """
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
                if v is not None and dst.get(k) is None:
                    dst[k] = v

        latest = incoming_macro.get("latest")
        field_dates = incoming_macro.get("field_dates") if isinstance(incoming_macro.get("field_dates"), dict) else {}
        if isinstance(latest, dict) and latest.get("date"):
            dt = str(latest["date"]).strip()
            dst = days_map.setdefault(dt, {"date": dt})
            for k, v in latest.items():
                if v is None or k == "date":
                    continue
                if dst.get(k) is not None:
                    continue
                if field_dates:
                    anchor = _MACRO_FIELD_DATE_GROUP.get(k, k)
                    f_dt = field_dates.get(anchor)
                    if f_dt is not None and str(f_dt).strip() != dt:
                        continue
                dst[k] = v

    sorted_dates = sorted(days_map.keys())
    return {
        "version": VERSION,
        "updated_at": datetime.now(TZ_TW).isoformat(timespec="seconds"),
        "tmf_launch_date": TMF_LAUNCH_DATE,
        "days_count": len(sorted_dates),
        "date_range": [sorted_dates[0], sorted_dates[-1]] if sorted_dates else [],
        "days": {dt: days_map[dt] for dt in sorted_dates},
    }


def is_taifex_settlement_date(dt_iso: str, trading_dates_set: set[str] | None = None) -> bool:
    """判斷指定交易日是否為台指期月結算日（每月第三個週三，若遇休市順延至次一交易日）。"""
    try:
        d = date.fromisoformat(str(dt_iso))
    except ValueError:
        return False
    first = date(d.year, d.month, 1)
    offset = (2 - first.weekday()) % 7  # 2 = Wednesday
    raw_settle = first + timedelta(days=offset + 14)
    if trading_dates_set:
        cur = raw_settle
        for _ in range(14):
            iso = cur.isoformat()
            if iso in trading_dates_set:
                return iso == dt_iso
            cur += timedelta(days=1)
        return False
    cur = raw_settle
    while cur.weekday() >= 5 or cur.isoformat() in TW_MARKET_HOLIDAYS:
        cur += timedelta(days=1)
    return cur == d


def compute_retail_eq_metrics(row: dict[str, Any] | None) -> dict[str, float | None]:
    """計算小台＋0.2×微台散戶綜合當量（MTX + 0.2×TMF；僅於 TMF 起日後雙欄位齊備時計算，絕不造假）。"""
    if not isinstance(row, dict):
        return {"retailEqNet": None, "retailEqTotalOI": None, "retailEqRatio": None, "tmfEqSharePct": None}
    mtx_net = safe_float(row.get("mtxRetailNet"))
    mtx_oi = safe_float(row.get("mtxTotalOI"))
    tmf_net = safe_float(row.get("tmfRetailNet"))
    tmf_oi = safe_float(row.get("tmfTotalOI"))
    if mtx_net is None or mtx_oi is None or mtx_oi <= 0 or tmf_net is None or tmf_oi is None or tmf_oi <= 0:
        return {"retailEqNet": None, "retailEqTotalOI": None, "retailEqRatio": None, "tmfEqSharePct": None}
    eq_net = mtx_net + 0.2 * tmf_net
    eq_oi = mtx_oi + 0.2 * tmf_oi
    if eq_oi <= 0:
        return {"retailEqNet": None, "retailEqTotalOI": None, "retailEqRatio": None, "tmfEqSharePct": None}
    return {
        "retailEqNet": round(eq_net, 1),
        "retailEqTotalOI": round(eq_oi, 1),
        "retailEqRatio": round(eq_net / eq_oi * 100.0, 2),
        "tmfEqSharePct": round((0.2 * tmf_oi) / eq_oi * 100.0, 1),
    }


def compute_futures_slopes(
    days_map: dict[str, dict[str, Any]],
    sorted_dates: list[str],
    settle_dates: set[str],
    window: int = 5,
) -> dict[str, Any]:
    """計算期貨 5 日斜率並標註是否跨月結算日（防結算換約 OI 驟降假減倉汙染判讀）。"""
    if len(sorted_dates) < 2:
        return {"crosses_settlement": False, "settlement_dates_in_win": [], "latest_is_settlement": False, "metrics": {}}
    tail_dates = sorted_dates[-(window + 1):]
    settle_in_win = [d for d in tail_dates[1:] if d in settle_dates]
    crosses = len(settle_in_win) > 0
    latest_dt = sorted_dates[-1]
    latest_is_settle = latest_dt in settle_dates

    # 結算後乾淨基準日：若近 5 日跨結算，改以最近結算日收盤作為換約後基準，避免把結算減倉算成方向訊號
    clean_base_dt = settle_in_win[-1] if (crosses and settle_in_win[-1] != latest_dt) else tail_dates[0]

    def _get_val(dt: str, field: str) -> float | None:
        r = days_map.get(dt) or {}
        if field == "retailEqRatio":
            return compute_retail_eq_metrics(r)["retailEqRatio"]
        return safe_float(r.get(field))

    metrics: dict[str, Any] = {}
    for field in ("txForeignOiNet", "mtxRetailRatio", "tmfRetailRatio", "retailEqRatio"):
        cur_v = _get_val(latest_dt, field)
        raw_base_v = _get_val(tail_dates[0], field)
        clean_base_v = _get_val(clean_base_dt, field)
        raw_d5 = round(cur_v - raw_base_v, 2) if (cur_v is not None and raw_base_v is not None) else None
        clean_d = round(cur_v - clean_base_v, 2) if (cur_v is not None and clean_base_v is not None and clean_base_dt != latest_dt) else None
        metrics[field] = {
            "latest": safe_round(cur_v, 2),
            "raw_5d_chg": raw_d5,
            "clean_post_settle_chg": clean_d if crosses else raw_d5,
            "clean_base_date": clean_base_dt if crosses else tail_dates[0],
        }
    return {
        "latest_date": latest_dt,
        "latest_is_settlement": latest_is_settle,
        "crosses_settlement": crosses,
        "settlement_dates_in_win": settle_in_win,
        "metrics": metrics,
    }


def summarize_macro_coverage(
    archive: dict[str, Any],
    official_index_days: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    days_map = archive.get("days") or {}
    off_map = official_index_days or {}
    all_dates = sorted(set(days_map.keys()) | set(off_map.keys()))
    sorted_mac = sorted(days_map.keys())

    tracked = [
        ("taiex", "加權指數", "taiex_c"),
        ("otc", "櫃買指數", "otc_c"),
        ("twseInstTotalYi", "上市三大法人金額", None),
        ("txForeignOiNet", "外資台指期未平倉", None),
        ("top10SpecNearNet", "十大特定法人近月", None),
        ("txoForeignCallValYi", "外資選擇權 Call/Put", None),
        ("mtxRetailRatio", "小台散戶多空比", None),
        ("tmfRetailRatio", "微台散戶多空比", None),
        ("retailEqRatio", "大小微台綜合散戶比", None),
        ("pcOiRatio", "選擇權 P/C Ratio", None),
        ("marginBalYi", "大盤融資餘額", None),
        ("twseMaintRatio", "上市融資維持率", None),
        ("otcMaintRatio", "上櫃融資維持率", None),
        ("sblBalanceLots", "外資借券賣出餘額", None),
    ]
    coverage: dict[str, dict[str, Any]] = {}
    for field, label, off_key in tracked:
        if off_key:
            valid = []
            for dt in all_dates:
                v = safe_float((off_map.get(dt) or {}).get(off_key))
                if v is None:
                    v = safe_float((days_map.get(dt) or {}).get(field))
                if v is not None and v > 0:
                    valid.append(v)
        elif field == "retailEqRatio":
            valid = [
                v for dt in sorted_mac
                if dt >= TMF_LAUNCH_DATE and (v := compute_retail_eq_metrics(days_map[dt])["retailEqRatio"]) is not None
            ]
        else:
            valid = [v for dt in sorted_mac if (v := safe_float(days_map[dt].get(field))) is not None]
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
        "total_days": len(sorted_mac),
        "date_range": archive.get("date_range", []),
        "fields": coverage,
    }


def compute_open_gap_stats(index_rows: list[dict[str, Any]], source_label: str) -> dict[str, Any]:
    buckets: dict[str, list[tuple[float, float]]] = {"gap_up_10": [], "gap_up_15": [], "gap_dn_10": []}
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
        return {
            "n": n,
            "black_k_rate": round(sum(1 for intra, _ in pairs if intra < 0) / n * 100.0, 1),
            "red_k_rate": round(sum(1 for intra, _ in pairs if intra > 0) / n * 100.0, 1),
            "fade_1pct_rate": round(sum(1 for intra, _ in pairs if intra <= -1.0) / n * 100.0, 1),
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


# ── 2026–2027 台股與美股重大事件避雷日曆 ────────────────────────────────────
def _is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in TW_MARKET_HOLIDAYS


def _next_trading_day(d: date) -> date:
    cur = d
    while not _is_trading_day(cur):
        cur += timedelta(days=1)
    return cur


def _last_trading_day_of_month(yr: int, mo: int) -> date:
    cur = date(yr, mo, calendar.monthrange(yr, mo)[1])
    while not _is_trading_day(cur):
        cur -= timedelta(days=1)
    return cur


def _nth_weekday(yr: int, mo: int, weekday: int, nth: int) -> date:
    first = date(yr, mo, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + (nth - 1) * 7)


def trading_days_between(start_iso: str, end_iso: str) -> int:
    d0 = date.fromisoformat(start_iso)
    d1 = date.fromisoformat(end_iso)
    if d0 == d1:
        return 0
    step = 1 if d1 > d0 else -1
    cur, cnt = d0, 0
    while cur != d1:
        cur += timedelta(days=step)
        if _is_trading_day(cur):
            cnt += step
    return cnt


def build_event_calendar(years: tuple[int, ...] = (2026, 2027)) -> list[dict[str, str]]:
    events: list[dict[str, str]] = []
    for yr in years:
        for mo in range(1, 13):
            raw_settle = _nth_weekday(yr, mo, 2, 3)  # 3rd Wednesday
            settle = _next_trading_day(raw_settle)
            note = "13:30結算震盪" + ("（順延）" if settle != raw_settle else "")
            events.append({"date": settle.isoformat(), "type": "futures_settlement", "title": f"{mo}月台指期結算", "note": note, "severity": "high"})

            rev_dt = _next_trading_day(date(yr, mo, 10))
            prev_mo = 12 if mo == 1 else mo - 1
            events.append({"date": rev_dt.isoformat(), "type": "revenue", "title": f"{prev_mo}月營收截止", "note": "績優與爆雷分化", "severity": "medium"})

            q_deadlines = {3: (31, f"{yr - 1}年報截止"), 5: (15, f"{yr} Q1財報截止"), 8: (14, f"{yr} Q2財報截止"), 11: (14, f"{yr} Q3財報截止")}
            if mo in q_deadlines:
                dd, title = q_deadlines[mo]
                events.append({"date": _next_trading_day(date(yr, mo, dd)).isoformat(), "type": "earnings", "title": title, "note": "留意三率爆雷股", "severity": "high"})

            if mo in (2, 5, 8, 11):
                events.append({"date": _last_trading_day_of_month(yr, mo).isoformat(), "type": "msci", "title": f"MSCI {mo}月調整生效", "note": "13:25尾盤爆量甩尾", "severity": "high"})

    for ndt, note in US_NFP_DATES_TW:
        if int(ndt[:4]) in years:
            events.append({"date": ndt, "type": "us_nfp", "title": "美國非農就業", "note": note, "severity": "medium"})

    for qdt, title, note in US_QUAD_WITCHING_DATES:
        if int(qdt[:4]) in years:
            events.append({"date": qdt, "type": "us_quad_witching", "title": title, "note": note, "severity": "high"})

    for fdt in FOMC_DATES_TW:
        if int(fdt[:4]) in years:
            events.append({"date": fdt, "type": "fomc", "title": "美國FOMC利率決議", "note": "凌晨公布，留意外資美債波動", "severity": "high"})

    for cdt in US_CPI_DATES_TW:
        if int(cdt[:4]) in years:
            events.append({"date": cdt, "type": "us_cpi", "title": "美國CPI物價指數", "note": "晚間公布，牽動科技股殖利率", "severity": "high"})

    for hdt in sorted(TW_MARKET_HOLIDAYS):
        if int(hdt[:4]) in years:
            events.append({"date": hdt, "type": "holiday", "title": f"休市：{TW_HOLIDAY_NAMES.get(hdt, '國定假日')}", "note": "節前留意丙種與隔日沖降槓桿", "severity": "info"})

    events.sort(key=lambda e: (e["date"], {"high": 0, "medium": 1, "info": 2}.get(e["severity"], 3)))
    return events


# ── 資料讀取層（Raw fallback 自 2019-01 起算）───────────────────────────────
def _read_json_local_or_raw(local_path: Path | None, raw_url: str, is_gzip: bool = False) -> Any | None:
    if local_path is not None and local_path.exists():
        try:
            if is_gzip:
                with gzip.open(local_path, "rt", encoding="utf-8") as fp:
                    return json.load(fp)
            return json.loads(local_path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[WARN] Failed reading local {local_path}: {exc}")
    if requests is None:
        return None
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
    days_raw: dict[str, list[list[Any]]] = {}
    cols: list[str] = [
        "code", "name", "market", "o", "h", "l", "c", "vol",
        "f", "t", "d", "inst", "mb_chg", "sb_chg", "dt_lots", "dt_ratio",
    ]
    hdir = (lab_dir / "data" / "history") if lab_dir else None
    if hdir and hdir.exists():
        for f in sorted(hdir.glob("20*.json.gz")):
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

    now = datetime.now(TZ_TW)
    yr, mo = 2019, 1
    if requests is None:
        return sorted(days_raw.keys()), days_raw, cols
    session = requests.Session()
    while (yr, mo) <= (now.year, now.month):
        ym = f"{yr:04d}-{mo:02d}"
        try:
            r = session.get(f"{RAW_LAB_BASE}/data/history/{ym}.json.gz", headers=HEADERS, timeout=20)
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
    merged: dict[str, dict[str, Any]] = {}
    for lp, url, gz in (
        ((lab_dir / "data" / "archive_sync" / "broker_history.json.gz") if lab_dir else None, f"{RAW_LAB_BASE}/data/archive_sync/broker_history.json.gz", True),
        ((lab_dir / "data" / "archive_sync" / "daily_cache.json.gz") if lab_dir else None, f"{RAW_LAB_BASE}/data/archive_sync/daily_cache.json.gz", True),
    ):
        obj = _read_json_local_or_raw(lp, url, is_gzip=gz)
        for dt, val in ((obj or {}).get("days") or {}).items():
            if isinstance(val, dict) and val.get("branches"):
                merged[str(dt)] = val

    sc_br = _read_json_local_or_raw(
        (screener_dir / "data" / "brokers.json") if screener_dir else None,
        f"{RAW_SCREENER_BASE}/data/brokers.json",
    )
    if isinstance(sc_br, dict) and sc_br.get("trade_date") and sc_br.get("branches"):
        merged[str(sc_br["trade_date"])] = {"trade_date": str(sc_br["trade_date"]), "branches": sc_br["branches"]}
    return merged


def splice_index_series(
    dates: list[str],
    official_days: dict[str, dict[str, Any]],
    macro_days: dict[str, dict[str, Any]],
    eqw_all: list[float],
    eqw_twse: list[float],
    eqw_otc: list[float],
) -> tuple[list[dict[str, Any]], str]:
    rows: list[dict[str, Any]] = []
    real_t_cnt = 0
    real_o_cnt = 0
    for dt in dates:
        off = official_days.get(dt) or {}
        mac = macro_days.get(dt) or {}
        t_c = safe_float(off.get("taiex_c")) or safe_float(mac.get("taiex"))
        o_c = safe_float(off.get("otc_c")) or safe_float(mac.get("otc"))
        if t_c is not None and t_c > 0:
            real_t_cnt += 1
        if o_c is not None and o_c > 0:
            real_o_cnt += 1
        rows.append({
            "d": dt,
            "o": safe_float(off.get("taiex_o")),
            "h": safe_float(off.get("taiex_h")),
            "l": safe_float(off.get("taiex_l")),
            "c": t_c,
            "pct": safe_float(off.get("taiex_pct")) or safe_float(mac.get("taiexPct")),
            "twse_turnover_yi": safe_float(off.get("twse_turnover_yi")) or safe_float(mac.get("taiexTurnoverYi")),
            "otc_c": o_c,
            "otc_pct": safe_float(off.get("otc_pct")) or safe_float(mac.get("otcPct")),
            "real_t": t_c is not None and t_c > 0,
            "real_o": o_c is not None and o_c > 0,
        })

    first_t = next((i for i, r in enumerate(rows) if r["real_t"]), None)
    if first_t is not None and eqw_twse[first_t] > 0:
        scale = rows[first_t]["c"] / eqw_twse[first_t]
        for i, r in enumerate(rows):
            if r["c"] is None:
                r["c"] = round(eqw_twse[i] * scale, 2)
    elif first_t is None:
        for i, r in enumerate(rows):
            r["c"] = round(eqw_twse[i], 2)

    first_o = next((i for i, r in enumerate(rows) if r["real_o"]), None)
    if first_o is not None and eqw_otc[first_o] > 0:
        scale = rows[first_o]["otc_c"] / eqw_otc[first_o]
        for i, r in enumerate(rows):
            if r["otc_c"] is None:
                r["otc_c"] = round(eqw_otc[i] * scale, 2)
    elif first_o is None:
        for i, r in enumerate(rows):
            r["otc_c"] = round(eqw_otc[i], 2)

    for i, r in enumerate(rows):
        if r["pct"] is None and i > 0 and rows[i - 1]["c"] and rows[i - 1]["c"] > 0:
            r["pct"] = round((r["c"] - rows[i - 1]["c"]) / rows[i - 1]["c"] * 100.0, 2)
        if r["otc_pct"] is None and i > 0 and rows[i - 1]["otc_c"] and rows[i - 1]["otc_c"] > 0:
            r["otc_pct"] = round((r["otc_c"] - rows[i - 1]["otc_c"]) / rows[i - 1]["otc_c"] * 100.0, 2)

    n = len(dates)
    if n > 0 and real_t_cnt >= n * 0.95 and real_o_cnt >= n * 0.95:
        src = "official_twse_tpex"
    elif real_t_cnt > 0 or real_o_cnt > 0:
        src = "hybrid_macro_eqw"
    else:
        src = "synthetic_eqw"
    return rows, src


# ── v2.0 擴充：基本面 API 微標籤、借券水位、美股條件矩陣、25 次題材、鎖漲溢價對照 ──
def load_fundamental_api(fund_dir: Path | None) -> tuple[dict[str, tuple[int, int, float | None]], dict[str, Any]]:
    """唯讀載入第 4 站 tw-fundamental-lab/data/api/fundamental_api.json。"""
    obj = _read_json_local_or_raw(
        (fund_dir / "data" / "api" / "fundamental_api.json") if fund_dir else None,
        f"{RAW_FUND_BASE}/data/api/fundamental_api.json",
    )
    if not isinstance(obj, dict) or not isinstance(obj.get("s"), dict):
        return {}, {"trade_date": None, "stocks": 0}
    cols = obj.get("cols") or ["vm", "vp", "rm", "ry"]
    i_vm = cols.index("vm") if "vm" in cols else 0
    i_rm = cols.index("rm") if "rm" in cols else 2
    i_ry = cols.index("ry") if "ry" in cols else 3
    fmap: dict[str, tuple[int, int, float | None]] = {}
    for code, row in obj["s"].items():
        if not isinstance(row, list) or len(row) <= max(i_vm, i_rm):
            continue
        vm = safe_float(row[i_vm])
        rm = safe_float(row[i_rm])
        ry = safe_float(row[i_ry]) if len(row) > i_ry else None
        if vm is None:
            continue
        fmap[str(code).strip()] = (int(vm) // 10, int(rm or 0), safe_round(ry, 1))
    return fmap, {"trade_date": obj.get("trade_date"), "stocks": len(fmap)}


def attach_fundamental_tags(
    items: list[dict[str, Any]],
    fund_map: dict[str, tuple[int, int, float | None]],
) -> list[dict[str, Any]]:
    """為清單項目掛載精簡基本面 3 欄：fv (定性碼 1..5)、frm (排雷 bitmask)、fry (營收 YoY%)。"""
    if not fund_map:
        return items
    for it in items:
        code = str(it.get("code") or "").strip()
        meta = fund_map.get(code)
        if meta is not None:
            it["fv"] = meta[0]
            it["frm"] = meta[1]
            it["fry"] = meta[2]
    return items


def load_sbl_daily_totals(lab_dir: Path | None) -> dict[str, dict[str, int]]:
    """唯讀彙總 tw-backtest-lab/data/archive_sync/sbl_history.json.gz 全市場借券賣出餘額。"""
    obj = _read_json_local_or_raw(
        (lab_dir / "data" / "archive_sync" / "sbl_history.json.gz") if lab_dir else None,
        f"{RAW_LAB_BASE}/data/archive_sync/sbl_history.json.gz",
        is_gzip=True,
    )
    if not isinstance(obj, dict) or not isinstance(obj.get("days"), dict):
        return {}
    cols = obj.get("cols") or []
    if "sblBalance" not in cols:
        return {}
    i_bal = cols.index("sblBalance")
    i_chg = cols.index("sblChg") if "sblChg" in cols else -1
    i_sell = cols.index("sblSell") if "sblSell" in cols else -1
    i_ret = cols.index("sblReturn") if "sblReturn" in cols else -1
    out: dict[str, dict[str, int]] = {}
    for dt, day_stocks in obj["days"].items():
        if not isinstance(day_stocks, dict):
            continue
        tot_bal = tot_chg = tot_sell = tot_ret = 0
        valid_cnt = 0
        for row in day_stocks.values():
            if not isinstance(row, list) or len(row) <= i_bal:
                continue
            bal = safe_float(row[i_bal])
            if bal is None:
                continue
            valid_cnt += 1
            tot_bal += int(round(bal))
            if 0 <= i_chg < len(row) and row[i_chg] is not None:
                tot_chg += int(round(safe_float(row[i_chg], 0.0) or 0.0))
            if 0 <= i_sell < len(row) and row[i_sell] is not None:
                tot_sell += int(round(safe_float(row[i_sell], 0.0) or 0.0))
            if 0 <= i_ret < len(row) and row[i_ret] is not None:
                tot_ret += int(round(safe_float(row[i_ret], 0.0) or 0.0))
        if valid_cnt >= 500:
            out[str(dt)] = {
                "sblBalanceLots": tot_bal,
                "sblChgLots": tot_chg,
                "sblSellLots": tot_sell,
                "sblReturnLots": tot_ret,
            }
    return out


def summarize_sbl_streak(days_map: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """彙整全市場外資借券賣出餘額水位與連續回補／加空天數（未滿 60 日不算百分位）。"""
    rows: list[tuple[str, float, float, float | None, float | None]] = []
    for dt in sorted(days_map.keys()):
        d = days_map[dt]
        bal = safe_float(d.get("sblBalanceLots"))
        if bal is None:
            continue
        chg = safe_float(d.get("sblChgLots"), 0.0) or 0.0
        rows.append((dt, bal, chg, safe_float(d.get("sblSellLots")), safe_float(d.get("sblReturnLots"))))
    n = len(rows)
    if n == 0:
        return {
            "valid_days": 0, "latest_date": None, "latest_balance_lots": None, "latest_chg_lots": None,
            "latest_sell_lots": None, "latest_return_lots": None,
            "streak_dir": "flat", "streak_days": 0, "pctile_ready": False, "pctile": None, "tail": [],
        }
    last_dt, last_bal, last_chg, last_sell, last_ret = rows[-1]
    s_dir = "cover" if last_chg < 0 else ("short" if last_chg > 0 else "flat")
    streak = 0
    if s_dir != "flat":
        for _, _, chg, _, _ in reversed(rows):
            if (s_dir == "cover" and chg < 0) or (s_dir == "short" and chg > 0):
                streak += 1
            else:
                break
    pctile = percentile_rank([r[1] for r in rows], last_bal) if n >= 60 else None
    return {
        "valid_days": n,
        "latest_date": last_dt,
        "latest_balance_lots": int(round(last_bal)),
        "latest_chg_lots": int(round(last_chg)),
        "latest_sell_lots": int(round(last_sell)) if last_sell is not None else None,
        "latest_return_lots": int(round(last_ret)) if last_ret is not None else None,
        "streak_dir": s_dir,
        "streak_days": streak,
        "pctile_ready": n >= 60,
        "pctile": pctile,
        "tail": [{"d": dt, "bal": int(round(b)), "chg": int(round(c))} for dt, b, c, _, _ in rows[-30:]],
    }


TEMP_STATE_3_META: dict[str, dict[str, str]] = {
    "low": {"key": "low", "label": "低檔（冰點/啟動）", "short": "低檔"},
    "mid": {"key": "mid", "label": "中段（主升）", "short": "中段"},
    "high": {"key": "high", "label": "高檔（高潮/退潮）", "short": "高檔"},
}

US_SCENARIO_2D_META: list[tuple[str, str]] = [
    ("us_surge", "美股大漲"),
    ("us_flat", "美股震盪"),
    ("us_drop", "美股大跌"),
    ("tsm_bleed", "TSM領漲抽血"),
]


def map_temp_state_3(stage: str | None) -> str:
    """將 5 階段情緒週期歸併為 3 態（低檔：冰點/啟動、中段：主升、高檔：高潮/退潮）。"""
    st = str(stage or "").strip()
    if st in ("ice", "startup"):
        return "low"
    if st == "main_rally":
        return "mid"
    if st in ("climax", "ebb"):
        return "high"
    return "mid"


def compute_us_window_return(
    sym_map: dict[str, tuple[float | None, float | None, float | None]],
    us_dates_in_window: list[str],
) -> float | None:
    """計算台股休市期間所有美股交易日（d_prev <= u < d_cur）之幾何累計報酬 (%)。"""
    if not us_dates_in_window:
        return None
    prod = 1.0
    valid_cnt = 0
    for u in us_dates_in_window:
        bar = sym_map.get(u)
        if bar is None or bar[2] is None:
            continue
        prod *= (1.0 + float(bar[2]) / 100.0)
        valid_cnt += 1
    if valid_cnt == 0:
        return None
    return round((prod - 1.0) * 100.0, 3)


def classify_us_scenario_2d(
    sox_pct: float | None,
    tsm_pct: float | None,
    ixic_pct: float | None = None,
) -> str:
    """將隔夜（或連假累計）美股表現歸類為 2D 矩陣主情境。"""
    if tsm_pct is not None and ixic_pct is not None and tsm_pct >= 2.0 and (tsm_pct - ixic_pct) >= 1.0:
        return "tsm_bleed"
    if (sox_pct is not None and sox_pct >= 1.5) or (tsm_pct is not None and tsm_pct >= 2.0):
        return "us_surge"
    if (sox_pct is not None and sox_pct <= -1.5) or (tsm_pct is not None and tsm_pct <= -2.0):
        return "us_drop"
    return "us_flat"


def evaluate_premarket_bleed_warning(
    temp_state_3: str,
    sox_pct: float | None,
    tsm_pct: float | None,
    ixic_pct: float | None = None,
) -> dict[str, Any]:
    """判斷是否觸發『高檔＋美股大漲（尤其 TSM ADR 強於大盤）』拉積盤抽血預警。"""
    tsm_vs_ixic = round(tsm_pct - ixic_pct, 2) if (tsm_pct is not None and ixic_pct is not None) else None
    is_high = temp_state_3 == "high"
    us_big_up = (sox_pct is not None and sox_pct >= 1.5) or (tsm_pct is not None and tsm_pct >= 2.0)
    tsm_outperform = (tsm_pct is not None and tsm_pct >= 2.0) and (tsm_vs_ixic is None or tsm_vs_ixic >= 1.0)

    if is_high and tsm_outperform:
        diff_txt = f"（領先那指 {tsm_vs_ixic:+.2f}pp）" if tsm_vs_ixic is not None else ""
        return {
            "active": True,
            "level": "danger",
            "tsm_outperform": True,
            "tsm_vs_ixic_pct": tsm_vs_ixic,
            "title": "🚨 慎防拉積盤抽血／昨日漲停開高減碼",
            "detail": f"台股水溫處高檔（高潮/退潮）且昨夜 TSM ADR 大漲 {tsm_pct:+.2f}%{diff_txt}，易現權值吸金抽血中小型；昨日漲停股開高宜分批減碼落袋，嚴防開高悶殺！",
        }
    if is_high and us_big_up:
        return {
            "active": True,
            "level": "warning",
            "tsm_outperform": False,
            "tsm_vs_ixic_pct": tsm_vs_ixic,
            "title": "⚠️ 高檔逢美股大漲：慎防拉積盤抽血／昨日漲停開高減碼",
            "detail": f"台股水溫已處高檔（高潮/退潮）且美股強攻（費半 {sox_pct:+.2f}%），早盤跳空易伴隨隔日沖與獲利盤調節，昨日漲停開高以減碼控倉為主。",
        }
    return {
        "active": False,
        "level": "none",
        "tsm_outperform": bool(tsm_outperform),
        "tsm_vs_ixic_pct": tsm_vs_ixic,
        "title": "",
        "detail": "",
    }


def compute_us_conditional_matrix(
    us_obj: dict[str, Any] | None,
    daily_records: list[dict[str, Any]],
    idx_rows: list[dict[str, Any]],
    latest_us_market: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """以真實 6+ 年美股日線對齊台股，採『台股休市期間多日美股幾何累計報酬』計算 1D + 2D(水溫3態×美股) 條件勝率矩陣。"""
    empty_out = {
        "available": False, "us_span": [], "us_days": 0, "matched_tw_days": 0,
        "multi_bar_holiday_days": 0, "skipped_us_holiday_days": 0,
        "buckets": [], "temp_x_us_matrix": None, "overnight_hint": None,
    }
    if not isinstance(us_obj, dict) or not isinstance(us_obj.get("data"), dict):
        return empty_out
    udata = us_obj["data"]

    def _sym_map(sym: str) -> dict[str, tuple[float | None, float | None, float | None]]:
        m: dict[str, tuple[float | None, float | None, float | None]] = {}
        for r in udata.get(sym) or []:
            if isinstance(r, list) and len(r) >= 4 and r[0]:
                m[str(r[0])] = (safe_float(r[1]), safe_float(r[2]), safe_float(r[3]))
        return m

    sox_m = _sym_map("^SOX")
    tsm_m = _sym_map("TSM")
    ixic_m = _sym_map("^IXIC")
    vix_m = _sym_map("^VIX")
    us_dates = sorted(sox_m.keys())
    if len(us_dates) < 60:
        return empty_out

    matched: list[dict[str, Any]] = []
    multi_bar_holiday_days = 0
    skipped_us_holiday_days = 0
    n_tw = len(daily_records)
    first_us_dt = us_dates[0]

    for i in range(1, n_tw):
        d_prev = daily_records[i - 1]["d"]
        d_tw = daily_records[i]["d"]
        prev_c = safe_float(idx_rows[i - 1].get("c"))
        o = safe_float(idx_rows[i].get("o"))
        c = safe_float(idx_rows[i].get("c"))
        if not prev_c or not o or not c or prev_c <= 0 or o <= 0:
            continue
        # 嚴格對齊：台股前一日收盤後至當日開盤前之所有美股交易日 [d_prev, d_tw)
        lo = bisect.bisect_left(us_dates, d_prev)
        hi = bisect.bisect_left(us_dates, d_tw)
        u_win = us_dates[lo:hi]
        if not u_win:
            if d_prev >= first_us_dt:
                skipped_us_holiday_days += 1
            continue
        d_us_last = u_win[-1]
        if (date.fromisoformat(d_tw) - date.fromisoformat(d_us_last)).days > 5:
            continue
        sox_pct = compute_us_window_return(sox_m, u_win)
        if sox_pct is None:
            continue
        if len(u_win) >= 2:
            multi_bar_holiday_days += 1
        tsm_pct = compute_us_window_return(tsm_m, u_win)
        ixic_pct = compute_us_window_return(ixic_m, u_win)
        vix_c = vix_m[d_us_last][1] if d_us_last in vix_m else None

        gap_pct = (o - prev_c) / prev_c * 100.0
        intra_pct = (c - o) / o * 100.0
        close_pct = (c - prev_c) / prev_c * 100.0
        otc_pct = safe_float(idx_rows[i].get("otc_pct"))
        otc_vs_taiex = (otc_pct - close_pct) if otc_pct is not None else None
        t1_ret = safe_float(daily_records[i + 1].get("prev_lu_close_ret")) if i + 1 < n_tw else None
        t1_win = safe_float(daily_records[i + 1].get("prev_lu_win_rate")) if i + 1 < n_tw else None
        # 零前瞻偏誤：盤前 08:30 僅已知前一日（i-1）收盤水溫階段
        prev_stage = daily_records[i - 1].get("stage")
        matched.append({
            "d": d_tw,
            "us_bars": len(u_win),
            "temp3": map_temp_state_3(prev_stage),
            "sox": sox_pct, "tsm": tsm_pct, "ixic": ixic_pct, "vix": vix_c,
            "gap": gap_pct, "intra": intra_pct, "close": close_pct,
            "otc_vs_taiex": otc_vs_taiex,
            "lu": float(daily_records[i].get("lu") or 0),
            "prev_lu_close": safe_float(daily_records[i].get("prev_lu_close_ret")),
            "prev_lu_stifle": safe_float(daily_records[i].get("prev_lu_stifle_rate")),
            "t1_ret": t1_ret, "t1_win": t1_win,
        })

    if not matched:
        return empty_out

    bucket_defs = [
        ("baseline", "全樣本基準", lambda r: True),
        ("sox_up_25", "費半 ≥ +2.5%", lambda r: r["sox"] >= 2.5),
        ("sox_up_10", "費半 +1.0%～+2.5%", lambda r: 1.0 <= r["sox"] < 2.5),
        ("sox_flat", "費半 -1.0%～+1.0%", lambda r: -1.0 < r["sox"] < 1.0),
        ("sox_dn_10", "費半 -2.5%～-1.0%", lambda r: -2.5 < r["sox"] <= -1.0),
        ("sox_dn_25", "費半 ≤ -2.5%", lambda r: r["sox"] <= -2.5),
        ("tsm_up_30", "TSM ADR ≥ +3%", lambda r: r["tsm"] is not None and r["tsm"] >= 3.0),
        ("tsm_dn_30", "TSM ADR ≤ -3%", lambda r: r["tsm"] is not None and r["tsm"] <= -3.0),
        ("vix_low_15", "VIX < 15（平靜）", lambda r: r["vix"] is not None and r["vix"] < 15.0),
        ("vix_high_25", "VIX ≥ 25（恐慌）", lambda r: r["vix"] is not None and r["vix"] >= 25.0),
        ("sox_up2_vix_lo20", "費半≥+2% 且 VIX<20", lambda r: r["sox"] >= 2.0 and r["vix"] is not None and r["vix"] < 20.0),
        ("sox_dn2_vix_lo20", "費半≤-2% 且 VIX<20", lambda r: r["sox"] <= -2.0 and r["vix"] is not None and r["vix"] < 20.0),
        ("sox_dn2_vix_hi25", "費半≤-2% 且 VIX≥25", lambda r: r["sox"] <= -2.0 and r["vix"] is not None and r["vix"] >= 25.0),
    ]

    def _avg(vals: list[float], nd: int = 2) -> float | None:
        return round(sum(vals) / len(vals), nd) if vals else None

    buckets: list[dict[str, Any]] = []
    bucket_map: dict[str, dict[str, Any]] = {}
    for bkey, label, pred in bucket_defs:
        sub = [r for r in matched if pred(r)]
        n = len(sub)
        b_obj = {
            "key": bkey, "label": label, "n": n, "low_sample": n < LOW_SAMPLE_THRESHOLD,
            "avg_gap": _avg([r["gap"] for r in sub]),
            "black_k_rate": round(sum(1 for r in sub if r["intra"] < 0) / n * 100.0, 1) if n else None,
            "fade_1pct_rate": round(sum(1 for r in sub if r["intra"] <= -1.0) / n * 100.0, 1) if n else None,
            "day_up_rate": round(sum(1 for r in sub if r["close"] > 0) / n * 100.0, 1) if n else None,
            "avg_lu": _avg([r["lu"] for r in sub], 1),
            "prev_lu_close": _avg([r["prev_lu_close"] for r in sub if r["prev_lu_close"] is not None]),
            "prev_lu_stifle": _avg([r["prev_lu_stifle"] for r in sub if r["prev_lu_stifle"] is not None], 1),
            "t1_lu_ret": _avg([r["t1_ret"] for r in sub if r["t1_ret"] is not None]),
            "t1_lu_win_rate": _avg([r["t1_win"] for r in sub if r["t1_win"] is not None], 1),
        }
        buckets.append(b_obj)
        bucket_map[bkey] = b_obj

    # v2.1 二維「台股水溫 3 態 × 隔夜美股情境」條件勝率矩陣
    scen_preds = {
        "us_surge": lambda r: r["sox"] >= 1.5 or (r["tsm"] is not None and r["tsm"] >= 2.0),
        "us_flat": lambda r: (not (r["sox"] >= 1.5 or (r["tsm"] is not None and r["tsm"] >= 2.0)))
                             and (not (r["sox"] <= -1.5 or (r["tsm"] is not None and r["tsm"] <= -2.0))),
        "us_drop": lambda r: r["sox"] <= -1.5 or (r["tsm"] is not None and r["tsm"] <= -2.0),
        "tsm_bleed": lambda r: r["tsm"] is not None and r["ixic"] is not None and r["tsm"] >= 2.0 and (r["tsm"] - r["ixic"]) >= 1.0,
    }
    cells_2d: list[dict[str, Any]] = []
    cell_2d_map: dict[tuple[str, str], dict[str, Any]] = {}
    for t3_key in ("low", "mid", "high"):
        t3_sub = [r for r in matched if r["temp3"] == t3_key]
        for sc_key, sc_label in US_SCENARIO_2D_META:
            pred = scen_preds[sc_key]
            sub = [r for r in t3_sub if pred(r)]
            n = len(sub)
            c_obj = {
                "temp_state": t3_key,
                "temp_label": TEMP_STATE_3_META[t3_key]["label"],
                "us_scenario": sc_key,
                "us_label": sc_label,
                "n": n,
                "low_sample": n < LOW_SAMPLE_THRESHOLD,
                "avg_gap": _avg([r["gap"] for r in sub]),
                "day_up_rate": round(sum(1 for r in sub if r["close"] > 0) / n * 100.0, 1) if n else None,
                "black_k_rate": round(sum(1 for r in sub if r["intra"] < 0) / n * 100.0, 1) if n else None,
                "prev_lu_close": _avg([r["prev_lu_close"] for r in sub if r["prev_lu_close"] is not None]),
                "prev_lu_stifle": _avg([r["prev_lu_stifle"] for r in sub if r["prev_lu_stifle"] is not None], 1),
                "otc_vs_taiex": _avg([r["otc_vs_taiex"] for r in sub if r["otc_vs_taiex"] is not None]),
            }
            cells_2d.append(c_obj)
            cell_2d_map[(t3_key, sc_key)] = c_obj

    temp_x_us_matrix = {
        "low_sample_threshold": LOW_SAMPLE_THRESHOLD,
        "temp_states": [TEMP_STATE_3_META[k] for k in ("low", "mid", "high")],
        "us_scenarios": [{"key": k, "label": lbl} for k, lbl in US_SCENARIO_2D_META],
        "cells": cells_2d,
    }

    # 萃取最新美股行情（連假若已累積多根美股交易日則採累計報酬）
    latest_tw_date = daily_records[-1]["d"] if daily_records else ""
    us_since_tw = [u for u in us_dates if latest_tw_date and u >= latest_tw_date]
    latest_sox = latest_tsm = latest_ixic = latest_vix = None
    latest_us_date = us_dates[-1]
    us_bars_acc = 1

    if len(us_since_tw) >= 2:
        latest_sox = compute_us_window_return(sox_m, us_since_tw)
        latest_tsm = compute_us_window_return(tsm_m, us_since_tw)
        latest_ixic = compute_us_window_return(ixic_m, us_since_tw)
        latest_vix = vix_m[us_since_tw[-1]][1] if us_since_tw[-1] in vix_m else None
        latest_us_date = us_since_tw[-1]
        us_bars_acc = len(us_since_tw)
    elif isinstance(latest_us_market, dict) and isinstance(latest_us_market.get("symbols"), list):
        for s in latest_us_market["symbols"]:
            if not isinstance(s, dict):
                continue
            sym = str(s.get("symbol") or "").upper()
            if sym == "^SOX":
                latest_sox = safe_float(s.get("changePct"))
            elif sym == "TSM":
                latest_tsm = safe_float(s.get("changePct"))
            elif sym == "^IXIC":
                latest_ixic = safe_float(s.get("changePct"))
            elif sym == "^VIX":
                latest_vix = safe_float(s.get("price"))
        if latest_us_market.get("updated_at"):
            latest_us_date = str(latest_us_market["updated_at"])[:10]

    if latest_sox is None:
        latest_sox = sox_m[us_dates[-1]][2]
    if latest_tsm is None and us_dates[-1] in tsm_m:
        latest_tsm = tsm_m[us_dates[-1]][2]
    if latest_ixic is None and us_dates[-1] in ixic_m:
        latest_ixic = ixic_m[us_dates[-1]][2]
    if latest_vix is None and us_dates[-1] in vix_m:
        latest_vix = vix_m[us_dates[-1]][1]

    hint_key = "sox_flat"
    sev = "neutral"
    if latest_sox is not None:
        if latest_sox <= -2.0 and latest_vix is not None and latest_vix >= 25.0:
            hint_key, sev = "sox_dn2_vix_hi25", "danger"
        elif latest_sox <= -2.0 and latest_vix is not None and latest_vix < 20.0:
            hint_key, sev = "sox_dn2_vix_lo20", "warning"
        elif latest_sox >= 2.0 and latest_vix is not None and latest_vix < 20.0:
            hint_key, sev = "sox_up2_vix_lo20", "bull"
        elif latest_sox <= -2.5:
            hint_key, sev = "sox_dn_25", "danger"
        elif latest_sox >= 2.5:
            hint_key, sev = "sox_up_25", "bull"
        elif latest_tsm is not None and latest_tsm <= -3.0:
            hint_key, sev = "tsm_dn_30", "warning"
        elif latest_tsm is not None and latest_tsm >= 3.0:
            hint_key, sev = "tsm_up_30", "bull"
        elif latest_vix is not None and latest_vix >= 25.0:
            hint_key, sev = "vix_high_25", "warning"
        elif latest_sox <= -1.0:
            hint_key, sev = "sox_dn_10", "warning"
        elif latest_sox >= 1.0:
            hint_key, sev = "sox_up_10", "bull"

    latest_temp3 = map_temp_state_3(daily_records[-1].get("stage") if daily_records else None)
    latest_us_scen = classify_us_scenario_2d(latest_sox, latest_tsm, latest_ixic)
    matched_2d = cell_2d_map.get((latest_temp3, latest_us_scen))
    bleed_warn = evaluate_premarket_bleed_warning(latest_temp3, latest_sox, latest_tsm, latest_ixic)

    hb = bucket_map.get(hint_key) or bucket_map["baseline"]
    acc_prefix = f"休市累計 {us_bars_acc} 日美股" if us_bars_acc >= 2 else "昨夜美股"
    if hint_key == "sox_dn2_vix_hi25":
        h_summary = f"{acc_prefix}費半急殺＋恐慌飆高：歷史樣本 {hb['n']} 日中開低收黑率 {hb['black_k_rate']}%、全日收紅僅 {hb['day_up_rate']}%，早盤勿急接刀，只盯逆勢活口。"
    elif hint_key in ("sox_up_25", "sox_up2_vix_lo20", "tsm_up_30"):
        h_summary = f"{acc_prefix}強攻：歷史樣本 {hb['n']} 日中全日收紅率 {hb['day_up_rate']}%（收黑 {hb['black_k_rate']}%），唯昨漲停股開高宜留意隔日沖獲利調節。"
    elif hint_key in ("sox_dn_25", "sox_dn2_vix_lo20", "tsm_dn_30", "vix_high_25"):
        h_summary = f"{acc_prefix}偏弱：歷史樣本 {hb['n']} 日中開低收黑率 {hb['black_k_rate']}%、打板 T+1 勝率 {hb['t1_lu_win_rate']}%，宜嚴控追高部位。"
    else:
        h_summary = f"{acc_prefix}波動溫和：歷史樣本 {hb['n']} 日中大盤收黑率 {hb['black_k_rate']}%、全日收紅 {hb['day_up_rate']}%，盤面回歸台股自身主線與籌碼。"

    return {
        "available": True,
        "alignment_mode": "cumulative_holiday_window",
        "us_span": [us_dates[0], us_dates[-1]],
        "us_days": len(us_dates),
        "matched_tw_days": len(matched),
        "multi_bar_holiday_days": multi_bar_holiday_days,
        "skipped_us_holiday_days": skipped_us_holiday_days,
        "buckets": buckets,
        "temp_x_us_matrix": temp_x_us_matrix,
        "overnight_hint": {
            "bucket_key": hint_key,
            "label": hb["label"],
            "severity": sev,
            "us_date": latest_us_date,
            "us_bars_accumulated": us_bars_acc,
            "sox_pct": safe_round(latest_sox, 2),
            "tsm_pct": safe_round(latest_tsm, 2),
            "ixic_pct": safe_round(latest_ixic, 2),
            "vix": safe_round(latest_vix, 2),
            "n": hb["n"],
            "low_sample": hb["low_sample"],
            "avg_gap": hb["avg_gap"],
            "black_k_rate": hb["black_k_rate"],
            "fade_1pct_rate": hb["fade_1pct_rate"],
            "day_up_rate": hb["day_up_rate"],
            "prev_lu_close": hb["prev_lu_close"],
            "prev_lu_stifle": hb["prev_lu_stifle"],
            "t1_lu_ret": hb["t1_lu_ret"],
            "t1_lu_win_rate": hb["t1_lu_win_rate"],
            "temp_state_3": latest_temp3,
            "temp_state_label": TEMP_STATE_3_META[latest_temp3]["label"],
            "us_scenario_2d": latest_us_scen,
            "matched_2d_cell": matched_2d,
            "bleed_warning": bleed_warn,
            "summary": h_summary,
        },
    }


def compute_vip_lu_premium_compare(
    lu_stock_factions: dict[str, dict[str, dict[str, Any]]],
    lu_next_day_obs: dict[str, dict[str, tuple[float, float, bool, bool, bool]]],
) -> list[dict[str, Any]]:
    """統計近 N 日 VIP 分點『純隔日沖孤軍 vs 波段外資主導 vs 雙強共振』鎖漲股隔日實盤溢價對照。"""
    groups: dict[str, list[tuple[float, float, bool, bool, bool]]] = {
        "pure_dt_orphan": [],
        "smart_led": [],
        "resonance": [],
        "other_lu": [],
    }
    meta = [
        ("pure_dt_orphan", "💣 純隔日沖孤軍"),
        ("smart_led", "🏦 波段／外資主導"),
        ("resonance", "🔹 雙強共振鎖漲"),
        ("other_lu", "其他漲停（無明顯VIP）"),
    ]
    for dt, day_obs in lu_next_day_obs.items():
        fac_map = lu_stock_factions.get(dt) or {}
        for code, obs in day_obs.items():
            fm = fac_map.get(code)
            if not fm:
                groups["other_lu"].append(obs)
                continue
            sm = float(fm.get("smart_net_yi") or 0.0)
            dtp = float(fm.get("dt_pure_net_yi") or 0.0)
            if dtp >= 0.10 and sm <= 0.0:
                groups["pure_dt_orphan"].append(obs)
            elif sm >= 0.15 and dtp <= 0.0:
                groups["smart_led"].append(obs)
            elif sm >= 0.15 and dtp >= 0.10:
                groups["resonance"].append(obs)
            else:
                groups["other_lu"].append(obs)

    out: list[dict[str, Any]] = []
    for gkey, glabel in meta:
        arr = groups[gkey]
        n = len(arr)
        if n == 0:
            out.append({"key": gkey, "label": glabel, "n": 0, "low_sample": True, "open_prem": None, "close_ret": None, "win_rate": None, "stifle_rate": None, "cont_lu_rate": None})
        else:
            out.append({
                "key": gkey, "label": glabel, "n": n, "low_sample": n < LOW_SAMPLE_THRESHOLD,
                "open_prem": round(sum(x[0] for x in arr) / n, 2),
                "close_ret": round(sum(x[1] for x in arr) / n, 2),
                "win_rate": round(sum(1 for x in arr if x[2]) / n * 100.0, 1),
                "stifle_rate": round(sum(1 for x in arr if x[3]) / n * 100.0, 1),
                "cont_lu_rate": round(sum(1 for x in arr if x[4]) / n * 100.0, 1),
            })
    return out


# ── v2.1 官方 TWSE/TPEx 注意股與處置股解析與降級抓取（免費官方 OpenAPI/RWD）──
def parse_roc_date_to_iso(raw: Any) -> str | None:
    """解析民國日期（115/12/28、115.12.28、1151228）或西元日期（2026-12-28、20261228）。"""
    if not raw:
        return None
    s = str(raw).strip()
    if re.fullmatch(r"\d{8}", s):
        yr, mo, dy = int(s[:4]), int(s[4:6]), int(s[6:8])
    elif re.fullmatch(r"\d{7}", s):
        yr, mo, dy = int(s[:3]) + 1911, int(s[3:5]), int(s[5:7])
    else:
        m = re.match(r"^(\d{2,4})[/\-\.](\d{1,2})[/\-\.](\d{1,2})$", s)
        if not m:
            return None
        yr, mo, dy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if yr < 1911:
            yr += 1911
    try:
        return date(yr, mo, dy).isoformat()
    except ValueError:
        return None


def parse_disposal_period(raw_period: Any) -> tuple[str | None, str | None]:
    """解析處置起迄期間（例：115/12/21～115/12/30、1151221~1151228、1151224~1151231｜連續3日）。"""
    if not raw_period:
        return None, None
    s = str(raw_period).strip()
    m = re.search(r"(\d{2,4}[/\-\.]?\d{1,2}[/\-\.]?\d{1,2})\s*[～~\-至]+\s*(\d{2,4}[/\-\.]?\d{1,2}[/\-\.]?\d{1,2})", s)
    if not m:
        return None, None
    return parse_roc_date_to_iso(m.group(1)), parse_roc_date_to_iso(m.group(2))


def classify_disposal_state(start_iso: str | None, end_iso: str | None, trade_date_iso: str) -> str | None:
    """依基準交易日判讀處置狀態：release（明日出關）、active（處置中）、enter（明日進處置）。"""
    if not trade_date_iso or not end_iso:
        return None
    if end_iso < trade_date_iso:
        return None
    if end_iso == trade_date_iso:
        return "release"
    if start_iso and start_iso > trade_date_iso:
        return "enter"
    return "active"


def _merge_disposal_entry(
    dst_map: dict[str, dict[str, Any]],
    code: str,
    start_iso: str | None,
    end_iso: str | None,
    trade_date_iso: str,
) -> None:
    c = str(code or "").strip()
    if not c or c.startswith("00") or len(c) > 6:
        return
    dp_state = classify_disposal_state(start_iso, end_iso, trade_date_iso)
    if not dp_state:
        return
    rec = dst_map.setdefault(c, {})
    prio = {"active": 3, "release": 2, "enter": 1}
    cur_p = prio.get(rec.get("dp") or "", 0)
    if prio.get(dp_state, 0) >= cur_p:
        rec["dp"] = dp_state
        if end_iso:
            rec["dp_end"] = end_iso[5:].replace("-", "/")


def fetch_notice_disposal_map(
    trade_date_iso: str,
    screener_meta: dict[str, dict[str, Any]] | None = None,
    live_fetch: bool = True,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """串接免費官方 TWSE/TPEx 注意股與處置股端點（單點失敗自動降級不阻斷主排程，並融合主站 stocks.json）。"""
    out: dict[str, dict[str, Any]] = {}
    status: dict[str, Any] = {
        "twse_notice_ok": False, "twse_punish_ok": False,
        "tpex_notice_ok": False, "tpex_punish_ok": False,
        "fallback_used": False, "notice_count": 0, "disposal_count": 0, "release_tomorrow_count": 0,
    }

    if live_fetch and trade_date_iso and requests is not None:
        session = requests.Session()
        ymd = trade_date_iso.replace("-", "")
        start_25 = (date.fromisoformat(trade_date_iso) - timedelta(days=25)).strftime("%Y%m%d")

        def _get(url: str, params: dict[str, str] | None = None) -> Any | None:
            try:
                r = session.get(url, params=params, headers=HEADERS, timeout=12)
                if r.status_code == 200 and r.content:
                    return r.json()
            except Exception as exc:
                print(f"[WARN] Notice/Disposal GET {url} failed: {type(exc).__name__}")
            return None

        # 1. TWSE 注意股（RWD 依日期查詢最精準，OpenAPI 備援並過濾空白占位列）
        tw_n = _get(TWSE_NOTICE_RWD_URL, {"response": "json", "startDate": ymd, "endDate": ymd})
        if isinstance(tw_n, dict) and tw_n.get("stat") == "OK":
            status["twse_notice_ok"] = True
            for row in tw_n.get("data") or []:
                if isinstance(row, list) and len(row) >= 2:
                    c = str(row[1]).strip()
                    if c and not c.startswith("00") and len(c) <= 6:
                        out.setdefault(c, {})["nt"] = 1
        else:
            tw_no = _get(TWSE_NOTICE_OPENAPI_URL)
            if isinstance(tw_no, list):
                status["twse_notice_ok"] = True
                for item in tw_no:
                    if not isinstance(item, dict):
                        continue
                    c = str(item.get("Code") or "").strip()
                    dt_i = parse_roc_date_to_iso(item.get("Date"))
                    if c and not c.startswith("00") and len(c) <= 6 and (not dt_i or dt_i == trade_date_iso):
                        out.setdefault(c, {})["nt"] = 1

        # 2. TWSE 處置股（RWD 近 25 日 + OpenAPI 補齊最新）
        tw_p = _get(TWSE_PUNISH_RWD_URL, {"response": "json", "startDate": start_25, "endDate": ymd})
        if isinstance(tw_p, dict) and tw_p.get("stat") == "OK":
            status["twse_punish_ok"] = True
            for row in tw_p.get("data") or []:
                if isinstance(row, list) and len(row) >= 7:
                    s_iso, e_iso = parse_disposal_period(row[6])
                    _merge_disposal_entry(out, str(row[2]), s_iso, e_iso, trade_date_iso)
        tw_po = _get(TWSE_PUNISH_OPENAPI_URL)
        if isinstance(tw_po, list):
            status["twse_punish_ok"] = True
            for item in tw_po:
                if not isinstance(item, dict):
                    continue
                s_iso, e_iso = parse_disposal_period(item.get("DispositionPeriod"))
                _merge_disposal_entry(out, str(item.get("Code") or ""), s_iso, e_iso, trade_date_iso)

        # 3. TPEx 注意股 OpenAPI（過濾最新交易日或基準交易日）
        tp_n = _get(TPEX_NOTICE_OPENAPI_URL)
        if isinstance(tp_n, list):
            status["tpex_notice_ok"] = True
            parsed_rows: list[tuple[str, str]] = []
            for item in tp_n:
                if not isinstance(item, dict):
                    continue
                c = str(item.get("SecuritiesCompanyCode") or "").strip()
                dt_i = parse_roc_date_to_iso(item.get("Date"))
                if c and not c.startswith("00") and len(c) <= 6 and dt_i and dt_i <= trade_date_iso:
                    parsed_rows.append((dt_i, c))
            if parsed_rows:
                target_dt = trade_date_iso if any(d == trade_date_iso for d, _ in parsed_rows) else max(d for d, _ in parsed_rows)
                for d_i, c in parsed_rows:
                    if d_i == target_dt:
                        out.setdefault(c, {})["nt"] = 1

        # 4. TPEx 處置股 OpenAPI
        tp_p = _get(TPEX_PUNISH_OPENAPI_URL)
        if isinstance(tp_p, list):
            status["tpex_punish_ok"] = True
            for item in tp_p:
                if not isinstance(item, dict):
                    continue
                s_iso, e_iso = parse_disposal_period(item.get("DispositionPeriod"))
                _merge_disposal_entry(out, str(item.get("SecuritiesCompanyCode") or ""), s_iso, e_iso, trade_date_iso)

    # 降級／補齊：融合主站 stocks.json 之 isNotice / isDisposal / disposalInfo（不覆蓋已從官方 API 取得之更精準日期）
    if screener_meta:
        any_failed = not (status["twse_notice_ok"] and status["twse_punish_ok"] and status["tpex_notice_ok"] and status["tpex_punish_ok"])
        if any_failed:
            status["fallback_used"] = True
        for code, sm in screener_meta.items():
            if not isinstance(sm, dict) or code.startswith("00"):
                continue
            if sm.get("isNotice"):
                out.setdefault(code, {})["nt"] = 1
            if sm.get("isDisposal"):
                s_iso, e_iso = parse_disposal_period(sm.get("disposalInfo"))
                if s_iso or e_iso:
                    _merge_disposal_entry(out, code, s_iso, e_iso, trade_date_iso)
                elif "dp" not in out.get(code, {}):
                    out.setdefault(code, {})["dp"] = "active"

    status["notice_count"] = sum(1 for v in out.values() if v.get("nt"))
    status["disposal_count"] = sum(1 for v in out.values() if v.get("dp") in ("active", "enter"))
    status["release_tomorrow_count"] = sum(1 for v in out.values() if v.get("dp") == "release")
    return out, status


def attach_notice_disposal_tags(
    items: list[dict[str, Any]],
    nd_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """掛載精簡注意／處置微標籤：nt=1（[注意]）、dp='active'([處置中])/'release'([明日出關])/'enter'([明日處置])、dp_end。"""
    if not nd_map:
        return items
    for it in items:
        code = str(it.get("code") or "").strip()
        info = nd_map.get(code)
        if not info:
            continue
        if info.get("nt"):
            it["nt"] = 1
        if info.get("dp"):
            it["dp"] = info["dp"]
            if info.get("dp_end"):
                it["dp_end"] = info["dp_end"]
            if info["dp"] in ("active", "release"):
                it["is_disposal"] = True
    return items


def _slim_leader(cand: dict[str, Any]) -> dict[str, Any]:
    out = {
        "code": cand["code"],
        "name": cand["name"],
        "close": cand["close"],
        "pct": cand["pct"],
        "turnover_yi": cand["turnover_yi"],
        "rs": cand.get("rs"),
    }
    if cand.get("is_lu"):
        out["is_lu"] = True
    if cand.get("streak", 0) > 0:
        out["streak"] = cand["streak"]
    if cand.get("is_disposal"):
        out["is_disposal"] = True
    return out


def compute_subthemes_payload(
    rrg_dates: list[str],
    bench_idx_arr: list[float],
    subtheme_daily_rets: dict[str, list[list[float]]],
    subtheme_tv_by_day: list[dict[str, float]],
    latest_subtheme_stats: dict[str, dict[str, Any]],
    latest_tot_tv: float,
    stock_vip_tags: dict[str, dict[str, Any]],
    fund_map: dict[str, tuple[int, int, float | None]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """建置 25 條動能細分次題材 RRG 四象限、純 14 家 VIP 籌碼流向與 Top 5 領頭羊。"""
    sub_idx_map: dict[str, list[float]] = {}
    for tid, _, _, _ in SUBTHEMES_SPEC:
        day_rets = subtheme_daily_rets.get(tid) or []
        arr, v = [], 100.0
        for rets in day_rets:
            v *= (1.0 + ((sum(rets) / len(rets)) if rets else 0.0))
            arr.append(v)
        if arr:
            sub_idx_map[tid] = arr

    r5_map = compute_rrg_snapshot(rrg_dates, sub_idx_map, bench_idx_arr, window=5, trail_len=5)
    r20_map = compute_rrg_snapshot(rrg_dates, sub_idx_map, bench_idx_arr, window=20, trail_len=5)
    day_totals = [sum(m.values()) or 1.0 for m in subtheme_tv_by_day]
    s_len = len(subtheme_tv_by_day)

    payload: list[dict[str, Any]] = []
    for tid, tname, tdesc, tcodes in SUBTHEMES_SPEC:
        sd = latest_subtheme_stats.get(tid)
        if not sd or sd["stock_count"] == 0:
            continue
        cands = list(sd["candidates"])
        cands.sort(key=lambda x: (1 if x["is_lu"] else 0, x["streak"], x["pct"], x["turnover_yi"]), reverse=True)
        leaders = attach_fundamental_tags([_slim_leader(c) for c in cands[:5]], fund_map)

        smart_net = smart_pos = dt_net = dt_pos = 0.0
        for code in tcodes:
            vt = stock_vip_tags.get(code)
            if not vt:
                continue
            smart_net += float(vt.get("smart_net_yi") or 0.0)
            smart_pos += float(vt.get("smart_pos_yi") or 0.0)
            dt_net += float(vt.get("dt_pure_net_yi") or 0.0)
            dt_pos += float(vt.get("dt_pure_pos_yi") or 0.0)

        avg_pct = round(sd["sum_pct"] / sd["pct_cnt"], 2) if sd["pct_cnt"] > 0 else 0.0
        today_share = round(sd["turnover_yi"] / max(latest_tot_tv, 1.0) * 100.0, 2)
        prev_shares = [
            subtheme_tv_by_day[j].get(tid, 0.0) / day_totals[j] * 100.0
            for j in range(max(0, s_len - 6), max(0, s_len - 1))
        ]
        avg_prev_share = (sum(prev_shares) / len(prev_shares)) if prev_shares else today_share
        ctag = classify_sector_chip_tag(avg_pct, smart_net, smart_pos, dt_pos)
        payload.append({
            "id": tid,
            "name": tname,
            "desc": tdesc,
            "stock_count": sd["stock_count"],
            "is_small": sd["stock_count"] < 5,
            "turnover_yi": round(sd["turnover_yi"], 2),
            "turnover_share_pct": today_share,
            "turnover_share_delta_5d": round(today_share - avg_prev_share, 2),
            "avg_pct": avg_pct,
            "lu_cnt": sd["lu_cnt"],
            "broken_cnt": sd["broken_cnt"],
            "inst_net_yi": round(sd["inst_net_yi"], 2),
            "vip_smart_net_yi": round(smart_net, 2),
            "vip_dt_net_yi": round(dt_net, 2),
            "chip_tag": ctag["key"],
            "chip_tag_label": ctag["label"],
            "short5": r5_map.get(tid),
            "swing20": r20_map.get(tid),
            "leaders": leaders,
        })

    top3 = select_top3_focus_sectors(payload)
    meta = {
        "count": len(payload),
        "editorial_note": SUBTHEMES_EDITORIAL_NOTE,
        "top3_focus": top3,
    }
    return payload, meta


def compute_loss_bleed_turnaround(daily_records: list[dict[str, Any]]) -> dict[str, Any]:
    """v2.1 主升轉折領先指標：昨日炸板修復率與昨日跌停反核率（6.3 年回算，衡量虧錢效應是否止血）。"""
    if not daily_records:
        return {
            "today": {}, "ma5": {}, "avg20": {}, "hist_baseline": {},
            "ice_to_startup_avg": {"n": 0, "low_sample": True, "broken_repair_rate": None, "ld_antinuke_rate": None},
            "bleed_state": "healing", "bleed_label": "⏳ 資料累積中", "hint": "歷史資料不足。",
        }

    def _agg_window(recs: list[dict[str, Any]]) -> dict[str, Any]:
        br_days = [r for r in recs if (r.get("prev_broken_n") or 0) > 0 and r.get("broken_repair_rate") is not None]
        ld_days = [r for r in recs if (r.get("prev_ld_n") or 0) > 0 and r.get("ld_antinuke_rate") is not None]
        br_tot_n = sum(int(r.get("prev_broken_n") or 0) for r in br_days)
        br_tot_ok = sum(int(r.get("prev_broken_repair_cnt") or 0) for r in br_days)
        ld_tot_n = sum(int(r.get("prev_ld_n") or 0) for r in ld_days)
        ld_tot_ok = sum(int(r.get("prev_ld_antinuke_cnt") or 0) for r in ld_days)
        # 每日等權平均（與階段校準一致）並保留樣本數
        br_rate_eq = round(sum(float(r["broken_repair_rate"]) for r in br_days) / len(br_days), 1) if br_days else None
        br_ret_eq = round(sum(float(r["broken_repair_ret"]) for r in br_days if r.get("broken_repair_ret") is not None) / len(br_days), 2) if br_days else None
        ld_rate_eq = round(sum(float(r["ld_antinuke_rate"]) for r in ld_days) / len(ld_days), 1) if ld_days else None
        ld_ret_eq = round(sum(float(r["ld_antinuke_ret"]) for r in ld_days if r.get("ld_antinuke_ret") is not None) / len(ld_days), 2) if ld_days else None
        return {
            "days": len(recs),
            "broken_days": len(br_days),
            "broken_n": br_tot_n,
            "broken_repair_cnt": br_tot_ok,
            "broken_repair_rate": br_rate_eq,
            "broken_repair_ret": br_ret_eq,
            "ld_days": len(ld_days),
            "ld_n": ld_tot_n,
            "ld_antinuke_cnt": ld_tot_ok,
            "ld_antinuke_rate": ld_rate_eq,
            "ld_antinuke_ret": ld_ret_eq,
        }

    lt = daily_records[-1]
    today = {
        "d": lt.get("d"),
        "prev_broken_n": int(lt.get("prev_broken_n") or 0),
        "broken_repair_cnt": int(lt.get("prev_broken_repair_cnt") or 0),
        "broken_repair_rate": lt.get("broken_repair_rate"),
        "broken_repair_ret": lt.get("broken_repair_ret"),
        "prev_ld_n": int(lt.get("prev_ld_n") or 0),
        "ld_antinuke_cnt": int(lt.get("prev_ld_antinuke_cnt") or 0),
        "ld_antinuke_rate": lt.get("ld_antinuke_rate"),
        "ld_antinuke_ret": lt.get("ld_antinuke_ret"),
    }
    ma5 = _agg_window(daily_records[-5:])
    avg20 = _agg_window(daily_records[-20:])
    hist_slice = daily_records[20:] if len(daily_records) > 25 else daily_records
    hist_base = _agg_window(hist_slice)

    # 冰點轉啟動（前一日為 ice，當日轉為 startup/main_rally）之歷史修復率對照
    turn_recs = []
    for i in range(max(1, 20 if len(daily_records) > 25 else 1), len(daily_records)):
        if daily_records[i - 1].get("stage") == "ice" and daily_records[i].get("stage") in ("startup", "main_rally"):
            turn_recs.append(daily_records[i])
    turn_agg = _agg_window(turn_recs)
    ice_to_startup = {
        "n": len(turn_recs),
        "low_sample": len(turn_recs) < LOW_SAMPLE_THRESHOLD,
        "broken_repair_rate": turn_agg["broken_repair_rate"],
        "broken_repair_ret": turn_agg["broken_repair_ret"],
        "ld_antinuke_rate": turn_agg["ld_antinuke_rate"],
        "ld_antinuke_ret": turn_agg["ld_antinuke_ret"],
    }

    br5 = ma5["broken_repair_rate"]
    ld5 = ma5["ld_antinuke_rate"]
    base_br = hist_base["broken_repair_rate"] or 45.0
    base_ld = hist_base["ld_antinuke_rate"] or 45.0

    br_ok = br5 is not None and br5 >= max(50.0, base_br + 3.0)
    ld_ok = ld5 is None or ld5 >= max(50.0, base_ld + 3.0)
    br_bad = br5 is not None and br5 < min(38.0, base_br - 6.0)
    ld_bad = ld5 is not None and ma5["ld_n"] >= 3 and ld5 < min(35.0, base_ld - 8.0)

    if br_ok and ld_ok:
        bleed_state = "stopped"
        bleed_label = "🩹 虧錢止血・轉折浮現"
        hint = f"近 5 日炸板修復率 {br5:.1f}%（歷史均值 {base_br:.1f}%），昨日套牢盤願意承接反包，虧錢效應顯著止血，利於情緒續攻或由冰點轉啟動。"
    elif br_bad or ld_bad:
        bleed_state = "bleeding"
        bleed_label = "🩸 虧錢擴散・慎防核殺"
        br_txt = f"{br5:.1f}%" if br5 is not None else "—"
        ld_txt = f"{ld5:.1f}%" if ld5 is not None else "—"
        hint = f"近 5 日炸板修復僅 {br_txt}、跌停反核 {ld_txt}，昨日失手籌碼持續遭補刀，虧錢效應尚未止血，冰點區勿過早左側重倉抄底。"
    else:
        bleed_state = "healing"
        bleed_label = "⏳ 虧錢收斂・分歧觀察"
        br_txt = f"{br5:.1f}%" if br5 is not None else "—"
        hint = f"近 5 日炸板修復率 {br_txt}（6 年均值 {base_br:.1f}%），短線虧錢效應處於中性整理，宜搭配主線集中度與隔日沖壓力擇強試單。"

    return {
        "today": today,
        "ma5": ma5,
        "avg20": avg20,
        "hist_baseline": hist_base,
        "ice_to_startup_avg": ice_to_startup,
        "bleed_state": bleed_state,
        "bleed_label": bleed_label,
        "hint": hint,
    }


def compute_position_guide(
    taiex_c: float | None,
    t_ma20: float | None,
    t_ma60: float | None,
    pct_ma20: float | None,
    stage: str | None,
    br_5d: float | None,
    all_maint_ratio: float | None,
    ld_antinuke_rate: float | None = None,
) -> dict[str, Any]:
    """v2.2 2027 四階倉位紅綠燈（依 8 年實證校準 ＋ 120% 新制斷頭區破格解鎖）。

    檔位：
      - stop  (🔴 0% 強制煞車，0 檔)：ice，或 (TAIEX < 60MA 且 ebb 且 pct_ma20 < 35%)
      - full  (🟢 100% 全速進攻，5 檔；climax 控倉 80%，4 檔)：TAIEX > 60MA 且 pct_ma20 >= 45% 且非 ice/ebb
      - half  (🟡 40%～60% 先鋒試探，2～3 檔)：未站上季線但 TAIEX > 20MA 且 pct_ma20 >= 50%
      - probe (🟠 0%～20% 慢熊假反彈警戒，0～1 檔)：其餘情境
    破格解鎖 capitulation_override：
      all_maint_ratio < 138.0%（對應 2026/11/24 起 120% 新制追繳門檻）
      且 (stage == "startup" 或當日跌停反核率 >= 45%)
    """
    tc = safe_float(taiex_c)
    m20 = safe_float(t_ma20)
    m60 = safe_float(t_ma60)
    pm20 = safe_float(pct_ma20)
    br5 = safe_float(br_5d)
    amr = safe_float(all_maint_ratio)
    ld_anti = safe_float(ld_antinuke_rate)
    st = str(stage or "").strip()

    vs_ma20 = round((tc - m20) / m20 * 100.0, 2) if (tc is not None and m20 is not None and m20 > 0) else None
    vs_ma60 = round((tc - m60) / m60 * 100.0, 2) if (tc is not None and m60 is not None and m60 > 0) else None

    below_ma60 = (tc is not None and m60 is not None and tc < m60)
    above_ma60 = (tc is not None and m60 is not None and tc > m60)
    above_ma20 = (tc is not None and m20 is not None and tc > m20)

    if st == "ice" or (below_ma60 and st == "ebb" and pm20 is not None and pm20 < 35.0):
        tier = "stop"
        label = "🔴 強制煞車"
        pct_label = "0%"
        max_slots = 0
        if st == "ice":
            reason = "動能水溫落入冰點期，空倉保本、靜待虧錢止血與啟動訊號。"
        else:
            reason = f"大盤壓在季線下方（{vs_ma60:+.2f}%）、退潮期且 20MA 寬度僅 {pm20:.1f}%（<35%），強制空倉煞車。"
    elif above_ma60 and pm20 is not None and pm20 >= 45.0 and st not in ("ice", "ebb"):
        tier = "full"
        if st == "climax":
            label = "🟢 全速進攻（高潮控倉）"
            pct_label = "80%（高潮控倉）"
            max_slots = 4
            reason = f"站上季線（{vs_ma60:+.2f}%）且寬度 {pm20:.1f}% 達標，但處高潮期宜控倉 80%（4 檔）、不追高。"
        else:
            label = "🟢 全速進攻"
            pct_label = "100%"
            max_slots = 5
            reason = f"大盤站上季線（{vs_ma60:+.2f}%）、20MA 寬度 {pm20:.1f}%（≥45%）且非冰點/退潮，可滿倉順勢進攻（最多 5 檔）。"
    elif (not above_ma60) and above_ma20 and pm20 is not None and pm20 >= 50.0:
        tier = "half"
        label = "🟡 先鋒試探"
        pct_label = "40%～60%"
        max_slots = 3
        if br5 is not None and br5 >= 38.0:
            br_note = f"5 日炸板修復率 {br5:.1f}% ≥ 38% 康復情緒未潰散"
        elif br5 is not None:
            br_note = f"5 日炸板修復率僅 {br5:.1f}%（<38%），留意反彈續航偏弱"
        else:
            br_note = "5 日炸板修復率資料不足，採保守試探"
        reason = f"未站上季線但收復月線（{vs_ma20:+.2f}%）且寬度 {pm20:.1f}%（≥50%），可先鋒試探 2～3 檔；{br_note}。"
    else:
        tier = "probe"
        label = "🟠 慢熊假反彈警戒"
        pct_label = "0%～20%"
        max_slots = 1
        if below_ma60 and pm20 is not None and pm20 < 45.0:
            reason = f"2022 慢熊假反彈高危區，嚴鎖 0～1 檔偵察（季線乖離 {vs_ma60:+.2f}%、寬度 {pm20:.1f}% < 45%）。"
        elif st in ("ice", "ebb"):
            reason = "動能仍處退潮整理或均線結構未轉強，僅保留 0～1 檔最強活口偵察。"
        else:
            reason = "尚未同時符合站上季線與寬度門檻，嚴控 0～1 檔偵察、不貿然加倉。"

    capit_ok = (amr is not None and amr < MAINT_CAPIT_HIGH_NEW) and (
        st == "startup" or (ld_anti is not None and ld_anti >= 45.0)
    )
    override_note = (
        "⚡ 極端斷頭反核觸發：可破格解鎖 40%～60%（2～3 檔）搶 V 轉"
        if capit_ok
        else ""
    )

    return {
        "tier": tier,
        "label": label,
        "pct_label": pct_label,
        "max_slots": max_slots,
        "reason": reason,
        "taiex_vs_ma20": vs_ma20,
        "taiex_vs_ma60": vs_ma60,
        "br_5d": safe_round(br5, 1),
        "capitulation_override": bool(capit_ok),
        "override_note": override_note,
    }


# ── 主建置流程 ───────────────────────────────────────────────────────────────
def build_pulse(
    lab_dir: Path | None,
    screener_dir: Path | None,
    index_file: Path,
    out_dir: Path,
    fund_dir: Path | None = None,
    us_file: Path | None = None,
    live_notice_fetch: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    print("[INFO] Loading sister datasets...")
    dates, days_raw, cols = load_lab_history(lab_dir)
    if len(dates) < 30:
        raise RuntimeError(f"Insufficient lab history trading days: {len(dates)}")
    col_idx = {name: i for i, name in enumerate(cols)}
    i_code, i_name, i_mkt = col_idx.get("code", 0), col_idx.get("name", 1), col_idx.get("market", 2)
    i_o, i_h, i_l, i_c = col_idx.get("o", 3), col_idx.get("h", 4), col_idx.get("l", 5), col_idx.get("c", 6)
    i_vol = col_idx.get("vol", 7)
    i_f, i_t, i_d, i_inst = col_idx.get("f", 8), col_idx.get("t", 9), col_idx.get("d", 10), col_idx.get("inst", 11)
    i_mb, i_dt_ratio = col_idx.get("mb_chg", 12), col_idx.get("dt_ratio", 15)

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
    fund_map, fund_meta = load_fundamental_api(fund_dir)
    sbl_daily_totals = load_sbl_daily_totals(lab_dir)

    us_path = us_file if us_file is not None else (out_dir / "us_history.json.gz")
    us_obj: dict[str, Any] | None = None
    if us_path.exists():
        try:
            with gzip.open(us_path, "rt", encoding="utf-8") as fp:
                us_obj = json.load(fp)
        except Exception as exc:
            print(f"[WARN] Failed reading {us_path}: {exc}")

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

    macro_archive_path = out_dir / "macro_archive.json.gz"
    macro_archive = merge_macro_archive(macro_archive_path, macro_raw)
    # 增量合併 SBL 全市場借券餘額日彙總（絕不覆寫既有歷史非空欄位）
    if sbl_daily_totals:
        arch_days = macro_archive.setdefault("days", {})
        for dt, sv in sbl_daily_totals.items():
            dst = arch_days.setdefault(dt, {"date": dt})
            for k, v in sv.items():
                if v is not None:
                    dst[k] = v
        s_dates = sorted(arch_days.keys())
        macro_archive["days_count"] = len(s_dates)
        macro_archive["date_range"] = [s_dates[0], s_dates[-1]] if s_dates else []
        macro_archive["days"] = {dt: arch_days[dt] for dt in s_dates}

    macro_cov = summarize_macro_coverage(macro_archive, official_index_days)
    sbl_summary = summarize_sbl_streak(macro_archive.get("days") or {})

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

    # 25 條次題材反查表
    subtheme_code_to_ids: dict[str, list[str]] = defaultdict(list)
    for tid, _, _, tcodes in SUBTHEMES_SPEC:
        for tc in tcodes:
            subtheme_code_to_ids[tc].append(tid)

    print(f"[INFO] Computing v{VERSION} daily metrics across {len(dates)} trading days...")
    n_days = len(dates)
    first_seen_idx: dict[str, int] = {}
    prev_raw_close: dict[str, float] = {}
    prev_d_idx: dict[str, int] = {}
    cum_adj_factor: dict[str, float] = {}
    adj_close_hist: dict[str, list[float]] = {}
    streak_map: dict[str, int] = {}
    prev_lu_codes: set[str] = set()
    prev_broken_codes: set[str] = set()
    prev_ld_codes: set[str] = set()
    prev_high_board_codes: set[str] = set()

    adl_all = adl_twse = adl_otc = 0
    eqw_all_val = eqw_twse_val = eqw_otc_val = 100.0
    eqw_all_series: list[float] = []
    eqw_twse_series: list[float] = []
    eqw_otc_series: list[float] = []

    daily_records: list[dict[str, Any]] = []
    lu_codes_by_date: dict[str, set[str]] = {}
    lu_next_day_obs: dict[str, dict[str, tuple[float, float, bool, bool, bool]]] = defaultdict(dict)
    hb_hist: list[dict[str, Any]] = []
    cap_style_hist: list[dict[str, Any]] = []

    rrg_start_idx = max(0, n_days - 260)
    sector_daily_rets: dict[str, list[list[float]]] = defaultdict(lambda: [[] for _ in range(n_days - rrg_start_idx)])
    subtheme_daily_rets: dict[str, list[list[float]]] = {tid: [[] for _ in range(n_days - rrg_start_idx)] for tid, _, _, _ in SUBTHEMES_SPEC}
    all_ord_daily_rets = [0.0] * (n_days - rrg_start_idx)
    all_ord_daily_cnt = [0] * (n_days - rrg_start_idx)
    sector_stock_counts: dict[str, set[str]] = defaultdict(set)

    share_start_idx = max(0, n_days - 10)
    sector_tv_by_day: list[dict[str, float]] = [{} for _ in range(n_days - share_start_idx)]
    subtheme_tv_by_day: list[dict[str, float]] = [{} for _ in range(n_days - share_start_idx)]
    cap_style_start_idx = max(0, n_days - 20)

    pending_t1: dict[int, list[tuple[int, str]]] = defaultdict(list)
    pending_t3: dict[int, list[tuple[int, str, float]]] = defaultdict(list)
    pending_t5: dict[int, list[tuple[int, str, float]]] = defaultdict(list)
    sig_t1_obs: dict[int, list[tuple[float, float, bool, bool]]] = defaultdict(list)
    sig_t3_obs: dict[int, list[tuple[float, bool]]] = defaultdict(list)
    sig_t5_obs: dict[int, list[tuple[float, bool]]] = defaultdict(list)

    vip_date_set = set(merged_brokers.keys())
    vip_price_lookup: dict[str, dict[str, float]] = {}

    latest_idx = n_days - 1
    latest_sector_stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"stock_count": 0, "turnover_yi": 0.0, "sum_pct": 0.0, "pct_cnt": 0, "lu_cnt": 0, "broken_cnt": 0, "inst_net_yi": 0.0, "candidates": []}
    )
    latest_subtheme_stats: dict[str, dict[str, Any]] = {
        tid: {"stock_count": 0, "turnover_yi": 0.0, "sum_pct": 0.0, "pct_cnt": 0, "lu_cnt": 0, "broken_cnt": 0, "inst_net_yi": 0.0, "candidates": []}
        for tid, _, _, _ in SUBTHEMES_SPEC
    }
    latest_sector_lu: dict[str, int] = defaultdict(int)
    latest_sector_strong_tv: dict[str, float] = defaultdict(float)
    latest_streak_raw: list[dict[str, Any]] = []
    latest_first_board_raw: list[dict[str, Any]] = []
    latest_broken_raw: list[dict[str, Any]] = []
    latest_day_stock_stats: dict[str, dict[str, Any]] = {}
    latest_stock_lookup_raw: dict[str, tuple[str, float, str, int]] = {}
    turnover_hist: list[float] = []
    dt_ratio_hist: list[float | None] = []
    dt_high_hist: list[float | None] = []

    for d_idx, dt in enumerate(dates):
        rows = days_raw[dt]
        prev_dt = dates[d_idx - 1] if d_idx > 0 else None
        prev_lu_cnt = len(prev_lu_codes)
        lu_cnt = ld_cnt = broken_cnt = one_word_cnt = 0
        cur_lu_codes: set[str] = set()
        cur_broken_codes: set[str] = set()
        cur_ld_codes: set[str] = set()
        cur_high_board_codes: set[str] = set()
        new_streak_map: dict[str, int] = {}
        raw_max_st = 0
        liq_max_st = 0

        prev_lu_open_prems: list[float] = []
        prev_lu_close_rets: list[float] = []
        prev_lu_wins = prev_lu_stifles = 0
        prev_broken_rets: list[float] = []
        prev_broken_repair_cnt = 0
        prev_ld_rets: list[float] = []
        prev_ld_antinuke_cnt = 0

        promo_1to2_base = promo_1to2_hit = 0
        promo_2to3_base = promo_2to3_hit = 0
        promo_3plus_base = promo_3plus_hit = 0
        hb_base = hb_cont = hb_mild = hb_nuke = 0
        hb_nuke_codes_today: list[str] = []

        cs_lu_px = {"lt50": 0, "mid50_200": 0, "gt200": 0}
        cs_tv_px = {"lt50": 0.0, "mid50_200": 0.0, "gt200": 0.0}
        cs_lu_tv = {"lt2": 0, "mid2_20": 0, "ge20": 0}
        cs_tv_tv = {"lt2": 0.0, "mid2_20": 0.0, "ge20": 0.0}

        def _empty_b() -> dict[str, int]:
            return {"ma5_n": 0, "ma5_d": 0, "ma20_n": 0, "ma20_d": 0, "ma60_n": 0, "ma60_d": 0, "adv": 0, "dec": 0, "flat": 0, "nh60": 0, "nl60": 0}

        b_all, b_twse, b_otc = _empty_b(), _empty_b(), _empty_b()
        rets_all, rets_twse, rets_otc = [], [], []
        turnover_yi = inst_f_yi = inst_t_yi = inst_d_yi = inst_tot_yi = margin_lots_chg = 0.0
        dt_vals: list[float] = []
        dt_high_cnt = 0

        if dt in vip_date_set:
            vip_price_lookup[dt] = {}

        t1_targets = {code: sig_i for sig_i, code in pending_t1.pop(d_idx, [])}
        t3_targets: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for sig_i, code, entry_adj in pending_t3.pop(d_idx, []):
            t3_targets[code].append((sig_i, entry_adj))
        t5_targets: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for sig_i, code, entry_adj in pending_t5.pop(d_idx, []):
            t5_targets[code].append((sig_i, entry_adj))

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
            if code.startswith("00") or o <= 0 or h <= 0 or l <= 0:
                continue

            if d_idx >= share_start_idx:
                sec_s = code_to_sector.get(code)
                if sec_s and sec_s != "ETF":
                    sb = sector_tv_by_day[d_idx - share_start_idx]
                    sb[sec_s] = sb.get(sec_s, 0.0) + tv_yi
                if code in subtheme_code_to_ids:
                    tb = subtheme_tv_by_day[d_idx - share_start_idx]
                    for tid in subtheme_code_to_ids[code]:
                        tb[tid] = tb.get(tid, 0.0) + tv_yi

            is_new_listing = False
            if code not in first_seen_idx:
                first_seen_idx[code] = d_idx
                is_new_listing = d_idx > 0
            elif first_seen_idx[code] > 0 and (d_idx - first_seen_idx[code]) < 5:
                is_new_listing = True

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

            row_dt_ratio = safe_float(r[i_dt_ratio]) if (len(r) > i_dt_ratio and r[i_dt_ratio] is not None) else None
            if row_dt_ratio is not None and 0.0 <= row_dt_ratio <= 100.0 and vol >= 50:
                dt_vals.append(row_dt_ratio)
                if row_dt_ratio >= 50.0:
                    dt_high_cnt += 1

            had_prev = (code in prev_raw_close) and (prev_d_idx.get(code) == d_idx - 1)
            prev_c = prev_raw_close.get(code, 0.0)
            ca_events = ca_map.get((dt, code))

            if code not in cum_adj_factor:
                cum_adj_factor[code] = 1.0
            elif ca_events and prev_c > 0:
                adj_ref = resolve_corp_action_ref(ca_events, allow_formula=True, prev_c=prev_c)
                if adj_ref and adj_ref > 0:
                    cum_adj_factor[code] *= (prev_c / adj_ref)
            adj_c = c * cum_adj_factor[code]
            hl_list = adj_close_hist.get(code)
            if hl_list is None:
                hl_list = []
                adj_close_hist[code] = hl_list
            hl_list.append(adj_c)
            if len(hl_list) > 65:
                del hl_list[:-65]

            lim_ref: float | None = None
            if ca_events:
                lim_ref = resolve_corp_action_ref(ca_events, allow_formula=False)
            elif had_prev and not is_new_listing and prev_c > 0:
                lim_ref = prev_c

            pct_for_broad: float | None = None
            status = None
            if lim_ref is not None and lim_ref > 0:
                status = classify_limit_status(o, h, l, c, lim_ref)
                if status["valid"]:
                    pct_for_broad = status["pct"]
                    is_lu_cur = bool(status["limit_up"])
                    if is_lu_cur:
                        lu_cnt += 1
                        cur_lu_codes.add(code)
                        st_num = (streak_map.get(code, 0) + 1) if (code in prev_lu_codes) else 1
                        new_streak_map[code] = st_num
                        if st_num > raw_max_st:
                            raw_max_st = st_num
                        is_ow = bool(status["one_word_up"])
                        if is_ow:
                            one_word_cnt += 1
                        is_liq = (tv_yi >= 0.5) and (not is_ow or vol >= 100.0)
                        if is_liq and st_num > liq_max_st:
                            liq_max_st = st_num
                        if is_liq and st_num >= 3:
                            cur_high_board_codes.add(code)
                    elif status["broken_board"]:
                        broken_cnt += 1
                        cur_broken_codes.add(code)
                    if status["limit_down"]:
                        ld_cnt += 1
                        cur_ld_codes.add(code)

                    if code in prev_broken_codes and abs(pct_for_broad) <= 10.5:
                        prev_broken_rets.append(pct_for_broad)
                        if pct_for_broad > 0.0:
                            prev_broken_repair_cnt += 1
                    if code in prev_ld_codes and abs(pct_for_broad) <= 10.5:
                        prev_ld_rets.append(pct_for_broad)
                        if pct_for_broad > 0.0:
                            prev_ld_antinuke_cnt += 1

                    # 資金風格偏好統計（近 20 日）
                    if d_idx >= cap_style_start_idx and (is_lu_cur or pct_for_broad >= 3.0):
                        px_b = "lt50" if c < 50.0 else ("mid50_200" if c <= 200.0 else "gt200")
                        tv_b = "lt2" if tv_yi < 2.0 else ("mid2_20" if tv_yi < 20.0 else "ge20")
                        if is_lu_cur:
                            cs_lu_px[px_b] += 1
                            cs_lu_tv[tv_b] += 1
                        if pct_for_broad >= 3.0:
                            cs_tv_px[px_b] += tv_yi
                            cs_tv_tv[tv_b] += tv_yi

                    if code in prev_lu_codes:
                        open_prem = (o - lim_ref) / lim_ref * 100.0
                        close_ret = (c - lim_ref) / lim_ref * 100.0
                        if abs(open_prem) <= 10.5 and abs(close_ret) <= 10.5:
                            prev_lu_open_prems.append(open_prem)
                            prev_lu_close_rets.append(close_ret)
                            if close_ret > 0:
                                prev_lu_wins += 1
                            stf_flag = (c - o) / o * 100.0 <= -3.0
                            if stf_flag:
                                prev_lu_stifles += 1
                            if code in t1_targets:
                                sig_t1_obs[t1_targets[code]].append((open_prem, close_ret, close_ret > 0, stf_flag))
                            if prev_dt and prev_dt in vip_date_set:
                                lu_next_day_obs[prev_dt][code] = (open_prem, close_ret, close_ret > 0, stf_flag, is_lu_cur)
                        ps = streak_map.get(code, 0)
                        if ps == 1:
                            promo_1to2_base += 1
                            if is_lu_cur:
                                promo_1to2_hit += 1
                        elif ps == 2:
                            promo_2to3_base += 1
                            if is_lu_cur:
                                promo_2to3_hit += 1
                        elif ps >= 3:
                            promo_3plus_base += 1
                            if is_lu_cur:
                                promo_3plus_hit += 1

                    if code in prev_high_board_codes:
                        hb_base += 1
                        if is_lu_cur:
                            hb_cont += 1
                        elif status["limit_down"] or pct_for_broad <= -5.0:
                            hb_nuke += 1
                            hb_nuke_codes_today.append(f"{code} {name}({pct_for_broad:+.1f}%)")
                        else:
                            hb_mild += 1

            if code in t3_targets:
                for sig_i, entry_adj in t3_targets[code]:
                    if entry_adj > 0:
                        t3_ret = (adj_c - entry_adj) / entry_adj * 100.0
                        if abs(t3_ret) <= 45.0:
                            sig_t3_obs[sig_i].append((t3_ret, t3_ret > 0))
            if code in t5_targets:
                for sig_i, entry_adj in t5_targets[code]:
                    if entry_adj > 0:
                        t5_ret = (adj_c - entry_adj) / entry_adj * 100.0
                        if abs(t5_ret) <= 65.0:
                            sig_t5_obs[sig_i].append((t5_ret, t5_ret > 0))

            if pct_for_broad is not None and abs(pct_for_broad) <= 10.5:
                rets_all.append(pct_for_broad / 100.0)
                (rets_twse if mkt == "TWSE" else rets_otc).append(pct_for_broad / 100.0)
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
                if d_idx >= rrg_start_idx and vol >= 10:
                    ri = d_idx - rrg_start_idx
                    all_ord_daily_rets[ri] += pct_for_broad / 100.0
                    all_ord_daily_cnt[ri] += 1
                    sec = code_to_sector.get(code)
                    if sec and sec != "ETF":
                        sector_daily_rets[sec][ri].append(pct_for_broad / 100.0)
                    if code in subtheme_code_to_ids:
                        for tid in subtheme_code_to_ids[code]:
                            subtheme_daily_rets[tid][ri].append(pct_for_broad / 100.0)

            hl_len = len(hl_list)
            tgt_m = b_twse if mkt == "TWSE" else b_otc
            if hl_len >= 5:
                b_all["ma5_d"] += 1
                tgt_m["ma5_d"] += 1
                if adj_c >= sum(hl_list[-5:]) / 5.0:
                    b_all["ma5_n"] += 1
                    tgt_m["ma5_n"] += 1
            if hl_len >= 20:
                b_all["ma20_d"] += 1
                tgt_m["ma20_d"] += 1
                if adj_c >= sum(hl_list[-20:]) / 20.0:
                    b_all["ma20_n"] += 1
                    tgt_m["ma20_n"] += 1
            if hl_len >= 60:
                b_all["ma60_d"] += 1
                tgt_m["ma60_d"] += 1
                if adj_c >= sum(hl_list[-60:]) / 60.0:
                    b_all["ma60_n"] += 1
                    tgt_m["ma60_n"] += 1
                if adj_c >= max(hl_list[-60:]) - 1e-9:
                    b_all["nh60"] += 1
                    tgt_m["nh60"] += 1
                if adj_c <= min(hl_list[-60:]) + 1e-9:
                    b_all["nl60"] += 1
                    tgt_m["nl60"] += 1

            if d_idx == latest_idx:
                sec = code_to_sector.get(code)
                is_lu_now = bool(status and status["limit_up"])
                is_br_now = bool(status and status["broken_board"])
                is_ow_now = bool(status and status["one_word_up"])
                pct_show = pct_for_broad if pct_for_broad is not None else ((c - prev_c) / prev_c * 100.0 if prev_c > 0 else 0.0)
                amp_base = lim_ref if (lim_ref and lim_ref > 0) else (prev_c if prev_c > 0 else o)
                amp_pct = round((h - l) / amp_base * 100.0, 2) if (amp_base and amp_base > 0 and h >= l) else None
                sm = screener_meta.get(code) or {}
                rs_val = int(sm["rsRating"]) if sm.get("rsRating") is not None else None
                inst_yi_stock = inst_lots * 1000.0 * c / 1e8

                latest_day_stock_stats[code] = {
                    "name": name, "sector": sec or "未分類", "close": c, "pct": pct_show,
                    "vol": vol, "amplitude_pct": amp_pct,
                    "turnover_yi": tv_yi, "is_lu": is_lu_now, "is_broken": is_br_now, "inst_yi": inst_yi_stock,
                }
                cand_obj = {
                    "code": code, "name": name, "close": round(c, 2), "pct": round(pct_show, 2),
                    "turnover_yi": round(tv_yi, 2), "vol": int(round(vol)),
                    "is_lu": is_lu_now, "is_broken": is_br_now, "streak": new_streak_map.get(code, 0),
                    "rs": rs_val, "is_disposal": bool(sm.get("isDisposal")), "is_notice": bool(sm.get("isNotice")),
                }
                if sec and sec != "ETF":
                    sector_stock_counts[sec].add(code)
                    sd = latest_sector_stats[sec]
                    sd["stock_count"] += 1
                    sd["turnover_yi"] += tv_yi
                    sd["sum_pct"] += pct_show
                    sd["pct_cnt"] += 1
                    sd["inst_net_yi"] += inst_yi_stock
                    if is_lu_now:
                        sd["lu_cnt"] += 1
                        latest_sector_lu[sec] += 1
                    if is_br_now:
                        sd["broken_cnt"] += 1
                    if pct_show >= 3.0:
                        latest_sector_strong_tv[sec] += tv_yi
                    sd["candidates"].append(cand_obj)
                    latest_stock_lookup_raw[code] = (name, round(pct_show, 2), sec, 1 if is_lu_now else 0)

                if code in subtheme_code_to_ids:
                    for tid in subtheme_code_to_ids[code]:
                        td = latest_subtheme_stats[tid]
                        td["stock_count"] += 1
                        td["turnover_yi"] += tv_yi
                        td["sum_pct"] += pct_show
                        td["pct_cnt"] += 1
                        td["inst_net_yi"] += inst_yi_stock
                        if is_lu_now:
                            td["lu_cnt"] += 1
                        if is_br_now:
                            td["broken_cnt"] += 1
                        td["candidates"].append(dict(cand_obj))

                if is_lu_now:
                    st_num = new_streak_map.get(code, 1)
                    is_liq = (tv_yi >= 0.5) and (not is_ow_now or vol >= 100.0)
                    item_lu = {
                        "code": code, "name": name, "sector": sec or "未分類",
                        "close": round(c, 2), "pct": round(pct_show, 2), "streak": st_num,
                        "one_word": is_ow_now, "turnover_yi": round(tv_yi, 2), "vol": int(round(vol)),
                        "is_liquid": is_liq, "rs": rs_val, "dt_ratio": safe_round(row_dt_ratio, 1),
                    }
                    latest_streak_raw.append(item_lu)
                    if st_num == 1:
                        latest_first_board_raw.append(item_lu)
                elif is_br_now and status and status.get("lu_px"):
                    lu_px = float(status["lu_px"])
                    drop_pct = round((c - lu_px) / lu_px * 100.0, 2) if lu_px > 0 else 0.0
                    latest_broken_raw.append({
                        "code": code, "name": name, "sector": sec or "未分類",
                        "close": round(c, 2), "pct": round(pct_show, 2), "drop_from_lu_pct": drop_pct,
                        "turnover_yi": round(tv_yi, 2), "rs": rs_val, "dt_ratio": safe_round(row_dt_ratio, 1),
                        "inst_yi": round(inst_yi_stock, 2),
                    })

            prev_raw_close[code] = c
            prev_d_idx[code] = d_idx

        lu_codes_by_date[dt] = cur_lu_codes
        if 20 <= d_idx <= n_days - 4:
            for code in cur_lu_codes:
                pending_t1[d_idx + 1].append((d_idx, code))
                pending_t3[d_idx + 3].append((d_idx, code, adj_close_hist[code][-1]))
                if d_idx <= n_days - 6:
                    pending_t5[d_idx + 5].append((d_idx, code, adj_close_hist[code][-1]))

        hb_hist.append({"d": dt, "base": hb_base, "cont": hb_cont, "mild": hb_mild, "nuke": hb_nuke, "nuke_codes": hb_nuke_codes_today})
        if d_idx >= cap_style_start_idx:
            cap_style_hist.append({"lu_px": cs_lu_px, "tv_px": cs_tv_px, "lu_tv": cs_lu_tv, "tv_tv": cs_tv_tv})

        eqw_all_val *= (1.0 + (sum(rets_all) / len(rets_all) if rets_all else 0.0))
        eqw_twse_val *= (1.0 + (sum(rets_twse) / len(rets_twse) if rets_twse else 0.0))
        eqw_otc_val *= (1.0 + (sum(rets_otc) / len(rets_otc) if rets_otc else 0.0))
        eqw_all_series.append(eqw_all_val)
        eqw_twse_series.append(eqw_twse_val)
        eqw_otc_series.append(eqw_otc_val)

        adl_all += b_all["adv"] - b_all["dec"]
        adl_twse += b_twse["adv"] - b_twse["dec"]
        adl_otc += b_otc["adv"] - b_otc["dec"]

        attempts = lu_cnt + broken_cnt
        lock_rate_pct = round(lu_cnt / attempts * 100.0, 1) if attempts > 0 else None
        one_word_ratio = round(one_word_cnt / lu_cnt * 100.0, 1) if lu_cnt > 0 else None
        prev_lu_n = len(prev_lu_close_rets)
        prev_lu_open_prem = round(sum(prev_lu_open_prems) / len(prev_lu_open_prems), 2) if prev_lu_open_prems else None
        prev_lu_close_ret = round(sum(prev_lu_close_rets) / prev_lu_n, 2) if prev_lu_n > 0 else None
        prev_lu_win_rate = round(prev_lu_wins / prev_lu_n * 100.0, 1) if prev_lu_n > 0 else None
        prev_lu_stifle_rate = round(prev_lu_stifles / prev_lu_n * 100.0, 1) if prev_lu_n > 0 else None

        prev_broken_n = len(prev_broken_rets)
        broken_repair_rate = round(prev_broken_repair_cnt / prev_broken_n * 100.0, 1) if prev_broken_n > 0 else None
        broken_repair_ret = round(sum(prev_broken_rets) / prev_broken_n, 2) if prev_broken_n > 0 else None
        prev_ld_n = len(prev_ld_rets)
        ld_antinuke_rate = round(prev_ld_antinuke_cnt / prev_ld_n * 100.0, 1) if prev_ld_n > 0 else None
        ld_antinuke_ret = round(sum(prev_ld_rets) / prev_ld_n, 2) if prev_ld_n > 0 else None

        eff_max_streak = liq_max_st if liq_max_st > 0 else raw_max_st
        max_streak_fallback = (liq_max_st == 0 and raw_max_st > 0)
        promo_1to2_rate = round(promo_1to2_hit / promo_1to2_base * 100.0, 1) if promo_1to2_base > 0 else None
        promo_2to3_rate = round(promo_2to3_hit / promo_2to3_base * 100.0, 1) if promo_2to3_base > 0 else None
        promo_3plus_rate = round(promo_3plus_hit / promo_3plus_base * 100.0, 1) if promo_3plus_base > 0 else None

        turnover_hist.append(turnover_yi)
        ma20_tv = sum(turnover_hist[-20:]) / min(20, len(turnover_hist))
        vol_ratio_20d = round(turnover_yi / ma20_tv, 2) if ma20_tv > 0 else None

        if len(dt_vals) >= 100:
            dt_avg = round(sum(dt_vals) / len(dt_vals), 1)
            dt_high_pct = round(dt_high_cnt / len(dt_vals) * 100.0, 1)
        else:
            dt_avg = dt_high_pct = None
        dt_ratio_hist.append(dt_avg)
        dt_high_hist.append(dt_high_pct)

        def _pct(num: int, den: int) -> float:
            return round(num / den * 100.0, 1) if den > 0 else 0.0

        pct_ma5_all = _pct(b_all["ma5_n"], b_all["ma5_d"])
        pct_ma20_all = _pct(b_all["ma20_n"], b_all["ma20_d"])
        pct_ma60_all = _pct(b_all["ma60_n"], b_all["ma60_d"])

        temp, breakdown = compute_temperature_and_breakdown(
            lu_cnt=lu_cnt, ld_cnt=ld_cnt, lock_rate_pct=lock_rate_pct,
            prev_lu_close_ret=prev_lu_close_ret, prev_lu_win_rate=prev_lu_win_rate,
            prev_lu_stifle_rate=prev_lu_stifle_rate, pct_ma20=pct_ma20_all,
            pct_ma5=pct_ma5_all, max_streak=eff_max_streak, vol_ratio_20d=vol_ratio_20d,
            max_streak_raw=raw_max_st, prev_lu_cnt=prev_lu_cnt,
        )

        daily_records.append({
            "d": dt, "lu": lu_cnt, "ld": ld_cnt, "broken": broken_cnt,
            "one_word": one_word_cnt, "one_word_ratio": one_word_ratio, "lock_rate": lock_rate_pct,
            "max_streak": eff_max_streak, "max_streak_raw": raw_max_st, "max_streak_fallback": max_streak_fallback,
            "promo_1to2_hit": promo_1to2_hit, "promo_1to2_base": promo_1to2_base, "promo_1to2_rate": promo_1to2_rate,
            "promo_2to3_hit": promo_2to3_hit, "promo_2to3_base": promo_2to3_base, "promo_2to3_rate": promo_2to3_rate,
            "promo_3plus_hit": promo_3plus_hit, "promo_3plus_base": promo_3plus_base, "promo_3plus_rate": promo_3plus_rate,
            "prev_lu_n": prev_lu_n, "prev_lu_open_prem": prev_lu_open_prem,
            "prev_lu_close_ret": prev_lu_close_ret, "prev_lu_win_rate": prev_lu_win_rate,
            "prev_lu_stifle_rate": prev_lu_stifle_rate,
            "prev_broken_n": prev_broken_n, "prev_broken_repair_cnt": prev_broken_repair_cnt,
            "broken_repair_rate": broken_repair_rate, "broken_repair_ret": broken_repair_ret,
            "prev_ld_n": prev_ld_n, "prev_ld_antinuke_cnt": prev_ld_antinuke_cnt,
            "ld_antinuke_rate": ld_antinuke_rate, "ld_antinuke_ret": ld_antinuke_ret,
            "temp": temp, "temp_breakdown": breakdown,
            "pct_ma5": pct_ma5_all, "pct_ma20": pct_ma20_all, "pct_ma60": pct_ma60_all,
            "twse_ma5": _pct(b_twse["ma5_n"], b_twse["ma5_d"]), "twse_ma20": _pct(b_twse["ma20_n"], b_twse["ma20_d"]), "twse_ma60": _pct(b_twse["ma60_n"], b_twse["ma60_d"]),
            "otc_ma5": _pct(b_otc["ma5_n"], b_otc["ma5_d"]), "otc_ma20": _pct(b_otc["ma20_n"], b_otc["ma20_d"]), "otc_ma60": _pct(b_otc["ma60_n"], b_otc["ma60_d"]),
            "adv": b_all["adv"], "dec": b_all["dec"], "adl_all": adl_all, "adl_twse": adl_twse, "adl_otc": adl_otc,
            "nh60": b_all["nh60"], "nl60": b_all["nl60"],
            "nh_nl_ratio": round(b_all["nh60"] / b_all["nl60"], 2) if b_all["nl60"] > 0 else (float(b_all["nh60"]) if b_all["nh60"] > 0 else None),
            "turnover_yi": round(turnover_yi, 1), "vol_ratio_20d": vol_ratio_20d,
            "dt_ratio": dt_avg, "dt_high_pct": dt_high_pct,
            "inst_f_yi": round(inst_f_yi, 1), "inst_t_yi": round(inst_t_yi, 1), "inst_d_yi": round(inst_d_yi, 1), "inst_tot_yi": round(inst_tot_yi, 1),
            "margin_lots_chg": int(round(margin_lots_chg)),
        })
        prev_lu_codes = cur_lu_codes
        prev_broken_codes = cur_broken_codes
        prev_ld_codes = cur_ld_codes
        prev_high_board_codes = cur_high_board_codes
        streak_map = new_streak_map

    # ── 補充指數、3 日 EMA 平滑、v2.0 階段閘門、統一空頭降階與每日等權 6 年校準 ──
    idx_rows, index_source = splice_index_series(
        dates, official_index_days, macro_archive.get("days") or {}, eqw_all_series, eqw_twse_series, eqw_otc_series
    )
    lab_regime_latest = scorecard.get("current_regime")

    def _new_calib_bucket() -> dict[str, Any]:
        return {"days": 0, "sample_stocks": 0, "t1_open": [], "t1_close": [], "t1_win": [], "t1_stifle": [], "t3_ret": [], "t3_win": []}

    stage_buckets: dict[str, dict[str, Any]] = {k: _new_calib_bucket() for k in STAGE_META}
    bear_split_buckets: dict[str, dict[str, dict[str, Any]]] = {
        k: {"normal": _new_calib_bucket(), "bear": _new_calib_bucket()} for k in STAGE_META
    }

    ema3_prev = 0.0
    prev_stage_loop: str | None = None
    for i, rec in enumerate(daily_records):
        op5 = [daily_records[j]["prev_lu_open_prem"] for j in range(max(0, i - 4), i + 1) if daily_records[j]["prev_lu_open_prem"] is not None]
        cl5 = [daily_records[j]["prev_lu_close_ret"] for j in range(max(0, i - 4), i + 1) if daily_records[j]["prev_lu_close_ret"] is not None]
        rec["prev_lu_open_prem_ma5"] = round(sum(op5) / len(op5), 2) if op5 else None
        rec["prev_lu_close_ret_ma5"] = round(sum(cl5) / len(cl5), 2) if cl5 else None

        ema3 = rec["temp"] if i == 0 else (0.5 * rec["temp"] + 0.5 * ema3_prev)
        ema3_prev = ema3
        rec["temp_ema3"] = round(ema3, 1)
        rec["temp_delta_5d"] = round(rec["temp"] - daily_records[i - 5]["temp"], 1) if i >= 5 else 0.0
        rec["temp_ema3_delta_5d"] = round(rec["temp_ema3"] - daily_records[i - 5]["temp_ema3"], 1) if i >= 5 else 0.0

        tc, oc = idx_rows[i]["c"], idx_rows[i]["otc_c"]
        t_win = [idx_rows[j]["c"] for j in range(max(0, i - 19), i + 1) if idx_rows[j]["c"]]
        t_win60 = [idx_rows[j]["c"] for j in range(max(0, i - 59), i + 1) if idx_rows[j]["c"]]
        o_win = [idx_rows[j]["otc_c"] for j in range(max(0, i - 19), i + 1) if idx_rows[j]["otc_c"]]
        t_ma20 = sum(t_win) / len(t_win) if len(t_win) >= 20 else None
        t_ma60 = sum(t_win60) / len(t_win60) if len(t_win60) >= 60 else None
        t_hi20 = max(t_win) if len(t_win) >= 20 else None
        o_ma20 = sum(o_win) / len(o_win) if len(o_win) >= 20 else None
        t_5d_pct = ((tc / idx_rows[i - 5]["c"] - 1.0) * 100.0) if (i >= 5 and idx_rows[i - 5]["c"]) else None
        pm20_5d = daily_records[i - 5]["pct_ma20"] if i >= 5 else None
        div_alert, div_reasons = detect_divergence(tc, t_ma20, t_hi20, t_5d_pct, oc, o_ma20, rec["pct_ma20"], pm20_5d)

        rec["taiex"] = safe_round(tc, 2)
        rec["taiex_pct"] = safe_round(idx_rows[i]["pct"], 2)
        rec["taiex_ma20"] = safe_round(t_ma20, 2)
        rec["taiex_ma60"] = safe_round(t_ma60, 2)
        rec["taiex_vs_ma20_pct"] = round((tc - t_ma20) / t_ma20 * 100.0, 2) if (tc and t_ma20 and t_ma20 > 0) else None
        rec["taiex_vs_ma60_pct"] = round((tc - t_ma60) / t_ma60 * 100.0, 2) if (tc and t_ma60 and t_ma60 > 0) else None
        rec["otc"] = safe_round(oc, 2)
        rec["otc_pct"] = safe_round(idx_rows[i]["otc_pct"], 2)
        rec["otc_idx_ma20"] = safe_round(o_ma20, 2)
        rec["twse_turnover_yi"] = safe_round(idx_rows[i]["twse_turnover_yi"], 1)
        rec["div_alert"] = div_alert
        rec["div_reasons"] = div_reasons

        stage = classify_stage(
            temp=rec["temp"], temp_ema3=rec["temp_ema3"], temp_ema3_delta_5d=rec["temp_ema3_delta_5d"],
            lu_cnt=rec["lu"], ld_cnt=rec["ld"], broken_cnt=rec["broken"], lock_rate_pct=rec["lock_rate"],
            prev_lu_stifle_rate=rec["prev_lu_stifle_rate"], prev_lu_close_ret=rec["prev_lu_close_ret"],
            pct_ma20=rec["pct_ma20"],
            prev_temp=(daily_records[i - 1]["temp"] if i > 0 else None),
            taiex_pct=idx_rows[i]["pct"],
            prev_stage=prev_stage_loop,
        )
        prev_stage_loop = stage
        rec["stage"] = stage
        rec["bear_override"] = compute_bear_override(stage, rec["pct_ma20"], tc, t_ma20, oc, o_ma20, lab_regime_latest)

        # v2.0 每日等權校準（納入 lu==0 冰點日，剔除冷啟動前 20 日與末尾 3 日）
        if 20 <= i <= n_days - 4:
            sb = stage_buckets[stage]
            sb["days"] += 1
            split_key = "bear" if rec["bear_override"] else "normal"
            bb = bear_split_buckets[stage][split_key]
            bb["days"] += 1
            o1 = sig_t1_obs.get(i, [])
            if o1:
                n1 = len(o1)
                d_op = sum(x[0] for x in o1) / n1
                d_cl = sum(x[1] for x in o1) / n1
                d_win = sum(1 for x in o1 if x[2]) / n1 * 100.0
                d_stf = sum(1 for x in o1 if x[3]) / n1 * 100.0
                for target in (sb, bb):
                    target["sample_stocks"] += n1
                    target["t1_open"].append(d_op)
                    target["t1_close"].append(d_cl)
                    target["t1_win"].append(d_win)
                    target["t1_stifle"].append(d_stf)
            o3 = sig_t3_obs.get(i, [])
            if o3:
                n3 = len(o3)
                d_r3 = sum(x[0] for x in o3) / n3
                d_w3 = sum(1 for x in o3 if x[1]) / n3 * 100.0
                for target in (sb, bb):
                    target["t3_ret"].append(d_r3)
                    target["t3_win"].append(d_w3)

    def _finalize_bucket(sk: str, sb: dict[str, Any], total_d: int) -> dict[str, Any]:
        n1_d, n3_d = len(sb["t1_close"]), len(sb["t3_ret"])
        return {
            "stage": sk, "label": STAGE_META[sk]["label"], "days": sb["days"],
            "day_share_pct": round(sb["days"] / total_d * 100.0, 1) if total_d > 0 else 0.0,
            "sample_stocks": sb["sample_stocks"],
            "sample_days_t1": n1_d,
            "t1_open_prem": round(sum(sb["t1_open"]) / n1_d, 2) if n1_d > 0 else None,
            "t1_close_ret": round(sum(sb["t1_close"]) / n1_d, 2) if n1_d > 0 else None,
            "t1_win_rate": round(sum(sb["t1_win"]) / n1_d, 1) if n1_d > 0 else None,
            "t1_stifle_rate": round(sum(sb["t1_stifle"]) / n1_d, 1) if n1_d > 0 else None,
            "t3_ret": round(sum(sb["t3_ret"]) / n3_d, 2) if n3_d > 0 else None,
            "t3_win_rate": round(sum(sb["t3_win"]) / n3_d, 1) if n3_d > 0 else None,
        }

    total_calib_days = sum(b["days"] for b in stage_buckets.values())
    stage_calibration = [_finalize_bucket(sk, stage_buckets[sk], total_calib_days) for sk in ("ice", "startup", "main_rally", "climax", "ebb")]
    stage_calibration_bear_split = {
        sk: {
            "normal": _finalize_bucket(sk, bear_split_buckets[sk]["normal"], total_calib_days),
            "bear": _finalize_bucket(sk, bear_split_buckets[sk]["bear"], total_calib_days),
        }
        for sk in ("main_rally", "climax")
    }

    # ── 動能微結構 2.1：高標核按鈕（含注意/處置標籤）、完整連板晉級漏斗、資金風格偏好、虧錢效應止血 ──
    latest_dt = dates[-1]
    nd_map, nd_status = fetch_notice_disposal_map(latest_dt, screener_meta, live_fetch=live_notice_fetch)

    hb_today = hb_hist[-1] if hb_hist else {"base": 0, "cont": 0, "mild": 0, "nuke": 0, "nuke_codes": []}
    hb_20 = hb_hist[-20:]
    hb20_base = sum(x["base"] for x in hb_20)
    hb20_cont = sum(x["cont"] for x in hb_20)
    hb20_nuke = sum(x["nuke"] for x in hb_20)
    today_hb_raw = [
        {
            "code": x["code"], "name": x["name"], "streak": x["streak"],
            "turnover_yi": x["turnover_yi"], "one_word": x["one_word"], "is_liquid": x["is_liquid"],
        }
        for x in latest_streak_raw if x["streak"] >= 3
    ]
    today_hb_raw.sort(key=lambda x: (-x["streak"], -x["turnover_yi"]))
    today_high_board_watch = attach_notice_disposal_tags(today_hb_raw[:8], nd_map)
    today_nuke_items = attach_notice_disposal_tags(
        [{"code": c, "name": (latest_day_stock_stats.get(c) or {}).get("name", "")} for c in hb_today["nuke_codes"][:5]],
        nd_map,
    )
    high_board_nuke = {
        "today_base": hb_today["base"],
        "today_cont_cnt": hb_today["cont"],
        "today_mild_cnt": hb_today["mild"],
        "today_nuke_cnt": hb_today["nuke"],
        "today_nuke_codes": hb_today["nuke_codes"][:5],
        "today_nuke_items": today_nuke_items,
        "today_high_board_watch": today_high_board_watch,
        "alert": hb_today["nuke"] >= 2,
        "avg20_base": hb20_base,
        "avg20_nuke_rate": round(hb20_nuke / hb20_base * 100.0, 1) if hb20_base > 0 else None,
        "avg20_survival_rate": round((hb20_base - hb20_nuke) / hb20_base * 100.0, 1) if hb20_base > 0 else None,
        "avg20_cont_rate": round(hb20_cont / hb20_base * 100.0, 1) if hb20_base > 0 else None,
    }

    def _agg_promo(recs: list[dict[str, Any]], key: str) -> dict[str, Any]:
        h = sum(int(r.get(f"{key}_hit") or 0) for r in recs)
        b = sum(int(r.get(f"{key}_base") or 0) for r in recs)
        return {"hit": h, "base": b, "rate": round(h / b * 100.0, 1) if b > 0 else None}

    latest_rec_pre = daily_records[-1]
    promotion_funnel = {
        "today": {
            "p12": {"hit": latest_rec_pre["promo_1to2_hit"], "base": latest_rec_pre["promo_1to2_base"], "rate": latest_rec_pre["promo_1to2_rate"]},
            "p23": {"hit": latest_rec_pre["promo_2to3_hit"], "base": latest_rec_pre["promo_2to3_base"], "rate": latest_rec_pre["promo_2to3_rate"]},
            "p3p": {"hit": latest_rec_pre["promo_3plus_hit"], "base": latest_rec_pre["promo_3plus_base"], "rate": latest_rec_pre["promo_3plus_rate"]},
        },
        "avg20": {
            "p12": _agg_promo(daily_records[-20:], "promo_1to2"),
            "p23": _agg_promo(daily_records[-20:], "promo_2to3"),
            "p3p": _agg_promo(daily_records[-20:], "promo_3plus"),
        },
    }

    def _agg_style(items: list[dict[str, Any]]) -> dict[str, Any]:
        lpx = {"lt50": 0, "mid50_200": 0, "gt200": 0}
        tpx = {"lt50": 0.0, "mid50_200": 0.0, "gt200": 0.0}
        ltv = {"lt2": 0, "mid2_20": 0, "ge20": 0}
        ttv = {"lt2": 0.0, "mid2_20": 0.0, "ge20": 0.0}
        for it in items:
            for k in lpx:
                lpx[k] += it["lu_px"][k]
                tpx[k] += it["tv_px"][k]
            for k in ltv:
                ltv[k] += it["lu_tv"][k]
                ttv[k] += it["tv_tv"][k]
        def _share(m: dict[str, Any]) -> dict[str, float]:
            tot = sum(m.values())
            return {k: (round(v / tot * 100.0, 1) if tot > 0 else 0.0) for k, v in m.items()}
        return {"lu_by_price": _share(lpx), "tv_by_price": _share(tpx), "lu_by_tv": _share(ltv), "tv_by_tv": _share(ttv)}

    capital_style = {"d5": _agg_style(cap_style_hist[-5:]), "d20": _agg_style(cap_style_hist[-20:])}
    loss_bleed_turnaround = compute_loss_bleed_turnaround(daily_records)
    microstructure = {
        "high_board_nuke": high_board_nuke,
        "promotion_funnel": promotion_funnel,
        "capital_style": capital_style,
        "loss_bleed_turnaround": loss_bleed_turnaround,
    }

    # ── 6 年歷史相似盤勢鏡像（Historical Twins v2.0）──
    historical_twins = compute_historical_twins(daily_records, sig_t1_obs, sig_t3_obs, sig_t5_obs, exclude_recent_days=20, top_k=5)

    # ── 美股隔夜 × 台股次日 5~6 年條件勝率矩陣（v2.1 連假累計＋水溫 3 態二維）──
    us_cond_matrix = compute_us_conditional_matrix(us_obj, daily_records, idx_rows, macro_raw.get("us_market"))

    # ── VIP 27 家分點溫度計 + 留倉 + 純 14 家高危倒貨雙級分層 Top 10 + 鎖漲溢價對照 ──
    print("[INFO] Aggregating 27 VIP brokers (pure-14 dual-tier dump & LU premium compare)...")
    vip_data = aggregate_vip_brokers(
        merged_brokers, vip_price_lookup, fallback_prices, code_to_sector,
        lu_codes_by_date=lu_codes_by_date, latest_day_stock_stats=latest_day_stock_stats,
    )
    stock_vip_tags = vip_data.pop("latest_stock_vip_tags", {})
    vip_sec_flows = vip_data.pop("latest_sector_flows", {})
    lu_stock_factions = vip_data.pop("lu_stock_factions", {})
    vip_data["lu_premium_compare"] = compute_vip_lu_premium_compare(lu_stock_factions, lu_next_day_obs)
    attach_fundamental_tags(vip_data.get("dump_watchlist") or [], fund_map)
    attach_notice_disposal_tags(vip_data.get("dump_watchlist") or [], nd_map)
    vip_series_keys = (
        "d", "foreign_net", "swing_net", "daytrade_net",
        "foreign_heavy", "swing_heavy", "daytrade_pure_heavy",
        "dt_pure_overnight_yi", "dt_pure_lu_overnight_yi", "dt_hq_overnight_yi",
    )
    vip_data["series"] = [
        {k: row[k] for k in vip_series_keys if k in row}
        for row in (vip_data.get("series") or [])[-120:]
    ]

    # ── 35 官方產業 & 25 條動能細分次題材 RRG + 5 日資金斜率 + 籌碼標籤 ──
    print("[INFO] Computing 35-sector & 25-subtheme RRG, 5d share delta & mainline HHI...")
    rrg_dates = dates[rrg_start_idx:]
    bench_idx_arr: list[float] = []
    b_val = 100.0
    for ri in range(len(rrg_dates)):
        b_val *= (1.0 + ((all_ord_daily_rets[ri] / all_ord_daily_cnt[ri]) if all_ord_daily_cnt[ri] > 0 else 0.0))
        bench_idx_arr.append(b_val)

    sec_idx_map: dict[str, list[float]] = {}
    for sec, day_rets in sector_daily_rets.items():
        if not sector_stock_counts.get(sec):
            continue
        arr, v = [], 100.0
        for rets in day_rets:
            v *= (1.0 + ((sum(rets) / len(rets)) if rets else 0.0))
            arr.append(v)
        sec_idx_map[sec] = arr

    rrg_short5 = compute_rrg_snapshot(rrg_dates, sec_idx_map, bench_idx_arr, window=5, trail_len=5)
    rrg_swing20 = compute_rrg_snapshot(rrg_dates, sec_idx_map, bench_idx_arr, window=20, trail_len=5)
    mainline = compute_mainline_concentration(dict(latest_sector_lu), dict(latest_sector_strong_tv))

    day_totals_share = [sum(m.values()) or 1.0 for m in sector_tv_by_day]
    latest_tot_tv = sum(sd["turnover_yi"] for sd in latest_sector_stats.values()) or 1.0
    sector_names_sorted = sorted(latest_sector_stats.keys())
    sector_id_map = {sec: i for i, sec in enumerate(sector_names_sorted)}
    sectors_payload: list[dict[str, Any]] = []

    for sec in sector_names_sorted:
        sd = latest_sector_stats[sec]
        cands = sd["candidates"]
        cands.sort(key=lambda x: (1 if x["is_lu"] else 0, x["streak"], x["pct"], x["turnover_yi"]), reverse=True)
        leaders = attach_notice_disposal_tags(attach_fundamental_tags([_slim_leader(c) for c in cands[:6]], fund_map), nd_map)
        vf = vip_sec_flows.get(sec) or {"smart_net_yi": 0.0, "smart_pos_yi": 0.0, "dt_net_yi": 0.0, "dt_pos_yi": 0.0}
        avg_pct = round(sd["sum_pct"] / sd["pct_cnt"], 2) if sd["pct_cnt"] > 0 else 0.0
        today_share = round(sd["turnover_yi"] / latest_tot_tv * 100.0, 2)

        prev_shares = []
        s_len = len(sector_tv_by_day)
        for j in range(max(0, s_len - 6), max(0, s_len - 1)):
            prev_shares.append(sector_tv_by_day[j].get(sec, 0.0) / day_totals_share[j] * 100.0)
        avg_prev_share = (sum(prev_shares) / len(prev_shares)) if prev_shares else today_share
        share_delta_5d = round(today_share - avg_prev_share, 2)

        ctag = classify_sector_chip_tag(avg_pct, vf["smart_net_yi"], vf["smart_pos_yi"], vf["dt_pos_yi"])
        sectors_payload.append({
            "id": sector_id_map[sec], "name": sec, "stock_count": sd["stock_count"], "is_small": sd["stock_count"] < 5,
            "turnover_yi": round(sd["turnover_yi"], 2), "turnover_share_pct": today_share,
            "turnover_share_delta_5d": share_delta_5d, "avg_pct": avg_pct,
            "lu_cnt": sd["lu_cnt"], "broken_cnt": sd["broken_cnt"], "inst_net_yi": round(sd["inst_net_yi"], 2),
            "vip_smart_net_yi": vf["smart_net_yi"], "vip_dt_net_yi": vf["dt_net_yi"],
            "chip_tag": ctag["key"], "chip_tag_label": ctag["label"],
            "short5": rrg_short5.get(sec), "swing20": rrg_swing20.get(sec), "leaders": leaders,
        })

    subthemes_payload, subthemes_meta = compute_subthemes_payload(
        rrg_dates, bench_idx_arr, subtheme_daily_rets, subtheme_tv_by_day,
        latest_subtheme_stats, latest_tot_tv, stock_vip_tags, fund_map,
    )
    for st_item in subthemes_payload:
        attach_notice_disposal_tags(st_item.get("leaders") or [], nd_map)

    stock_lookup = {
        code: [nm, pct, sector_id_map[sec], is_lu]
        for code, (nm, pct, sec, is_lu) in latest_stock_lookup_raw.items()
        if sec in sector_id_map
    }

    # ── 板塊復盤 3 頁籤清單（附 VIP 標籤 + 第 4 站基本面微標籤 + 官方注意/處置標籤）──
    def _attach_vip(item: dict[str, Any]) -> dict[str, Any]:
        vi = stock_vip_tags.get(item["code"]) or {}
        item["vip_tag"] = vi.get("vip_tag", "")
        item["vip_label"] = vi.get("vip_label", "")
        item["smart_net_yi"] = vi.get("smart_net_yi", 0.0)
        item["dt_pure_net_yi"] = vi.get("dt_pure_net_yi", 0.0)
        return item

    multi_streak = [_attach_vip(dict(x)) for x in latest_streak_raw if x["streak"] >= 2]
    if multi_streak:
        multi_streak.sort(key=lambda x: (-x["streak"], -x["turnover_yi"]))
        streak_leaders_out = attach_notice_disposal_tags(attach_fundamental_tags(multi_streak[:25], fund_map), nd_map)
    else:
        tmp_lu = [_attach_vip(dict(x)) for x in latest_streak_raw]
        tmp_lu.sort(key=lambda x: (-x["turnover_yi"], -x["pct"]))
        streak_leaders_out = attach_notice_disposal_tags(attach_fundamental_tags(tmp_lu[:10], fund_map), nd_map)

    first_boards = [_attach_vip(dict(x)) for x in latest_first_board_raw]
    first_boards.sort(key=lambda x: (-x["turnover_yi"], -x["pct"]))
    first_board_top15 = attach_notice_disposal_tags(attach_fundamental_tags(first_boards[:15], fund_map), nd_map)

    broken_boards = []
    for raw_b in latest_broken_raw:
        b = _attach_vip(dict(raw_b))
        sn = float(b.get("smart_net_yi") or 0.0)
        inst_y = float(b.get("inst_yi") or 0.0)
        if sn >= 0.5 or (sn >= -0.2 and inst_y >= 0.5 and b["pct"] >= 3.0):
            b["absorb_tag"], b["absorb_label"] = "absorb", "🛡️ 承接洗盤"
        elif sn <= -0.5 or b["pct"] < 1.0:
            b["absorb_tag"], b["absorb_label"] = "dump", "⚠️ 炸板出貨"
        else:
            b["absorb_tag"], b["absorb_label"] = "neutral", "觀察分歧"
        broken_boards.append(b)
    broken_boards.sort(key=lambda x: (-x["turnover_yi"], -x["pct"]))
    broken_board_top15 = attach_notice_disposal_tags(attach_fundamental_tags(broken_boards[:15], fund_map), nd_map)

    # ── 跳空開高歷史統計 ──
    real_ohlc_rows = [r for r in idx_rows if r.get("o") and r.get("c") and r["o"] > 0 and r["c"] > 0]
    if len(real_ohlc_rows) >= 60:
        open_gap_stats = compute_open_gap_stats(real_ohlc_rows, "TWSE 官方加權指數 OHLC")
    else:
        open_gap_stats = compute_open_gap_stats(
            [{"d": dates[i], "o": eqw_twse_series[i], "c": eqw_twse_series[i]} for i in range(n_days)],
            "合成指數（尚無足夠官方 OHLC）",
        )

    # ── 2026–2027 事件日曆（v2.0 官方修正 18 處）──
    events_calendar = build_event_calendar((2026, 2027))
    upcoming_14d, near_3td_alerts = [], []
    for ev in events_calendar:
        cal_days = (date.fromisoformat(ev["date"]) - date.fromisoformat(latest_dt)).days
        if 0 <= cal_days <= 14:
            td_left = trading_days_between(latest_dt, ev["date"])
            ev_item = {**ev, "cal_days": cal_days, "trading_days": td_left}
            upcoming_14d.append(ev_item)
            if ev["severity"] == "high" and 0 <= td_left <= 3:
                near_3td_alerts.append(ev_item)

    # ── 最新作戰卡、雙向 Top 3 與改善埋伏 Top 3 ──
    latest = daily_records[-1]
    stage_key = latest["stage"]
    stage_info = STAGE_META[stage_key]
    bear_ov = bool(latest["bear_override"])
    vr = latest["vol_ratio_20d"]
    vol_label = "N/A" if vr is None else ("攻擊增量" if vr >= 1.25 else ("健康量能" if vr >= 0.85 else ("退潮縮量" if vr >= 0.70 else "窒息量")))

    top3_focus = select_top3_focus_sectors(sectors_payload)
    imp_cands = [
        sp for sp in sectors_payload
        if not sp["is_small"] and (sp.get("short5") or {}).get("quad") == "improving" and sp["vip_smart_net_yi"] > -5.0
    ]
    imp_cands.sort(key=lambda sp: (-sp["vip_smart_net_yi"], -sp["turnover_share_delta_5d"], -sp["avg_pct"]))
    rrg_improving_top3 = [
        {"id": sp["id"], "name": sp["name"], "avg_pct": sp["avg_pct"], "lu_cnt": sp["lu_cnt"], "vip_smart_net_yi": sp["vip_smart_net_yi"], "turnover_share_delta_5d": sp["turnover_share_delta_5d"]}
        for sp in imp_cands[:3]
    ]

    dt_pctile_latest = percentile_rank([v for v in dt_ratio_hist if v is not None], latest["dt_ratio"]) if latest["dt_ratio"] is not None else None
    dt_high_pctile_latest = percentile_rank([v for v in dt_high_hist if v is not None], latest["dt_high_pct"]) if latest["dt_high_pct"] is not None else None

    alerts: list[dict[str, str]] = []
    if bear_ov:
        alerts.append({"level": "warning", "title": "空頭大環境反彈（降階操作）", "detail": f"目前 20MA 寬度 {latest['pct_ma20']:.1f}% 或雙指數破月線（實驗室狀態：{scorecard.get('current_regime_zh') or '—'}），短線雖熱但屬反彈性質。"})
    if high_board_nuke["alert"]:
        alerts.append({"level": "danger", "title": "高標股核按鈕預警", "detail": f"昨日 ≥3 連板高標今日 {high_board_nuke['today_nuke_cnt']} 檔大跌/跌停核按鈕：{', '.join(high_board_nuke['today_nuke_codes'])}，嚴控高位接力！"})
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

    advice_parts = []
    if bear_ov:
        advice_parts.append("大盤處於空頭結構，短線雖熱但屬反彈性質，以短打／減碼控倉為主，切忌戀戰")
    elif stage_key == "main_rally" and mainline["mode"] == "mainline":
        advice_parts.append("主升段＋主線集中：積極盯緊 Top 3 主流族群的盤中量價與大單鎖板")
    elif stage_key == "main_rally":
        advice_parts.append("主升段但輪動偏快：鎖定領先/改善象限強勢股，嚴控追高節奏")
    elif stage_key == "startup":
        advice_parts.append("情緒剛啟動／反彈：優先觀察改善區首板與波段＋外資 VIP 同步卡位族群")
    elif stage_key == "climax":
        advice_parts.append("高潮分歧：留意炸板與悶殺升溫，勿情緒化追高、適時分批落袋")
    elif stage_key == "ebb":
        advice_parts.append("退潮修正：縮減出手頻率與部位，等待跌停潮／悶殺收斂與新主線浮現")
    else:
        advice_parts.append("情緒冰點：管住手多看少做，僅關注逆勢抗跌與法人低接核心族群")
    if high_board_nuke["alert"]:
        advice_parts.append("高標核按鈕頻發，避免高位連板接力")
    if latest["div_alert"]:
        advice_parts.append("出現拉積盤背離，勿被加權漲幅迷惑")
    if vip_data["dt_dump_alert"]:
        advice_parts.append("明日 09:00–09:30 避開純隔日沖重押股開高急追")
    action_advice = "；".join(advice_parts) + "。"

    # ── 組裝精簡近期序列與長週期序列 ──
    recent_series = [
        {
            "d": r["d"], "lu": r["lu"], "ld": r["ld"], "broken": r["broken"], "one_word": r["one_word"],
            "lock_rate": r["lock_rate"], "max_streak": r["max_streak"], "max_streak_raw": r["max_streak_raw"],
            "promo_1to2_rate": r["promo_1to2_rate"],
            "prev_lu_open_prem": r["prev_lu_open_prem"], "prev_lu_close_ret": r["prev_lu_close_ret"],
            "prev_lu_win_rate": r["prev_lu_win_rate"], "prev_lu_stifle_rate": r["prev_lu_stifle_rate"],
            "prev_lu_open_prem_ma5": r["prev_lu_open_prem_ma5"], "prev_lu_close_ret_ma5": r["prev_lu_close_ret_ma5"],
            "br_rep": r["broken_repair_rate"], "ld_anti": r["ld_antinuke_rate"],
            "temp": r["temp"], "temp_ema3": r["temp_ema3"], "temp_ema3_delta_5d": r["temp_ema3_delta_5d"],
            "stage": r["stage"], "bear_override": 1 if r["bear_override"] else 0,
            "pct_ma5": r["pct_ma5"], "pct_ma20": r["pct_ma20"], "pct_ma60": r["pct_ma60"],
            "twse_ma20": r["twse_ma20"], "otc_ma20": r["otc_ma20"],
            "adl_all": r["adl_all"], "adl_twse": r["adl_twse"], "adl_otc": r["adl_otc"],
            "nh60": r["nh60"], "nl60": r["nl60"],
            "turnover_yi": r["turnover_yi"], "vol_ratio_20d": r["vol_ratio_20d"],
            "dt_ratio": r["dt_ratio"], "dt_high_pct": r["dt_high_pct"],
            "taiex": r["taiex"], "otc": r["otc"], "div_alert": 1 if r["div_alert"] else 0,
            "inst_f_yi": r["inst_f_yi"], "inst_t_yi": r["inst_t_yi"], "inst_d_yi": r["inst_d_yi"],
            "inst_tot_yi": r["inst_tot_yi"], "margin_lots_chg": r["margin_lots_chg"],
        }
        for r in daily_records[-120:]
    ]

    mac_days_map = macro_archive.get("days") or {}
    mac_dates_all = sorted(mac_days_map.keys())
    all_trading_dates_set = set(dates) | set(mac_dates_all)
    settle_dates_set = {dt for dt in mac_dates_all if is_taifex_settlement_date(dt, all_trading_dates_set)}
    futures_slopes = compute_futures_slopes(mac_days_map, mac_dates_all, settle_dates_set, window=5)
    latest_tmf_eq_share = None
    for dt in reversed(mac_dates_all):
        if dt >= TMF_LAUNCH_DATE:
            req_l = compute_retail_eq_metrics(mac_days_map[dt])
            if req_l["tmfEqSharePct"] is not None:
                latest_tmf_eq_share = req_l["tmfEqSharePct"]
                break
    futures_slopes["tmf_eq_share_pct"] = latest_tmf_eq_share

    mac_fields_out = (
        "txForeignOiNet", "top10SpecNearNet",
        "txoForeignCallValYi", "txoForeignPutValYi",
        "mtxRetailRatio", "tmfRetailRatio",
        "marginBalYi", "twseMaintRatio", "otcMaintRatio",
    )
    macro_series = []
    for dt in mac_dates_all[-120:]:
        d_raw = mac_days_map[dt]
        m_row: dict[str, Any] = {"d": dt}
        for fk in mac_fields_out:
            v = safe_round(safe_float(d_raw.get(fk)), 2)
            if v is not None:
                m_row[fk] = v
        if dt >= TMF_LAUNCH_DATE:
            req = compute_retail_eq_metrics(d_raw)
            if req["retailEqRatio"] is not None:
                m_row["retailEqRatio"] = req["retailEqRatio"]
        if dt in settle_dates_set:
            m_row["is_settlement"] = 1
        macro_series.append(m_row)

    long_cols = [
        "d", "taiex", "otc", "temp", "temp_ema3", "stage", "bear_override", "lu", "ld", "broken", "lock_rate",
        "prev_lu_open_prem", "prev_lu_close_ret", "prev_lu_win_rate", "prev_lu_stifle_rate",
        "max_streak", "max_streak_raw", "pct_ma20", "pct_ma5", "twse_ma20", "otc_ma20", "adl_all",
        "nh60", "nl60", "turnover_yi", "vol_ratio_20d", "dt_ratio", "div_alert",
        "inst_tot_yi", "inst_f_yi", "inst_t_yi", "margin_lots_chg",
        "broken_repair_rate", "ld_antinuke_rate",
    ]
    long_rows = [
        [
            r["d"], r["taiex"], r["otc"], r["temp"], r["temp_ema3"], r["stage"], 1 if r["bear_override"] else 0, r["lu"], r["ld"], r["broken"], r["lock_rate"],
            r["prev_lu_open_prem"], r["prev_lu_close_ret"], r["prev_lu_win_rate"], r["prev_lu_stifle_rate"],
            r["max_streak"], r["max_streak_raw"], r["pct_ma20"], r["pct_ma5"], r["twse_ma20"], r["otc_ma20"], r["adl_all"],
            r["nh60"], r["nl60"], r["turnover_yi"], r["vol_ratio_20d"], r["dt_ratio"], 1 if r["div_alert"] else 0,
            r["inst_tot_yi"], r["inst_f_yi"], r["inst_t_yi"], r["margin_lots_chg"],
            r["broken_repair_rate"], r["ld_antinuke_rate"],
        ]
        for r in daily_records
    ]
    pulse_long = {
        "version": VERSION, "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(TZ_TW).isoformat(timespec="seconds"),
        "days_count": len(long_rows), "date_range": [dates[0], dates[-1]],
        "cols": long_cols, "rows": long_rows,
    }

    span_years = scorecard.get("span_years") or round(n_days / 245.0, 1)
    generated_at = datetime.now(TZ_TW).isoformat(timespec="seconds")

    # 融資維持率摘要與 2026/11/24 追繳門檻 130% → 120% 階段切換摘要
    maint_twse_cov = macro_cov["fields"].get("twseMaintRatio") or {}
    maint_otc_cov = macro_cov["fields"].get("otcMaintRatio") or {}
    latest_all_maint = None
    for dt in reversed(mac_dates_all):
        v = safe_float(mac_days_map[dt].get("allMaintRatio"))
        if v is not None:
            latest_all_maint = safe_round(v, 2)
            break

    idx_pct_by_dt = {r["d"]: r.get("pct") for r in idx_rows if r.get("pct") is not None}
    pre_maint_days = post_maint_days = maint_anomaly_cnt = 0
    prev_m_val: float | None = None
    for dt in mac_dates_all:
        mv = safe_float(mac_days_map[dt].get("twseMaintRatio"))
        if mv is None:
            continue
        if dt < MAINT_REGIME_CHANGE_DATE:
            pre_maint_days += 1
        else:
            post_maint_days += 1
        if mv < 80.0 or mv > 300.0:
            maint_anomaly_cnt += 1
        elif prev_m_val is not None and prev_m_val > 0:
            ratio_pct = (mv - prev_m_val) / prev_m_val * 100.0
            tp = idx_pct_by_dt.get(dt)
            if (tp is not None and abs(ratio_pct - tp) > 6.0) or (tp is None and abs(mv - prev_m_val) > 22.0):
                maint_anomaly_cnt += 1
        prev_m_val = mv
    cur_call_pct = 120.0 if latest_dt >= MAINT_REGIME_CHANGE_DATE else 130.0
    lt_twse_maint = maint_twse_cov.get("latest")
    maint_regime = {
        "change_date": MAINT_REGIME_CHANGE_DATE,
        "old_call_pct": 130.0,
        "new_call_pct": 120.0,
        "current_call_pct": cur_call_pct,
        "capitulation_low_pct": MAINT_CAPIT_LOW_NEW,
        "capitulation_high_pct": MAINT_CAPIT_HIGH_NEW,
        "old_capitulation_low_pct": MAINT_CAPIT_LOW_OLD,
        "old_capitulation_high_pct": MAINT_CAPIT_HIGH_OLD,
        "latest_twse": lt_twse_maint,
        "latest_otc": maint_otc_cov.get("latest"),
        "latest_all": latest_all_maint,
        "buffer_to_call_pp": round(lt_twse_maint - cur_call_pct, 2) if lt_twse_maint is not None else None,
        "pre_change_days": pre_maint_days,
        "post_change_days": post_maint_days,
        "anomaly_count": maint_anomaly_cnt,
    }

    position_guide = compute_position_guide(
        taiex_c=latest["taiex"],
        t_ma20=latest["taiex_ma20"],
        t_ma60=latest["taiex_ma60"],
        pct_ma20=latest["pct_ma20"],
        stage=stage_key,
        br_5d=(loss_bleed_turnaround.get("ma5") or {}).get("broken_repair_rate"),
        all_maint_ratio=latest_all_maint,
        ld_antinuke_rate=(loss_bleed_turnaround.get("today") or {}).get("ld_antinuke_rate"),
    )

    pulse_summary: dict[str, Any] = {
        "version": VERSION, "schema_version": SCHEMA_VERSION, "generated_at": generated_at,
        "trade_date": latest_dt, "span_years": span_years, "history_days": n_days, "history_range": [dates[0], dates[-1]],
        "position_guide": position_guide,
        "playbook": {
            "temperature": latest["temp"], "temp_ema3": latest["temp_ema3"],
            "temp_delta_5d": latest["temp_delta_5d"], "temp_ema3_delta_5d": latest["temp_ema3_delta_5d"],
            "stage": stage_key, "stage_label": stage_info["label"], "stage_short": stage_info["short"],
            "stage_desc": stage_info["desc"], "bear_override": bear_ov, "action_advice": action_advice,
            "temp_breakdown": latest["temp_breakdown"], "top3_focus": top3_focus, "alerts": alerts,
            "vol_label": vol_label, "lab_regime": lab_regime_latest, "lab_regime_zh": scorecard.get("current_regime_zh"),
            "lab_span_years": scorecard.get("span_years"),
        },
        "latest": {
            "d": latest_dt, "taiex": latest["taiex"], "taiex_pct": latest["taiex_pct"], "taiex_ma20": latest["taiex_ma20"],
            "taiex_ma60": latest["taiex_ma60"], "taiex_vs_ma20_pct": latest["taiex_vs_ma20_pct"],
            "taiex_vs_ma60_pct": latest["taiex_vs_ma60_pct"],
            "otc": latest["otc"], "otc_pct": latest["otc_pct"], "otc_idx_ma20": latest["otc_idx_ma20"],
            "twse_turnover_yi": latest["twse_turnover_yi"], "lu": latest["lu"], "ld": latest["ld"], "broken": latest["broken"],
            "one_word": latest["one_word"], "one_word_ratio": latest["one_word_ratio"], "lock_rate": latest["lock_rate"],
            "max_streak": latest["max_streak"], "max_streak_raw": latest["max_streak_raw"], "max_streak_fallback": latest["max_streak_fallback"],
            "promo_1to2_hit": latest["promo_1to2_hit"], "promo_1to2_base": latest["promo_1to2_base"], "promo_1to2_rate": latest["promo_1to2_rate"],
            "promo_2to3_rate": latest["promo_2to3_rate"], "promo_3plus_rate": latest["promo_3plus_rate"],
            "prev_lu_n": latest["prev_lu_n"], "prev_lu_open_prem": latest["prev_lu_open_prem"],
            "prev_lu_close_ret": latest["prev_lu_close_ret"], "prev_lu_win_rate": latest["prev_lu_win_rate"],
            "prev_lu_stifle_rate": latest["prev_lu_stifle_rate"],
            "prev_broken_n": latest["prev_broken_n"], "broken_repair_rate": latest["broken_repair_rate"], "broken_repair_ret": latest["broken_repair_ret"],
            "prev_ld_n": latest["prev_ld_n"], "ld_antinuke_rate": latest["ld_antinuke_rate"], "ld_antinuke_ret": latest["ld_antinuke_ret"],
            "pct_ma5": latest["pct_ma5"], "pct_ma20": latest["pct_ma20"], "pct_ma60": latest["pct_ma60"],
            "twse_ma5": latest["twse_ma5"], "twse_ma20": latest["twse_ma20"], "twse_ma60": latest["twse_ma60"],
            "otc_ma5": latest["otc_ma5"], "otc_ma20": latest["otc_ma20"], "otc_ma60": latest["otc_ma60"],
            "adv": latest["adv"], "dec": latest["dec"], "nh60": latest["nh60"], "nl60": latest["nl60"],
            "nh_nl_ratio": latest["nh_nl_ratio"], "div_alert": latest["div_alert"], "div_reasons": latest["div_reasons"],
            "turnover_yi": latest["turnover_yi"], "vol_ratio_20d": latest["vol_ratio_20d"], "vol_label": vol_label,
            "dt_ratio": latest["dt_ratio"], "dt_pctile": dt_pctile_latest, "dt_high_pct": latest["dt_high_pct"], "dt_high_pctile": dt_high_pctile_latest,
            "inst_tot_yi": latest["inst_tot_yi"], "margin_lots_chg": latest["margin_lots_chg"],
            "temp_ema3": latest["temp_ema3"], "bear_override": bear_ov,
        },
        "streak_leaders": streak_leaders_out,
        "first_board_top15": first_board_top15,
        "broken_board_top15": broken_board_top15,
        "microstructure": microstructure,
        "stage_calibration": stage_calibration,
        "stage_calibration_bear_split": stage_calibration_bear_split,
        "historical_twins": historical_twins,
        "recent_series": recent_series,
        "vip": vip_data,
        "mainline": mainline,
        "rrg_improving_top3": rrg_improving_top3,
        "sectors": sectors_payload,
        "subthemes_meta": subthemes_meta,
        "subthemes": subthemes_payload,
        "stock_lookup": stock_lookup,
        "macro": {
            "coverage": macro_cov,
            "series": macro_series,
            "futures_slopes": futures_slopes,
            "maint_regime": maint_regime,
            "us_market": macro_raw.get("us_market") or None,
            "us_cond_matrix": us_cond_matrix,
            "open_gap_stats": open_gap_stats,
            "sbl_summary": sbl_summary,
            "maint_ratio_note": "精準口徑：官方個股融資張數×1000×收盤價÷官方融資餘額金額（2026/11/24 法定追繳線調降至 120% → 2027 實盤斷頭極端區對應下移至 130%～138%，舊制為 140%～148%）",
        },
        "events_upcoming": upcoming_14d,
        "events_calendar": events_calendar,
        "data_quality": {
            "index_source": index_source, "index_status": index_source_status, "index_official_days": len(official_index_days),
            "corp_actions_events": ca_total_events, "vip_days": vip_data["days_count"], "macro_days": macro_cov["total_days"],
            "sectors_count": len(sectors_payload), "subthemes_count": len(subthemes_payload),
            "screener_trade_date": stocks_obj.get("trade_date"),
            "fund_api_stocks": fund_meta["stocks"], "fund_api_trade_date": fund_meta["trade_date"],
            "us_history_days": us_cond_matrix.get("us_days", 0),
            "sbl_days": sbl_summary.get("valid_days", 0),
            "maint_ratio_days": maint_twse_cov.get("valid_days", 0),
            "tmf_launch_date": TMF_LAUNCH_DATE,
            "notice_disposal_status": nd_status,
        },
    }

    vip_lt = vip_data.get("latest") or {}
    market_pulse_api: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "version": VERSION, "generated_at": generated_at, "trade_date": latest_dt,
        "position_guide": position_guide,
        "temperature": latest["temp"], "temp_ema3": latest["temp_ema3"],
        "temp_delta_5d": latest["temp_delta_5d"], "temp_ema3_delta_5d": latest["temp_ema3_delta_5d"],
        "stage": stage_key, "stage_label": stage_info["label"], "bear_override": bear_ov,
        "effective_max_streak": latest["max_streak"], "max_streak_raw": latest["max_streak_raw"],
        "action_advice": action_advice, "lab_regime": lab_regime_latest, "lab_regime_zh": scorecard.get("current_regime_zh"),
        "sentiment": {
            "lu": latest["lu"], "ld": latest["ld"], "broken": latest["broken"], "lock_rate": latest["lock_rate"],
            "max_streak": latest["max_streak"], "promo_1to2_rate": latest["promo_1to2_rate"],
            "promo_2to3_rate": latest["promo_2to3_rate"], "promo_3plus_rate": latest["promo_3plus_rate"],
            "prev_lu_open_prem": latest["prev_lu_open_prem"], "prev_lu_close_ret": latest["prev_lu_close_ret"],
            "prev_lu_win_rate": latest["prev_lu_win_rate"], "prev_lu_stifle_rate": latest["prev_lu_stifle_rate"],
            "broken_repair_rate": latest["broken_repair_rate"], "ld_antinuke_rate": latest["ld_antinuke_rate"],
        },
        "breadth": {
            "pct_ma20": latest["pct_ma20"], "twse_ma20": latest["twse_ma20"], "otc_ma20": latest["otc_ma20"],
            "div_alert": latest["div_alert"], "vol_ratio_20d": latest["vol_ratio_20d"], "dt_ratio": latest["dt_ratio"],
        },
        "vip": {
            "days_count": vip_data["days_count"], "dt_dump_alert": vip_data["dt_dump_alert"],
            "dt_overnight_yi": vip_lt.get("dt_overnight_yi"),
            "dt_pure_overnight_yi": vip_lt.get("dt_pure_overnight_yi"),
            "dt_lu_overnight_yi": vip_lt.get("dt_lu_overnight_yi"),
            "dt_pure_lu_overnight_yi": vip_lt.get("dt_pure_lu_overnight_yi"),
            "latest": vip_lt,
            "dump_watchlist_top5": [
                {
                    "code": x["code"], "name": x["name"], "dt_net_yi": x["dt_net_yi"],
                    "dt_pure_net_yi": x["dt_pure_net_yi"], "dt_pure_cnt": x["dt_pure_cnt"],
                    "dt_pure_share_pct": x["dt_pure_share_pct"], "dt_pure_vol_share_pct": x.get("dt_pure_vol_share_pct"),
                    "amplitude_pct": x.get("amplitude_pct"),
                    "risk_tag": x["risk_tag"], "risk_tier": x.get("risk_tier"), "risk_tier_label": x.get("risk_tier_label"),
                    **({"nt": x["nt"]} if x.get("nt") else {}),
                    **({"dp": x["dp"], **({"dp_end": x["dp_end"]} if x.get("dp_end") else {})} if x.get("dp") else {}),
                }
                for x in (vip_data.get("dump_watchlist") or [])[:5]
            ],
        },
        "mainline": mainline,
        "top3_focus_sectors": top3_focus,
        "top3_subthemes": subthemes_meta["top3_focus"],
        "rrg_improving_top3": rrg_improving_top3,
        "margin_maint_ratio": {
            "twse": maint_twse_cov.get("latest"),
            "otc": maint_otc_cov.get("latest"),
            "all": latest_all_maint,
            "valid_days": maint_twse_cov.get("valid_days", 0),
            "pctile": maint_twse_cov.get("pctile"),
            "call_threshold_pct": cur_call_pct,
            "regime_change_date": MAINT_REGIME_CHANGE_DATE,
        },
        "high_board_nuke": {
            "today_base": high_board_nuke["today_base"],
            "today_nuke_cnt": high_board_nuke["today_nuke_cnt"],
            "today_cont_cnt": high_board_nuke["today_cont_cnt"],
            "alert": high_board_nuke["alert"],
            "avg20_nuke_rate": high_board_nuke["avg20_nuke_rate"],
            "avg20_survival_rate": high_board_nuke["avg20_survival_rate"],
        },
        "loss_bleed_turnaround": {
            "bleed_state": loss_bleed_turnaround["bleed_state"],
            "bleed_label": loss_bleed_turnaround["bleed_label"],
            "ma5_broken_repair_rate": (loss_bleed_turnaround.get("ma5") or {}).get("broken_repair_rate"),
            "ma5_ld_antinuke_rate": (loss_bleed_turnaround.get("ma5") or {}).get("ld_antinuke_rate"),
            "hist_broken_repair_rate": (loss_bleed_turnaround.get("hist_baseline") or {}).get("broken_repair_rate"),
        },
        "futures_slopes": {
            "latest_is_settlement": futures_slopes["latest_is_settlement"],
            "crosses_settlement": futures_slopes["crosses_settlement"],
            "retail_eq_ratio": (macro_cov["fields"].get("retailEqRatio") or {}).get("latest"),
            "tmf_eq_share_pct": latest_tmf_eq_share,
        },
        "us_overnight_hint": us_cond_matrix.get("overnight_hint"),
        "sbl_streak": {
            "valid_days": sbl_summary["valid_days"],
            "latest_balance_lots": sbl_summary["latest_balance_lots"],
            "latest_chg_lots": sbl_summary["latest_chg_lots"],
            "streak_dir": sbl_summary["streak_dir"],
            "streak_days": sbl_summary["streak_days"],
            "pctile_ready": sbl_summary["pctile_ready"],
        },
        "historical_twins_summary": historical_twins.get("summary"),
        "alerts": alerts,
        "upcoming_high_events": [e for e in upcoming_14d if e["severity"] == "high"][:5],
        "index_source": index_source,
    }

    atomic_write_gz_json(macro_archive_path, macro_archive)
    long_bytes = atomic_write_json(out_dir / "pulse_history_long.json", pulse_long)
    api_bytes = atomic_write_json(out_dir / "api" / "market_pulse_api.json", market_pulse_api)
    summary_bytes = atomic_write_json(out_dir / "pulse_summary.json", pulse_summary)

    # 若首頁 JSON 超過 370 KB 預算，自動依序瘦身次要欄位
    if summary_bytes >= MAX_SUMMARY_BYTES:
        pulse_summary["sectors"] = [{**sp, "leaders": sp["leaders"][:6]} for sp in pulse_summary["sectors"]]
        pulse_summary["subthemes"] = [{**st, "leaders": st["leaders"][:4]} for st in pulse_summary["subthemes"]]
        summary_bytes = atomic_write_json(out_dir / "pulse_summary.json", pulse_summary)
    if summary_bytes >= MAX_SUMMARY_BYTES:
        pulse_summary["stock_lookup"] = {k: [v[1], v[2], v[3]] for k, v in pulse_summary["stock_lookup"].items()}
        summary_bytes = atomic_write_json(out_dir / "pulse_summary.json", pulse_summary)
    if summary_bytes >= MAX_SUMMARY_BYTES:
        pulse_summary["macro"]["series"] = pulse_summary["macro"]["series"][-90:]
        pulse_summary["recent_series"] = pulse_summary["recent_series"][-90:]
        summary_bytes = atomic_write_json(out_dir / "pulse_summary.json", pulse_summary)

    print(
        f"[OK] Built tw-macro-pulse v{VERSION} for {latest_dt}: "
        f"summary={summary_bytes / 1024:.1f}KB, long={long_bytes / 1024:.1f}KB, api={api_bytes / 1024:.1f}KB"
    )
    if summary_bytes >= MAX_SUMMARY_BYTES:
        raise RuntimeError(f"pulse_summary.json exceeds 370 KB limit: {summary_bytes} bytes")
    if api_bytes >= MAX_API_BYTES:
        raise RuntimeError(f"market_pulse_api.json exceeds 50 KB limit: {api_bytes} bytes")
    return pulse_summary, pulse_long, market_pulse_api


def main() -> None:
    parser = argparse.ArgumentParser(description="Build tw-macro-pulse v2.1 static data JSON files")
    parser.add_argument("--lab-dir", type=Path, default=None, help="Path to tw-backtest-lab checkout")
    parser.add_argument("--screener-dir", type=Path, default=None, help="Path to tw-stock-screener checkout")
    parser.add_argument("--fund-dir", type=Path, default=None, help="Path to tw-fundamental-lab checkout")
    parser.add_argument("--us-file", type=Path, default=None, help="Path to us_history.json.gz (default: <out-dir>/us_history.json.gz)")
    parser.add_argument("--index-file", type=Path, default=Path("data/index_history.json"), help="Official index history JSON")
    parser.add_argument("--out-dir", type=Path, default=Path("data"), help="Output data directory")
    parser.add_argument("--no-live-notice", action="store_true", help="Skip live TWSE/TPEx notice/disposal HTTP fetch (fallback to screener metadata)")
    args = parser.parse_args()
    build_pulse(
        lab_dir=args.lab_dir,
        screener_dir=args.screener_dir,
        index_file=args.index_file,
        out_dir=args.out_dir,
        fund_dir=args.fund_dir,
        us_file=args.us_file,
        live_notice_fetch=not args.no_live_notice,
    )


if __name__ == "__main__":
    main()


