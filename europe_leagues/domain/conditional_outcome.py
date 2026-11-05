"""League-specific three-class learning from strictly prior-date goal and xG records."""

from collections import Counter
from datetime import date
import json
import math
from pathlib import Path

from domain.draw_research import historical_features, history_from_fixtures
from domain.fusion_learning import paired_quality
from domain.prediction_evidence import certified_evaluation_entries, probabilities, WINNERS

VERSION = "league_conditional_softmax_v1"
KEYS = ("goal_total", "goal_gap", "goal_pace_change", "recent_draw_rate",
        "xg_total", "xg_gap", "xg_pace_change", "goal_balance_change",
        "signed_goal_edge", "signed_xg_edge")
OUTCOMES = ("home_win", "draw", "away_win")


def features(goals, xgs, home, away, cutoff):
    values, audit, rates = historical_features(goals, xgs, home, away, cutoff)
    for name in ("goal", "xg"):
        values[f"signed_{name}_edge"] = rates[name][0]-rates[name][1] if rates[name] else None
    return values, audit


def fit(rows, *, league, cutoff):
    """Fit all three logits jointly. No draw ceiling, class balancing or global uplift."""
    date.fromisoformat(cutoff)
    train = [r for r in rows if r["league"] == league and date.fromisoformat(r["date"]) < date.fromisoformat(cutoff)]
    counts = Counter(r["y"] for r in train)
    if len(train) < 60 or any(counts[i] < 10 for i in range(3)):
        return None
    centers, scales = [], []
    for key in KEYS:
        values = [float(r["features"][key]) for r in train
                  if r["features"].get(key) is not None and math.isfinite(r["features"][key])]
        mean = sum(values)/len(values) if values else 0.0
        centers.append(mean)
        scales.append(max(.1, math.sqrt(sum((v-mean)**2 for v in values)/len(values))) if values else 1.)
    artifact = {"version": VERSION, "league": league, "cutoff_exclusive": cutoff,
                "centers": centers, "scales": scales, "training_n": len(train),
                "training_max_date": max(r["date"] for r in train)}
    xs = [design(r["features"], artifact) for r in train]
    beta = [[0.]*3 for _ in xs[0]]
    beta[0] = [math.log((counts[i]+1)/(len(train)+3)) for i in range(3)]
    for step in range(240):
        gradient = [[0.]*3 for _ in beta]
        for x, row in zip(xs, train):
            p = softmax([sum(v*b[i] for v, b in zip(x, beta)) for i in range(3)])
            error = [p[i]-int(row["y"] == i) for i in range(3)]
            for g, v in zip(gradient, x):
                for i in range(3):
                    g[i] += v*error[i]
        rate = .12/math.sqrt(1+step/40)
        for j, (b, g) in enumerate(zip(beta, gradient)):
            for i in range(3):
                b[i] -= rate*(g[i]/len(train)+(.08*b[i] if j else 0))
            mean = sum(b)/3
            for i in range(3):
                b[i] -= mean
    artifact["beta"] = beta
    return artifact


def design(values, artifact):
    result = [1.]
    for key, mean, scale in zip(KEYS, artifact["centers"], artifact["scales"]):
        value = values.get(key)
        present = value is not None and math.isfinite(float(value))
        result.extend((max(-4., min(4., (float(value)-mean)/scale)) if present else 0.,
                       float(not present)))
    return result


def predict(values, artifact, *, league, cutoff):
    if (artifact["version"] != VERSION or artifact["league"] != league
            or artifact["cutoff_exclusive"] > cutoff or artifact["training_max_date"] >= artifact["cutoff_exclusive"]):
        raise ValueError("conditional model provenance mismatch")
    if (len(artifact["centers"]) != len(KEYS) or len(artifact["scales"]) != len(KEYS)
            or len(artifact["beta"]) != 1 + 2 * len(KEYS)
            or any(not math.isfinite(value) for value in artifact["centers"])
            or any(not math.isfinite(value) or value <= 0 for value in artifact["scales"])
            or any(len(row) != 3 or any(not math.isfinite(value) for value in row)
                   for row in artifact["beta"])):
        raise ValueError("conditional model dimensions invalid")
    x = design(values, artifact)
    logits = [sum(v*b[i] for v, b in zip(x, artifact["beta"])) for i in range(3)]
    return dict(zip(OUTCOMES, softmax(logits)))


def softmax(logits):
    peak = max(logits)
    exp = [math.exp(v-peak) for v in logits]
    return [v/sum(exp) for v in exp]


