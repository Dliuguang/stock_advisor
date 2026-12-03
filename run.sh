#!/usr/bin/env bash
# 一键扫描自选股（无需 pip install，直接用 src 源码运行）
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
export PYTHONPATH="$DIR/src${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m stock_advisor scan "$@"
