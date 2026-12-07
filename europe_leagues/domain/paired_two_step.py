"""User-authorized two-quarter-line experience; prospective, league-local only."""
from collections import defaultdict
from copy import deepcopy
import math

from domain.paired_asian import _asian, company
from domain.prediction_evidence import parse_time

KEYS = ("home_win", "draw", "away_win")
SCHEMA = "two_step_experience_v1"
# W/D/L and historical implied probabilities are in giving/draw/receiving order.
# Source: asian_two_step_analysis_20261107.json, complete same-company euro rows.
# These are descriptive experience seeds, not certified prematch training labels.
SEEDS = {
    "10bet": {
        "deepen_0.50": {
            "bundesliga": [0, 1, 1, .567905778432, .220426941480, .211667280088, "2026-10-17"],
            "la_liga": [2, 0, 2, .626762458859, .219921258884, .153316282257, "2026-09-18"],
            "ligue_1": [1, 0, 0, .653522128615, .190721764065, .155756107320, "2026-09-21"],
            "serie_a": [2, 0, 0, .690763257545, .190704002808, .118532739647, "2026-09-15"],
        },
        "retreat_0.50": {
            "bundesliga": [0, 0, 1, .542015159435, .221968112912, .236016727653, "2026-09-21"],
            "la_liga": [1, 1, 0, .646103908597, .211223868770, .142672222632, "2026-10-25"],
            "ligue_1": [1, 0, 0, .563343875441, .239782264931, .196873859628, "2026-09-20"],
            "serie_a": [3, 2, 1, .559429022692, .248045800590, .192525176719, "2026-10-29"],
        },
    },
    "Bet365": {
        "deepen_0.50": {
            "bundesliga": [0, 1, 0, .802506222642, .111406746202, .086087031156, "2026-10-10"],
            "la_liga": [0, 1, 3, .608457511560, .225503124019, .166039364421, "2026-09-16"],
            "ligue_1": [3, 0, 0, .660337282516, .188652600418, .151010117066, "2026-09-21"],
            "premier_league": [0, 1, 0, .560885608856, .238376383764, .200738007380, "2026-09-20"],
            "serie_a": [3, 0, 1, .706947568075, .179932893690, .113119538235, "2026-09-20"],
        },
        "retreat_0.50": {
            "bundesliga": [2, 0, 0, .651357964958, .180152454283, .168489580759, "2026-10-26"],
            "la_liga": [1, 0, 0, .714796283059, .158446509411, .126757207529, "2026-10-11"],
            "ligue_1": [1, 0, 0, .526159921027, .242843040474, .230997038500, "2026-10-18"],
            "premier_league": [2, 0, 2, .531697172847, .240393956216, .227908870936, "2026-10-25"],
            "serie_a": [2, 2, 0, .513455343575, .250850969753, .235693686673, "2026-10-25"],
        },
    },
    "伟德": {
        "deepen_0.50": {
            "bundesliga": [1, 1, 0, .709905365467, .159733486661, .130361147873, "2026-10-18"],
            "la_liga": [2, 3, 0, .559683464907, .247100550033, .193215985061, "2026-09-19"],
            "ligue_1": [2, 0, 1, .583622471916, .211369041427, .205008486657, "2026-09-20"],
            "premier_league": [2, 3, 0, .558620998602, .234534043786, .206844957611, "2026-10-25"],
            "serie_a": [2, 0, 0, .639825098661, .205434590038, .154740311301, "2026-10-24"],
        },
        "retreat_0.50": {
            "bundesliga": [3, 0, 0, .656322784848, .182390634082, .161286581070, "2026-10-26"],
            "la_liga": [1, 0, 0, .709905757439, .164204288242, .125889954319, "2026-10-11"],
            "ligue_1": [0, 1, 0, .587251356239, .216998191682, .195750452080, "2026-09-13"],
            "premier_league": [1, 0, 1, .551174211192, .232379357364, .216446431444, "2026-10-24"],
            "serie_a": [1, 0, 0, .607594936709, .235443037975, .156962025316, "2026-10-18"],
        },
    },
    "利记": {
        "deepen_0.50": {
            "bundesliga": [0, 1, 0, .536934180966, .229558816500, .233507002533, "2026-10-24"],
            "la_liga": [3, 1, 1, .595894289488, .233962231142, .170143479370, "2026-10-11"],
            "ligue_1": [1, 0, 0, .776340110906, .134195933457, .089463955638, "2026-09-14"],
            "premier_league": [0, 1, 0, .464020710048, .264970043342, .271009246609, "2026-09-13"],
            "serie_a": [2, 0, 1, .723084174783, .165794444145, .111121381073, "2026-09-21"],
        },
        "retreat_0.50": {
            "bundesliga": [1, 0, 0, .640908258561, .189708844534, .169382896905, "2026-10-26"],
            "la_liga": [0, 1, 0, .540931850134, .261549465999, .197518683867, "2026-09-13"],
            "premier_league": [0, 0, 2, .459822611664, .268490769901, .271686618435, "2026-09-12"],
            "serie_a": [0, 1, 0, .495880428932, .230530368898, .273589202170, "2026-10-25"],
        },
    },
    "澳门彩票": {
        "deepen_0.50": {
            "la_liga": [1, 0, 0, .647080838323, .196257485030, .156661676647, "2026-10-12"],
            "ligue_1": [1, 0, 0, .789581624282, .128589007383, .081829368335, "2026-09-14"],
            "premier_league": [0, 1, 0, .580784652882, .216919569149, .202295777970, "2026-09-20"],
            "serie_a": [2, 0, 0, .698032051397, .160188067984, .141779880619, "2026-10-30"],
        },
        "retreat_0.50": {
            "la_liga": [0, 0, 1, .444971521155, .242930398036, .312098080810, "2026-09-20"],
            "premier_league": [0, 1, 0, .506739810117, .231764719356, .261495470527, "2026-10-11"],
        },
    },
    "皇冠": {
        "deepen_0.50": {
            "bundesliga": [0, 2, 1, .684609358373, .166697711398, .148692930230, "2026-10-17"],
            "la_liga": [4, 1, 2, .676812826053, .188591496620, .134595677328, "2026-10-26"],
            "ligue_1": [2, 0, 0, .728855496135, .154883818560, .116260685305, "2026-09-21"],
            "premier_league": [0, 1, 1, .542165284575, .243680563504, .214154151921, "2026-10-25"],
            "serie_a": [3, 1, 1, .665774342137, .198445656108, .135780001755, "2026-10-25"],
        },
        "retreat_0.50": {
            "ligue_1": [0, 1, 0, .455273201154, .260690682305, .284036116541, "2026-10-18"],
            "premier_league": [1, 0, 0, .721346513492, .177664974619, .100988511889, "2026-09-20"],
            "serie_a": [2, 0, 1, .591069378608, .243056434567, .165874186825, "2026-10-29"],
        },
    },
    "香港马会": {
        "deepen_0.50": {
            "bundesliga": [2, 0, 1, .503971226971, .215348540162, .280680232867, "2026-10-25"],
            "la_liga": [2, 1, 0, .555473819007, .244513033650, .200013147343, "2026-10-26"],
            "ligue_1": [3, 1, 0, .509466567157, .242683681853, .247849750990, "2026-10-25"],
            "premier_league": [0, 1, 1, .495212074587, .249691988754, .255095936659, "2026-09-19"],
            "serie_a": [2, 0, 0, .616617230288, .202240965382, .181141804329, "2026-10-25"],
        },
        "retreat_0.50": {
            "bundesliga": [1, 0, 0, .644703061264, .182111998749, .173184939987, "2026-10-26"],
            "la_liga": [1, 0, 1, .621893433091, .185194830792, .192911736117, "2026-09-20"],
        },
    },
}
POLICY = {
    "schema": SCHEMA, "enabled": True, "effective_at": "2026-11-07T20:00:55+08:00",
    "authorization": "user_direct_experience_20261107",
    "shrinkage_matches": 40, "maximum_migration": .005,
    "history_scope": "same_league_same_company_descriptive_experience",
    "statistical_validation": False, "production_qualified": False, "seeds": SEEDS,
}