class ConditionalOutcomeService:
    def __init__(self, base_dir):
        self.root = Path(base_dir)
        self.datasets = {}
        self.fits = {}

    def dataset(self, league):
        from storage.frozen_inputs import snapshot_state, exists
        frozen = snapshot_state() is not None
        if not frozen and league in self.datasets:
            return self.datasets[league]
        from result_manager import ResultManager
        from collectors.aliasing import load_team_alias_map, normalize_team_name
        manager = ResultManager(str(self.root))
        aliases = load_team_alias_map(str(self.root))
        canonical = lambda name: normalize_team_name(league, name, aliases)
        fixtures = {}
        old = self.root/league/"season_fixtures_understat.json"
        if exists(old):
            from storage.frozen_inputs import read_text
            for r in json.loads(read_text(old)).get("fixtures") or []:
                h, a = canonical(r["home"]), canonical(r["away"])
                fixtures[(r["date"], h, a)] = {"date": r["date"], "home": h, "away": a,
                    "hg": r["home_goals"], "ag": r["away_goals"]}
        for r in manager._iter_teams_rows():
            if r["league"] != league:
                continue
            pair = manager._parse_completed_score(r["score_text"])
            if pair:
                h, a = canonical(r["home_team"]), canonical(r["away_team"])
                fixtures[(r["match_date"], h, a)] = {"date": r["match_date"], "home": h, "away": a,
                                              "hg": pair[0], "ag": pair[1]}
        goals = history_from_fixtures(fixtures.values())
        xgs = {}
        path = self.root/league/"team_xg_understat.json"
        if exists(path):
            from storage.frozen_inputs import read_text
            payload = json.loads(read_text(path))
            tables = [payload.get("teams") or {}, *(payload.get("historical_seasons") or {}).values()]
            for table in tables:
                for team, data in table.items():
                    for r in data.get("matches") or []:
                        xgs.setdefault(canonical(team), []).append({
                            "date": r["date"], "gf": r["scored"], "ga": r["missed"],
                            "xf": r["xg_for"], "xa": r["xga"]})
        rows = []
        for r in sorted(fixtures.values(), key=lambda r: r["date"]):
            value, audit = features(goals, xgs, r["home"], r["away"], r["date"])
            if value.get("goal_total") is None:
                continue
            rows.append({"date": r["date"], "league": league, "features": value,
                         "y": 0 if r["hg"] > r["ag"] else 1 if r["hg"] == r["ag"] else 2})
        dataset = (rows, goals, xgs)
        if not frozen:
            self.datasets[league] = dataset
        return dataset

    def candidate(self, league, home, away, cutoff):
        from storage.frozen_inputs import snapshot_state
        state = snapshot_state()
        if state is not None:
            artifact = ((state.get("manifest") or {}).get("parameters") or {}).get("conditional_outcome")
            if not isinstance(artifact, dict):
                return None, {"applied": False, "reason": "frozen_conditional_artifact_missing",
                              "evidence": "no_inference_time_fit", "league": league}
            _, goals, xgs = self.dataset(league)
            values, audit = features(goals, xgs, home, away, cutoff)
            p = predict(values, artifact, league=league, cutoff=cutoff)
            return p, {"applied": False, "reason": "frozen_artifact_candidate",
                       "probabilities": p, "history_audit": audit, "league": league,
                       "artifact_version": artifact.get("version")}
        rows, goals, xgs = self.dataset(league)
        key = (league, cutoff)
        if key not in self.fits:
            self.fits[key] = fit(rows, league=league, cutoff=cutoff)
        artifact = self.fits[key]
        values, audit = features(goals, xgs, home, away, cutoff)
        diag = {"version": VERSION, "league": league, "cutoff_exclusive": cutoff,
                "features": values, "history_audit": audit, "applied": False,
                "evidence": "dated_reconstruction_shadow"}
        if artifact is None or values.get("goal_total") is None:
            return None, {**diag, "reason": "insufficient_dated_training_or_team_history"}
        p = predict(values, artifact, league=league, cutoff=cutoff)
        return p, {**diag, "probabilities": p, "training_n": artifact["training_n"],
                   "training_max_date": artifact["training_max_date"],
                   "reason": "awaiting_certified_prospective_gain"}


def authorize(archive, *, league, cutoff, version_hash=None):
    """Only frozen forecasts of this candidate count; retrospective research cannot enable it."""
    entries, exclusions = certified_evaluation_entries(archive, before_date=cutoff)
    baseline_rows, market_rows = [], []
    for entry, version in entries:
        if entry.get("league") != league:
            continue
        shadow = version.get("conditional_outcome") or {}
        if (shadow.get("version") != VERSION or shadow.get("cutoff_exclusive") != entry["match_date"]
                or shadow.get("training_max_date", cutoff) >= entry["match_date"]):
            continue
        from domain.prospective_validation import execution_status
        if execution_status(version, entry) != "verified_execution":
            continue
        if not version_hash or version["execution_provenance"]["manifest"]["version_hash"] != version_hash:
            continue
        candidate = probabilities(shadow.get("probabilities"))
        baseline = probabilities(version.get("final_probabilities"))
        market = probabilities(((version.get("model_fusion_analysis") or {}).get("stage2_market_fusion") or {}).get("market_probs"))
        if any(p is None for p in (candidate, baseline, market)):
            continue
        y = WINNERS.index(entry["actual_winner"])
        baseline_rows.append((entry["match_date"], baseline, candidate, y))
        market_rows.append((entry["match_date"], market, candidate, y))
    quality, market_quality = paired_quality(baseline_rows), paired_quality(market_rows)
    enabled = len(baseline_rows) >= 90 and quality["passed"] and market_quality["passed"]
    return enabled, {"enabled": enabled, "sample_count": len(baseline_rows),
                     "baseline_quality": quality, "market_quality": market_quality,
                     "excluded": exclusions, "reason": "certified_gain" if enabled else "no_certified_gain"}
