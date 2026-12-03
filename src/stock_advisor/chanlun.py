"""缠论技术分析（简化实现）。

分析链路:
原始 K 线 -> K 线包含处理 -> 分型 -> 笔 -> 中枢 -> MACD 背驰 -> 一/二/三类买卖点

说明: 缠论原文中线段、走势级别等概念体系庞大，本模块聚焦日线级别上
可程序化的核心结构，买卖点判定基于最近 1~2 笔与最新中枢的关系，
输出附带判定依据，作为人工复盘的辅助而非自动交易信号。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import indicators as ind
from .datasource import Bar


@dataclass
class MergedBar:
    idx: int            # 合并 K 序号
    high: float
    low: float
    raw_start: int      # 对应原始 K 起始下标
    raw_end: int        # 对应原始 K 结束下标（含）
    direction: int      # 1 向上 / -1 向下 / 0 初始
    date: str


@dataclass
class Fractal:
    idx: int            # 所在合并 K 的序号
    kind: int           # 1 顶分型 / -1 底分型
    value: float
    date: str
    raw_idx: int        # 对应原始 K 下标


@dataclass
class Bi:
    index: int
    direction: int      # 1 向上笔 / -1 向下笔
    start: Fractal
    end: Fractal
    high: float
    low: float
    raw_start: int
    raw_end: int
    macd_area: float = 0.0   # 笔区间内顺势 MACD 柱面积


@dataclass
class Zhongshu:
    index: int
    start_bi: int
    end_bi: int
    zg: float           # 中枢上沿 = 三笔高点最小值
    zd: float           # 中枢下沿 = 三笔低点最大值
    gg: float           # 区间内最高点
    dd: float           # 区间内最低点
    entry_dir: int      # 进入笔方向
    raw_start: int
    raw_end: int


@dataclass
class ChanSignal:
    kind: str           # 1B/2B/3B/1S/2S/3S/底背驰/顶背驰
    name: str
    direction: int      # 1 看多 / -1 看空
    confidence: float
    detail: str


@dataclass
class ChanResult:
    merged: list[MergedBar]
    fractals: list[Fractal]
    bis: list[Bi]
    pending: Fractal | None
    zhongshus: list[Zhongshu]
    signals: list[ChanSignal]
    state_text: str
    latest_pivot: Zhongshu | None = None
    forming_direction: int = 0   # 未确认笔的延伸方向


def merge_inclusion(bars: list[Bar]) -> list[MergedBar]:
    """K 线包含处理: 向上趋势取高高、向下趋势取低低。"""
    merged: list[MergedBar] = []
    direction = 1
    for i, bar in enumerate(bars):
        h, low = bar.high, bar.low
        if not merged:
            merged.append(MergedBar(0, h, low, i, i, 0, bar.date))
            continue
        m = merged[-1]
        included = (h <= m.high and low >= m.low) or (h >= m.high and low <= m.low)
        if included:
            if direction == 1:
                m.high = max(m.high, h)
                m.low = max(m.low, low)
            else:
                m.high = min(m.high, h)
                m.low = min(m.low, low)
            m.raw_end = i
            m.date = bar.date
        else:
            direction = 1 if h > m.high else -1
            merged.append(MergedBar(len(merged), h, low, i, i, direction, bar.date))
    return merged


def find_fractals(merged: list[MergedBar]) -> list[Fractal]:
    """顶/底分型: 合并 K 三连，中间一根高低点同时高于/低于两侧。"""
    out: list[Fractal] = []
    for i in range(1, len(merged) - 1):
        a, b, c = merged[i - 1], merged[i], merged[i + 1]
        if b.high > a.high and b.high > c.high and b.low > a.low and b.low > c.low:
            out.append(Fractal(i, 1, b.high, b.date, b.raw_end))
        elif b.high < a.high and b.high < c.high and b.low < a.low and b.low < c.low:
            out.append(Fractal(i, -1, b.low, b.date, b.raw_end))
    return out


def _make_bi(index: int, start: Fractal, end: Fractal) -> Bi:
    direction = 1 if end.kind == 1 else -1
    return Bi(
        index=index,
        direction=direction,
        start=start,
        end=end,
        high=max(start.value, end.value),
        low=min(start.value, end.value),
        raw_start=start.raw_idx,
        raw_end=end.raw_idx,
    )


def build_bis(fractals: list[Fractal], min_gap: int = 4) -> tuple[list[Bi], Fractal | None]:
    """画笔: 顶底交替、分型间距 >= min_gap 根合并 K（即至少 5 根），同类取更极端者。"""
    if not fractals:
        return [], None
    bis: list[Bi] = []
    pending = fractals[0]
    for f in fractals[1:]:
        if f.kind == pending.kind:
            if (f.kind == 1 and f.value > pending.value) or \
               (f.kind == -1 and f.value < pending.value):
                pending = f
            continue
        if f.idx - pending.idx >= min_gap:
            bis.append(_make_bi(len(bis), pending, f))
            pending = f
        # 间距不足的异类分型直接忽略
    return bis, pending


def build_zhongshus(bis: list[Bi]) -> list[Zhongshu]:
    """中枢: 连续三笔重叠区间 [ZD, ZG]，后续重叠笔延伸中枢。"""
    zss: list[Zhongshu] = []
    i = 0
    while i + 2 < len(bis):
        b1, b2, b3 = bis[i], bis[i + 1], bis[i + 2]
        zg = min(b1.high, b2.high, b3.high)
        zd = max(b1.low, b2.low, b3.low)
        if zd <= zg:
            gg = max(b1.high, b2.high, b3.high)
            dd = min(b1.low, b2.low, b3.low)
            j = i + 3
            while j < len(bis):
                bj = bis[j]
                if bj.low <= zg and bj.high >= zd:
                    gg = max(gg, bj.high)
                    dd = min(dd, bj.low)
                    j += 1
                else:
                    break
            zss.append(Zhongshu(
                index=len(zss), start_bi=i, end_bi=j - 1,
                zg=zg, zd=zd, gg=gg, dd=dd,
                entry_dir=b1.direction,
                raw_start=b1.raw_start, raw_end=bis[j - 1].raw_end,
            ))
            i = j       # 离开中枢的笔作为下一中枢候选
        else:
            i += 1
    return zss


def _fill_macd_area(bis: list[Bi], hist: np.ndarray) -> None:
    for bi in bis:
        seg = hist[bi.raw_start:bi.raw_end + 1]
        seg = seg[~np.isnan(seg)]
        if bi.direction == 1:
            bi.macd_area = float(np.clip(seg, 0, None).sum())
        else:
            bi.macd_area = float(np.clip(seg, None, 0).sum())


def _is_divergence(bi: Bi, prev_same: Bi | None) -> bool:
    """同向两笔价格创新极值但 MACD 柱面积收缩 -> 背驰。"""
    if prev_same is None:
        return False
    if bi.direction == -1:
        return bi.low < prev_same.low and abs(bi.macd_area) < abs(prev_same.macd_area)
    return bi.high > prev_same.high and bi.macd_area < prev_same.macd_area


def _find_signals(bis: list[Bi], zss: list[Zhongshu],
                  hist: np.ndarray) -> list[ChanSignal]:
    sigs: list[ChanSignal]
    sigs = []
    if len(bis) < 2:
        return sigs
    last = bis[-1]
    prev_down = next((b for b in reversed(bis[:-1]) if b.direction == -1), None)
    prev_up = next((b for b in reversed(bis[:-1]) if b.direction == 1), None)
    pivot = zss[-1] if zss else None

    # 背驰（针对最后一笔）
    if last.direction == -1 and _is_divergence(last, prev_down):
        sigs.append(ChanSignal("底背驰", "MACD 底背驰", 1, 0.55,
                               f"最新向下笔低点 {last.low:.2f} 低于前低 "
                               f"{prev_down.low:.2f}，但 MACD 绿柱面积收缩"))
    if last.direction == 1 and _is_divergence(last, prev_up):
        sigs.append(ChanSignal("顶背驰", "MACD 顶背驰", -1, 0.55,
                               f"最新向上笔高点 {last.high:.2f} 高于前高 "
                               f"{prev_up.high:.2f}，但 MACD 红柱面积收缩"))

    if last.direction == -1:
        # 一类买点: 向下离开中枢后背驰
        if pivot and last.low < pivot.zd:
            if _is_divergence(last, prev_down):
                sigs.append(ChanSignal("1B", "一类买点", 1, 0.8,
                                       f"价格向下离开中枢(ZD={pivot.zd:.2f})并出现底背驰，"
                                       "趋势力度衰竭"))
        # 二类买点: 回调低点高于前一个向下笔低点
        if prev_down and last.low > prev_down.low and last.end.value > last.start.value * 0.9:
            loc = f"，企稳于中枢下沿 ZD={pivot.zd:.2f} 之上" if pivot and last.low > pivot.zd else ""
            sigs.append(ChanSignal("2B", "二类买点", 1, 0.6,
                                   f"回调低点 {last.low:.2f} 高于前低 "
                                   f"{prev_down.low:.2f}，下跌不再创新低{loc}"))
        # 三类买点: 向上突破中枢后回抽不进入中枢
        if pivot and prev_up and prev_up.high > pivot.zg and last.low > pivot.zg:
            sigs.append(ChanSignal("3B", "三类买点", 1, 0.72,
                                   f"前笔向上突破中枢上沿 ZG={pivot.zg:.2f}，"
                                   f"本笔回调低点 {last.low:.2f} 未回中枢"))
    else:
        # 一类卖点
        if pivot and last.high > pivot.zg:
            if _is_divergence(last, prev_up):
                sigs.append(ChanSignal("1S", "一类卖点", -1, 0.8,
                                       f"价格向上离开中枢(ZG={pivot.zg:.2f})并出现顶背驰，"
                                       "上涨力度衰竭"))
        # 二类卖点
        if prev_up and last.high < prev_up.high:
            sigs.append(ChanSignal("2S", "二类卖点", -1, 0.6,
                                   f"反弹高点 {last.high:.2f} 低于前高 "
                                   f"{prev_up.high:.2f}，上涨不再创新高"))
        # 三类卖点
        if pivot and prev_down and prev_down.low < pivot.zd and last.high < pivot.zd:
            sigs.append(ChanSignal("3S", "三类卖点", -1, 0.72,
                                   f"前笔向下跌破中枢下沿 ZD={pivot.zd:.2f}，"
                                   f"本笔反弹高点 {last.high:.2f} 未回中枢"))
    return sigs


def analyze_chan(bars: list[Bar]) -> ChanResult:
    merged = merge_inclusion(bars)
    fractals = find_fractals(merged)
    bis, pending = build_bis(fractals)

    close = ind.closes(bars)
    _, _, hist = ind.macd(close)
    _fill_macd_area(bis, hist)
    zss = build_zhongshus(bis)
    signals = _find_signals(bis, zss, hist)

    # 状态描述
    state_parts = [f"合并K {len(merged)} 根", f"分型 {len(fractals)} 个", f"笔 {len(bis)} 笔"]
    forming_dir = 0
    if pending and bis:
        last_price = bars[-1].close
        if pending.kind == -1 and last_price > pending.value:
            forming_dir = 1
            state_parts.append(f"当前向上笔形成中(自 {pending.date} 低点 {pending.value:.2f})")
        elif pending.kind == 1 and last_price < pending.value:
            forming_dir = -1
            state_parts.append(f"当前向下笔形成中(自 {pending.date} 高点 {pending.value:.2f})")
    pivot = zss[-1] if zss else None
    if pivot:
        price = bars[-1].close
        if price > pivot.zg:
            pos = "中枢上方（强势）"
        elif price < pivot.zd:
            pos = "中枢下方（弱势）"
        else:
            pos = "中枢区间内震荡"
        state_parts.append(f"最新中枢 [{pivot.zd:.2f}, {pivot.zg:.2f}]，{pos}")

    return ChanResult(
        merged=merged,
        fractals=fractals,
        bis=bis,
        pending=pending,
        zhongshus=zss,
        signals=signals,
        state_text="；".join(state_parts),
        latest_pivot=pivot,
        forming_direction=forming_dir,
    )
