"""兼容入口：实现位于 scripts/research/okooo_reliability_test.py。"""
import sys
from scripts.research import okooo_reliability_test as _implementation

if __name__ == "__main__":
    _implementation.main()
else:
    sys.modules[__name__] = _implementation
