"""路径与自选股管理。"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from pathlib import Path

# 包路径: <root>/src/stock_advisor/config.py -> 项目根目录向上三级
PROJECT_ROOT = Path(__file__).resolve().parents[2]
# 允许通过环境变量切换数据目录（自选股 / 缓存 / 报告）
_HOME = Path(os.environ.get("STOCK_ADVISOR_HOME", PROJECT_ROOT))

CONFIG_DIR = _HOME / "config"
REPORTS_DIR = _HOME / "reports"
CACHE_DIR = _HOME / "data" / "cache"
WATCHLIST_FILE = CONFIG_DIR / "watchlist.json"

# 首次运行时的示例自选股（A 股 + 港股）
DEFAULT_WATCHLIST = {
    "stocks": [
        {"code": "600519", "name": "贵州茅台", "market": "auto"},
        {"code": "000001", "name": "平安银行", "market": "auto"},
        {"code": "00700", "name": "腾讯控股", "market": "auto"},
        {"code": "09988", "name": "阿里巴巴-W", "market": "auto"},
    ]
}


@dataclass
class WatchItem:
    """自选股条目。market: auto / sh / sz / bj / hk"""

    code: str
    name: str = ""
    market: str = "auto"

    @property
    def norm_code(self) -> str:
        """统一为纯数字代码（港股 5 位补零）。"""
        return normalize_code(self.code)


def normalize_code(code: str) -> str:
    """把 SH600519 / hk700 / 600519 等写法统一为纯数字代码。"""
    code = code.strip().upper()
    for prefix in ("SH", "SZ", "BJ", "HK"):
        if code.startswith(prefix):
            code = code[len(prefix):]
    if not code.isdigit():
        raise ValueError(f"无法识别的股票代码: {code}")
    # A 股代码恒为 6 位；港股为 1~5 位，统一补零到 5 位
    return code if len(code) == 6 else code.zfill(5)


def ensure_dirs() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)


def load_watchlist() -> list[WatchItem]:
    ensure_dirs()
    if not WATCHLIST_FILE.exists():
        save_watchlist([WatchItem(**s) for s in DEFAULT_WATCHLIST["stocks"]])
    with WATCHLIST_FILE.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return [WatchItem(**item) for item in data.get("stocks", [])]


def save_watchlist(items: list[WatchItem]) -> None:
    ensure_dirs()
    payload = {"stocks": [asdict(it) for it in items]}
    with WATCHLIST_FILE.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def add_stock(code: str, name: str = "", market: str = "auto") -> WatchItem:
    items = load_watchlist()
    norm = normalize_code(code)
    for it in items:
        if it.norm_code == norm:
            if name:
                it.name = name
            it.market = market
            save_watchlist(items)
            return it
    item = WatchItem(code=norm, name=name, market=market)
    items.append(item)
    save_watchlist(items)
    return item


def remove_stock(code: str) -> bool:
    norm = normalize_code(code)
    items = load_watchlist()
    remain = [it for it in items if it.norm_code != norm]
    if len(remain) == len(items):
        return False
    save_watchlist(remain)
    return True
