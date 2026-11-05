"""Dated low-parameter coverage and real-goal ablations; research outputs only."""
from collections import defaultdict
import csv
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path
import random
import re
import sys

FOLDER = Path(__file__).resolve().parents[1]
WORKSPACE = FOLDER.parent
ROOT = WORKSPACE / "europe_leagues"
OUT = FOLDER / "lean_recent_followup"
sys.path.insert(0, str(ROOT))
from validate_draw_pressure import fit_scaled
from domain.draw_classifier import predict, outcome_probabilities
from domain.draw_research import GOALS, historical_features, history_from_fixtures
from domain.prediction_evidence import probabilities, metrics as probability_metrics
from domain.adjustment_ledger import AdjustmentLedger
from domain.draw_market_model import pattern

LEAN = ("market_draw_logit", "market_gap", "total_line", "handicap_depth")
MOVEMENT = (*LEAN, "paired_draw_change", "paired_balance_change",
            "favorite_water_change", "handicap_retreat", "total_line_drop", "under_support_change")
# Fixed before this run; no arm is chosen for deployment by its final score.
ARMS = {
    "lean": LEAN, "movement": MOVEMENT,
    "goal_level": (*LEAN, "goal_total", "goal_gap"),
    "attack": (*LEAN, "gf_total", "gf_gap"),
    "defense": (*LEAN, "ga_total", "ga_gap"),
    "pace_balance": (*LEAN, "goal_pace_change", "goal_balance_change"),
    "draw_rest": (*LEAN, "recent_draw_rate", "rest_gap"),
    "recent_compact": (*LEAN, *GOALS),
    "recent_full": (*MOVEMENT, *GOALS),
}
pick = lambda p: max(range(3), key=p.__getitem__)
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def write(name, value):
    (OUT / (name + ".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2))


def histories():
    groups, hashes = defaultdict(list), {}
    for path in sorted((ROOT / "bundesliga").glob("teams_*.md")):
        hashes[str(path)] = sha(path)
        for number, line in enumerate(path.read_text().splitlines(), 1):
            cols = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cols) < 6 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cols[0]):
                continue
            score = re.fullmatch(r"(\d+)-(\d+)", cols[3])
            if not score or re.search(r"进行中|友谊|欧冠|欧联|欧协|杯", cols[5]):
                continue
            date.fromisoformat(cols[0])
            row = dict(date=cols[0], home=cols[2], away=cols[4],
                       hg=int(score[1]), ag=int(score[2]), source=str(path), source_line=number)
            groups[(row["date"], row["home"], row["away"])].append(row)
    conflicts = [v for v in groups.values() if len({(r["hg"], r["ag"]) for r in v}) > 1]
    fixtures = [v[0] for v in groups.values() if len({(r["hg"], r["ag"]) for r in v}) == 1]
    return fixtures, hashes, conflicts


def goal_features(history, row):
    f, audit, _ = historical_features(history, {}, row["home"], row["away"], row["date"])
    h, a = audit["goal"]["home"], audit["goal"]["away"]
    for prefix, idx in (("gf", 0), ("ga", 1)):
        valid = h is not None and a is not None and min(h["n"], a["n"]) >= 3
        f[prefix + "_total"] = h["mean"][idx] + a["mean"][idx] if valid else None
        f[prefix + "_gap"] = abs(h["mean"][idx] - a["mean"][idx]) if valid else None
    used = {t: sorted((r for r in history.get(t, []) if r["date"] < row["date"]),
                      key=lambda r: r["date"])[-10:] for t in (row["home"], row["away"])}
    assert all(r["date"] < row["date"] for rs in used.values() for r in rs)
    return f, {"summary": audit["goal"], "used_matches": used}


def formal(league):
    path = OUT / "current_full_chain" / f"latest_{league}.json.gz"
    with gzip.open(path, "rt") as stream:
        payload = json.load(stream)
    assert not payload["failures"] and all(payload["checks"].values())
    rows, blocked = {}, []
    for match in payload["matches"]:
        r, arm = match["record"], match["arms"]["after"]
        if not arm["formal"]["market_quality_gate"]["passed"]:
            blocked.append(r["external_match_id"])
            continue
        p = probabilities(arm["formal"]["final_probabilities"])
        assert p is not None
        assert arm["formal"]["prediction"] == ("主胜", "平局", "客胜")[pick(p)], (
            r["match_id"], "displayed_direction_differs_from_probability_top")
        rows[str(r["external_match_id"])] = (p, r)
    return rows, blocked, payload["checks"]


