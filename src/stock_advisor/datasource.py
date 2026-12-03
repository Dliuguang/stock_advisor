"""行情数据客户端（A 股 / 港股通用，免 token）。

主数据源: 东方财富
- 实时报价: push2 节点 /api/qt/stock/get
- 历史 K 线: push2his 节点 /api/qt/stock/kline/get
备用数据源: 腾讯行情 qt.gtimg.cn（报价兜底，不同基础设施，抗限流）

内置多主机故障转移、退避重试、全局限速与本地 JSON 缓存。
"""
from __future__ import annotations

import json
import random
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import requests

from .config import CACHE_DIR, WatchItem, normalize_code

QUOTE_HOSTS = [
    "https://82.push2.eastmoney.com",
    "https://48.push2.eastmoney.com",
    "https://27.push2.eastmoney.com",
    "https://17.push2.eastmoney.com",
    "https://7.push2.eastmoney.com",
    "https://push2.eastmoney.com",
]
KLINE_HOSTS = [
    "https://push2his.eastmoney.com",
    "https://82.push2his.eastmoney.com",
    "https://17.push2his.eastmoney.com",
]
TENCENT_QUOTE = "https://qt.gtimg.cn/q={symbol}"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Referer": "https://quote.eastmoney.com/",
}

# secid 市场前缀: 1=沪市, 0=深市/北交所, 116=港股
def to_secid(code: str, market: str = "auto") -> str:
    code = normalize_code(code)
    mkt = market.lower()
    if mkt == "hk" or len(code) == 5:
        return f"116.{code}"
    if mkt == "sh":
        return f"1.{code}"
    if mkt in ("sz", "bj"):
        return f"0.{code}"
    # auto: 6/9 开头为沪市，其余（0/2/3/4/8）归深市/北交所
    if code[0] in ("6", "9"):
        return f"1.{code}"
    return f"0.{code}"


def tencent_symbol(code: str, market: str = "auto") -> str:
    code = normalize_code(code)
    mkt = market.lower()
    if mkt == "hk" or len(code) == 5:
        return f"hk{code}"
    if mkt == "sh" or code[0] in ("6", "9"):
        return f"sh{code}"
    if mkt == "bj" or code[0] in ("4", "8"):
        return f"bj{code}"
    return f"sz{code}"


@dataclass
class Quote:
    code: str
    name: str
    price: float
    prev_close: float
    open: float
    high: float
    low: float
    change: float
    pct: float
    amplitude: float
    volume: float
    amount: float
    timestamp: str
    source: str = "eastmoney"


@dataclass
class Bar:
    date: str
    open: float
    close: float
    high: float
    low: float
    volume: float
    amount: float


class _Throttle:
    """简单的全局限速，避免突发请求触发行情站限流。"""

    def __init__(self, min_interval: float = 0.15) -> None:
        self.min_interval = min_interval
        self._last = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            gap = time.time() - self._last
            if gap < self.min_interval:
                time.sleep(self.min_interval - gap)
            self._last = time.time()


_throttle = _Throttle()
_session = requests.Session()
_session.headers.update(_HEADERS)


def _http_get(url: str, params: dict | None = None, retries: int = 2) -> dict:
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        _throttle.wait()
        try:
            resp = _session.get(url, params=params, timeout=10)
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, json.JSONDecodeError) as exc:
            last_err = exc
            time.sleep(0.5 * (attempt + 1) + random.random() * 0.3)
    raise RuntimeError(f"请求失败 {url}: {last_err}")


def _request_with_failover(hosts: list[str], path: str, params: dict) -> dict:
    errors = []
    for host in hosts:
        try:
            payload = _http_get(host + path, params)
            if payload.get("rc") == 0 and payload.get("data"):
                return payload["data"]
            errors.append(f"{host}: rc={payload.get('rc')} data为空")
        except RuntimeError as exc:
            errors.append(str(exc))
    raise RuntimeError("东方财富所有节点均不可用: " + " | ".join(errors))


# f43 最新 f44 高 f45 低 f46 开 f47 量 f48 额 f57 代码 f58 名称
# f59 小数位 f60 昨收 f169 涨跌额 f170 涨跌幅 f171 振幅
_QUOTE_FIELDS = "f43,f44,f45,f46,f47,f48,f57,f58,f59,f60,f169,f170,f171"


def _quote_from_eastmoney(item: WatchItem) -> Quote:
    secid = to_secid(item.code, item.market)
    data = _request_with_failover(
        QUOTE_HOSTS, "/api/qt/stock/get", {"secid": secid, "fields": _QUOTE_FIELDS}
    )
    scale = 10 ** int(data.get("f59", 2))
    return Quote(
        code=item.norm_code,
        name=item.name or data.get("f58", ""),
        price=data["f43"] / scale,
        prev_close=data["f60"] / scale,
        open=data["f46"] / scale,
        high=data["f44"] / scale,
        low=data["f45"] / scale,
        change=data["f169"] / scale,
        pct=data["f170"] / 100.0,
        amplitude=data["f171"] / 100.0,
        volume=data.get("f47", 0.0),
        amount=data.get("f48", 0.0),
        timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )


