"""完整真实特征提取与原257場概率对照，不仅复算存量向量。"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent / "europe_leagues"
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from domain import league_market_runtime as runtime
from domain.direction_runtime import history_rows

rows = runtime.source_rows(ROOT.parent)
facts = runtime.read(ROOT.parent / "fotmob_full_history_2026-11-02/facts.json")
targets = runtime.read(ROOT.parent / "fotmob_market_score_verified_2026-11-02/training_rows.json")
expected = {r["id"]: r for r in runtime.read(
    ROOT.parent / "league_data_routes_verified_2026-11-02/predictions.json")}
folds = {}
maximum = feature_error = 0.
checks = 0
for target in targets:
    key = target["league"], target["date"]
    if key not in folds:
        folds[key] = runtime.fit_models(rows, *key)
    actual = runtime.build_features(target, facts, target["market_snapshot"], folds[key], {
        "helper_path": str(ROOT.parent / "market_state_pricing_diagnosis_2026-11-02/analyze.py")})
    feature_error = max(feature_error, max(abs(p-q) for p, q in zip(
        actual["features"]["direction_features"], target["direction_features"])))
    maximum = max(maximum, max(abs(p-q) for p, q in zip(
        actual["probabilities"], expected[target["id"]]["arms"]["recommended"])))
    assert runtime.state.top(actual["probabilities"]) == runtime.state.top(
        expected[target["id"]]["arms"]["recommended"]), target["id"]
    if checks == 0:
        poisoned = [dict(f, score={"home": 99, "away": 0}, xg={"home": 99., "away": 0.})
                    if runtime.parse_time(f["kickoff"]).astimezone(runtime.BEIJING).date().isoformat()
                    >= target["date"] else f for f in facts]
        assert actual == runtime.build_features(target, poisoned, target["market_snapshot"], folds[key], {
            "helper_path": str(ROOT.parent / "market_state_pricing_diagnosis_2026-11-02/analyze.py")})
    checks += 1
assert maximum < 2e-6 and feature_error < 1e-12, (maximum, feature_error)
audit = {"status": "PASS", "targets": checks, "folds": len(folds),
         "maximum_probability_error": maximum, "maximum_feature_error": feature_error,
         "raw_same_day_future_poison": True, "production_qualification_claimed": False}
(OUT / "runtime_feature_verification.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2))
print(audit, flush=True)