def interval(rows, arm, base="formal"):
    days = defaultdict(list)
    for r in rows:
        days[r["date"]].append(int(pick(r[arm]) == r["y"]) - int(pick(r[base]) == r["y"]))
    blocks, gains, rng = list(days.values()), [], random.Random(20261028)
    if not blocks:
        return None
    for _ in range(2000):
        sample = [rng.choice(blocks) for _ in blocks]
        gains.append(sum(map(sum, sample)) / sum(map(len, sample)))
    gains.sort()
    return [gains[49], gains[1949]]


def auc(rows, arm):
    pos = [r[arm][1] for r in rows if r["y"] == 1]
    neg = [r[arm][1] for r in rows if r["y"] != 1]
    return sum((a > b) + .5 * (a == b) for a in pos for b in neg) / (len(pos) * len(neg)) if pos and neg else None


def measure(rows, arm):
    s = probability_metrics([(r[arm], r["y"]) for r in rows])
    changes = [r for r in rows if pick(r[arm]) != pick(r["formal"])]
    dp = sum(pick(r[arm]) == 1 for r in rows)
    dh = sum(pick(r[arm]) == r["y"] == 1 for r in rows)
    rescued = sum(pick(r["formal"]) != r["y"] and pick(r[arm]) == r["y"] for r in rows)
    damaged = sum(pick(r["formal"]) == r["y"] and pick(r[arm]) != r["y"] for r in rows)
    s.update(n=len(rows), draw_picks=dp, draw_hits=dh, actual_draws=sum(r["y"] == 1 for r in rows),
             draw_precision=dh / dp if dp else None, auc_draw=auc(rows, arm),
             rescued=rescued, damaged=damaged, net_hits=rescued-damaged,
             changed=len(changes), gain_interval_by_day=interval(rows, arm))
    return s


def trigger(r, base, q, gap):
    return pick(r[base]) != 1 and r["market"][1] >= q and abs(r["market"][0]-r["market"][2]) <= gap


def policy(history, base):
    if len(history) < 20 or sum(r["y"] == 1 for r in history) < 4:
        return None
    options = []
    for q in (.25, .28, .30, .32):
        for gap in (.15, .30, 1.):
            selected = [r for r in history if trigger(r, base, q, gap)]
            hits = sum(r["y"] == 1 for r in selected)
            damaged = sum(pick(r[base]) == r["y"] for r in selected)
            if len(selected) >= 5 and hits / len(selected) >= .4 and hits-damaged >= 2:
                options.append(dict(q=q, gap=gap, n=len(selected), hits=hits, damaged=damaged,
                                    net=hits-damaged, precision=hits/len(selected)))
    return max(options, key=lambda x: (x["net"], x["precision"], x["q"], -x["gap"])) if options else None


def west(rows):
    folds = []
    # Select policies on earlier certified OOF rows, using the freshly reconstructed formal base.
    for day in sorted({r["date"] for r in rows}):
        prior = [r for r in rows if r["date"] < day]
        policies = {b: policy(prior, b) for b in ("formal", "market")}
        for b, p in policies.items():
            folds.append(dict(date=day, base=b, policy=p, history_n=len(prior),
                              history_max_date=max((r["date"] for r in prior), default=None)))
        for r in (r for r in rows if r["date"] == day):
            r["policies"], r["covers"] = policies, {}
            for b in policies:
                p = policies[b]
                yes = p is not None and trigger(r, b, p["q"], p["gap"])
                r["covers"][b] = yes
                # Labels are deliberately separate from probabilities.
                r[b+"_label"] = 1 if yes else pick(r[b])
            ledger = AdjustmentLedger(dict(zip(("home_win", "draw", "away_win"), r["formal"])))
            if r["covers"]["formal"]:
                decision, audit = ledger.arbitrate_decision(stage="lean_market_draw_cover",
                    candidate_top="draw", source_group="draw_market_model", independent=False)
                r["formal_budget_label"] = ("home_win", "draw", "away_win").index(decision)
                r["budget_audit"] = audit
            else:
                r["formal_budget_label"] = pick(r["formal"])
                r["budget_audit"] = None
    result = {}
    for b in ("formal", "market"):
        copied = [{**r, "formal": r[b], "label_proxy": [float(j == r[b+"_label"]) for j in range(3)]}
                  for r in rows]
        s = measure(copied, "label_proxy")
        for k in ("brier", "nll", "auc_draw"):
            s.pop(k, None)  # A label override is not a calibrated probability distribution.
        s.update(base_hits=sum(pick(r[b]) == r["y"] for r in rows),
                 double_cover_hits=sum(pick(r[b]) == r["y"] or r[b+"_label"] == r["y"] for r in rows),
                 extra_double_selections=sum(r["covers"][b] for r in rows),
                 non_draw_false_alarms=sum(r["covers"][b] and r["y"] != 1 for r in rows),
                 rank_inconsistent_overrides=sum(r["covers"][b] and pick(r[b]) != 1 for r in rows))
        result[b] = s
    copied = [{**r, "label_proxy": [float(j == r["formal_budget_label"]) for j in range(3)]}
              for r in rows]
    s = measure(copied, "label_proxy")
    for k in ("brier", "nll", "auc_draw"):
        s.pop(k, None)
    s.update(base_hits=sum(pick(r["formal"]) == r["y"] for r in rows),
             blocked_by_budget=sum(r["budget_audit"] is not None and
                                   not r["budget_audit"]["accepted"] for r in rows))
    result["formal_budget_qualified"] = s
    return result, folds


