"""兼容入口：实现位于 scripts/research/bundesliga_upset_gate_ab.py。"""
import sys
from scripts.research import bundesliga_upset_gate_ab as _implementation

if __name__ == "__main__":
    raise SystemExit(_implementation.main())
else:
    sys.modules[__name__] = _implementation
