"""Same-bookmaker paired-price Asian movement risk and shrunk 1X2 residuals.

AH settlements never substitute for outright results in probability weighting.
History is supplied by the existing prior-day qualification and frozen-input layer.
"""
from collections import defaultdict, Counter
import math

from domain.market_quality import asian_source_conflicts
from domain.market_water import normalize_water_pair
from domain.odds import parse_handicap_value

SCHEMA = "paired_asian_movement_v1"
ALIASES = {
    "b365": "Bet365", "bet365": "Bet365", "b**365": "Bet365",
    "立": "立博", "立*": "立博", "皇": "皇冠", "皇*": "皇冠",
    "澳票": "澳门彩票", "澳**票": "澳门彩票", "澳门": "澳门彩票",
    "伟际": "伟德", "伟**际": "伟德", "韦德": "伟德",
    "香会": "香港马会", "香**会": "香港马会", "利": "利记",
    "利*": "利记", "10t": "10bet", "10**t": "10bet",
}
SETTLEMENTS = ("full_win", "half_win", "push", "half_loss", "full_loss")


def company(name):
    name = str(name or "").strip()
    if not name or any(x in name.lower() for x in ("均", "average", "consensus")):
        return None
    return ALIASES.get(name.lower(), ALIASES.get(name, name))


def change(initial, final, down, up):
    if initial is None:
        return "unknown"
    return down if final < initial - 1e-9 else up if final > initial + 1e-9 else "flat"


def water_bucket(water):
    return "low" if water <= .85 + 1e-9 else "high" if water >= 1 - 1e-9 else "medium"


def _asian(row, phase, market):
    block = row.get(phase) or {}
    if block.get("blocked") or block.get("verification_required"):
        return None
    lines = [parse_handicap_value(block[k]) for k in (
        "handicap_value", "handicap", "handicap_text", "line") if block.get(k) not in (None, "")]
    line = lines[0] if lines else None
    if (line is None or not math.isfinite(line) or abs(line) > 20
            or abs(line * 4 - round(line * 4)) > 1e-8
            or any(value is None or not math.isfinite(value) or abs(line - value) > 1e-8
                   for value in lines)):
        return None
    water = normalize_water_pair(block, ("home_water", "away_water"),
                                 row.get("format") or row.get("water_format")
                                 or market.get("format") or market.get("water_format"))
    if not water["available"]:
        return None
    return (float(line), water["home_water_decimal"] - 1,
            water["away_water_decimal"] - 1, water["format_source"])


def observations(snapshot):
    """No consensus substitutions; exact phase joins, explicit alias mapping only."""
    from domain.paired_odds import exact_price
    euro, asian, audit = defaultdict(lambda: defaultdict(set)), defaultdict(lambda: defaultdict(set)), Counter()
    for market_name, target in (("欧赔", euro), ("亚值", asian)):
        market = snapshot.get(market_name) or {}
        if market.get("found") is False or market.get("parsed") is False:
            continue
        for row in market.get("companies") or []:
            name = company(row.get("company"))
            if not name:
                continue
            if market_name == "亚值" and asian_source_conflicts({"companies": [row]}):
                audit["raw_asian_direction_conflict"] += 1
                continue
            for phase in ("initial", "final"):
                if market_name == "欧赔":
                    values = tuple(exact_price((row.get(phase) or {}).get(k))
                                   for k in ("home", "draw", "away"))
                    parsed = values if all(values) else None
                else:
                    parsed = _asian(row, phase, market)
                if parsed:
                    target[name][phase].add(parsed)
    output = []
    for name, phases in euro.items():
        if len(phases["final"]) != 1:
            audit["ambiguous_euro_company"] += 1
            continue
        prices = next(iter(phases["final"]))
        paired_sides = [(side, i) for side, i in (("home", 0), ("away", 2))
                        if exact_price(prices[i], True)]
        if not paired_sides:
            continue
        if len(asian[name]["final"]) != 1:
            audit["same_company_asian_missing_or_conflicting"] += 1
            continue
        line, hw, aw, fmt = next(iter(asian[name]["final"]))
        initial_asian = next(iter(asian[name]["initial"])) if len(asian[name]["initial"]) == 1 else None
        initial_euro = next(iter(phases["initial"])) if len(phases["initial"]) == 1 else None
        for side, i in paired_sides:
            quoted_line = line if side == "home" else -line
            favorite = float(prices[i]) < min(float(prices[j]) for j in range(3) if j != i)
            item = {"company": name, "side": side, "price": prices[i],
                    "quoted_handicap": quoted_line, "water_format_source": fmt,
                    "quoted_water": hw if side == "home" else aw,
                    "orientation": "upper" if quoted_line < 0 else "lower" if quoted_line > 0 else "zero",
                    "direction_review_required": favorite and quoted_line > 0}
            if not line or item["direction_review_required"]:
                output.append(item)
                continue
            upper = "home" if line < 0 else "away"
            ui, wi = (0, 1) if upper == "home" else (2, 2)
            upper_initial_line = (initial_asian[0] if upper == "home" else -initial_asian[0]) if initial_asian else None
            upper_water = hw if upper == "home" else aw
            initial_water = initial_asian[wi] if initial_asian else None
            item.update(
                upper_side=upper, upper_handicap=-abs(line),
                upper_initial_handicap=upper_initial_line,
                upper_initial_euro=float(initial_euro[ui]) if initial_euro else None,
                upper_euro=float(prices[ui]), upper_initial_water=initial_water,
                upper_water=upper_water, upper_water_bucket=water_bucket(upper_water),
                upper_euro_change=change(float(initial_euro[ui]) if initial_euro else None,
                                         float(prices[ui]), "shorten", "drift"),
                upper_line_change=change(upper_initial_line, -abs(line), "deepen", "retreat"),
                upper_water_change=change(initial_water, upper_water, "fall", "rise"),
                movement_basis="same_company_page_initial_current",
                usable_movement=initial_euro is not None and initial_asian is not None
                                and upper_initial_line <= 0,
            )
            output.append(item)
    return {"schema": SCHEMA, "observations": output, "audit": dict(audit)}