def policy():
    return deepcopy(POLICY)


def candidates(snapshot):
    """Join provider identity before reading labels; never use consensus odds."""
    from domain.paired_odds import exact_price
    from domain.market_quality import assess_full_real_market, asian_source_conflicts
    if not assess_full_real_market(snapshot)["passed"]:
        return []
    markets = {}
    labels = defaultdict(set)
    for kind in ("欧赔", "亚值"):
        grouped = defaultdict(lambda: defaultdict(set))
        market = snapshot.get(kind) or {}
        for row in market.get("companies") or []:
            name = company(row.get("company"))
            if not name or row.get("blocked") or row.get("verification_required"):
                continue
            if kind == "亚值" and asian_source_conflicts({"companies": [row]}):
                continue
            for phase in ("initial", "final"):
                block = row.get(phase) or {}
                if block.get("blocked") or block.get("verification_required"):
                    continue
                if kind == "欧赔":
                    values = tuple(exact_price(block.get(k)) for k in ("home", "draw", "away"))
                    parsed = values if all(values) else None
                else:
                    parsed = _asian(row, phase, market)
                if parsed:
                    grouped[name][phase].add(parsed)
                    if block.get("display_company"):
                        labels[name].add(company(block["display_company"]))
        markets[kind] = grouped
    output = []
    for name, euro in sorted(markets["欧赔"].items()):
        asian = markets["亚值"].get(name, {})
        if any(len(block.get(phase, set())) != 1 for block in (euro, asian)
               for phase in ("initial", "final")):
            continue
        initial, final = (next(iter(asian[p])) for p in ("initial", "final"))
        a, b = initial[0], final[0]
        if abs(abs(b - a) - .5) > 1e-8:
            continue
        special = a == 0 or b == 0 or a * b < 0
        signal = ("separate_zero_or_side_switch" if special else
                  "deepen_0.50" if abs(b) > abs(a) else "retreat_0.50")
        upper = "home" if b < 0 else "away" if b > 0 else None
        implied = {}
        prices = {}
        for phase in ("initial", "final"):
            values = [float(v) for v in next(iter(euro[phase]))]
            inverse = [1 / v for v in values]
            implied[phase] = dict(zip(KEYS, (v / sum(inverse) for v in inverse)))
            prices[phase] = dict(zip(("home", "draw", "away"), values))
        reference = (next(iter(labels[name])) if len(labels[name]) == 1 else
                     name if not name.startswith("okooo:") and not labels[name] else None)
        # A price favorite receiving the handicap is a direction conflict.
        if upper and prices["final"][upper] > min(prices["final"]["home"], prices["final"]["away"]):
            continue
        output.append({
            "company": name, "reference_company": reference, "signal": signal,
            "upper_side": upper, "upper_initial_handicap": a, "upper_handicap": b,
            "implied_initial": implied["initial"], "implied_final": implied["final"],
            "initial": prices["initial"], "final": prices["final"],
            "reference_only": special, "captured_at": snapshot.get("captured_at"),
            "strategy": ("平手或换边单列，不套用升退两档经验" if special else
                         "区分赢球与穿盘，防范升盘热门高估" if signal == "deepen_0.50" else
                         "退盘仍可能让球方赢球，按欧赔分别保护平局和对手胜"),
        })
    return output


