"""Read frozen v6 evidence; counterfactuals are research, never deployment evidence."""
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path
from statistics import mean, median
import sys

OUT = Path(__file__).resolve().parent
BASE = OUT.parent / "europe_leagues"
SOURCE = OUT.parent / "early_season_training_2026-10-28/full_cli"
PREVIOUS = OUT.parent / "early_season_pace_2026-10-28/full_cli"
sys.path.insert(0, str(BASE))
from domain.draw_classifier import predict
from domain.draw_joint_model import (
    early_training_candidate, history_ready, prior_validation, projected,
    ranked_candidate, qualification, RANK_PROFILES,
)
from domain.draw_validation_state import restore
from domain.prediction_evidence import metrics
from domain.prospective_validation import fingerprint

NAMES = ("home_win", "draw", "away_win")
CN = dict(zip(RANK_PROFILES, ("英超", "西甲", "意甲", "德甲", "法甲")))


def vec(p):
    return [p[k] for k in NAMES] if isinstance(p, dict) else list(p)


def top(p):
    return max(range(3), key=p.__getitem__)


def score(rows, key):
    hits = sum(top(r[key]) == r["y"] for r in rows)
    draws = sum(r["y"] == 1 for r in rows)
    picks = sum(top(r[key]) == 1 for r in rows)
    dh = sum(top(r[key]) == 1 and r["y"] == 1 for r in rows)
    return {**metrics([(r[key], r["y"]) for r in rows]), "n": len(rows),
            "hits": hits, "actual_draws": draws, "draw_picks": picks, "draw_hits": dh,
            "false_draws": picks-dh, "draw_recall": dh/draws if draws else None,
            "draw_precision": dh/picks if picks else None}


def changes(rows, key):
    rescued = [r["id"] for r in rows if top(r["final"]) != r["y"] and top(r[key]) == r["y"]]
    damaged = [r["id"] for r in rows if top(r["final"]) == r["y"] and top(r[key]) != r["y"]]
    return {"rescued": len(rescued), "damaged": len(damaged),
            "net": len(rescued)-len(damaged), "rescued_ids": rescued, "damaged_ids": damaged}


def auc(rows, key):
    draws = [r[key][1] for r in rows if r["y"] == 1]
    other = [r[key][1] for r in rows if r["y"] != 1]
    return sum((a>b)+.5*(a==b) for a in draws for b in other)/(len(draws)*len(other)) \
        if draws and other else None


