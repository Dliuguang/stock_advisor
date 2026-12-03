"""港股 / A 股行情查询与技术分析决策系统。

模块划分：
- config:     自选股维护与路径管理
- datasource: 东方财富行情接口（实时报价、历史 K 线）
- indicators: MA / EMA / MACD / RSI / ATR 等技术指标
- chanlun:    缠论分析（包含处理、分型、笔、中枢、背驰、买卖点）
- elliott:    波浪理论分析（ZigZag 波段、五浪驱动 / ABC 调整）
- strategy:   多维度综合评分与机会判定
- report:     终端彩色报告
- html_report: 交互式 HTML 报告（K 线 + 中枢 + 买卖点标注）
"""

__version__ = "1.0.0"
