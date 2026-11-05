"""标准发布盘链契约。字段门仍可用于抓取诊断，不能替代盘链资格。"""
import math
import re

from domain.prediction_evidence import parse_time


def assess_current_market(snapshot, *, as_of, policy=None):
    """基础预测只要求真实三盘与采集时点；合同链仅供独立诊断。"""
    from domain.market_quality import assess_full_real_market
    source = snapshot if isinstance(snapshot, dict) else {}
    gate = assess_full_real_market(source)
    clock, captured = parse_time(as_of), parse_time(source.get("captured_at"))
    errors = ["missing_real_market:" + name for name in gate["missing_markets"]]
    if not clock or not captured or captured > clock:
        errors.append("market_capture_time_invalid")
    policy = policy if isinstance(policy, dict) else {}
    age = policy.get("max_capture_age_seconds", policy.get("max_quote_age_seconds", 86400))
    if (isinstance(age, bool) or not isinstance(age, (int, float))
            or not math.isfinite(age) or age <= 0):
        errors.append("market_capture_age_policy_invalid")
    elif clock and captured and (clock - captured).total_seconds() > age:
        errors.append("market_capture_stale")
    return {"schema_version": 3, "passed": not errors, "errors": errors,
            "mode": "real_three_market_capture_v1", "checks": gate["checks"],
            "contract_required": False, "contract_verified": False}


