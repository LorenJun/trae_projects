"""水位统一口径：原值保留，计算用小数赔率，位移为终盘减初盘。"""

from __future__ import annotations

import math
from typing import Any, Dict

WATER_SCHEMA_VERSION = 1


def normalize_water_pair(prices: Any, keys=("over", "under"), fallback_format=None) -> Dict[str, Any]:
    source = prices if isinstance(prices, dict) else {}
    try:
        raw = [float(source[k]) for k in keys]
    except (KeyError, TypeError, ValueError):
        return {"available": False, "reason": "missing_prices"}
    if not all(math.isfinite(v) and v > 0 for v in raw):
        return {"available": False, "reason": "invalid_prices"}
    declared = source.get("format") or source.get("water_format") or fallback_format
    aliases = {"hk": "hong_kong", "hongkong": "hong_kong", "港水": "hong_kong",
               "decimal": "decimal", "hong_kong": "hong_kong"}
    fmt = aliases.get(str(declared).lower()) if declared else (
        "hong_kong" if max(raw) <= 1.2 else "decimal")
    if fmt is None:
        return {"available": False, "reason": "unsupported_water_format"}
    decimal = [v + 1 if fmt == "hong_kong" else v for v in raw]
    if not all(1 < v < 100 for v in decimal):
        return {"available": False, "reason": "invalid_decimal_prices"}
    inv = [1 / v for v in decimal]
    total = sum(inv)
    result = {"available": True, "format": fmt,
              "format_source": source.get("water_format_source") or (
                  "declared" if declared else "legacy_pair_inference")}
    for key, r, d, p in zip(keys, raw, decimal, inv):
        result.update({key + "_raw": r, key + "_decimal": round(d, 6),
                       key + "_prob": round(p / total, 6)})
    return result


def normalize_water_block(block: Any, keys=("home_water", "away_water")) -> Dict[str, Any]:
    """返回拷贝；绝不改写采集原文。兼容缺少格式的历史数据并标明推断来源。"""
    if not isinstance(block, dict):
        return {}
    output = dict(block)
    for phase in ("initial", "final"):
        row = block.get(phase)
        if not isinstance(row, dict):
            continue
        row = dict(row)
        pair = normalize_water_pair(row, keys, block.get("format") or block.get("water_format"))
        if pair["available"]:
            row.setdefault("water_raw", {k: row.get(k) for k in keys})
            row.setdefault("source_water_format", pair["format"])
            row.setdefault("water_format_source", pair["format_source"])
            row.update({k: pair[k + "_decimal"] for k in keys})
            row["format"] = "decimal"
        output[phase] = row
    if isinstance(block.get("companies"), list):
        output["companies"] = [
            normalize_water_block(
                {**r, "format": r.get("format") or r.get("water_format") or
                 block.get("format") or block.get("water_format")}, keys)
            for r in block["companies"] if isinstance(r, dict)
        ]
    initial, final = output.get("initial") or {}, output.get("final") or {}
    if initial.get("format") == final.get("format") == "decimal" and all(
        isinstance(row.get(k), (int, float)) for row in (initial, final) for k in keys
    ):
        output.setdefault("source_delta", block.get("delta"))
        delta = dict(block.get("delta") or {})
        for key in keys:
            delta[key] = round(final[key] - initial[key], 6)
        delta["water_format"] = "decimal"
        output["delta"] = delta
    output["water_schema_version"] = WATER_SCHEMA_VERSION
    return output


def water_movement(block: Any, keys=("home_water", "away_water")) -> Dict[str, Any]:
    """公司面板有明确矛盾时不给位移；缺少面板仅兼容，不能当认证资金流。"""
    normalized = normalize_water_block(block, keys)
    initial, final = normalized.get("initial") or {}, normalized.get("final") or {}
    consensus = normalized.get("consensus") or {}
    ip = initial.get("water_companies") or consensus.get("initial_companies")
    fp = final.get("water_companies") or consensus.get("companies")
    if ip is not None and fp is not None and set(ip) != set(fp):
        return {"available": False, "reason": "company_panel_changed"}
    ic, fc = consensus.get("initial_line_count"), consensus.get("final_line_count")
    if ic is not None and fc is not None and ic != fc and ip is None:
        return {"available": False, "reason": "company_panel_changed"}
    pi, pf = normalize_water_pair(initial, keys), normalize_water_pair(final, keys)
    if not pi["available"] or not pf["available"]:
        return {"available": False, "reason": "missing_or_invalid_prices"}
    return {"available": True, "format": "decimal",
            "panel_status": "declared_same_panel" if ip is not None and fp is not None else "legacy_unverified",
            "delta": {k: round(pf[k + "_decimal"] - pi[k + "_decimal"], 6) for k in keys}}


def comparable_water_block(block: Any, keys=("home_water", "away_water")) -> Dict[str, Any]:
    """供遗留直接相减的消费者使用；不可比初盘价格只留在诊断，不参与运算。"""
    result = normalize_water_block(block, keys)
    movement = water_movement(result, keys)
    result["water_comparison"] = movement
    if not movement["available"] and isinstance(result.get("initial"), dict):
        row = result["initial"]
        row.setdefault("water_raw", {k: row.get(k) for k in keys})
        for key in keys:
            row.pop(key, None)
            if isinstance(result.get("delta"), dict):
                result["delta"][key] = None
    return result


def normalize_market_water(snapshot: Any) -> Dict[str, Any]:
    result = dict(snapshot) if isinstance(snapshot, dict) else {}
    for key, keys in (("亚值", ("home_water", "away_water")), ("大小球", ("over", "under"))):
        if isinstance(result.get(key), dict):
            result[key] = normalize_water_block(result[key], keys)
    if "凯利" in result:
        from domain.market_indices import normalize_kelly_market
        result["凯利"] = normalize_kelly_market(result["凯利"])
    return result
