"""波浪理论分析（规则匹配式简化实现）。

流程: ZigZag 提取波段拐点 -> 按艾略特波浪规则匹配
五浪驱动结构（1-5 浪）与 ABC 调整结构，输出置信度与当前可能所处浪型。

波浪划分天然存在多解性，本模块只做"规则符合度"打分，
用于辅助人工判断，不应视为唯一数浪结论。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import indicators as ind
from .datasource import Bar


@dataclass
class Pivot:
    idx: int
    price: float
    kind: int        # 1 高点 / -1 低点
    date: str
    confirmed: bool


@dataclass
class WavePattern:
    name: str
    direction: int       # 1 看多含义 / -1 看空含义
    confidence: float
    position: str
    detail: str


@dataclass
class ElliottResult:
    pivots: list[Pivot]
    patterns: list[WavePattern]
    threshold: float
    state_text: str


def auto_threshold(bars: list[Bar]) -> float:
    """根据 ATR 自适应 ZigZag 反转阈值，限制在 3%~12%。"""
    atr_arr = ind.atr(bars, 14)
    last = atr_arr[-1]
    if np.isnan(last):
        return 0.05
    return float(np.clip(2.0 * last / bars[-1].close, 0.03, 0.12))


def zigzag(bars: list[Bar], pct: float) -> list[Pivot]:
    """百分比 ZigZag: 自极值反向波动超过 pct 才确认拐点。"""
    pivots: list[Pivot] = []
    trend = 0
    hi_idx, hi = 0, bars[0].high
    lo_idx, lo = 0, bars[0].low
    for i in range(1, len(bars)):
        b = bars[i]
        if trend >= 0 and b.low <= hi * (1 - pct):
            pivots.append(Pivot(hi_idx, hi, 1, bars[hi_idx].date, True))
            trend, lo_idx, lo = -1, i, b.low
            continue
        if trend <= 0 and b.high >= lo * (1 + pct):
            pivots.append(Pivot(lo_idx, lo, -1, bars[lo_idx].date, True))
            trend, hi_idx, hi = 1, i, b.high
            continue
        if b.high > hi:
            hi_idx, hi = i, b.high
        if b.low < lo:
            lo_idx, lo = i, b.low
    # 末端尚未确认的拐点
    if trend == 1:
        pivots.append(Pivot(hi_idx, hi, 1, bars[hi_idx].date, False))
    elif trend == -1:
        pivots.append(Pivot(lo_idx, lo, -1, bars[lo_idx].date, False))

    # 保证首个拐点为低点且序列交替（便于数浪），缺则补一个起点
    if pivots and pivots[0].kind == 1:
        pivots.insert(0, Pivot(0, bars[0].low, -1, bars[0].date, False))
    return pivots


def _macd_area(hist: np.ndarray, i0: int, i1: int, positive: bool) -> float:
    seg = hist[i0:i1 + 1]
    seg = seg[~np.isnan(seg)]
    return float(np.clip(seg, 0, None).sum() if positive else np.clip(seg, None, 0).sum())


def _score_impulse(pivots: list[Pivot], s: int, direction: int,
                   hist: np.ndarray) -> WavePattern | None:
    """对起点 s 尝试五浪驱动匹配，方向 1=向上驱动 / -1=向下驱动。"""
    need = 6                       # 完整五浪需要 6 个拐点
    have = min(need, len(pivots) - s)
    if have < 4:                   # 至少要有 3 个浪（4 个拐点）才可评估
        return None

    def price(k: int) -> float:
        return pivots[s + k].price

    sign = direction
    legs = [(price(k + 1) - price(k)) * sign for k in range(have - 1)]
    if any(v <= 0 for v in legs):     # 浪型方向被破坏
        return None

    score = 0.0
    notes: list[str] = []
    # 2 浪回撤比例
    r2 = legs[1] / legs[0]
    if 0.382 <= r2 <= 0.786:
        score += 0.25
    elif 0.2 <= r2 <= 0.9:
        score += 0.15
    else:
        notes.append(f"2 浪回撤 {r2:.0%} 偏离常见区间")
    # 3 浪不是最短浪，且通常 >= 1 浪
    if legs[2] >= legs[0]:
        score += 0.20
        if 1.2 <= legs[2] / legs[0] <= 2.2:
            score += 0.05
    else:
        notes.append("3 浪弱于 1 浪（非理想驱动）")
    # 4 浪
    if have >= 5:
        r4 = legs[3] / legs[2]
        if r4 <= 0.618:
            score += 0.20
        elif r4 <= 0.9:
            score += 0.10
        # 4 浪不应进入 1 浪价格区间
        overlap = (price(4) <= price(1)) if direction == 1 else (price(4) >= price(1))
        if not overlap:
            score += 0.15
        else:
            notes.append("4 浪与 1 浪区间重叠（或为倾斜三角形）")
    # 5 浪
    position = "3 浪延伸中（主升/主跌段）"
    if have >= 6:
        ratio5 = legs[4] / legs[0]
        if 0.5 <= ratio5 <= 2.0:
            score += 0.15
        # 5 浪 MACD 背驰 -> 末段特征
        a3 = _macd_area(hist, pivots[s + 2].idx, pivots[s + 3].idx, direction == 1)
        a5 = _macd_area(hist, pivots[s + 4].idx, pivots[s + 5].idx, direction == 1)
        if a5 and abs(a5) < abs(a3) * 0.85:
            notes.append("5 浪 MACD 力度弱于 3 浪，疑似末段背驰")
        position = "5 浪运行中（驱动结构进入末段）" if pivots[s + 5].confirmed \
            else "5 浪拐点待确认"
    elif have == 5:
        position = "4 浪调整中，关注 5 浪启动"
        score *= 0.85
    else:
        score *= 0.75

    if not pivots[s + have - 1].confirmed:
        position += "，末端拐点未确认"
    name = "五浪驱动(向上)" if direction == 1 else "五浪驱动(向下)"
    detail = "；".join(notes) if notes else "各浪比例与交替规则符合度良好"
    return WavePattern(name, direction, round(min(score, 0.95), 2), position, detail)


def _score_abc(pivots: list[Pivot], s: int, direction: int) -> WavePattern | None:
    """ABC 三浪调整。direction=1 表示向下调整结束、看多；-1 相反。"""
    if len(pivots) - s < 4:
        return None

    def price(k: int) -> float:
        return pivots[s + k].price

    sign = direction
    a = (price(0) - price(1)) * sign
    b = (price(2) - price(1)) * sign
    c = (price(2) - price(3)) * sign
    if a <= 0 or b <= 0 or c <= 0:
        return None
    score = 0.0
    notes: list[str] = []
    rb = b / a
    if 0.382 <= rb <= 0.786:
        score += 0.35
    elif 0.2 <= rb <= 0.9:
        score += 0.2
    rc = c / a
    if 0.618 <= rc <= 1.618:
        score += 0.35
    elif 0.382 <= rc <= 2.0:
        score += 0.2
    if 0.9 <= rc <= 1.1:
        score += 0.05
        notes.append("C 浪与 A 浪等长，经典调整目标位")
    end_pivot = pivots[s + 3]
    position = "C 浪拐点待确认" if not end_pivot.confirmed else "C 浪已完成，调整或结束"
    name = "ABC调整(向下)" if direction == 1 else "ABC调整(向上)"
    return WavePattern(name, direction, round(min(score, 0.9), 2),
                       position, "；".join(notes) if notes else "A/B/C 比例协调")


def analyze_elliott(bars: list[Bar], pct: float | None = None) -> ElliottResult:
    if pct is None:
        pct = auto_threshold(bars)
    pivots = zigzag(bars, pct)
    close = ind.closes(bars)
    _, _, hist = ind.macd(close)

    patterns: list[WavePattern] = []
    # 只在最近若干个起点上扫描，避免老旧结构干扰
    starts = range(max(0, len(pivots) - 6), max(0, len(pivots) - 3))
    for s in starts:
        for direction in (1, -1):
            if (p := _score_impulse(pivots, s, direction, hist)) and p.confidence >= 0.45:
                patterns.append(p)
            if (p := _score_abc(pivots, s, direction)) and p.confidence >= 0.45:
                patterns.append(p)
    # 同结构取置信度最高者
    best: dict[str, WavePattern] = {}
    for p in patterns:
        if p.name not in best or p.confidence > best[p.name].confidence:
            best[p.name] = p
    patterns = sorted(best.values(), key=lambda x: x.confidence, reverse=True)[:3]

    kinds = "".join("高" if p.kind == 1 else "低" for p in pivots[-6:])
    state = f"ZigZag 阈值 {pct:.1%}，近 {len(pivots[-6:])} 个波段拐点({kinds})"
    if patterns:
        state += "；" + " / ".join(f"{p.name}[{p.confidence:.0%}]" for p in patterns)
    return ElliottResult(pivots=pivots, patterns=patterns, threshold=pct, state_text=state)