def assess_market_chain(snapshot, *, as_of, policy=None):
    """逐市场复核登记模式下的两次报价；不推断初盘、时间或公司。"""
    source = snapshot if isinstance(snapshot, dict) else {}
    clock = parse_time(as_of)
    policy = policy if isinstance(policy, dict) else {}
    errors, times = [], []
    checks = {}
    snapshot_mode = source.get("market_capture_mode") == "first_seen_snapshot_v1"
    if (policy.get("mode") not in (None, "source_opening", "first_seen_snapshot_v1")
            or source.get("market_capture_mode") not in (None, "source_opening", "first_seen_snapshot_v1")):
        errors.append("market_chain_policy:unsupported_mode")
    if snapshot_mode != (policy.get("mode") == "first_seen_snapshot_v1"):
        errors.append("market_chain_policy:mode_mismatch")
    for market, selections in (("欧赔", ("home", "draw", "away")),
                               ("亚值", ("home_water", "away_water")),
                               ("大小球", ("over", "under"))):
        block = source.get(market)
        block = block if isinstance(block, dict) else {}
        initial = block.get("first_seen" if snapshot_mode else "initial")
        initial = initial if isinstance(initial, dict) else {}
        latest = block.get("current" if snapshot_mode else "latest_as_of")
        latest = latest if isinstance(latest, dict) else {}
        failures = []
        for phase, row in (("first_seen" if snapshot_mode else "initial", initial),
                           ("current" if snapshot_mode else "latest_as_of", latest)):
            if not isinstance(row, dict):
                row = {}
            required = ("bookmaker", "market_id", "rules", "source_snapshot_id",
                        "raw_format", "raw_value", "available_at")
            required += ("captured_at",) if snapshot_mode else ("quote_at",)
            for key in required:
                if row.get(key) in (None, "", {}):
                    failures.append(f"{phase}.{key}:missing")
            if row.get("verified") is not True:
                failures.append(f"{phase}:unverified")
            if re.search(r"平均|consensus|average", str(row.get("bookmaker") or ""), re.I):
                failures.append(f"{phase}:aggregate_not_executable")
            if row.get("rules") != "90_minutes":
                failures.append(f"{phase}.rules:unsupported")
            if row.get("raw_format") not in ("decimal", "hong_kong"):
                failures.append(f"{phase}.raw_format:unsupported")
            quote, available = parse_time(row.get("quote_at")), parse_time(row.get("available_at"))
            observed = parse_time(row.get("captured_at")) if snapshot_mode else quote
            if (not clock or not observed or not available or not observed <= available <= clock
                    or (snapshot_mode and row.get("quote_at") and
                        (not quote or not quote <= observed))):
                failures.append(f"{phase}.time:unverifiable_or_future")
            if market != "欧赔" and (isinstance(row.get("line"), bool)
                                     or not isinstance(row.get("line"), (int, float))
                                     or not math.isfinite(row["line"])
                                     or abs(row["line"] * 4 - round(row["line"] * 4)) > 1e-8):
                failures.append(f"{phase}.line:invalid")
            if market == "亚值" and row.get("perspective") != "home":
                failures.append(f"{phase}.perspective:unverified")
            prices = []
            for key in selections:
                try:
                    if isinstance(row[key], bool):
                        raise ValueError()
                    value = float(row[key])
                    if row.get("raw_format") == "hong_kong":
                        value += 1
                    if not math.isfinite(value) or not 1 < value < 100:
                        raise ValueError()
                    prices.append(value)
                except (TypeError, ValueError, KeyError):
                    failures.append(f"{phase}.{key}:invalid")
            if len(prices) == len(selections):
                overround = sum(1 / price for price in prices)
                if not 0.90 <= overround <= 1.30:
                    failures.append(f"{phase}.overround:abnormal")
        for key in ("bookmaker", "market_id", "rules") + (("raw_format",) if snapshot_mode else ()):
            if not initial.get(key) or initial.get(key) != latest.get(key):
                failures.append(f"{key}:chain_mismatch")
        final = block.get("final")
        if not isinstance(final, dict):
            failures.append("consumed_quote:missing")
        else:
            try:
                consumed_format = final.get("format") or final.get("raw_format") or latest.get("raw_format")
                consumed = [float(final[key]) + int(consumed_format == "hong_kong") for key in selections]
                expected = [float(latest[key]) + int(latest.get("raw_format") == "hong_kong")
                            for key in selections]
                if (consumed_format not in ("decimal", "hong_kong")
                        or not all(math.isfinite(value) for value in consumed + expected)
                        or any(abs(left - right) > 1e-8 for left, right in zip(consumed, expected))):
                    failures.append("consumed_quote:latest_mismatch")
                if market != "欧赔" and final.get("line") != latest.get("line"):
                    failures.append("consumed_quote:line_mismatch")
                if market == "亚值" and final.get("perspective") != latest.get("perspective"):
                    failures.append("consumed_quote:perspective_mismatch")
            except (KeyError, ValueError, TypeError):
                failures.append("consumed_quote:latest_mismatch")
        time_key = "captured_at" if snapshot_mode else "quote_at"
        first, last = parse_time(initial.get(time_key)), parse_time(latest.get(time_key))
        if first and last and first > last:
            failures.append("initial:after_latest")
        expected_kind = "source_first_seen" if snapshot_mode else "source_opening"
        if initial.get("source_kind") != expected_kind:
            failures.append("first_seen:source_kind_invalid" if snapshot_mode
                            else "initial:opening_not_proven")
        if snapshot_mode:
            if latest.get("source_kind") != "captured_current":
                failures.append("current:source_kind_invalid")
            # Compatibility aliases must describe the same observation.
            for alias, row in (("initial", initial), ("latest_as_of", latest)):
                projected = block.get(alias) or {}
                if not isinstance(projected, dict):
                    failures.append(alias + ":snapshot_alias_mismatch")
                    continue
                metadata = ("bookmaker", "market_id", "rules", "source_snapshot_id",
                            "raw_format", "raw_value", "quote_at", "available_at",
                            "captured_at", "source_kind", "line", "perspective", "verified")
                differs = any(projected.get(key) != row.get(key) for key in metadata)
                try:
                    projected_format = projected.get("format") or projected.get("raw_format")
                    left = [float(projected[key]) + int(projected_format == "hong_kong")
                            for key in selections]
                    right = [float(row[key]) + int(row.get("raw_format") == "hong_kong")
                             for key in selections]
                    differs = (differs or projected_format not in ("decimal", "hong_kong")
                               or not all(math.isfinite(value) for value in left + right)
                               or any(abs(a - b) > 1e-8 for a, b in zip(left, right)))
                except (KeyError, TypeError, ValueError):
                    differs = True
                if differs:
                    failures.append(alias + ":snapshot_alias_mismatch")
        max_age = policy.get("max_capture_age_seconds" if snapshot_mode else "max_quote_age_seconds")
        if (isinstance(max_age, bool) or not isinstance(max_age, (int, float))
                or not math.isfinite(max_age) or max_age <= 0):
            failures.append("quote_age_policy:unqualified")
        elif clock and last and (clock - last).total_seconds() > max_age:
            failures.append("latest_as_of:stale")
        if last:
            times.append(last)
        checks[market] = {"passed": not failures, "errors": failures}
        errors.extend(f"{market}.{failure}" for failure in failures)
    max_skew = policy.get("max_market_skew_seconds")
    if (isinstance(max_skew, bool) or not isinstance(max_skew, (int, float))
            or not math.isfinite(max_skew) or max_skew < 0):
        errors.append("synchronization_policy:unqualified")
    elif len(times) == 3 and (max(times) - min(times)).total_seconds() > max_skew:
        errors.append("markets:asynchronous")
    if not policy.get("policy_version") or policy.get("qualified") is not True:
        errors.append("market_chain_policy:unqualified")
    return {"schema_version": 2 if snapshot_mode else 1, "passed": not errors, "errors": errors,
            "mode": "first_seen_snapshot_v1" if snapshot_mode else "source_opening",
            "checks": checks, "policy_version": policy.get("policy_version")}
