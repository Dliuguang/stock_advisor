# 港股 / A 股行情查询与技术分析决策系统

维护一个自选股列表，一条命令抓取全部自选股的**实时价格、涨跌幅、日 K 线**，
按**缠论**与**波浪理论**自动做技术分析，出现机会或风险时给出提示，
并生成带 K 线、中枢、买卖点标注的交互式 HTML 报告。

## 功能特性

- 自选股增删查，配置持久化在 `config/watchlist.json`
- 实时报价（现价、涨跌额/幅、振幅、量额）+ 前复权日 K 线，A 股 / 港股统一接口
- 双数据源容错：东方财富主用，腾讯行情自动兜底；多节点故障转移 + 本地缓存 + 限速
- 缠论分析：K 线包含处理 → 分型 → 笔 → 中枢 → MACD 背驰 → 一/二/三类买卖点
- 波浪分析：ATR 自适应 ZigZag 波段 → 五浪驱动 / ABC 调整规则匹配，输出置信度
- 综合评分（0~100）与评级，附全部看多依据 / 风险因素、支撑阻力与止损参考
- 终端彩色报告（红涨绿跌）+ 单文件离线 HTML 报告（plotly 交互图）
- 可选桌面通知（`--notify`，依赖 `notify-send`）与 JSON 导出

## 安装

要求 **Python ≥ 3.10**（用了 `X | None` 等新语法，Python 3.6/3.9 及以下不可用）。

```bash
# 方式一：可编辑安装，之后可直接用 stock-advisor 命令
python3 -m pip install -e .

# 方式二：免安装，直接用源码运行（run.sh 已内置 PYTHONPATH）
pip install -r requirements.txt
./run.sh            # 等价于 python -m stock_advisor scan
```

如果 `pip install -e .` 报 "editable mode currently requires a setuptools-based
build"，说明该环境 pip 版本低于 21.3（常见于老 conda 环境），任选其一：

```bash
python3 -m pip install --upgrade pip setuptools wheel   # 升级后重试
# 或者干脆不安装，用 ./run.sh 或 PYTHONPATH=src python3 -m stock_advisor scan
```

注意确认 `python3 --version` ≥ 3.10；在 conda 下先 `conda activate base`
（本机 base 为 Python 3.14，旧环境 python3_6 是 3.6，无法运行本项目）。

## 使用

```bash
# 自选股管理（代码支持 600519 / sh600519 / HK00700 等写法，市场默认自动识别）
stock-advisor list
stock-advisor add 600519 贵州茅台
stock-advisor add 00700 腾讯控股
stock-advisor remove 09988

# 一键扫描全部自选股（核心命令）
stock-advisor scan
stock-advisor scan --refresh            # 忽略缓存强制刷新
stock-advisor scan --no-html            # 只看终端报告
stock-advisor scan --json result.json   # 导出结构化结果
stock-advisor scan --notify             # 有机会/风险时弹桌面通知
stock-advisor scan --days 500           # 加长 K 线回看窗口
stock-advisor scan --zigzag 0.06        # 手动指定 ZigZag 反转阈值 6%

# 单只股票完整分析
stock-advisor show 600519
```

也可以用 `python -m stock_advisor ...` 调用，参数完全相同。

## 报告怎么看

### 评分与评级

| 评分 | 评级 | 含义 |
| --- | --- | --- |
| ≥ 65 | 机会·重点关注 | 触发机会提醒（评分达标或出现缠论买点） |
| 50–64 | 偏多观察 | 多头因素占优，等待更明确信号 |
| 35–49 | 中性观望 | 多空交织或结构不明 |
| < 35 | 风险·注意回避 | 触发风险提醒（评分过低或出现缠论卖点） |

评分由 7 个维度加权：缠论买卖点（权重最高）、波浪结构、MACD、均线排列、
RSI、量能、中枢相对位置，每条加减分的原因都会打印在报告里。

### 缠论信号

- **一类买点 (1B)**：价格向下离开中枢后出现 MACD 底背驰，趋势力度衰竭
- **二类买点 (2B)**：一买反弹后的回调不再创新低
- **三类买点 (3B)**：向上突破中枢后回抽不重新进入中枢
- 卖点 1S/2S/3S 为镜像含义；背驰信号单独列出
- 关键位：中枢内用 ZD/ZG；价格远离中枢时，中枢边界转为反向压力/支撑，
  近端关键位取最近 20 根 K 线极值；止损参考 = 支撑位 × 0.98

### HTML 报告（`reports/` 目录）

每只股票一张三联图：K 线 + MA5/20/60 + 顶底分型 + 笔连线 + ZigZag 波段 +
中枢黄色矩形 + 买卖点标注，下方为成交量与 MACD（DIF/DEA/柱）。
单文件自包含，断网也能打开。

## 方法论与简化说明

缠论原文体系庞大（线段、走势级别、区间套等），本项目聚焦日线级别上
可程序化、可解释的核心结构，有意做了以下取舍：

1. **笔**：分型间距 ≥ 5 根合并 K 线、顶底交替、同类分型取更极端者，
   未实现线段划分，笔直接作为中枢构件
2. **中枢**：连续三笔重叠区间 `[ZD, ZG]`，后续重叠笔延伸，
   离开笔作为下一个中枢候选
3. **背驰**：比较同向相邻两笔的 MACD 柱面积（价格创新极值但面积收缩）
4. **波浪**：艾略特波浪天然存在多解性，程序只按 2/4 浪回撤比例、
   3 浪非最短、1/4 浪不重叠、C 浪与 A 浪长度关系等规则做**符合度打分**，
   输出置信度而非唯一数浪结论，末端拐点未确认时会明确标注

所有信号都是**人工复盘的辅助**，不是自动交易指令。

## 数据源与容错

| 数据 | 主源（东方财富） | 兜底（腾讯行情） |
| --- | --- | --- |
| 实时报价 | `push2.eastmoney.com`（多编号节点轮询） | `qt.gtimg.cn` |
| 历史 K 线 | `push2his.eastmoney.com` | `web.ifzq.gtimg.cn` |

- K 线缓存 1 小时（`data/cache/`），报价不缓存
- 全局限速 0.15s + 退避重试，避免触发限流；腾讯兜底的 K 线在盘中
  可能比东财晚一根，收盘后一致
- 免 token、免登录，接口为公开行情接口

## 定时扫描

A 股 / 港股收盘后跑一次，crontab 示例（工作日 15:10）：

```cron
10 15 * * 1-5 cd /path/to/stock_advisor && /usr/bin/python3 -m stock_advisor scan --notify >> data/scan.log 2>&1
```

## 测试

```bash
python -m unittest discover -s tests -v
```

## 免责声明

本系统仅用于技术分析学习与研究，基于公开行情数据和规则化模型生成，
不构成任何投资建议。技术分析有固有局限，市场受宏观、政策、情绪等多重因素影响，
据此操作风险自担。市场有风险，投资需谨慎。
# stock_advisor
