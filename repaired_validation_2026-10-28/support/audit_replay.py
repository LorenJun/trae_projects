"""Independent research audit; never edits production sources or model weights."""
import argparse
from collections import Counter
from datetime import datetime
import gzip
import hashlib
import json
import math
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[2]
ROOT = WORKSPACE / "europe_leagues"
LEAGUES = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")
LABELS = ("主胜", "平局", "客胜")
KEYS = ("home_win", "draw", "away_win")


def load(path):
    if str(path).endswith(".gz"):
        with gzip.open(path, "rt") as stream:
            return json.load(stream)
    return json.loads(Path(path).read_text())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def probs(value):
    p = [float(value[k]) for k in KEYS]
    assert all(math.isfinite(v) and 0 <= v <= 1 for v in p)
    assert abs(sum(p) - 1) < 0.01
    return [v / sum(p) for v in p]


def outcome(record):
    h, a = map(int, record["actual"].split("-"))
    return 0 if h > a else 1 if h == a else 2


def rows(directory):
    result = []
    for league in LEAGUES:
        payload = load(directory / f"latest_{league}.json.gz")
        assert not payload["failures"] and all(payload["checks"].values())
        result.extend(payload["matches"])
    return result


def measure(items, stage="final"):
    confusion = [[0] * 3 for _ in range(3)]
    nll = brier = 0.0
    for row in items:
        arm = row["arms"]["after"]
        core = arm["core"]
        fusion = core["fusion_result"]
        value = {
            "final": core["final_probabilities"],
            "model": fusion.get("model_only"),
            "fusion": fusion.get("final"),
            "market": (fusion.get("market_fusion") or {}).get("market_probs"),
        }[stage]
        if not value:
            continue
        p = probs(value)
        y = outcome(row["record"])
        chosen = LABELS.index(core["main_prediction"]) if stage == "final" else max(
            range(3), key=lambda j: p[j])
        confusion[y][chosen] += 1
        nll -= math.log(max(p[y], 1e-15))
        brier += sum((p[j] - int(j == y)) ** 2 for j in range(3))
    n = sum(map(sum, confusion))
    draws = sum(confusion[1])
    picks = sum(row[1] for row in confusion)
    hits = confusion[1][1]
    return {
        "n": n, "confusion_actual_rows_H_D_A": confusion,
        "single_direction_hits": sum(confusion[j][j] for j in range(3)),
        "single_direction_accuracy": sum(confusion[j][j] for j in range(3)) / n if n else None,
        "actual_draws": draws, "draw_picks": picks, "draw_hits": hits,
        "draw_recall": hits / draws if draws else None,
        "draw_precision": hits / picks if picks else None,
        "nll": nll / n if n else None, "brier": brier / n if n else None,
        "decision_basis": "accepted_final_decision" if stage == "final" else "stage_argmax",
    }


