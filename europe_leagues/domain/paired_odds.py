"""Exact bookmaker paired prices; prior-day, league-local residual correction."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import json
import math
from pathlib import Path

from domain.prediction_evidence import BEIJING, parse_time
from storage import frozen_inputs
from storage.revisions import digest

SCHEMA = "paired_odds_prior_day_v1"
SIDES = ("home", "draw", "away")
KEYS = ("home_win", "draw", "away_win")
LEAGUES = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")
COMPETITIONS = dict(zip(("英超", "西甲", "意甲", "德甲", "法甲"), LEAGUES)) | {
    "欧冠": "champions_league", "欧联": "europa_league", "欧罗巴": "europa_league",
    "欧协联": "conference_league", "世界杯": "world_cup",
    "英冠": "championship", "德乙": "bundesliga_2", "法乙": "ligue_2",
    "瑞超": "allsvenskan", "瑞典超": "allsvenskan", "挪超": "eliteserien",
    "芬超": "veikkausliiga", "葡超": "primeira_liga", "土超": "super_lig",
    "意大利杯": "coppa_italia", "意大利": "coppa_italia", "德国杯": "dfb_pokal",
    "法国杯": "coupe_de_france", "英格兰联赛杯": "efl_cup",
    "沙特联": "saudi_pro_league", "瑞典甲": "sweden_superettan",
    "友谊赛": "friendly", "欧国联": "uefa_nations_league", "国家队赛事": "international",
}
DATA = ".okooo-scraper/runtime/paired_odds_history.json"
POLICY = {"enabled": True, "mode": "direct_shrunk_prior_v2",
          "minimum_pair_matches": 1, "minimum_control_matches": 1,
          "full_sample_pair_matches": 20, "full_sample_control_matches": 30,
          "neighbor_radius": .10, "shrinkage_matches": 80,
          "small_sample_maximum_migration": .005, "maximum_migration": .02}


def competition_key(code="", name=""):
    """Resolve explicit aliases; unidentified runtime events never share a pool."""
    code, name = str(code or "").strip(), str(name or "").strip()
    generic = {"", "runtime_only", "other", "international"}
    resolved_code = COMPETITIONS.get(code, code)
    resolved_name = COMPETITIONS.get(name, name)
    known = set(COMPETITIONS.values())
    if resolved_code in known and resolved_code not in generic:
        if resolved_name in known and resolved_name != resolved_code:
            return None
        return resolved_code
    if resolved_name in known:
        return resolved_name
    if name and name not in generic:
        return "competition_name:" + name
    return resolved_code if resolved_code and resolved_code not in generic else None


def exact_price(value, paired=False):
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number <= 1 or number != number.quantize(Decimal(".01")):
            return None
        text = format(number, ".2f")
        return text if not paired or (text[-1] == text[-2] and text[-1] != "0") else None
    except (InvalidOperation, ValueError):
        return None


def quotes(snapshot):
    """Deduplicate companies; reject ambiguous duplicate company rows and averages."""
    grouped = defaultdict(set)
    for row in (snapshot.get("欧赔") or {}).get("companies", []):
        name = str(row.get("company") or "").strip()
        if not name or any(s in name.lower() for s in ("均", "average", "consensus")):
            continue
        values = tuple(exact_price((row.get("final") or {}).get(side)) for side in SIDES)
        if all(values):
            grouped[name].add(values)
    return [{"company": name, "prices": list(next(iter(values)))}
            for name, values in sorted(grouped.items()) if len(values) == 1]


def load(base_dir):
    path = Path(base_dir) / DATA
    if not frozen_inputs.exists(path):
        return {"schema": SCHEMA, "policy": POLICY, "rows": [], "status": "history_missing"}
    value = json.loads(frozen_inputs.read_text(path))
    if value.get("schema") != SCHEMA or value.get("policy") != POLICY:
        raise ValueError("paired_odds_history_schema_or_policy_conflict")
    return value


def eligible_rows(history, league, date, as_of, exclude_id):
    """Keep one nonconflicting event; captured and known times cannot be backdated."""
    groups = defaultdict(list)
    for row in history.get("rows", []):
        try:
            kickoff = parse_time(row["kickoff_at"])
            captured = parse_time(row["captured_at"])
            known = parse_time(row["result_available_at"])
            if (row["league"] == league and row["date"] < date
                    and kickoff.astimezone(BEIJING).date().isoformat() == row["date"]
                    and captured < kickoff < known <= parse_time(as_of)
                    and str(row["match_id"]) != str(exclude_id)
                    and row["actual"] in SIDES and row["three_markets"] is True):
                groups[str(row["match_id"])].append(row)
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return [rows[0] for rows in groups.values() if len({digest(r) for r in rows}) == 1]


def observation(row, side, price, control=False):
    """One match per price/side, regardless of how many companies quote it."""
    values = []
    for quote in row["quotes"]:
        triplet = quote["prices"]
        if len(triplet) != 3 or not all(exact_price(x) for x in triplet):
            continue
        offered = float(triplet[side])
        matches = (abs(offered - float(price)) <= POLICY["neighbor_radius"] + 1e-12
                   and exact_price(triplet[side], True) is None) if control else triplet[side] == price
        if matches:
            inverse = [1 / float(x) for x in triplet]
            values.append(inverse[side] / sum(inverse))
    if not values:
        return None
    expected = math.fsum(values) / len(values)
    hit = int(row["actual"] == SIDES[side])
    return {"date": row["date"], "hit": hit, "expected": expected, "residual": hit - expected}


def residual_request(pair, control):
    """Direct user-authorized evidence weighting; scarcity reduces influence.

    Mature disjoint date windows still veto contradictory evidence. Small samples
    are explicitly unvalidated and receive at most half a probability point.
    """
    item = {"pair_matches": len(pair), "control_matches": len(control),
            "applied": False, "requested_delta": 0.}
    if len(pair) < POLICY["minimum_pair_matches"] or len(control) < POLICY["minimum_control_matches"]:
        return item | {"reason": "prior_pair_or_control_missing"}
    residual = lambda values: math.fsum(o["residual"] for o in values) / len(values)
    effect = residual(pair) - residual(control)
    dates = sorted({o["date"] for o in pair + control})
    split = dates[len(dates) // 2]
    effects = []
    for earlier in (True, False):
        a = [o for o in pair if (o["date"] < split) == earlier]
        b = [o for o in control if (o["date"] < split) == earlier]
        if min(len(a), len(b)) >= 5:
            effects.append(residual(a) - residual(b))
    small = (len(pair) < POLICY["full_sample_pair_matches"]
             or len(control) < POLICY["full_sample_control_matches"] or len(effects) != 2)
    shrink = min(len(pair), len(control)) / (min(len(pair), len(control)) + POLICY["shrinkage_matches"])
    item.update(win_rate=sum(o["hit"] for o in pair) / len(pair),
                market_expected=math.fsum(o["expected"] for o in pair) / len(pair),
                residual_effect=effect, date_half_effects=effects, shrinkage=shrink,
                sample_mode="small_sample_shrunk" if small else "two_window_stable",
                statistical_validation=False)
    if effects and not all(e * effect > 0 for e in effects):
        return item | {"reason": "date_halves_not_stable"}
    limit = POLICY["small_sample_maximum_migration"] if small else POLICY["maximum_migration"]
    delta = max(-limit, min(limit, effect * shrink))
    return item | {"applied": abs(delta) > 1e-12, "requested_delta": delta,
                   "reason": "direct_shrunk_prior" if abs(delta) > 1e-12 else "zero_prior_residual"}


def record_actual(diagnostic, after, *, accepted=True):
    """Keep public actual deltas and component requests distinct after budgets."""
    diagnostic["after"] = dict(after)
    diagnostic["delta_pp"] = {
        k: (after[k] - diagnostic["before"][k]) * 100 for k in KEYS}
    diagnostic["applied"] = accepted and any(abs(v) > 1e-10 for v in diagnostic["delta_pp"].values())
    movement = diagnostic.get("asian_movement")
    if movement is not None:
        movement.setdefault("requested_probability_adjustment", movement["probability_adjustment"])
        movement["probability_adjustment"] = bool(
            diagnostic["applied"] and movement["requested_probability_adjustment"])


def candidate(probabilities, snapshot, league, date, as_of, history):
    baseline = {key: float(probabilities[key]) for key in KEYS}
    diagnostic = {"schema": SCHEMA, "enabled": POLICY["enabled"], "applied": False,
                  "reason": "no_paired_company_price", "comparisons": [], "before": baseline,
                  "history_fingerprint": digest(history),
                  "maximum_migration": POLICY["maximum_migration"], "weighting_mode": POLICY["mode"]}
    if (not all(math.isfinite(v) and v > 0 for v in baseline.values())
            or abs(sum(baseline.values()) - 1) > 1e-9):
        raise ValueError("paired_odds_probabilities_invalid")
    from domain.market_quality import assess_full_real_market
    if not assess_full_real_market(snapshot)["passed"]:
        diagnostic["reason"] = "real_three_markets_required"
        return baseline, diagnostic
    try:
        if (not date or str(snapshot.get("match_date")) != date
                or parse_time(snapshot["captured_at"]) > parse_time(as_of)):
            raise ValueError("target_time_conflict")
    except (ValueError, KeyError, TypeError):
        diagnostic["reason"] = "target_time_conflict"
        return baseline, diagnostic
    league = competition_key(league, snapshot.get("league") or snapshot.get("league_name"))
    diagnostic["competition"] = league
    if not league:
        diagnostic["reason"] = "competition_identity_required"
        return baseline, diagnostic
    rows = eligible_rows(history, league, date, as_of, snapshot.get("match_id"))
    diagnostic["eligible_history_matches"] = len(rows)
    from domain.paired_asian import assess
    diagnostic["asian_movement"] = assess(snapshot, rows)
    adjustments = defaultdict(list)
    offered = {(i, q["prices"][i]) for q in quotes(snapshot) for i in range(3)
               if exact_price(q["prices"][i], True)}
    for side, price in sorted(offered):
        pair = [o for r in rows if (o := observation(r, side, price))]
        control = [o for r in rows if observation(r, side, price) is None
                   and (o := observation(r, side, price, True))]
        item = {"side": KEYS[side], "price": price} | residual_request(pair, control)
        diagnostic["comparisons"].append(item)
        if item["applied"]:
            adjustments[side].append(item["requested_delta"])
    movement = diagnostic["asian_movement"]
    if movement["probability_adjustment"]:
        for i, key in enumerate(KEYS):
            adjustments[i].append(movement["requested_deltas"][key])
    delta = [sum(adjustments[i]) / len(adjustments[i]) if adjustments[i] else 0. for i in range(3)]
    # Preserve total probability, average overlapping price signals, cap total migration.
    shifts = [delta[i] - sum(delta) / 3 for i in range(3)]
    migration = sum(abs(v) for v in shifts) / 2
    active_modes = [c["sample_mode"] for c in diagnostic["comparisons"] if c["applied"]]
    active_modes += [c["sample_mode"] for c in movement["comparisons"] if c.get("weight_eligible")]
    limit = (POLICY["small_sample_maximum_migration"]
             if active_modes and all(mode == "small_sample_shrunk" for mode in active_modes)
             else POLICY["maximum_migration"])
    scale = min(1., limit / migration) if migration else 1.
    scale = min([scale] + [baseline[KEYS[i]] * .5 / -v for i, v in enumerate(shifts) if v < 0])
    corrected = {key: baseline[key] + shifts[i] * scale for i, key in enumerate(KEYS)}
    diagnostic.update(after=corrected, applied=migration > 1e-12,
                      delta_pp={key: (corrected[key]-baseline[key])*100 for key in KEYS},
                      effective_migration_limit=limit,
                      reason="direct_shrunk_prior" if migration > 1e-12 else
                      ("comparison_only" if offered else "no_paired_company_price"))
    diagnostic["strategy"] = ("减少被下调方向的单胆暴露，核查防平/对手保护" if diagnostic["applied"]
                              else "缺合格对子/对照或日期信号冲突，维持原概率")
    if diagnostic["applied"] and "small_sample_shrunk" in active_modes:
        diagnostic["strategy"] += "；小样本收缩调权，尚未证明准确率提升"
    if diagnostic["asian_movement"]["comparisons"]:
        diagnostic["strategy"] += "；" + diagnostic["asian_movement"]["strategy"]
    record_actual(diagnostic, corrected)
    return corrected, diagnostic


def evaluate(base_dir, probabilities, snapshot, league, date, as_of):
    try:
        return candidate(probabilities, snapshot, league, date, as_of, load(base_dir))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        # Current market risk observations do not disappear with missing history.
        try:
            _, diagnostic = candidate(probabilities, snapshot, league, date, as_of,
                                      {"schema": SCHEMA, "policy": POLICY, "rows": []})
        except (ValueError, TypeError, KeyError):
            diagnostic = {"schema": SCHEMA, "enabled": True, "applied": False}
        diagnostic.update(applied=False, reason="history_unavailable", error=str(exc))
        return dict(probabilities), diagnostic
