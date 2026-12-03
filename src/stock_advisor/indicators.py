"""常用技术指标（numpy 实现，未成熟区间用 NaN 填充）。"""
from __future__ import annotations

import numpy as np

from .datasource import Bar


def closes(bars: list[Bar]) -> np.ndarray:
    return np.array([b.close for b in bars], dtype=float)


def highs(bars: list[Bar]) -> np.ndarray:
    return np.array([b.high for b in bars], dtype=float)


def lows(bars: list[Bar]) -> np.ndarray:
    return np.array([b.low for b in bars], dtype=float)


def sma(values: np.ndarray, period: int) -> np.ndarray:
    out = np.full_like(values, np.nan, dtype=float)
    if len(values) < period:
        return out
    csum = np.cumsum(np.insert(values, 0, 0.0))
    out[period - 1:] = (csum[period:] - csum[:-period]) / period
    return out


def ema(values: np.ndarray, period: int) -> np.ndarray:
    out = np.full_like(values, np.nan, dtype=float)
    if len(values) < period:
        return out
    alpha = 2.0 / (period + 1)
    # 首值取前 period 个的简单均线
    seed = values[:period].mean()
    out[period - 1] = seed
    for i in range(period, len(values)):
        out[i] = alpha * values[i] + (1 - alpha) * out[i - 1]
    return out


def macd(values: np.ndarray, fast: int = 12, slow: int = 26, signal: int = 9
         ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """返回 (DIF 快线, DEA 慢线, MACD 柱)。柱 = 2 * (DIF - DEA)，与通达信/东财一致。"""
    ema_fast = ema(values, fast)
    ema_slow = ema(values, slow)
    dif = ema_fast - ema_slow
    # DEA 对 DIF 的有效部分再做 EMA
    valid = ~np.isnan(dif)
    dea = np.full_like(values, np.nan, dtype=float)
    if valid.sum() >= signal:
        first = np.argmax(valid)
        seg = dif[first:]
        alpha = 2.0 / (signal + 1)
        dea_seg = np.empty_like(seg)
        dea_seg[0] = seg[:signal].mean()
        for i in range(1, len(seg)):
            if i < signal:
                # 暖机阶段用可用数据均值，保证序列连续
                dea_seg[i] = seg[: i + 1].mean()
            else:
                dea_seg[i] = alpha * seg[i] + (1 - alpha) * dea_seg[i - 1]
        dea[first:] = dea_seg
    hist = 2.0 * (dif - dea)
    return dif, dea, hist


def rsi(values: np.ndarray, period: int = 14) -> np.ndarray:
    out = np.full_like(values, np.nan, dtype=float)
    if len(values) <= period:
        return out
    delta = np.diff(values)
    gain = np.clip(delta, 0, None)
    loss = np.clip(-delta, 0, None)
    avg_gain = gain[:period].mean()
    avg_loss = loss[:period].mean()
    out[period] = 100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)
    for i in range(period + 1, len(values)):
        avg_gain = (avg_gain * (period - 1) + gain[i - 1]) / period
        avg_loss = (avg_loss * (period - 1) + loss[i - 1]) / period
        out[i] = 100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)
    return out


def atr(bars: list[Bar], period: int = 14) -> np.ndarray:
    h = highs(bars)
    l = lows(bars)
    c = closes(bars)
    tr = np.empty(len(bars))
    tr[0] = h[0] - l[0]      # 首根 K 线无前收，TR 取自身振幅
    tr[1:] = np.maximum.reduce([
        h[1:] - l[1:],
        np.abs(h[1:] - c[:-1]),
        np.abs(l[1:] - c[:-1]),
    ])
    out = np.full(len(bars), np.nan)
    if len(bars) <= period:
        return out
    out[period] = np.nanmean(tr[1:period + 1])
    for i in range(period + 1, len(bars)):
        out[i] = (out[i - 1] * (period - 1) + tr[i]) / period
    return out


def cross(fast: np.ndarray, slow: np.ndarray) -> np.ndarray:
    """金叉/死叉信号数组: 1=金叉(上穿), -1=死叉(下穿), 0=无。"""
    sig = np.zeros(len(fast), dtype=int)
    for i in range(1, len(fast)):
        if np.isnan(fast[i - 1]) or np.isnan(slow[i - 1]):
            continue
        if fast[i - 1] <= slow[i - 1] and fast[i] > slow[i]:
            sig[i] = 1
        elif fast[i - 1] >= slow[i - 1] and fast[i] < slow[i]:
            sig[i] = -1
    return sig
