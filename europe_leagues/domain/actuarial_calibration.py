"""Certified daily calibration, Asian totals pricing and joint score diagnostics."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
import math

from domain.prediction_evidence import certified_evaluation_entries, probabilities
from domain.totals_settlement import settle_totals, totals_pick

SCHEMA = "actuarial_v1"
LEAGUES = {"premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1"}
MIN_TRAIN = 30
MIN_VALIDATION = 30
MIN_DAYS = 5


def poisson_mass(total):
    total = float(total)
    if not math.isfinite(total) or not 0 < total <= 12:
        raise ValueError("unsupported goal mean")
    mass = {0: math.exp(-total)}
    for goals in range(1, 81):
        mass[goals] = mass[goals - 1] * total / goals
    return mass


def settlement_probabilities(total, line, side):
    """Full win, half win, push, half loss and full loss, without renormalizing bets."""
    output = dict.fromkeys(("win", "half_win", "push", "half_loss", "loss"), 0.0)
    for goals, p in poisson_mass(total).items():
        output[settle_totals(goals, line, side)["label"]] += p
    return output


def totals_distribution(total, line):
    """One full settlement distribution for display shares and Asian stake pricing."""
    output = {}
    for side in ("over", "under"):
        p = settlement_probabilities(total, line, side)
        win = p["win"] + .5 * p["half_win"]
        loss = p["loss"] + .5 * p["half_loss"]
        output[side] = {
            "settlement_probabilities": p, "win_stake": win, "loss_stake": loss,
            "nonpush_stake_share": win / (win + loss),
        }
    return output


def quoted_totals(market, line):
    """Select a fixed company at the exact line; consensus averages are not quotes."""
    from domain.market_water import normalize_water_pair
    try:
        line = float(line)
        if not math.isfinite(line) or line < 0 or abs(line*4-round(line*4)) > 1e-8:
            raise ValueError("invalid line")
    except (ValueError, TypeError):
        return {"available": False, "reason": "invalid_totals_line"}
    companies = (market or {}).get("companies") or []
    for row in sorted(
        (r for r in companies if isinstance(r, dict)),
        key=lambda r: (str(r.get("company")) != "Bet365", str(r.get("company"))),
    ):
        final = row.get("final") or {}
        try:
            op, up = float(final["over"]), float(final["under"])
            quoted_line = float(final["line"])
            if not math.isfinite(quoted_line) or abs(quoted_line - line) > 1e-8:
                continue
            prices = normalize_water_pair(final, fallback_format=row.get("format") or (market or {}).get("format"))
            if not prices["available"]:
                continue
            op, up = prices["over_decimal"], prices["under_decimal"]
            if not all(math.isfinite(x) and 1 < x < 100 for x in (op, up)):
                continue
            if not row.get("company"):
                continue
            return {"available": True, "company": row["company"], "line": float(line),
                    "over": op, "under": up, "source": "same_company_final_row"}
        except (KeyError, TypeError, ValueError):
            continue
    return {"available": False, "reason": "missing_same_company_same_line_quote"}


def totals_value(over_under, market):
    """Expected net return per stake, not win rate × consensus price."""
    try:
        total, line = float(over_under["total_lambda"]), float(over_under["line"])
        quote = quoted_totals(market, line)
        if not quote["available"]:
            return quote
        output = {"available": True, "quote": quote, "probability_basis": "asian_split_stake"}
        for side, distribution in totals_distribution(total, line).items():
            win, loss = distribution["win_stake"], distribution["loss_stake"]
            output[side] = {
                **distribution,
                "fair_decimal": 1 + loss / win if win > 0 else None,
                "expected_net_return": win * (quote[side] - 1) - loss,
            }
        return output
    except (KeyError, TypeError, ValueError):
        return {"available": False, "reason": "invalid_totals_distribution"}


def market_totals_mean(market, line):
    """Same-line de-vigged price baseline; never evidence of a positive model edge."""
    quote = quoted_totals(market, line)
    if not quote["available"]:
        return quote
    target = (1 / quote["over"]) / (1 / quote["over"] + 1 / quote["under"])
    low, high = .01, 12.0
    def share(mean):
        p = settlement_probabilities(mean, line, "over")
        w, l = p["win"] + .5*p["half_win"], p["loss"] + .5*p["half_loss"]
        return w / (w + l)
    if not share(low) < target < share(high):
        return {"available": False, "reason": "same_line_market_mean_outside_support"}
    for _ in range(50):
        mid = (low + high) / 2
        if share(mid) < target:
            low = mid
        else:
            high = mid
    return {"available": True, "total_lambda": (low + high)/2, "quote": quote,
            "over_share": target, "probability_basis": "nonpush_stake_share"}


def draw_offset(values, offset):
    values = dict(values)
    original = max(values, key=values.get)
    values["draw"] *= math.exp(offset)
    total = sum(values.values())
    values = {k: v / total for k, v in values.items()}
    # Price calibration must preserve the committed 1X2 direction.
    if max(values, key=values.get) != original:
        other = max(v for k, v in values.items() if k != original)
        values[original] = other + .001
        z = sum(values.values())
        values = {k: v / z for k, v in values.items()}
    return values


def joint_scores(home, away, total, outcome, *, rho=0.0, seed=None):
    """IPF candidate with both OU total and 1X2 marginals; never selects actual scores."""
    hp, ap = poisson_mass(home), poisson_mass(away)
    tg = poisson_mass(total)
    # 40 goals covers means up to 12 with negligible truncation; retain its audit.
    raw = {}
    for n in range(41):
        for h in range(n + 1):
            a = n - h
            tau = {(0, 0): 1-home*away*rho, (0, 1): 1+home*rho,
                   (1, 0): 1+away*rho, (1, 1): 1-rho}.get((h, a), 1)
            raw[f"{h}-{a}"] = max(1e-30, hp[h] * ap[a] * max(.01, tau))
    if seed is not None:
        raw = {s: max(1e-30, seed.get(s, 0)) for s in raw}
    def key(score):
        h, a = map(int, score.split("-"))
        return "home_win" if h > a else "away_win" if a > h else "draw"
    groups = {k: [s for s in raw if key(s) == k] for k in outcome}
    totals = {n: [f"{h}-{n-h}" for h in range(n+1)] for n in range(41)}
    z = sum(tg[n] for n in totals)
    targets = {n: tg[n] / z for n in totals}
    joint = dict(raw)
    error = math.inf
    for _ in range(200):
        for k, scores in groups.items():
            factor = outcome[k] / sum(joint[s] for s in scores)
            for s in scores:
                joint[s] *= factor
        for n, scores in totals.items():
            factor = targets[n] / sum(joint[s] for s in scores)
            for s in scores:
                joint[s] *= factor
        error = max(abs(sum(joint[s] for s in groups[k]) - outcome[k]) for k in outcome)
        if error < 1e-9:
            break
    return joint, {"marginal_error": error, "converged": error < 1e-6,
                   "truncated_total_mass": 1-z,
                   "projected_mean": sum(n * sum(joint[s] for s in scores)
                                         for n, scores in totals.items())}


def score_audit(raw, top_scores, projected, projection_diag):
    """Absolute mass belongs to the distribution; rerank weights are not probabilities."""
    z = sum(raw.values())
    base = {s: p / z for s, p in raw.items()} if z else {}
    absolute = [(s, base.get(s, 0.0)) for s, _ in top_scores]
    high = [(s, p) for s, p in projected.items() if sum(map(int, s.split("-"))) >= 5]
    return {
        "schema": SCHEMA, "probability_basis": "absolute_score_mass",
        "top3_absolute": absolute, "top3_mass": sum(p for _, p in absolute),
        "remaining_mass": 1-sum(p for _, p in absolute),
        "joint_candidate_top3": sorted(projected.items(), key=lambda x: -x[1])[:3],
        "high_total_mass": sum(p for _, p in high),
        "zero_zero_probability": projected.get("0-0", 0),
        "risk_candidates": sorted(high, key=lambda x: -x[1])[:3] + [("0-0", projected.get("0-0", 0))],
        "candidate_status": "shadow_only",
        "projection": projection_diag,
    }


def _transform(row, kind, parameter):
    if kind == "draw":
        return draw_offset(row["p"], parameter)
    if kind == "totals":
        return row["total"] * parameter
    return parameter


def _loss(row, kind, parameter):
    candidate = _transform(row, kind, parameter)
    if kind == "draw":
        y = row["winner"]
        nll = -math.log(max(candidate[y], 1e-12))
        brier = sum((p - int(k == y))**2 for k, p in candidate.items())
    elif kind == "totals":
        p = poisson_mass(candidate)
        y = row["goals"]
        nll = -math.log(max(p.get(y, 0), 1e-12))
        # Full-count ranked probability score; supports integer and quarter lines.
        cumulative = 0.0
        brier = 0.0
        for n in range(81):
            cumulative += p[n]
            brier += (cumulative - int(y <= n)) ** 2
    else:
        base, joint = row["scores"], row["joint"]
        y = row["actual"]
        scores = set(base) | set(joint)
        p = {s: (1-parameter)*base.get(s, 0) + parameter*joint.get(s, 0) for s in scores}
        if parameter > 0:
            p, diag = joint_scores(1, 1, row["total"], row["p"], seed=p)
            if not diag["converged"]:
                p = base
        nll = -math.log(max(p.get(y, 0), 1e-12))
        brier = sum((v-int(s == y))**2 for s, v in p.items()) + int(y not in p)
    return nll, brier


def _fit(rows, global_rows, kind):
    grid = {"draw": (-.25, 0, .25), "totals": (.9, 1, 1.1),
            "scores": (0, .5, 1)}[kind]
    neutral = {"draw": 0, "totals": 1, "scores": 0}[kind]
    def best(data):
        return min(grid, key=lambda p: (
            sum(a + .2*b for a, b in (_loss(r, kind, p) for r in data)) / len(data)
            + .02*(p-neutral)**2, abs(p-neutral)))
    global_value = best(global_rows)
    local_value = best(rows)
    w = len(rows)/(len(rows)+60)
    return global_value*(1-w)+local_value*w


def validate_rows(rows, league, kind):
    """Expanding daily refits; cluster confidence gate on genuinely unseen days."""
    rows = sorted(rows, key=lambda r: r["date"])
    local = [r for r in rows if r["league"] == league]
    neutral = {"draw": 0, "totals": 1, "scores": 0}[kind]
    daily = defaultdict(list)
    brier_deltas = []
    trade_returns = defaultdict(list)
    market_daily, market_brier = defaultdict(list), []
    needs_market = league == "premier_league" and kind == "totals"
    for day in sorted({r["date"] for r in local}):
        prior = [r for r in rows if r["date"] < day]
        train = [r for r in prior if r["league"] == league]
        if len(train) < MIN_TRAIN:
            continue
        parameter = _fit(train, prior, kind)
        for row in local:
            if row["date"] != day:
                continue
            a, b = _loss(row, kind, neutral), _loss(row, kind, parameter)
            daily[day].append(b[0]-a[0])
            brier_deltas.append(b[1]-a[1])
            if needs_market and row.get("market_total") is not None:
                benchmark = _loss(row, kind, row["market_total"]/row["total"])
                market_daily[day].append(b[0]-benchmark[0])
                market_brier.append(b[1]-benchmark[1])
            if kind == "totals" and row.get("pick"):
                value = totals_value({"total_lambda": row["total"]*parameter, "line": row["pick"]["line"]}, row["market"])
                side = "over" if row["pick"]["side"] == "大" else "under"
                if value.get("available") and value[side]["expected_net_return"] > 0:
                    units = settle_totals(row["goals"], row["pick"]["line"], side)["units"]
                    profit = units*(value["quote"][side]-1) if units > 0 else units
                    trade_returns[day].append(profit)
    clusters = [sum(v)/len(v) for v in daily.values()]
    n = len(brier_deltas)
    mean = sum(clusters)/len(clusters) if clusters else 0
    se = (math.sqrt(sum((x-mean)**2 for x in clusters)/(len(clusters)-1)/len(clusters))
          if len(clusters) > 1 else math.inf)
    upper = mean + 1.96*se
    passed = n >= MIN_VALIDATION and len(clusters) >= MIN_DAYS and upper < 0 and sum(brier_deltas) < 0
    market_clusters = [sum(v)/len(v) for v in market_daily.values()]
    market_mean = sum(market_clusters)/len(market_clusters) if market_clusters else 0
    market_se = (math.sqrt(sum((x-market_mean)**2 for x in market_clusters)
                          /(len(market_clusters)-1)/len(market_clusters))
                 if len(market_clusters) > 1 else math.inf)
    market_upper = market_mean + 1.96*market_se
    market_passed = (
        needs_market and len(market_brier) == n and n >= MIN_VALIDATION
        and len(market_clusters) >= MIN_DAYS
        and market_upper < 0 and sum(market_brier) < 0
    )
    if needs_market:
        passed = passed and market_passed
    trade_clusters = [sum(v)/len(v) for v in trade_returns.values()]
    trade_n = sum(len(v) for v in trade_returns.values())
    tm = sum(trade_clusters)/len(trade_clusters) if trade_clusters else 0
    ts = (math.sqrt(sum((x-tm)**2 for x in trade_clusters)/(len(trade_clusters)-1)/len(trade_clusters))
          if len(trade_clusters) > 1 else math.inf)
    trade_lower = tm-1.96*ts
    return {
        "schema": SCHEMA, "kind": kind, "league": league, "passed": passed,
        "sample_count": len(local), "validation_count": n, "validation_days": len(clusters),
        "daily_nll_delta": dict(daily), "nll_cluster_upper95": upper if math.isfinite(upper) else None,
        "brier_delta": sum(brier_deltas)/n if n else None,
        "parameter": _fit(local, rows, kind) if passed else neutral,
        "market_benchmark_required": needs_market,
        "market_benchmark_passed": market_passed,
        "market_validation_count": len(market_brier),
        "market_validation_days": len(market_clusters),
        "market_nll_cluster_upper95": market_upper if math.isfinite(market_upper) else None,
        "market_brier_delta": sum(market_brier)/len(market_brier) if market_brier else None,
        "daily_market_nll_delta": dict(market_daily),
        "trade_validation_count": trade_n, "trade_validation_days": len(trade_clusters),
        "trade_return_cluster_lower95": trade_lower if math.isfinite(trade_lower) else None,
        "trade_passed": kind == "totals" and trade_n >= MIN_VALIDATION and len(trade_clusters) >= MIN_DAYS and trade_lower > 0,
        "reason": "validated" if passed else "insufficient_or_failed_daily_evidence",
    }


def build_calibration(archive, *, league, match_date, version_hash=None):
    date.fromisoformat(str(match_date)[:10])
    entries, excluded = certified_evaluation_entries(archive, before_date=match_date)
    records = defaultdict(list)
    available = dict.fromkeys(("draw", "totals"), 0)
    for entry, version in entries:
        if entry.get("league") not in LEAGUES:
            continue
        if version_hash is not None:
            from domain.prospective_validation import execution_status
            audit = version.get("execution_provenance") or {}
            if (execution_status(version, entry) != "verified_execution"
                    or (audit.get("manifest") or {}).get("version_hash") != version_hash):
                continue
        pv = probabilities(version.get("final_probabilities"))
        inputs = version.get("actuarial_inputs") or {}
        row = {"league": entry["league"], "date": entry["match_date"],
               "winner": {"home": "home_win", "away": "away_win", "draw": "draw"}[entry["actual_winner"]]}
        if pv:
            if entry["league"] == league:
                available["draw"] += 1
            base_p = probabilities(inputs.get("draw_probabilities")) if inputs.get("schema") == SCHEMA else None
            if base_p:
                row["p"] = dict(zip(("home_win", "draw", "away_win"), base_p))
                records["draw"].append(row)
        try:
            actual = str(entry["actual_score"]).replace(" ", "")
            goals = sum(map(int, actual.split("-")))
            total = float(version["over_under"]["total_lambda"])
            poisson_mass(total)
            if entry["league"] == league:
                available["totals"] += 1
            total_inputs = version["over_under"].get("actuarial_calibration") or {}
            base_total = float(total_inputs["base_total_lambda"]) if total_inputs.get("schema") == SCHEMA else None
            pick = totals_pick(version["over_under"])
            candidate = version["over_under"].get("actuarial_candidate_pick") or {}
            if (pick is None and candidate.get("schema") == SCHEMA
                    and candidate.get("status") == "prematch_shadow_only"):
                pick = totals_pick({"available": True, "conviction": {"commit": True},
                                    "side": candidate.get("side"), "line": candidate.get("line")})
            if base_total is not None:
                poisson_mass(base_total)
                market = version["over_under"].get("market") or (version.get("market_snapshot") or {}).get("大小球") or {}
                benchmark = (market_totals_mean(market, version["over_under"].get("line"))
                             if entry["league"] == "premier_league" else {"available": False})
                records["totals"].append({
                    **row, "goals": goals, "total": base_total, "pick": pick,
                    "market": market,
                    "market_total": benchmark["total_lambda"] if benchmark["available"] else None,
                })
        except (KeyError, TypeError, ValueError):
            continue
        # Historical raw score grids cannot be inferred from normalized Top3 weights.
        if pv and inputs.get("schema") == SCHEMA and inputs.get("scores") and inputs.get("joint"):
            score_p = probabilities(inputs.get("score_outcome_probabilities"))
            if score_p:
                records["scores"].append({
                    **row, "actual": actual, "total": inputs["score_total_lambda"],
                    "p": dict(zip(("home_win", "draw", "away_win"), score_p)),
                    "scores": inputs["scores"], "joint": inputs["joint"],
                })
    return {
        "schema": SCHEMA, "league": league, "history_cutoff_exclusive": match_date,
        "execution_version_hash": version_hash,
        "excluded": excluded,
        "certified_available_counts": available,
        **{kind: validate_rows(records[kind], league, kind) for kind in ("draw", "totals", "scores")},
    }


def authorized(model, kind, *, league, cutoff):
    from storage.frozen_inputs import snapshot_state
    state = snapshot_state()
    registered = False
    if state is not None:
        from storage.revisions import digest
        from domain.model_manifest import validate_manifest
        manifest = state.get("manifest") or {}
        expected = (manifest.get("parameters") or {}).get("actuarial_calibration")
        try:
            registered = (expected is not None and digest(expected) == digest(model)
                          and validate_manifest(manifest, league=league,
                                                as_of=state.get("run_as_of"),
                                                base_dir=state.get("base_dir"))["passed"])
        except (ValueError, TypeError):
            registered = False
        if not registered:
            return False
    try:
        training_cutoff = date.fromisoformat(str((model or {}).get("history_cutoff_exclusive") or "")[:10])
        requested = date.fromisoformat(str(cutoff or "")[:10])
        cutoff_allowed = training_cutoff <= requested if registered else training_cutoff == requested
    except ValueError:
        return False
    gate = (model or {}).get(kind) or {}
    return bool(
        model and model.get("schema") == SCHEMA and model.get("league") == league
        and cutoff_allowed
        and gate.get("passed") is True and gate.get("schema") == SCHEMA
        and gate.get("league") == league and gate.get("kind") == kind
        and gate.get("validation_count", 0) >= MIN_VALIDATION
        and gate.get("validation_days", 0) >= MIN_DAYS
        and (kind != "totals" or league != "premier_league"
             or (gate.get("market_benchmark_passed") is True
                 and gate.get("market_validation_count", 0) >= MIN_VALIDATION
                 and gate.get("market_validation_days", 0) >= MIN_DAYS))
    )


def actuarial_display(prediction):
    context = ((prediction.get("realtime") or {}).get("context_applied") or {})
    audit = prediction.get("score_probability_audit") or context.get("score_probability_audit") or {}
    ou = prediction.get("over_under") or {}
    lines = []
    if audit:
        lines.append("绝对比分概率：" + " / ".join(f"{s} {p:.1%}" for s, p in audit["top3_absolute"]))
        lines.append(f"其余比分概率 {audit['remaining_mass']:.1%}")
        lines.append("长尾观察候选：" + " / ".join(f"{s} {p:.1%}" for s, p in audit["risk_candidates"]))
    if ou.get("ou_neutral") or (ou.get("conviction") or {}).get("commit") is False:
        lines.append("大小球观望：" + str(ou.get("neutral_reason") or "未通过出手门"))
    value = ou.get("actuarial_value") or {}
    pricing = ou.get("pricing_validation") or {}
    if pricing.get("basis") == "same_line_market_baseline":
        lines.append("英超OU定价：模型尚未通过同线市场基准验收，采用去水市场概率。")
        candidate = ou.get("unvalidated_model_value") or {}
        if candidate.get("available"):
            lines.append(f"未认证模型诊断EV：大球 {candidate['over']['expected_net_return']:+.1%}"
                         f" / 小球 {candidate['under']['expected_net_return']:+.1%}（仅供验收）")
    if value.get("available"):
        lines.append(f"同线报价 {value['quote']['company']}：大球EV {value['over']['expected_net_return']:+.1%}"
                     f" / 小球EV {value['under']['expected_net_return']:+.1%}")
    tail = (prediction.get("selection_policy") or {}).get("tail_audit") or {}
    if tail.get("draw_omitted"):
        lines.append(f"平局未覆盖，模型遗漏概率 {tail['draw_probability']:.1%}")
    observation = prediction.get("draw_condition_observation") or {}
    draw_model = prediction.get("draw_market_model") or {}
    if draw_model.get("available"):
        fallback = draw_model.get("selected_model") == "formal_draw_market_v1"
        state = "已调整综合概率" if draw_model.get("applied") and not fallback else "未调整综合概率"
        lines.append(f"独立平局模型：{draw_model['draw_probability']:.1%}（{state}）")
        history = draw_model.get("history_audit") or {}
        if history:
            available = history.get("availability") or {}
            lines.append("近期真实输入：攻防" + ("已接入" if available.get("goal") else "不足")
                         + " / xG" + ("已接入" if available.get("xg") else "不足")
                         + "；严格排除比赛当天及未来数据。")
        if fallback:
            legacy_state = "已调整综合概率" if draw_model.get("applied") else "未调整综合概率"
            lines.append(f"原盘口平局模型：{draw_model['selected_draw_probability']:.1%}（{legacy_state}）；"
                         "真实攻防/xG模型尚未通过联合验收。")
        elif draw_model.get("joint_reason"):
            lines.append("攻防/xG模型未调权：" + str(draw_model["joint_reason"]))
        lines.append("应对：" + draw_model["advice"])
        lines.append("重要提示：" + draw_model["important_note"])
    elif draw_model:
        lines.append("独立平局模型未介入：" + str(draw_model.get("reason") or "证据不足"))
    if observation.get("available") and observation.get("signals"):
        lines.append("防平观察：" + "；".join(observation["signals"]))
        lines.append("应对：" + observation["advice"])
        if not draw_model.get("applied"):
            lines.append("重要提示：" + observation["important_note"])
    return "\n".join(lines)
