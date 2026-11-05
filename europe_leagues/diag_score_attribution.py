"""兼容入口：实现位于 scripts/research/diag_score_attribution.py。"""
import sys
from scripts.research import diag_score_attribution as _implementation

if __name__ == "__main__":
    raise SystemExit(_implementation.main())
else:
    sys.modules[__name__] = _implementation
