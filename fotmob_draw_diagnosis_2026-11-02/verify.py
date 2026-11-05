"""独立重读原始数据，核验诊断分母、标签、指标和时间边界。"""
import hashlib
import json
import math
from pathlib import Path

OUT = Path(__file__).parent
SOURCE = OUT.parent / "fotmob_direction_training_2026-11-02"
read = lambda p: json.loads(p.read_text())
report = read(OUT / "diagnostics.json")
details = read(OUT / "individual_diagnostics.json")
raw = {r["id"]: r for r in read(SOURCE / "raw_rows.json")}
rows = {r["id"]: r for r in read(SOURCE / "training_rows.json")}
frozen = read(SOURCE / "walkforward_predictions.json")
folds = read(SOURCE / "walkforward_folds.json")
for name, fingerprint in read(OUT / "input_manifest.json").items():
    assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == fingerprint
assert len(details) == len(frozen) == 294
assert len({r["id"] for r in details}) == 294
assert len(folds) == 99
for r, original in zip(details, frozen):
    assert all(r[k] == original[k] for k in ("id", "league", "date", "label", "prob"))
    a, b = raw[r["id"]]["goals"]
    assert r["label"] == (0 if a > b else 2 if a < b else 1)
for f in folds:
    assert all(rows[i]["league"] == f["league"] and rows[i]["date"] < f["date"]
               for i in f["training_ids"])
    assert max(rows[i]["date"] for i in f["training_ids"]) == f["maximum_training_date"]


def score(records, field):
    matrix = [[0] * 3 for _ in range(3)]
    nll, brier = 0., 0.
    for r in records:
        p = r["prob"] if field == "baseline" else r["interventions"][field]
        assert len(p) == 3 and all(0 < x < 1 for x in p) and abs(sum(p)-1) < 1e-12
        k = max(range(3), key=lambda i: p[i])
        matrix[r["label"]][k] += 1
        nll -= math.log(p[r["label"]]) / len(records)
        brier += sum((p[i]-int(i == r["label"]))**2 for i in range(3))/len(records)
    return matrix, nll, brier


for name in ("baseline", "converged_same_objective", "same_features_independent_draw_head", "weighted_league_prior"):
    expected = report["baseline"] if name == "baseline" else report["diagnostic_interventions"][name]
    matrix, nll, brier = score(details, name)
    assert matrix == expected["confusion"]
    assert abs(nll-expected["nll"]) < 1e-12
    assert abs(brier-expected["brier"]) < 1e-12
positives = [r for r in details if r["label"] == 1]
negatives = [r for r in details if r["label"] != 1]
auc = sum(1 if a["prob"][1] > b["prob"][1] else .5 if a["prob"][1] == b["prob"][1] else 0
          for a in positives for b in negatives)/(len(positives)*len(negatives))
assert abs(auc-report["baseline"]["draw_auc"]) < 1e-12
result = {"status": "PASS", "predictions": 294, "folds": 99,
          "independent_pairwise_draw_auc": auc, "label_errors": 0,
          "denominator_errors": 0, "time_boundary_errors": 0,
          "input_hashes_match": True, "probability_and_metric_checks": "PASS",
          "interpretation": "历史描述性研究，不是上线验收或新比赛验证"}
(OUT / "verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
print(json.dumps(result, ensure_ascii=False, indent=2))