def main():
    OUT.mkdir(exist_ok=True)
    source = FOLDER / "paired_evidence.json"
    oof_source = FOLDER / "base_feature_validation/predictions.json"
    hashes = {str(source): sha(source), str(oof_source): sha(oof_source)}
    cards = json.loads(source.read_text())
    old_oof = json.loads(oof_source.read_text())
    ids = {r["external_id"] for r in old_oof}
    baselines, replay_checks = {}, {}
    for league in ("la_liga", "bundesliga"):
        fs, blocked, checks = formal(league)
        baselines[league] = fs
        replay_checks[league] = dict(checks=checks, passed_n=len(fs), blocked=blocked)
    full_stats = {}
    for league, fs in baselines.items():
        data = []
        for mid, (p, rec) in fs.items():
            hg, ag = map(int, rec["actual"].split("-"))
            data.append(dict(external_id=mid, date=rec["date"], formal=p,
                             y=0 if hg > ag else 1 if hg == ag else 2))
        full_stats[league] = measure(data, "formal")
    write("full_chain_baseline_metrics", full_stats)
    west_rows = []
    for r in old_oof:
        if r["league"] == "la_liga":
            p, rec = baselines["la_liga"][str(r["external_id"])]
            assert rec["date"] == r["date"] and rec["home"] == r["home"] and rec["away"] == r["away"]
            west_rows.append({**r, "formal": p})
    ws, wf = west(west_rows)
    write("west_metrics", ws)
    write("west_folds", wf)
    write("west_predictions", west_rows)
    west_lock_day = "2026-10-24"
    west_locked = {}
    for b in ("formal", "market"):
        locked_policy = policy([r for r in west_rows if r["date"] < west_lock_day], b)
        locked_rows = []
        for r in west_rows:
            if r["date"] < west_lock_day:
                continue
            yes = locked_policy is not None and trigger(r, b, locked_policy["q"], locked_policy["gap"])
            label = 1 if yes else pick(r[b])
            locked_rows.append({**r, "formal": r[b],
                               "locked_label": [float(j == label) for j in range(3)]})
        stats = measure(locked_rows, "locked_label")
        for k in ("brier", "nll", "auc_draw"):
            stats.pop(k, None)
        west_locked[b] = dict(policy=locked_policy, metrics=stats, predictions=locked_rows)
    write("west_locked_tail", dict(cutoff=west_lock_day, by_base=west_locked))

    fixtures, fh, conflicts = histories()
    hashes.update(fh)
    history = history_from_fixtures(fixtures)
    cohort = [dict(r, features=dict(r["features"])) for r in cards if r["league"] == "bundesliga"]
    for r in cohort:
        f, audit = goal_features(history, r)
        r["features"].update(f)
        r["recent_audit"] = audit
        if str(r["external_id"]) in baselines["bundesliga"]:
            r["formal"] = baselines["bundesliga"][str(r["external_id"])][0]
    write("goal_completeness", dict(cohort_n=len(cohort),
        missing={k: sum(r["features"][k] is None for r in cohort)
                 for k in (*GOALS, "gf_total", "gf_gap", "ga_total", "ga_gap")}))
    evaluated, folds = [], []
    for day in sorted({r["date"] for r in cohort}):
        artifacts = {a: fit_scaled(cohort, "bundesliga", day, keys) for a, keys in ARMS.items()}
        if any(a is None for a in artifacts.values()):
            continue
        folds.append(dict(date=day, artifacts=artifacts))
        prior = [r for r in cohort if r["date"] < day]
        for r in (r for r in cohort if r["date"] == day and r["external_id"] in ids):
            for arm, fitted in artifacts.items():
                assert fitted["training_max_date"] < day
                q = predict(r["features"], fitted, league="bundesliga", cutoff=day)
                r[arm] = outcome_probabilities(q, r["market"])
                r[arm+"_formal_split"] = outcome_probabilities(q, r["formal"])
                cover = pick(r["formal"]) != 1 and q >= .45 and pick(r[arm]) == 1
                label = 1 if cover else pick(r["formal"])
                r[arm+"_cover45"] = [float(j == label) for j in range(3)]
                ledger = AdjustmentLedger(dict(zip(("home_win", "draw", "away_win"), r["formal"])))
                bucket = [x for x in prior if pattern(x["features"]) == pattern(r["features"])]
                misses = sum(pick(x["market"]) != x["y"] for x in bucket)
                if len(bucket) >= 3 and misses / len(bucket) >= .45:
                    after, entry = ledger.apply(stage="recent_goal_ablation",
                        candidate=dict(zip(("home_win", "draw", "away_win"), r[arm+"_formal_split"])),
                        source_group="draw_market_model", independent=False,
                        allow_flip=pick(r[arm+"_formal_split"]) == 1, allowed_flip_target="draw")
                else:
                    after, entry = ledger.current, dict(accepted=False, reason="pattern_evidence_insufficient")
                r[arm+"_ledger"] = list(after.values())
                r[arm+"_ledger_audit"] = entry
                assert abs(sum(r[arm])-1) < 1e-10
            evaluated.append(r)
    assert len(evaluated) == len([r for r in old_oof if r["league"] == "bundesliga"])
    summaries = {}
    for arm in ("formal", "market", *ARMS, *(a+"_formal_split" for a in ARMS),
                *(a+"_ledger" for a in ARMS), *(a+"_cover45" for a in ARMS)):
        s = measure(evaluated, arm)
        if arm.endswith("cover45"):
            for k in ("brier", "nll", "auc_draw"):
                s.pop(k, None)
        summaries[arm] = s
    # Locked end-block sensitivity: fit once on dates before Oct 24 and stop updating.
    lock_day = "2026-10-24"
    lock = {a: fit_scaled(cohort, "bundesliga", lock_day, keys) for a, keys in ARMS.items()}
    tail = []
    for r in evaluated:
        if r["date"] < lock_day:
            continue
        t = dict(r)
        for arm, fitted in lock.items():
            # Prediction validates the artifact's original fitting cutoff, not future labels.
            q = predict(r["features"], fitted, league="bundesliga", cutoff=lock_day)
            t[arm] = outcome_probabilities(q, r["market"])
        tail.append(t)
    write("bundesliga_metrics", summaries)
    write("bundesliga_predictions", evaluated)
    write("bundesliga_folds", folds)
    write("bundesliga_locked_tail", dict(cutoff=lock_day, artifacts=lock, predictions=tail,
        metrics={a: measure(tail, a) for a in ("formal", "market", *ARMS)}))
    # Season transition sensitivity: previous-season form is not automatically current form.
    season_history = history_from_fixtures([r for r in fixtures if r["date"] >= "2026-07-01"])
    season_cohort = [{**r, "features": dict(r["features"])} for r in cohort]
    for r in season_cohort:
        for arm in ARMS:
            for suffix in ("", "_formal_split", "_cover45", "_ledger", "_ledger_audit"):
                r.pop(arm + suffix, None)
        f, audit = goal_features(season_history, r)
        r["features"].update(f)
        r["recent_audit"] = audit
    season_arms = ("goal_level", "pace_balance", "recent_compact", "recent_full")
    season_preds, season_folds = [], []
    for fold in folds:
        day = fold["date"]
        fits = {a: fit_scaled(season_cohort, "bundesliga", day, ARMS[a]) for a in season_arms}
        season_folds.append(dict(date=day, artifacts=fits))
        for row in (r for r in season_cohort if r["date"] == day and r["external_id"] in ids):
            r = dict(row)
            for arm, fitted in fits.items():
                assert fitted["training_max_date"] < day
                q = predict(r["features"], fitted, league="bundesliga", cutoff=day)
                r[arm] = outcome_probabilities(q, r["market"])
            season_preds.append(r)
    assert len(season_preds) == len(evaluated)
    write("current_season_sensitivity", dict(history_start="2026-07-01",
        metrics={a: measure(season_preds, a) for a in ("formal", "market", *season_arms)},
        folds=season_folds, predictions=season_preds,
        missing={k: sum(r["features"][k] is None for r in season_cohort) for k in GOALS}))

    budget_diagnostics = []
    for variant, r in [(variant, r) for variant, rows in (
            ("cross_season", evaluated), ("current_season_only", season_preds)) for r in rows]:
        if r["y"] != 1 or pick(r["recent_full"]) != 1:
            continue
        ledger = AdjustmentLedger(dict(zip(("home_win", "draw", "away_win"), r["formal"])))
        _, decision_audit = ledger.arbitrate_decision(stage="optimistic_budget_probe",
            candidate_top="draw", source_group="research_probe", independent=False)
        ledger = AdjustmentLedger(dict(zip(("home_win", "draw", "away_win"), r["formal"])))
        after, projection_audit = ledger.apply(stage="optimistic_projection_probe",
            candidate=dict(zip(("home_win", "draw", "away_win"),
                               outcome_probabilities(r["recent_full"][1], r["formal"]))),
            source_group="research_probe", independent=False, allow_flip=True, allowed_flip_target="draw")
        budget_diagnostics.append(dict(variant=variant, external_id=r["external_id"], home=r["home"], away=r["away"],
            score=r["score"], actual_gate=r.get("recent_full_ledger_audit"),
            optimistic_minimum_decision_cost=decision_audit, optimistic_projection=projection_audit))
    write("budget_diagnostics", budget_diagnostics)

    # Same/future score perturbation must not change any feature or any earlier fitted artifact.
    feature_checks, fit_checks = 0, 0
    for r in cohort:
        polluted = [{**m, "hg": m["hg"]+13, "ag": m["ag"]+7} if m["date"] >= r["date"] else m
                    for m in fixtures]
        before = goal_features(history, r)[0]
        after = goal_features(history_from_fixtures(polluted), r)[0]
        assert before == after
        feature_checks += 1
        assert goal_features(season_history, r)[0] == goal_features(
            history_from_fixtures([m for m in polluted if m["date"] >= "2026-07-01"]), r)[0]
        feature_checks += 1
    for fold in folds:
        day = fold["date"]
        polluted = [{**r, "y": (r["y"]+1) % 3} if r["date"] >= day else r for r in cohort]
        for arm, keys in ARMS.items():
            assert fit_scaled(polluted, "bundesliga", day, keys) == fold["artifacts"][arm]
            fit_checks += 1
    for fold in season_folds:
        day = fold["date"]
        polluted = [{**r, "y": (r["y"]+1) % 3} if r["date"] >= day else r for r in season_cohort]
        for arm in season_arms:
            assert fit_scaled(polluted, "bundesliga", day, ARMS[arm]) == fold["artifacts"][arm]
            fit_checks += 1
    for fold in wf:
        day, b = fold["date"], fold["base"]
        polluted = [{**r, "y": (r["y"]+1) % 3} if r["date"] >= day else r for r in west_rows]
        assert policy([r for r in polluted if r["date"] < day], b) == fold["policy"]
    assert all(sha(p) == h for p, h in hashes.items())
    write("checks", dict(source_hashes_unchanged=True, source_hashes=hashes,
        replay_checks=replay_checks, history_n=len(fixtures), history_conflicts=conflicts,
        future_goal_perturbation_checks=feature_checks, future_fit_perturbation_checks=fit_checks,
        same_day_policy_excluded=True, postmatch_refetch_used_for_training=False,
        production_changed=False, evaluation="reused_retrospective_OOF_not_independent_prospective"))
    with (OUT / "coverage_cases.csv").open("w") as stream:
        fields = ("league", "matchid", "date", "home", "away", "score", "base", "before",
                  "after", "rescued", "damaged", "market_draw", "market_gap")
        w = csv.DictWriter(stream, fieldnames=fields)
        w.writeheader()
        for r in west_rows:
            for b in ("formal", "market"):
                if r["covers"][b]:
                    w.writerow(dict(zip(fields, (r["league"], r["external_id"], r["date"],
                        r["home"], r["away"], r["score"], b, pick(r[b]), 1, r["y"] == 1,
                        pick(r[b]) == r["y"], r["market"][1], abs(r["market"][0]-r["market"][2])))))
    compact = lambda s: {k: s[k] for k in ("n", "top1_hits", "draw_hits", "rescued", "damaged")}
    print("WEST", json.dumps({a: compact(s) for a, s in ws.items()}, ensure_ascii=False), flush=True)
    print("BUNDESLIGA", json.dumps({a: compact(summaries[a]) for a in ("formal", "market", *ARMS)},
                                 ensure_ascii=False), flush=True)
    print("CHECKS", feature_checks, "future-goal checks,", fit_checks, "future-fit checks", flush=True)


if __name__ == "__main__":
    main()
