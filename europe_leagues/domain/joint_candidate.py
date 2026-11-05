"""统一q候选接主链；只有独立比分/OU验收的登记包能替换正式分布。"""
from domain.joint_distribution import derive_joint, lambda_joint_candidate
from domain.model_manifest import validate_manifest
from domain.market_settlement import market_return_distribution
from domain.market_water import normalize_water_pair


def quote_values(q, snapshot, *, fee):
    """同一分布、同线两侧真实报价；缺报价不能回填默认赔率。"""
    output = []
    for name, market, sides in (("欧赔", "1X2", ("home", "draw", "away")),
                                ("亚值", "AH", ("home", "away")),
                                ("大小球", "OU", ("over", "under"))):
        block = (snapshot.get(name) or {}).get("latest_as_of") or {}
        line = None
        if market == "1X2":
            prices = {side: block.get(side) for side in sides}
        else:
            water_keys = ("home_water", "away_water") if market == "AH" else sides
            normalized = normalize_water_pair(block, water_keys, fallback_format=block.get("raw_format"))
            if not normalized.get("available"):
                raise ValueError("joint_real_quote_unavailable:" + name)
            prices = {side: normalized.get(key + "_decimal") for side, key in zip(sides, water_keys)}
            line = block.get("line", block.get("handicap_value"))
        for side in sides:
            selection = {"market": market, "side": side, "line": line,
                         "decimal_odds": prices[side], "fee": fee}
            value = market_return_distribution(q, **selection)
            output.append({**selection, **value, "bookmaker": block.get("bookmaker"),
                           "quote_time": block.get("quote_at"), "rules": block.get("rules")})
    return output


def attach_joint_candidate(result, *, home_lambda, away_lambda, manifest, as_of, base_dir):
    policy = ((manifest or {}).get("parameters") or {}).get("joint_distribution") or {}
    candidate = {"qualified": False, "status": "shadow_candidate", "passed": False}
    try:
        limit = policy.get("max_reweight", 3)
        q, candidate = lambda_joint_candidate(home_lambda, away_lambda,
                                             result["final_probabilities"], max_reweight=limit)
        acceptance = (manifest or {}).get("acceptance") or {}
        qualified = (policy.get("qualified") is True
                     and policy.get("version") == candidate["version"]
                     and policy.get("evaluation_plan_id") == acceptance.get("evaluation_plan_id")
                     and policy.get("scores_noninferior") is True and policy.get("ou_noninferior") is True
                     and validate_manifest(manifest, league=result.get("league_code"), as_of=as_of,
                                           base_dir=base_dir)["passed"])
        candidate["qualified"] = qualified
        # 研究q保存在内部审计；公开门从未把未合格q候选当正式概率。
        result["joint_candidate"] = {**candidate, "q": q}
        if not qualified or not candidate["passed"]:
            return result
        values = quote_values(q, result["market_snapshot"], fee=policy.get("fee", 0.0))
        result["risk_candidates"] = result.get("top_scores") or []
        result["q_final"] = q
        result["joint_audit"] = {**candidate, "status": "registered_inference"}
        result["probability_top_scores"] = candidate["probability_top_scores"]
        result["top_scores"] = candidate["probability_top_scores"][:3]
        result["predicted_scores"] = [score for score, _ in result["top_scores"]]
        buckets = {}
        for total, probability in candidate["totals"].items():
            key = str(total) if total < 7 else "7+"
            buckets[key] = buckets.get(key, 0) + probability
        result["total_goals"] = {"buckets": buckets, "probability_basis": "q_final",
                                 "top_totals": [{"total": key, "prob": value} for key, value in
                                                sorted(buckets.items(), key=lambda item: -item[1])[:3]]}
        result["market_values"] = values
        ou = {value["side"]: value for value in values if value["market"] == "OU"}
        win = sum(ou["over"]["states"].get(key, 0) * multiplier for key, multiplier in
                  (("win", 1), ("half_win", .5)))
        loss = sum(ou["over"]["states"].get(key, 0) * multiplier for key, multiplier in
                   (("loss", 1), ("half_loss", .5)))
        if win + loss <= 0:
            raise ValueError("joint_ou_nonpush_support_missing")
        result["over_under"] = {"available": True, "line": ou["over"]["line"],
                                "over": win / (win + loss), "under": loss / (win + loss),
                                "total_lambda": sum(n * p for n, p in candidate["totals"].items()),
                                "probability_basis": "q_final_nonpush_stake_share",
                                "line_source": "verified_latest_as_of",
                                "market_values": [ou["over"], ou["under"]]}
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        result["joint_candidate"] = {**candidate, "passed": False, "reason": str(exc)}
        if policy.get("qualified") is True:
            from domain.market_quality import block_prediction
            block_prediction(result, "qualified_joint_candidate_invalid")
    return result