data = json.loads((BASE/"config/draw_market_training_2026-27.json").read_text())
training = data["rows"]
policy = json.loads((BASE/"config/draw_market_model.json").read_text())
assert fingerprint(training) == data["rows_sha256"] == policy["training_sha256"]
rows, blocked, sources, verification = [], [], {}, Counter()
for league in RANK_PROFILES:
    source = SOURCE/f"latest_{league}.json.gz"
    sources[str(source)] = hashlib.sha256(source.read_bytes()).hexdigest()
    frozen = json.load(gzip.open(source, "rt"))
    assert not frozen["failures"]
    for m in frozen["matches"]:
        record = m["record"]
        if not record["after_gate"]["passed"]:
            blocked.append({"id": record["match_id"], "gate": record["after_gate"]})
            continue
        ctx = m["arms"]["after"]["context_audit"]
        core = m["arms"]["after"]["core"]
        diag = ctx["draw_market_model"]
        hg, ag = map(int, record["actual"].split("-"))
        r = {"id": record["match_id"], "external_id": record["external_match_id"],
             "league": league, "date": record["date"], "home": record["home"],
             "away": record["away"], "actual": record["actual"],
             "y": 0 if hg>ag else 1 if hg==ag else 2,
             "baseline": diag["baseline"], "market": diag["market"],
             "final": vec(core["final_probabilities"]),
             "model_only": vec(core["fusion_result"]["model_only"]),
             "validation_state": diag["validation_state"], "diag": diag,
             "models": {k: vec(v) for k,v in core["fusion_result"]["all_models"].items()},
             "stages": {k: vec(v) for k,v in ctx["execution_provenance"]["stages"].items()
                        if isinstance(v, dict) and all(n in v for n in NAMES)}}
        ledger, state = restore(r, evidence_mode="research")
        verification["states_restored"] += 1
        assert state["sha256"] == ctx["execution_provenance"]["stages"]["_draw_validation_state"]["sha256"]
        verification["execution_state_hashes"] += 1
        r["phase"] = ("early" if diag.get("training_stage") == "early_market_intercept"
                      else "mature" if diag.get("available") else "unavailable")
        r["raw"] = vec(diag["joint_probabilities"]) if diag.get("available") else r["final"]
        r["history_ready"] = history_ready(league, diag.get("history_audit"))
        r["eligible"] = bool(diag.get("adjustment_eligible"))
        r["projected"] = r["final"]
        r["no_pattern"] = r["final"]
        if diag.get("available"):
            r.update(features=diag["features"], history_audit=diag["history_audit"])
            prefix = [t for t in training if t["league"] == league and t["date"] < r["date"]]
            assert fingerprint(prefix) == diag["training_sha256"]
            assert diag["artifact"]["training_max_date"] < r["date"]
            if r["phase"] == "early":
                p, audit = early_training_candidate(
                    training, league=league, cutoff=r["date"],
                    values=r["features"], baseline=r["baseline"])
                assert audit["artifact"] == diag["artifact"]
                assert not diag["applied"] and not diag["allow_flip"] and not diag["adjustment_eligible"]
                assert not diag["joint_qualification"]["deployment_authorized"]
                verification["early_refits"] += 1
            else:
                q = predict(r["features"], diag["artifact"], league=league, cutoff=r["date"])
                from domain.draw_classifier import outcome_probabilities
                p = outcome_probabilities(q, r["baseline"])
                verification["mature_prediction_recomputed"] += 1
                if r["history_ready"]:
                    d = {"adjustment_eligible": r["eligible"],
                         "allow_flip": r["eligible"] and top(r["raw"]) == 1}
                    r["projected"] = projected(r["baseline"], r["raw"], d,
                                              validation_row=r, evidence_mode="research")
                    r["no_pattern"] = projected(r["baseline"], r["raw"],
                        {"adjustment_eligible": True, "allow_flip": top(r["raw"]) == 1},
                        validation_row=r, evidence_mode="research")
            assert max(abs(a-b) for a,b in zip(p,r["raw"])) < 1e-12
            s = max(r["baseline"][0],r["baseline"][2])/(r["baseline"][0]+r["baseline"][2])
            r["draw_top1_threshold"] = s/(1+s)
            r["shortfall"] = r["draw_top1_threshold"]-r["raw"][1]
            assert (top(r["raw"]) == 1) == (r["shortfall"] < 0)
            verification["probability_rank_checks"] += 1
        assert not diag.get("joint_applied")
        if r["y"] != 1:
            r["category"] = "non_draw"
        elif top(r["final"]) == 1:
            r["category"] = "final_hit"
        elif r["phase"] == "unavailable":
            r["category"] = "training_unavailable"
        elif r["phase"] == "early":
            r["category"] = "early_candidate_not_draw"
        elif not r["history_ready"]:
            r["category"] = "history_or_pace_unavailable"
        elif top(r["raw"]) != 1:
            r["category"] = "mature_candidate_not_draw"
        elif not r["eligible"]:
            r["category"] = "pattern_ineligible"
        elif top(r["projected"]) != 1:
            r["category"] = "ledger_or_lock_blocked"
        else:
            r["category"] = "joint_gate_only"
        rows.append(r)
    print("EXTRACT", league, Counter(r["phase"] for r in rows if r["league"] == league), flush=True)

assert len(rows) == 390 and len(blocked) == 3 and len({r["id"] for r in rows}) == 390
assert sum(r["y"] == 1 for r in rows) == 94
early = [r for r in rows if r["phase"] == "early"]
mature = [r for r in rows if r["phase"] == "mature" and r["history_ready"]]
missed = [r for r in rows if r["y"] == 1 and top(r["final"]) != 1]
prior_index = {}
for p in PREVIOUS.glob("latest_*.json.gz"):
    for m in json.load(gzip.open(p,"rt"))["matches"]:
        if m["record"]["after_gate"]["passed"]:
            prior_index[m["record"]["match_id"]] = vec(m["arms"]["after"]["core"]["final_probabilities"])