def apply(probabilities, snapshot, league, date, as_of, *, experience_policy=None):
    rules = deepcopy(experience_policy if experience_policy is not None else POLICY)
    baseline = {k: float(probabilities[k]) for k in KEYS}
    if (any(not math.isfinite(v) or v < 0 for v in baseline.values())
            or abs(sum(baseline.values()) - 1) > 1e-9):
        raise ValueError("two_step_probabilities_invalid")
    result = {k: rules[k] for k in (
        "schema", "enabled", "effective_at", "maximum_migration", "history_scope",
        "statistical_validation", "production_qualified")}
    result.update(applied=False, before=baseline, after=baseline, comparisons=[],
                  delta_pp=dict.fromkeys(KEYS, 0.), reason="no_two_step_candidate")
    if rules["schema"] != SCHEMA:
        raise ValueError("two_step_policy_schema_conflict")
    try:
        if not rules["enabled"] or parse_time(as_of) < parse_time(rules["effective_at"]):
            result["reason"] = "experience_not_yet_effective"
            return baseline, result
        if snapshot.get("match_date") != date or parse_time(snapshot["captured_at"]) > parse_time(as_of):
            raise ValueError("target_time_conflict")
    except (ValueError, KeyError, TypeError):
        result["reason"] = "target_time_conflict"
        return baseline, result
    requests = []
    for item in candidates(snapshot):
        seed = ((rules["seeds"].get(item["reference_company"]) or {}).get(item["signal"]) or {}).get(league)
        item.update(weight_eligible=False, requested_deltas=dict.fromkeys(KEYS, 0.))
        if seed and seed[6] < date and not item["reference_only"]:
            n = sum(seed[:3])
            shrink = n / (n + rules["shrinkage_matches"])
            residuals = [(seed[i] / n - seed[i+3]) * shrink for i in range(3)]
            order = (0, 1, 2) if item["upper_side"] == "home" else (2, 1, 0)
            shifts = [residuals[i] for i in order]
            shifts = [v - sum(shifts) / 3 for v in shifts]
            migration = sum(abs(v) for v in shifts) / 2
            scale = min(1., rules["maximum_migration"] / migration) if migration else 1.
            scale = min([scale] + [item["implied_final"][k] * .5 / -v
                                  for k, v in zip(KEYS, shifts) if v < 0])
            delta = dict(zip(KEYS, (v * scale for v in shifts)))
            item.update(
                weight_eligible=True, reference_only=False, history_matches=n,
                sample_mode="user_authorized_descriptive_experience", shrinkage=shrink,
                win_rate=seed[0] / n, draw_rate=seed[1] / n, away_rate=seed[2] / n,
                requested_deltas=delta,
                experience_market_probabilities={k: item["implied_final"][k]+delta[k] for k in KEYS},
            )
            requests.append(delta)
        else:
            item["qualification_reason"] = "special_or_company_league_experience_missing_or_not_prior"
        result["comparisons"].append(item)
    if requests:
        shifts = {k: math.fsum(d[k] for d in requests) / len(requests) for k in KEYS}
        scale = min([1.] + [baseline[k] * .5 / -v for k, v in shifts.items() if v < 0])
        after = {k: baseline[k] + shifts[k] * scale for k in KEYS}
        result.update(after=after, delta_pp={k: (after[k]-baseline[k])*100 for k in KEYS},
                      applied=any(abs(v) > 1e-12 for v in shifts.values()),
                      reason="user_authorized_experience",
                      strategy="经验残差已小幅接入；结合平局和对手概率减少单胆暴露，等待真实赛果复核")
        return after, result
    return baseline, result