def settlement(margin, line):
    quarters = int(round(line * 4))
    legs = [quarters, quarters] if quarters % 2 == 0 else [quarters - 1, quarters + 1]
    signs = sum(1 if margin * 4 + h > 0 else -1 if margin * 4 + h < 0 else 0 for h in legs)
    return {-2: "full_loss", -1: "half_loss", 0: "push", 1: "half_win", 2: "full_win"}[signs]


def history_observations(snapshot, score):
    values = observations(snapshot)
    home, away = score
    for item in values["observations"]:
        if item.get("usable_movement") and not item["direction_review_required"]:
            margin = home - away if item["upper_side"] == "home" else away - home
            item.update(upper_settlement=settlement(margin, item["upper_handicap"]),
                        lower_settlement=settlement(-margin, -item["upper_handicap"]))
    return values


def _pattern(item):
    line, euro, bucket = (item["upper_line_change"], item["upper_euro_change"],
                          item["upper_water_bucket"])
    if line == "retreat" and euro == "drift" and bucket in ("medium", "high"):
        return "retreat_drift_lower_watch", "上盘升赔退盘；退盘后降水不能单独视为恢复支持", (
            "减少上盘单注暴露，结合平局概率与阵容核查下盘保护；不据此直接改选对手胜")
    if line == "deepen" and euro == "shorten" and bucket == "high":
        return "deepen_shorten_high_water", "上盘降赔升盘但仍高水，警惕热门小胜不穿盘", (
            "区分主客胜与亚洲赢盘，检查净胜球门槛，避免把低胜赔当上盘稳胆")
    if line == "deepen" and euro == "shorten" and bucket == "low":
        return "deepen_shorten_low_water", "降赔升盘仍低水，列为上盘支持候选，样本不足不认定稳盘", (
            "核查阵容与同联赛先前样本，方向按真实胜平负残差收缩，不据此提高仓位")
    if line == "flat" and euro == "shorten" and bucket == "medium":
        return "flat_shorten_medium_water", "固定盘口降赔中水，历史联赛差异明显", (
            "按当前联赛与具体盘线复核，不套用跨联赛通用真支持规则")
    if item["orientation"] == "lower":
        return "receiving_side_watch", "下盘可凭平局或小负打出，弱方未赢不等于下盘输盘", (
            "按受让线拆注评估全赢、半赢与走水，分别考虑防平和直接防对手胜")
    return "movement_observation", "同公司对子欧赔与亚盘联动观察", "按具体盘口与同联赛历史复核"


def _outcome(row, name):
    """Same bookmaker 1X2 residual; no AH win-rate to outright-win conversion."""
    from domain.paired_odds import exact_price, SIDES
    triplets = {tuple(q["prices"]) for q in row.get("quotes", [])
                if company(q.get("company")) == name and len(q.get("prices", [])) == 3
                and all(exact_price(p) for p in q["prices"])}
    if len(triplets) != 1 or row.get("actual") not in SIDES:
        return None
    inverse = [1 / float(p) for p in next(iter(triplets))]
    return [{"date": row["date"], "hit": int(row["actual"] == side),
             "expected": inverse[i] / sum(inverse),
             "residual": int(row["actual"] == side) - inverse[i] / sum(inverse)}
            for i, side in enumerate(SIDES)]