def dated_audit(value, cutoff):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("last_date", "training_max_date") and item:
                assert str(item)[:10] < cutoff, (key, item, cutoff)
            if key in ("cutoff_exclusive", "history_cutoff_exclusive") and item:
                assert str(item)[:10] == cutoff, (key, item, cutoff)
            dated_audit(item, cutoff)
    elif isinstance(value, list):
        for item in value:
            dated_audit(item, cutoff)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prior", type=Path)
    parser.add_argument("--require-full", action="store_true")
    args = parser.parse_args()
    assert not args.output.exists(), "Evidence output must be a new path"
    inputs = load(args.inputs)
    jobs = {j["record"]["match_id"]: j for j in inputs["jobs"]}
    data = rows(args.replay)
    assert len(data) == len(jobs) == len({r["record"]["match_id"] for r in data})
    manifest = load(args.replay / "presentation_manifest.json")
    assert manifest["actual_cli_execution"] is True
    for key in ("code_hashes", "source_hashes"):
        assert all(sha(ROOT / path) == h for path, h in manifest[key].items())
    assert sha(args.replay / "inputs/audited_inputs.json.gz") == sha(args.inputs)
    for path, expected in manifest.get("refetched_source_hashes", {}).items():
        assert sha(WORKSPACE / path) == expected
    qualified, mismatches = [], []
    for row in data:
        record = row["record"]
        job = jobs[record["match_id"]]
        assert record == job["record"]
        arm = row["arms"]["after"]
        formal, core = arm["formal"], arm["core"]
        assert not formal["persisted"]["enabled"]
        assert formal["market_quality_gate"]["passed"] == record["after_gate"]["passed"]
        context = arm["context_audit"]
        for form in (context.get("ewma_form") or {}).values():
            assert all(m["date"] < record["date"] for m in form.get("recent_matches") or [])
        for key in ("conditional_outcome", "attack_defense_evidence", "historical_ratings"):
            dated_audit(context.get(key), record["date"])
        if not record["after_gate"]["passed"]:
            continue
        assert formal["prediction"] == core["main_prediction"]
        assert formal["final_probabilities"] == core["final_probabilities"]
        p = probs(core["final_probabilities"])
        argmax = LABELS[max(range(3), key=lambda j: p[j])]
        if core["main_prediction"] != argmax:
            mismatches.append({"match_id": record["match_id"], "actual": record["actual"],
                               "decision": core["main_prediction"], "argmax": argmax})
        qualified.append(row)
    provenance = inputs.get("input_provenance", {})
    if args.require_full:
        assert len(qualified) == len(data)
        assert provenance.get("fetch_counts") == {"complete": len(data)}
        assert provenance.get("old_price_fallback_n") == 0
        assert provenance.get("postmatch_lineups_excluded") is True
        assert provenance.get("partial_research") is False
    prior = rows(args.prior) if args.prior else []
    old = {r["record"]["match_id"]: r for r in prior if r["record"]["after_gate"]["passed"]}
    pairs = []
    different = []
    for row in qualified:
        r = row["record"]
        if r["match_id"] not in old:
            continue
        before = old[r["match_id"]]
        assert all(before["record"][k] == r[k] for k in ("league", "date", "home", "away", "actual"))
        if before["record"].get("source_sha256") != r.get("source_sha256"):
            different.append(r["match_id"])
        else:
            pairs.append((before, row))
    payload = {
        "generated_at": datetime.now().isoformat(),
        "evaluation_mode": provenance.get("evaluation_mode", "historical_shadow_replay"),
        "full_cohort_required": args.require_full, "cohort_n": len(data),
        "qualified_n": len(qualified), "blocked_n": len(data) - len(qualified),
        "cohort_actual_draws": sum(outcome(r["record"]) == 1 for r in data),
        "metrics": measure(qualified),
        "by_league": {l: measure([r for r in qualified if r["record"]["league"] == l])
                      for l in LEAGUES},
        "stages": {s: measure(qualified, s) for s in ("model", "market", "fusion", "final")},
        "draw_guard_reasons": dict(Counter(
            (r["arms"]["after"]["context_audit"].get("draw_confirmation_guard") or {}).get("reason")
            for r in qualified)),
        "accepted_decision_differs_from_argmax": mismatches,
        "same_raw_prior_pairs": {
            "n": len(pairs), "before": measure([a for a, _ in pairs]),
            "after": measure([b for _, b in pairs]),
            "different_raw_excluded_n": len(different),
        },
        "checks": {"immutable_inputs_and_sources": True, "formal_cli_no_writeback": True,
                   "dated_cutoff_and_same_day_exclusion": True,
                   "formal_and_core_decision_match": True},
        "limitations": [
            "Postmatch refetch cannot certify prospective prediction performance.",
            "New-price overall metrics are not a paired causal estimate of the five fixes.",
            "A stage argmax is descriptive and is not an ablation experiment.",
        ],
    }
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    print(json.dumps({k: payload[k] for k in ("cohort_n", "qualified_n", "blocked_n", "metrics")},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
