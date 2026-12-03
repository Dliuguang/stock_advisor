"""命令行入口: 自选股维护 + 一键扫描 + 个股详情。"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
from dataclasses import asdict
from pathlib import Path

from . import config as cfg
from .datasource import get_kline, get_quote
from .html_report import write_html_report
from rich.table import Table

from .report import console, print_detail, print_scan
from .strategy import StockAdvice, analyze_stock


def cmd_list(_args: argparse.Namespace) -> None:
    items = cfg.load_watchlist()
    if not items:
        console.print("[yellow]自选股为空，使用 add 命令添加。[/yellow]")
        return
    table = Table(title="我的自选股")
    table.add_column("代码", style="cyan")
    table.add_column("名称")
    table.add_column("市场")
    for it in items:
        table.add_row(it.norm_code, it.name or "—", it.market)
    console.print(table)
    console.print(f"配置文件: {cfg.WATCHLIST_FILE}")


def cmd_add(args: argparse.Namespace) -> None:
    item = cfg.add_stock(args.code, args.name or "", args.market)
    console.print(f"[green]已添加/更新[/green] {item.norm_code} {item.name}")


def cmd_remove(args: argparse.Namespace) -> None:
    if cfg.remove_stock(args.code):
        console.print(f"[green]已移除[/green] {args.code}")
    else:
        console.print(f"[yellow]自选股中未找到 {args.code}[/yellow]")


def _notify(advices: list[StockAdvice]) -> None:
    if not shutil.which("notify-send"):
        return
    opp = [a for a in advices if a.is_opportunity]
    risk = [a for a in advices if a.is_risk_alert]
    if not opp and not risk:
        return
    msg = f"机会 {len(opp)} 只: " + "、".join(a.quote.name for a in opp[:5])
    if risk:
        msg += f"\n风险 {len(risk)} 只: " + "、".join(a.quote.name for a in risk[:5])
    subprocess.run(["notify-send", "-u", "critical", "自选股扫描提醒", msg],
                   check=False)


def cmd_scan(args: argparse.Namespace) -> None:
    items = cfg.load_watchlist()
    if not items:
        console.print("[yellow]自选股为空，请先 add。[/yellow]")
        return
    advices: list[StockAdvice] = []
    started = time.time()
    for i, item in enumerate(items):
        try:
            quote = get_quote(item)
            if not item.name:
                item.name = quote.name
            bars = get_kline(item, days=args.days, force_refresh=args.refresh)
            advices.append(analyze_stock(item, quote, bars, args.zigzag))
            console.print(f"[dim]({i + 1}/{len(items)}) {quote.name}({quote.code}) 分析完成[/dim]")
        except Exception as exc:  # 单只失败不影响整体
            console.print(f"[yellow]{item.norm_code} 分析失败: {exc}[/yellow]")
        time.sleep(0.25)
    if not advices:
        console.print("[red]没有成功分析任何股票，请检查网络或代码。[/red]")
        return

    print_scan(advices, time.time() - started)

    if not args.no_html:
        path = write_html_report(advices)
        console.print(f"\n[cyan]HTML 报告已生成: {path}[/cyan]")
    if args.json:
        payload = [{
            "code": a.quote.code, "name": a.quote.name,
            "price": a.quote.price, "pct": a.quote.pct,
            "score": a.score, "rating": a.rating,
            "signals": [s.name for s in a.chan.signals],
            "support": a.support, "resistance": a.resistance,
            "stop_loss": a.stop_loss,
            "evidence": a.evidence, "risks": a.risks,
        } for a in advices]
        Path(args.json).write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
        console.print(f"[cyan]JSON 结果已导出: {args.json}[/cyan]")
    if args.notify:
        _notify(advices)


def cmd_show(args: argparse.Namespace) -> None:
    code = cfg.normalize_code(args.code)
    item = cfg.WatchItem(code=code, market=args.market)
    quote = get_quote(item)
    item.name = quote.name
    bars = get_kline(item, days=args.days, force_refresh=args.refresh)
    print_detail(analyze_stock(item, quote, bars, args.zigzag))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stock_advisor",
        description="港股/A股行情查询与缠论+波浪理论技术分析决策系统",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="查看自选股").set_defaults(func=cmd_list)

    p_add = sub.add_parser("add", help="添加自选股，如 add 600519 贵州茅台")
    p_add.add_argument("code")
    p_add.add_argument("name", nargs="?", default="")
    p_add.add_argument("--market", default="auto",
                       choices=["auto", "sh", "sz", "bj", "hk"])
    p_add.set_defaults(func=cmd_add)

    p_rm = sub.add_parser("remove", aliases=["rm"], help="移除自选股")
    p_rm.add_argument("code")
    p_rm.set_defaults(func=cmd_remove)

    p_scan = sub.add_parser("scan", help="扫描全部自选股并给出决策建议")
    p_scan.add_argument("--days", type=int, default=250, help="K 线回看天数，默认 250")
    p_scan.add_argument("--refresh", action="store_true", help="忽略本地缓存强制刷新")
    p_scan.add_argument("--no-html", action="store_true", help="只输出终端报告")
    p_scan.add_argument("--json", default="", help="结果导出到指定 JSON 文件")
    p_scan.add_argument("--notify", action="store_true", help="有机会/风险时弹出桌面通知")
    p_scan.add_argument("--zigzag", type=float, default=None,
                        help="ZigZag 反转阈值，默认按 ATR 自适应（3%%~12%%）")
    p_scan.set_defaults(func=cmd_scan)

    p_show = sub.add_parser("show", help="查看单只股票的完整分析")
    p_show.add_argument("code")
    p_show.add_argument("--days", type=int, default=250)
    p_show.add_argument("--refresh", action="store_true")
    p_show.add_argument("--market", default="auto", choices=["auto", "sh", "sz", "bj", "hk"])
    p_show.add_argument("--zigzag", type=float, default=None)
    p_show.set_defaults(func=cmd_show)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    try:
        args.func(args)
    except (ValueError, RuntimeError) as exc:
        console.print(f"[red]错误: {exc}[/red]")
        raise SystemExit(1) from exc
