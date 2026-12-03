"""rich 终端彩色报告。"""
from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .strategy import StockAdvice

console = Console()

# A 股配色习惯: 红涨绿跌
UP = "bold red"
DOWN = "bold green"


def _pct_text(pct: float) -> str:
    return f"[{UP}]{pct:+.2f}%[/{UP}]" if pct >= 0 else f"[{DOWN}]{pct:+.2f}%[/{DOWN}]"


def _rating_style(rating: str) -> str:
    if "机会" in rating:
        return "bold white on red"
    if "偏多" in rating:
        return "red"
    if "风险" in rating:
        return "bold white on green"
    return "dim"


def _chan_summary(advice: StockAdvice) -> str:
    if advice.chan.signals:
        return "、".join(s.name for s in advice.chan.signals)
    return "无明确信号"


def _wave_summary(advice: StockAdvice) -> str:
    if advice.elliott.patterns:
        p = advice.elliott.patterns[0]
        return f"{p.name} {p.confidence:.0%}"
    return "结构不明"


def print_scan(advices: list[StockAdvice], elapsed: float) -> None:
    advices = sorted(advices, key=lambda a: a.score, reverse=True)
    table = Table(title=f"自选股扫描结果（{len(advices)} 只，耗时 {elapsed:.1f}s）",
                  show_lines=False, expand=True)
    table.add_column("代码", style="cyan", no_wrap=True)
    table.add_column("名称", no_wrap=True)
    table.add_column("现价", justify="right", no_wrap=True)
    table.add_column("涨跌%", justify="right", no_wrap=True)
    table.add_column("评分", justify="center", no_wrap=True)
    table.add_column("评级", justify="center", no_wrap=True)
    table.add_column("缠论信号", justify="center", no_wrap=True)
    table.add_column("波浪结构", justify="center", no_wrap=True)
    table.add_column("支/阻", justify="right", no_wrap=True)

    for a in advices:
        q = a.quote
        score_style = UP if a.score >= 65 else (DOWN if a.score <= 35 else "yellow")
        table.add_row(
            q.code,
            q.name,
            f"{q.price:.3f}" if len(q.code) == 5 else f"{q.price:.2f}",
            _pct_text(q.pct),
            f"[{score_style}]{a.score}[/{score_style}]",
            f"[{_rating_style(a.rating)}]{a.rating}[/{_rating_style(a.rating)}]",
            _chan_summary(a),
            _wave_summary(a),
            f"{a.support:.2f}/{a.resistance:.2f}",
        )
    console.print(table)

    opportunities = [a for a in advices if a.is_opportunity]
    risks = [a for a in advices if a.is_risk_alert]

    if opportunities:
        lines = []
        for a in opportunities:
            lines.append(
                f"[bold]{a.quote.name}({a.quote.code})[/bold]  评分 {a.score}  "
                f"现价 {a.quote.price:.2f}  止损参考 {a.stop_loss:.2f}\n"
                + ("\n".join(f"  · {e}" for e in a.evidence[:5]) or "  · 综合评分达到机会阈值")
            )
        console.print(Panel("\n\n".join(lines), title="[red]★ 机会提醒[/red]",
                            border_style="red"))
    if risks:
        lines = []
        for a in risks:
            lines.append(
                f"[bold]{a.quote.name}({a.quote.code})[/bold]  评分 {a.score}\n"
                + ("\n".join(f"  · {r}" for r in a.risks[:5]) or "  · 综合评分处于风险区间")
            )
        console.print(Panel("\n\n".join(lines), title="[green]▼ 风险提醒[/green]",
                            border_style="green"))
    if not opportunities and not risks:
        console.print("[dim]本轮回扫未出现达到阈值的机会或风险信号，建议继续观察。[/dim]")


def print_detail(a: StockAdvice) -> None:
    q = a.quote
    head = (
        f"{q.name}({q.code})  现价 {q.price:.2f}  {_pct_text(q.pct)}  "
        f"评分 [bold]{a.score}[/bold]  [{_rating_style(a.rating)}]{a.rating}[/{_rating_style(a.rating)}]"
    )
    console.print(Panel(head, title="个股分析详情", border_style="cyan"))
    console.print(f"[bold]缠论结构[/bold]: {a.chan.state_text}")
    if a.chan.latest_pivot:
        p = a.chan.latest_pivot
        console.print(f"  中枢 ZD={p.zd:.2f}  ZG={p.zg:.2f}  "
                      f"区间 DD={p.dd:.2f} ~ GG={p.gg:.2f}  共 {p.end_bi - p.start_bi + 1} 笔")
    console.print(f"[bold]波浪结构[/bold]: {a.elliott.state_text}")
    for p in a.elliott.patterns:
        console.print(f"  · {p.name} | {p.position} | 置信度 {p.confidence:.0%} | {p.detail}")
    console.print(f"[bold]关键位[/bold]: 支撑 {a.support:.2f} / 阻力 {a.resistance:.2f} "
                  f"/ 止损参考 {a.stop_loss:.2f}")
    if a.evidence:
        console.print("\n[bold red]看多依据:[/bold red]")
        for e in a.evidence:
            console.print(f"  + {e}")
    if a.risks:
        console.print("\n[bold green]风险因素:[/bold green]")
        for r in a.risks:
            console.print(f"  - {r}")