def _quote_from_tencent(item: WatchItem) -> Quote:
    symbol = tencent_symbol(item.code, item.market)
    _throttle.wait()
    resp = _session.get(TENCENT_QUOTE.format(symbol=symbol), timeout=10)
    resp.encoding = "gbk"
    resp.raise_for_status()
    if '"' not in resp.text:
        raise RuntimeError(f"腾讯行情返回异常: {resp.text[:80]}")
    f = resp.text.split('"')[1].split("~")
    if len(f) < 44 or not f[3]:
        raise RuntimeError(f"腾讯行情未找到 {symbol}（代码或市场是否正确？）")
    is_hk = symbol.startswith("hk")
    amount = float(f[37]) if is_hk else float(f[37]) * 10000  # A 股单位为万元
    raw_ts = "".join(ch for ch in f[30] if ch.isdigit())  # 兼容 2026/12/03 14:21:36
    if len(raw_ts) >= 14:
        ts = f"{raw_ts[:4]}-{raw_ts[4:6]}-{raw_ts[6:8]} {raw_ts[8:10]}:{raw_ts[10:12]}:{raw_ts[12:14]}"
    else:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return Quote(
        code=item.norm_code,
        name=item.name or f[1],
        price=float(f[3]),
        prev_close=float(f[4]),
        open=float(f[5]),
        high=float(f[33]),
        low=float(f[34]),
        change=float(f[31]),
        pct=float(f[32]),
        amplitude=float(f[43]) if f[43] else 0.0,
        volume=float(f[6]),
        amount=amount,
        timestamp=ts,
        source="tencent",
    )


def get_quote(item: WatchItem) -> Quote:
    """实时报价: 东方财富优先，失败自动切换腾讯行情。"""
    try:
        return _quote_from_eastmoney(item)
    except RuntimeError:
        return _quote_from_tencent(item)


def _cache_path(secid: str, days: int, fqt: int) -> Path:
    return CACHE_DIR / f"kline_{secid.replace('.', '_')}_{days}_{fqt}.json"


def _kline_from_eastmoney(item: WatchItem, days: int, fqt: int) -> list[Bar]:
    secid = to_secid(item.code, item.market)
    beg = (datetime.now() - timedelta(days=int(days * 1.6) + 30)).strftime("%Y%m%d")
    params = {
        "secid": secid,
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57",
        "klt": 101,            # 日线
        "fqt": fqt,
        "beg": beg,
        "end": "20500101",
        "lmt": days,
    }
    data = _request_with_failover(KLINE_HOSTS, "/api/qt/stock/kline/get", params)
    bars = []
    for line in data.get("klines", []):
        p = line.split(",")
        bars.append(Bar(
            date=p[0], open=float(p[1]), close=float(p[2]),
            high=float(p[3]), low=float(p[4]),
            volume=float(p[5]), amount=float(p[6]),
        ))
    return bars


def _kline_from_tencent(item: WatchItem, days: int, adjust: str) -> list[Bar]:
    symbol = tencent_symbol(item.code, item.market)
    start = (datetime.now() - timedelta(days=int(days * 1.6) + 30)).strftime("%Y-%m-%d")
    end = datetime.now().strftime("%Y-%m-%d")
    adj = {"qfq": "qfq", "hfq": "hfq", "none": "day"}[adjust]
    url = (f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?"
           f"param={symbol},day,{start},{end},{days + 50},{adj}")
    _throttle.wait()
    resp = _session.get(url, timeout=10)
    resp.raise_for_status()
    payload = resp.json()
    node = payload.get("data", {}).get(symbol, {})
    rows = node.get(f"{adj}day") or node.get("day") or []
    bars = []
    for r in rows:                      # [日期, 开, 收, 高, 低, 量]
        bars.append(Bar(date=r[0], open=float(r[1]), close=float(r[2]),
                        high=float(r[3]), low=float(r[4]),
                        volume=float(r[5]), amount=0.0))
    if not bars:
        raise RuntimeError(f"腾讯 K 线未找到 {symbol} 数据")
    return bars


def get_kline(item: WatchItem, days: int = 250, adjust: str = "qfq",
              force_refresh: bool = False, cache_ttl: int = 3600) -> list[Bar]:
    """取日 K 线。adjust: qfq 前复权 / hfq 后复权 / none 不复权。

    东方财富优先，失败时自动切换腾讯行情，成功结果写入本地缓存。
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    secid = to_secid(item.code, item.market)
    fqt = {"qfq": 1, "hfq": 2, "none": 0}[adjust]
    cache = _cache_path(secid, days, fqt)

    if not force_refresh and cache.exists():
        age = time.time() - cache.stat().st_mtime
        if age < cache_ttl:
            raw = json.loads(cache.read_text(encoding="utf-8"))
            return [Bar(**row) for row in raw]

    try:
        bars = _kline_from_eastmoney(item, days, fqt)
    except RuntimeError:
        bars = _kline_from_tencent(item, days, adjust)
    if not bars:
        raise RuntimeError(f"{item.code} 未返回 K 线数据（代码或市场是否正确？）")
    cache.write_text(
        json.dumps([b.__dict__ for b in bars], ensure_ascii=False), encoding="utf-8"
    )
    return bars
