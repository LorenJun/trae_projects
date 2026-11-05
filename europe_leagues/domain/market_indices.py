"""机构凯利指数保持无量纲原值；不按水位转换，不归一为概率。"""

import math
from typing import Any, Dict


def normalize_kelly_market(block: Any) -> Dict[str, Any]:
    if not isinstance(block, dict):
        return {}
    result = dict(block)
    for phase in ("initial", "final"):
        source = block.get(phase)
        source = source if isinstance(source, dict) else {}
        try:
            values = [float(source[key]) for key in ("home", "draw", "away")]
            valid = all(math.isfinite(value) and value > 0 for value in values)
        except (KeyError, TypeError, ValueError):
            valid = False
        result[phase + "_status"] = "available" if valid else "unavailable"
        if not valid and source:
            result.setdefault(phase + "_raw", source)
            result[phase] = {}
        if phase == "final":
            result["available"] = valid and not (block.get("blocked") or block.get("verification_required"))
    if block.get("blocked") or block.get("verification_required"):
        for phase in ("initial", "final"):
            if block.get(phase):
                result.setdefault(phase + "_raw", block[phase])
            result[phase] = {}
            result[phase + "_status"] = "unavailable"
    return result