assert len(prior_index) == 390
verification["final_probabilities_changed_since_pace_adaptation"] = sum(
    r["final"] != prior_index[r["id"]] for r in rows)
assert verification["final_probabilities_changed_since_pace_adaptation"] == 0

# Research probability substitution is a diagnostic upper boundary, not a proposed policy.
for r in rows:
    r["direct_all"] = r["raw"] if r["phase"] == "early" or (
        r["phase"] == "mature" and r["history_ready"]) else r["final"]

live = {}
for league in RANK_PROFILES:
    cohort = [t for t in training if t["league"] == league and t["date"] < "2026-10-28"]
    gate, evaluated = prior_validation(training, league=league, cutoff="2026-10-28")
    live[league] = {"training_n":len(cohort), "draws":sum(t["y"]==1 for t in cohort),
                   "numeric_feature_n":{k:sum(t["features"].get(k) is not None for t in cohort)
                                        for k in RANK_PROFILES[league]},
                   "qualification":gate}
    assert gate["n"] == 0 and not gate["deployment_authorized"]
    print("LIVE_GATE", league, len(cohort), gate["excluded_states"], flush=True)

from storage import PredictionArchiveStore
from domain.prediction_evidence import certified_evaluation_entries
from domain.draw_joint_model import version_for_league
from domain.prospective_validation import execution_status
archive = PredictionArchiveStore(str(BASE)).load()
entries, archive_excluded = certified_evaluation_entries(archive, before_date="2026-10-28")
learning_excluded, learning_ids = Counter(), []
for entry, frozen in entries:
    league = entry.get("league")
    learned = frozen.get("draw_market_model") or {}
    if league not in RANK_PROFILES:
        learning_excluded["other_league"] += 1
        continue
    if learned.get("version") != version_for_league(league):
        learning_excluded["missing_or_old_draw_model_version"] += 1
        continue
    if not learned.get("available") or learned.get("training_stage") == "early_market_intercept":
        learning_excluded["unavailable_or_early_monitor"] += 1
        continue
    if not history_ready(league, learned.get("history_audit")):
        learning_excluded["history_not_ready"] += 1
        continue
    if execution_status(frozen, entry) != "verified_execution":
        learning_excluded["execution_not_verified"] += 1
        continue
    state = learned.get("validation_state") or {}
    bound = frozen["execution_provenance"]["stages"].get("_draw_validation_state",{}).get("sha256")
    if not bound or bound != state.get("sha256"):
        learning_excluded["state_not_bound"] += 1
        continue
    learning_ids.append(entry["match_id"])
assert not learning_ids
pre_pace = {}
for p in (OUT.parent/"draw_state_fusion_repair_2026-10-28/full_cli_final").glob("latest_*.json.gz"):
    for m in json.load(gzip.open(p,"rt"))["matches"]:
        if m["record"]["after_gate"]["passed"]:
            pre_pace[m["record"]["match_id"]] = m["arms"]["after"]["context_audit"]["draw_market_model"]
pace_changes = {}
for league in ("bundesliga","ligue_1"):
    changed = [r for r in rows if r["league"] == league and r["phase"] == "mature"
               and abs(r["raw"][1]-pre_pace[r["id"]]["draw_probability"]) > 1e-12]
    pace_changes[league] = {
        "q_changed":len(changed),
        "new_raw_draw_picks":sum(top(r["raw"])==1 for r in changed),
        "new_raw_draw_hits":sum(top(r["raw"])==1 and r["y"]==1 for r in changed),
        "pace_features_available":sum(
            r["features"].get("goal_pace_adaptive") is not None
            and r["features"].get("xg_pace_adaptive") is not None
            for r in rows if r["league"] == league and r["phase"] == "mature"),
    }

