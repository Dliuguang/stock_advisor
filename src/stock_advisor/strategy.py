"""多维度综合评分与机会判定。

评分面向"是否存在做多机会"，区间 0~100，证据全部保留以便复盘：
缠论买卖点 + 波浪结构 + MACD/均线/RSI/量能 + 中枢位置。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import indicators as ind
from .chanlun import ChanResult, analyze_chan
from .config import WatchItem
from .datasource import Bar, Quote
from .elliott import ElliottResult, analyze_elliott

# 评级阈值
RATING_OPPORTUNITY = 65     # 机会（重点关注）
RATING_BULLISH = 50         # 偏多观察
RATING_NEUTRAL = 35         # 中性，以下为风险
ALERT_SCORE = 65

CHAN_SCORE = {
    "1B": 30, "2B": 22, "3B": 26, "底背驰": 12,
    "1S": -30, "2S": -22, "3S": -26, "顶背驰": -12,
}


@dataclass
class StockAdvice:
    item: WatchItem
    quote: Quote
    bars: list[Bar]
    chan: ChanResult
    elliott: ElliottResult
    score: int
    rating: str
    evidence: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    support: float = 0.0
    resistance: float = 0.0
    stop_loss: float = 0.0

    @property
    def is_opportunity(self) -> bool:
        return self.score >= ALERT_SCORE or any(
            s.kind in ("1B", "2B", "3B") for s in self.chan.signals
        )

    @property
    def is_risk_alert(self) -> bool:
        return self.score <= 25 or any(
            s.kind in ("1S", "2S", "3S") for s in self.chan.signals
        )


def _rating(score: int) -> str:
    if score >= RATING_OPPORTUNITY:
        return "机会·重点关注"
    if score >= RATING_BULLISH:
        return "偏多观察"
    if score >= RATING_NEUTRAL:
        return "中性观望"
    return "风险·注意回避"


def analyze_stock(item: WatchItem, quote: Quote, bars: list[Bar],
                  zigzag_pct: float | None = None) -> StockAdvice:
    score = 50.0
    evidence: list[str] = []
    risks: list[str] = []

    chan = analyze_chan(bars)
    elliott = analyze_elliott(bars, zigzag_pct)
    close = ind.closes(bars)
    price = close[-1]

    # ---- 1. 缠论信号 ----
    for sig in chan.signals:
        delta = CHAN_SCORE.get(sig.kind, 0)
        score += delta
        text = f"[缠论] {sig.name}(置信度 {sig.confidence:.0%}): {sig.detail}"
        (evidence if delta > 0 else risks).append(text)

    # ---- 2. 波浪结构 ----
    for p in elliott.patterns:
        if p.direction == 1:
            add = 16 if "ABC" in p.name else (18 if "3 浪" in p.position else 10)
            score += add * p.confidence
            evidence.append(f"[波浪] {p.name} {p.position}（{p.confidence:.0%}）: {p.detail}")
        else:
            score -= 14 * p.confidence
            risks.append(f"[波浪] {p.name} {p.position}（{p.confidence:.0%}）: {p.detail}")

    # ---- 3. MACD ----
    dif, dea, hist = ind.macd(close)
    macd_cross = ind.cross(dif, dea)
    recent_cross = macd_cross[-5:]
    if 1 in recent_cross:
        score += 10
        evidence.append("[MACD] 近 5 日出现金叉")
    elif -1 in recent_cross:
        score -= 10
        risks.append("[MACD] 近 5 日出现死叉")
    if not np.isnan(dif[-1]):
        if dif[-1] > 0:
            score += 5
        else:
            score -= 5
        if len(hist) >= 3 and not np.isnan(hist[-1]) and not np.isnan(hist[-2]):
            if hist[-1] > hist[-2] > 0:
                score += 4
                evidence.append("[MACD] 红柱持续放大")
            elif hist[-1] < hist[-2] < 0:
                score -= 4
                risks.append("[MACD] 绿柱持续放大")

    # ---- 4. 均线系统（排列信号与单条均线信号互斥，避免重复计分）----
    ma5, ma20, ma60 = ind.sma(close, 5), ind.sma(close, 20), ind.sma(close, 60)
    aligned = not any(np.isnan(x) for x in (ma5[-1], ma20[-1], ma60[-1]))
    if aligned and ma5[-1] > ma20[-1] > ma60[-1]:
        score += 12
        evidence.append("[均线] MA5>MA20>MA60 多头排列")
    elif aligned and ma5[-1] < ma20[-1] < ma60[-1]:
        score -= 12
        risks.append("[均线] MA5<MA20<MA60 空头排列")
    else:
        if not np.isnan(ma20[-1]):
            if price > ma20[-1]:
                score += 6
            else:
                score -= 6
                risks.append(f"[均线] 现价跌破 MA20({ma20[-1]:.2f})")
        if not np.isnan(ma60[-1]):
            if price > ma60[-1]:
                score += 8
                evidence.append(f"[均线] 站上 60 日线({ma60[-1]:.2f})，中期趋势向上")
            else:
                score -= 8
                risks.append(f"[均线] 位于 60 日线({ma60[-1]:.2f}) 之下，中期趋势偏弱")

    # ---- 5. RSI ----
    rsi = ind.rsi(close, 14)
    if not np.isnan(rsi[-1]):
        if rsi[-1] < 30:
            score += 8
            evidence.append(f"[RSI] {rsi[-1]:.0f} 进入超卖区，关注反弹")
        elif rsi[-1] > 75:
            score -= 6
            risks.append(f"[RSI] {rsi[-1]:.0f} 超买，追高风险大")
        elif 50 <= rsi[-1] <= 70:
            score += 3

    # ---- 6. 量能 ----
    vol = np.array([b.volume for b in bars], dtype=float)
    if len(vol) >= 23:
        v3 = vol[-3:].mean()
        v20 = vol[-20:].mean()
        up3 = close[-1] > close[-4] if len(close) >= 4 else close[-1] > close[0]
        if v3 > 1.5 * v20:
            if up3:
                score += 6
                evidence.append(f"[量能] 近 3 日放量上涨（{v3 / v20:.1f} 倍）")
            else:
                score -= 6
                risks.append(f"[量能] 近 3 日放量下跌（{v3 / v20:.1f} 倍），抛压明显")

    # ---- 7. 中枢位置 ----
    pivot = chan.latest_pivot
    if pivot:
        if price > pivot.zg:
            score += 4
        elif price < pivot.zd:
            score -= 4

    score = int(np.clip(round(score), 0, 100))

    # ---- 关键位与止损 ----
    # 价格远离中枢时，中枢边界充当反向压力/支撑，近端支撑阻力取最近笔极值
    recent_low = float(np.min(ind.lows(bars)[-20:]))
    recent_high = float(np.max(ind.highs(bars)[-20:]))
    if pivot:
        if price < pivot.zd:                 # 中枢下方: 下沿变阻力
            support, resistance = recent_low, pivot.zd
        elif price > pivot.zg:               # 中枢上方: 上沿变支撑
            support, resistance = pivot.zg, recent_high
        else:                                # 中枢内震荡
            support, resistance = pivot.zd, pivot.zg
    elif chan.bis:
        support, resistance = chan.bis[-1].low, chan.bis[-1].high
    else:
        support, resistance = recent_low, recent_high
    stop_loss = support * 0.98

    return StockAdvice(
        item=item, quote=quote, bars=bars,
        chan=chan, elliott=elliott,
        score=score, rating=_rating(score),
        evidence=evidence, risks=risks,
        support=support, resistance=resistance, stop_loss=stop_loss,
    )
