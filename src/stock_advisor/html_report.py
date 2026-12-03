"""生成单文件交互式 HTML 报告（plotly，离线可看）。"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from . import indicators as ind
from .config import REPORTS_DIR
from .strategy import StockAdvice

RED = "#d62728"
GREEN = "#2ca02c"
BLUE = "#1f77b4"
ORANGE = "#ff7f0e"
PIVOT_FILL = "rgba(255, 193, 7, 0.18)"


def _build_figure(a: StockAdvice) -> go.Figure:
    bars = a.bars
    n = len(bars)
    x = list(range(n))
    dates = [b.date for b in bars]
    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True,
        row_heights=[0.6, 0.18, 0.22], vertical_spacing=0.03,
        subplot_titles=(f"{a.quote.name}({a.quote.code}) 评分 {a.score} · {a.rating}",
                        "成交量", "MACD"),
    )

    # K 线（A 股习惯红涨绿跌）
    fig.add_trace(go.Candlestick(
        x=x, open=[b.open for b in bars], close=[b.close for b in bars],
        high=[b.high for b in bars], low=[b.low for b in bars],
        increasing_line_color=RED, decreasing_line_color=GREEN,
        increasing_fillcolor=RED, decreasing_fillcolor=GREEN,
        name="K线", whiskerwidth=0.6,
    ), row=1, col=1)

    close = ind.closes(bars)
    for period, color in ((5, "#888888"), (20, BLUE), (60, ORANGE)):
        ma = ind.sma(close, period)
        fig.add_trace(go.Scatter(
            x=x, y=ma, mode="lines", name=f"MA{period}",
            line=dict(width=1.2 if period == 60 else 1, color=color),
        ), row=1, col=1)

    # 分型标记
    tops = [(f.raw_idx, f.value) for f in a.chan.fractals if f.kind == 1]
    bottoms = [(f.raw_idx, f.value) for f in a.chan.fractals if f.kind == -1]
    if tops:
        fig.add_trace(go.Scatter(
            x=[i for i, _ in tops], y=[v for _, v in tops],
            mode="markers", name="顶分型", marker=dict(symbol="triangle-down", size=8, color=RED),
        ), row=1, col=1)
    if bottoms:
        fig.add_trace(go.Scatter(
            x=[i for i, _ in bottoms], y=[v for _, v in bottoms],
            mode="markers", name="底分型", marker=dict(symbol="triangle-up", size=8, color=GREEN),
        ), row=1, col=1)

    # 笔连线
    for bi in a.chan.bis:
        fig.add_trace(go.Scatter(
            x=[bi.raw_start, bi.raw_end],
            y=[bi.start.value, bi.end.value],
            mode="lines", showlegend=False,
            line=dict(dash="dash", width=1.1,
                      color=RED if bi.direction == 1 else GREEN),
        ), row=1, col=1)

    # ZigZag 波段拐点（淡灰点线，辅助看波浪）
    piv = a.elliott.pivots
    if piv:
        fig.add_trace(go.Scatter(
            x=[p.idx for p in piv], y=[p.price for p in piv],
            mode="lines+markers", name="ZigZag波段",
            line=dict(width=1, color="rgba(120,120,120,0.55)", dash="dot"),
            marker=dict(size=4, color="rgba(120,120,120,0.7)"),
        ), row=1, col=1)

    # 中枢矩形
    for zs in a.chan.zhongshus:
        fig.add_shape(type="rect", x0=zs.raw_start, x1=zs.raw_end,
                      y0=zs.zd, y1=zs.zg, fillcolor=PIVOT_FILL,
                      line=dict(color="#f39c12", width=1, dash="dashdot"),
                      row=1, col=1)
        fig.add_annotation(x=zs.raw_start, y=zs.zg, text=f"中枢{zs.index+1}",
                           showarrow=False, yanchor="bottom", font=dict(size=10, color="#b8860b"),
                           row=1, col=1)

    # 买卖点标注（取最后一笔端点）
    if a.chan.signals and a.chan.bis:
        last_bi = a.chan.bis[-1]
        for sig in a.chan.signals:
            fig.add_annotation(
                x=last_bi.raw_end, y=last_bi.end.value,
                text=f"{sig.name} {sig.confidence:.0%}",
                showarrow=True, arrowhead=2,
                font=dict(color="white", size=11),
                bgcolor=RED if sig.direction == 1 else GREEN,
                row=1, col=1,
            )

    # 成交量
    vol_colors = [RED if b.close >= b.open else GREEN for b in bars]
    fig.add_trace(go.Bar(x=x, y=[b.volume for b in bars],
                         marker_color=vol_colors, name="成交量", showlegend=False),
                  row=2, col=1)

    # MACD
    dif, dea, hist = ind.macd(close)
    hist_colors = [RED if (not np.isnan(v) and v >= 0) else GREEN for v in hist]
    fig.add_trace(go.Bar(x=x, y=hist, marker_color=hist_colors,
                         name="MACD柱", showlegend=False), row=3, col=1)
    fig.add_trace(go.Scatter(x=x, y=dif, name="DIF",
                             line=dict(width=1, color=BLUE)), row=3, col=1)
    fig.add_trace(go.Scatter(x=x, y=dea, name="DEA",
                             line=dict(width=1, color=ORANGE)), row=3, col=1)

    tick_step = max(1, n // 12)
    tickvals = x[::tick_step]
    ticktext = dates[::tick_step]
    fig.update_layout(
        height=760, margin=dict(l=50, r=20, t=60, b=30),
        xaxis3=dict(tickvals=tickvals, ticktext=ticktext, tickangle=0),
        xaxis_rangeslider_visible=False,
        template="plotly_white", legend=dict(orientation="h", y=1.07),
    )
    fig.update_yaxes(side="right", row=1, col=1)
    fig.update_yaxes(side="right", row=2, col=1)
    fig.update_yaxes(side="right", row=3, col=1)
    return fig


def write_html_report(advices: list[StockAdvice]) -> Path:
    advices = sorted(advices, key=lambda a: a.score, reverse=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORTS_DIR / f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"

    rows = []
    for a in advices:
        q = a.quote
        color = "#d62728" if a.is_opportunity else ("#2ca02c" if a.is_risk_alert else "#555")
        rows.append(
            f"<tr><td>{q.code}</td><td>{q.name}</td><td>{q.price:.2f}</td>"
            f"<td style='color:{'red' if q.pct >= 0 else 'green'}'>{q.pct:+.2f}%</td>"
            f"<td style='color:{color};font-weight:bold'>{a.score}</td>"
            f"<td>{a.rating}</td>"
            f"<td>{'、'.join(s.name for s in a.chan.signals) or '—'}</td>"
            f"<td>{a.support:.2f} / {a.resistance:.2f}</td>"
            f"<td>{a.stop_loss:.2f}</td></tr>"
        )
    summary = f"""
    <h2>自选股扫描概览（{datetime.now().strftime('%Y-%m-%d %H:%M')}）</h2>
    <table border="1" cellspacing="0" cellpadding="6"
           style="border-collapse:collapse;font-size:14px">
      <tr style="background:#f0f0f0"><th>代码</th><th>名称</th><th>现价</th>
      <th>涨跌幅</th><th>评分</th><th>评级</th><th>缠论信号</th>
      <th>支撑/阻力</th><th>止损参考</th></tr>
      {''.join(rows)}
    </table><hr>"""

    divs = []
    for i, a in enumerate(advices):
        fig = _build_figure(a)
        divs.append(fig.to_html(full_html=False, include_plotlyjs=(i == 0)))
    html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>股票分析报告 {datetime.now():%Y-%m-%d}</title></head>
<body style="font-family:'Noto Sans CJK SC','WenQuanYi Micro Hei',sans-serif;
margin:24px">{summary}{''.join(divs)}
<p style="color:#888;font-size:12px">本报告基于公开行情与技术分析规则自动生成，
仅供学习参考，不构成任何投资建议。市场有风险，投资需谨慎。</p></body></html>"""
    out.write_text(html, encoding="utf-8")
    return out