result = {
    "evidence_mode":"dated_reconstruction_not_certified_prematch_performance",
    "source":str(SOURCE), "sources_sha256":sources,
    "baseline":score(rows,"final"), "blocked":blocked,
    "phase_counts":dict(Counter(r["phase"] for r in rows)),
    "actual_draw_attribution":dict(Counter(r["category"] for r in rows if r["y"] == 1)),
    "early":{k:score(early,k) for k in ("final","market","raw")},
    "mature_ready":{k:score(mature,k) for k in ("final","market","raw","projected","no_pattern")},
    "mature_changes":{k:changes(mature,k) for k in ("raw","projected","no_pattern")},
    "all_direct_research":score(rows,"direct_all"),
    "all_direct_changes":changes(rows,"direct_all"),
    "joint_applied":sum(r["diag"].get("joint_applied",False) for r in rows),
    "legacy_applied":sum(r["diag"].get("applied",False) for r in rows),
    "certified_gate_n_counts":dict(Counter(
        r["diag"]["joint_qualification"]["n"] for r in rows if r["phase"] == "mature")),
    "training_state_n":sum("validation_state" in t for t in training),
    "archive_audit":{"certified_prematch_n":len(entries),
                     "eligible_new_draw_learning_n":len(learning_ids),
                     "learning_excluded":dict(learning_excluded),
                     "certification_excluded":archive_excluded,
                     "archive_content_sha256":fingerprint(archive)},
    "pace_changes":pace_changes,
    "mature_auc":{"market":auc(mature,"market"), "raw":auc(mature,"raw")},
    "live_oct28":live, "production_availability":policy["available_from"],
    "by_league":{}, "verification":dict(verification),
    "components": {k: {"n":sum(k in r["models"] for r in rows),
                       "draw_picks":sum(top(r["models"][k]) == 1 for r in rows if k in r["models"]),
                       "draw_hits":sum(top(r["models"][k]) == 1 and r["y"] == 1
                                       for r in rows if k in r["models"])}
                   for k in sorted({k for r in rows for k in r["models"]})},
    "model_draw_rank_on_actual":dict(Counter(
        sorted(range(3),key=lambda i:-r["model_only"][i]).index(1)+1
        for r in rows if r["y"] == 1)),
    "missed_with_no_component_draw":sum(
        not any(top(p)==1 for p in r["models"].values()) for r in missed),
}
for league in RANK_PROFILES:
    all_r = [r for r in rows if r["league"] == league]
    mature_r = [r for r in mature if r["league"] == league]
    early_r = [r for r in early if r["league"] == league]
    result["by_league"][league] = {
        "final":score(all_r,"final"),
        "phase_counts":dict(Counter(r["phase"] for r in all_r)),
        "attribution":dict(Counter(r["category"] for r in all_r if r["y"] == 1)),
        "early":{k:score(early_r,k) for k in ("final","raw")},
        "early_probability_means":{k:mean(r[k][1] for r in early_r)
                                   for k in ("market","raw")} if early_r else {},
        "mature":{k:score(mature_r,k) for k in ("final","raw","projected","no_pattern")},
        "mature_auc":{k:auc(mature_r,k) for k in ("market","raw")},
        "research_gate":qualification([{**r,"reference":r["final"],"joint":r["projected"]}
                                       for r in mature_r]),
        "mature_score_means":{str(y):mean(r["raw"][1] for r in mature_r if (r["y"]==1)==y)
                             for y in (True,False)},
    }
not_top = [r for r in missed if r["phase"] == "mature"
           and r["history_ready"] and top(r["raw"]) != 1]
result["mature_missed_gap"] = {"n":len(not_top), "mean_draw_probability":mean(r["raw"][1] for r in not_top),
    "mean_top1_threshold":mean(r["draw_top1_threshold"] for r in not_top),
    "median_shortfall":median(r["shortfall"] for r in not_top)}
assert sum(result["actual_draw_attribution"].values()) == 94
(OUT/"metrics.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
(OUT/"cases.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2)+"\n")
keys = ["id","league","date","home","away","actual","y","phase","category","history_ready",
        "eligible","draw_top1_threshold","shortfall","baseline","market","raw","projected","no_pattern","final"]
with (OUT/"cases.csv").open("w",newline="") as f:
    writer = csv.DictWriter(f,fieldnames=keys);writer.writeheader()
    writer.writerows({k:json.dumps(r.get(k),ensure_ascii=False) if isinstance(r.get(k),list)
                     else r.get(k) for k in keys} for r in rows)
print(json.dumps({k:result[k] for k in ("baseline","actual_draw_attribution","mature_ready",
                                    "all_direct_research","verification")},ensure_ascii=False,indent=2))