def assess(snapshot, prior_rows):
    from domain.paired_odds import KEYS, residual_request
    result = observations(snapshot)
    result.update(enabled=True, applied_to_risk=False, probability_adjustment=False,
                  history_scope="same_competition_same_company_prior_day_prematch_only",
                  comparisons=[], strategy="未发现可用同公司对子亚盘联动",
                  requested_deltas=dict.fromkeys(KEYS, 0.))
    keys = ("company", "upper_side", "upper_handicap", "upper_line_change",
            "upper_euro_change", "upper_water_bucket", "upper_water_change")
    base_keys = keys[:3]
    requests = {}
    for item in result["observations"]:
        if item["direction_review_required"]:
            result["comparisons"].append(item | {"signal": "direction_review_required",
                "message": "低赔对应方受让，盘口方向待核验，不猜测翻转",
                "strategy": "核查原文方向和赛事身份，暂不使用该公司亚盘结论",
                "history_matches": 0, "reference_only": True})
            continue
        if not item.get("usable_movement"):
            result["comparisons"].append(item | {"signal": "movement_unavailable",
                "message": "平手盘或同公司初终盘不足，无法判断上下盘变动",
                "strategy": "补齐同公司初终盘；平手盘单独研究",
                "history_matches": 0, "reference_only": True})
            continue
        counts, exact_counts, matched, exact_matched = Counter(), Counter(), [], []
        pair, control = [], []
        for row in prior_rows:
            if (row.get("asian_movement") or {}).get("schema") != SCHEMA:
                continue
            base = [o for o in row["asian_movement"].get("observations", [])
                     if o.get("usable_movement") and not o.get("direction_review_required")
                     and all(o.get(k) == item[k] for k in base_keys)
                     and o.get("upper_settlement") in SETTLEMENTS]
            found = [o for o in base if all(o.get(k) == item[k] for k in keys)]
            outcome_residual = _outcome(row, item["company"]) if base else None
            if base and not found and outcome_residual:
                control.append(outcome_residual)
            # Same event and line count once even if both sides have a paired price.
            outcomes = {o["upper_settlement"] for o in found}
            if len(outcomes) != 1:
                continue
            outcome = next(iter(outcomes))
            counts[outcome] += 1
            matched.append(row["match_id"])
            if outcome_residual:
                pair.append(outcome_residual)
            if any(o["side"] == item["side"] and o["price"] == item["price"] for o in found):
                exact_counts[outcome] += 1
                exact_matched.append(row["match_id"])
        signal, message, strategy = _pattern(item)
        evidence = [residual_request([p[i] for p in pair], [c[i] for c in control])
                    for i in range(3)]
        # A mature contradictory window vetoes the vector, not just one side.
        conflict = any(e.get("reason") == "date_halves_not_stable" for e in evidence)
        delta = {key: e["requested_delta"] if not conflict else 0.
                 for key, e in zip(KEYS, evidence)}
        eligible = any(abs(v) > 1e-12 for v in delta.values())
        if eligible:
            requests[tuple(item[k] for k in keys)] = delta
        mode = ("prior_pair_or_control_missing" if not pair or not control else
                "small_sample_shrunk" if any(e.get("sample_mode") == "small_sample_shrunk"
                                           for e in evidence) else "two_window_stable")
        result["comparisons"].append(item | {
            "signal": signal, "message": message, "strategy": strategy,
            "history_matches": len(matched), "exact_price_matches": len(exact_matched),
            "upper_settlements": {k: counts[k] for k in SETTLEMENTS},
            "lower_settlements": {k: counts[SETTLEMENTS[4-i]] for i, k in enumerate(SETTLEMENTS)},
            "exact_price_upper_settlements": {k: exact_counts[k] for k in SETTLEMENTS},
            "history_match_ids": matched, "exact_price_match_ids": exact_matched,
            "reference_only": not eligible, "weight_eligible": eligible,
            "direction_pair_matches": len(pair), "direction_control_matches": len(control),
            "direction_delta_pp": {k: v * 100 for k, v in delta.items()},
            "sample_mode": mode, "statistical_validation": False,
            "qualification_reason": ("date_halves_not_stable" if conflict else
                "direct_1x2_residual_not_asian_win_rate" if eligible else
                "prior_pair_or_control_missing"),
        })
        result["applied_to_risk"] = signal != "movement_observation" or result["applied_to_risk"]
    if result["comparisons"]:
        result["strategy"] = "；".join(dict.fromkeys(c["strategy"] for c in result["comparisons"]))
    if requests:
        result["requested_deltas"] = {
            k: math.fsum(v[k] for v in requests.values()) / len(requests) for k in KEYS}
        result["probability_adjustment"] = any(abs(v) > 1e-12 for v in result["requested_deltas"].values())
    return result
