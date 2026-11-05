"""兼容入口：实现位于 scripts/research/backtest_score_ab.py。"""
import sys
from scripts.research import backtest_score_ab as _implementation

if __name__ == "__main__":
    raise SystemExit(_implementation.main())
else:
    sys.modules[__name__] = _implementation
