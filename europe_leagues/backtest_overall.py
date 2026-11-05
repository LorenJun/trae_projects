"""兼容入口：实现位于 scripts/research/backtest_overall.py。"""
import sys
from scripts.research import backtest_overall as _implementation

if __name__ == "__main__":
    raise SystemExit(_implementation.main())
else:
    sys.modules[__name__] = _implementation
