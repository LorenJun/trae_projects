"""独立NumPy复算研究全量/联赛/月指标及候选错误互补。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save


def metrics(rows, name):
    p = np.array([r["arms"][name] for r in rows], dtype=float)
    y = np.array([r["label"] for r in rows], dtype=int)
    assert p.shape == (len(rows), 3) and np.isfinite(p).all() and (p > 0).all()
    np.testing.assert_allclose(p.sum(axis=1), 1., atol=1e-10, rtol=0)
    decisions = p.argmax(axis=1)
    counts = np.bincount(y*3+decisions, minlength=9).reshape(3, 3)
    hits = int(np.trace(counts))
    return {"samples": len(rows), "hits": hits, "accuracy": round(100*hits/len(rows), 4),
        "nll": round(float(-np.log(p[np.arange(len(y)), y]).mean()), 6),
        "brier": round(float(np.square(p-np.eye(3)[y]).sum(axis=1).mean()), 6),
        "confusion_actual_rows": counts.tolist(), "draw_hits": int(counts[1, 1]),
        "draw_false_positives": int(counts[[0, 2], 1].sum()), "away_hits": int(counts[2, 2]),
        "away_false_positives": int(counts[:2, 2].sum())}


def verify(source, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    rows, summary = load(source/"predictions.json"), load(source/"summary.json")
    assert len(rows) == len({r["id"] for r in rows}) == 258
    names = list(rows[0]["arms"])
    checks, complement = 0, {}
    groups = {"overall": {"all": rows},
        "by_league": {l: [r for r in rows if r["league"] == l] for l in summary["by_league"]},
        "by_month": {m: [r for r in rows if r["date"][:7] == m] for m in summary["by_month"]}}
    for scope, grouped in groups.items():
        for group, selected in grouped.items():
            for name in names:
                recomputed = metrics(selected, name)
                expected = summary[scope][name] if scope == "overall" else summary[scope][group][name]
                assert recomputed == expected, (scope, group, name, recomputed, expected)
                checks += 1
    y = np.array([r["label"] for r in rows])
    reference = np.array([r["arms"]["round22_best"] for r in rows]).argmax(axis=1) == y
    for name in names:
        correct = np.array([r["arms"][name] for r in rows]).argmax(axis=1) == y
        complement[name] = {"gain": int((correct & ~reference).sum()),
            "loss": int((~correct & reference).sum()),
            "net": int(correct.sum()-reference.sum()),
            "by_class": {str(k): {
                "gain": int((correct & ~reference & (y == k)).sum()),
                "loss": int((~correct & reference & (y == k)).sum())} for k in range(3)}}
    save(receipt, {"status": "PASS", "independent_probability_metric_groups": checks,
        "full_market_denominator": len(rows), "outcome_based_diagnostic_only": complement,
        "scope": "previously_inspected_research_not_untouched_holdout",
        "production_activation": False, "source_hashes": {
            str(source/name): hashlib.sha256((source/name).read_bytes()).hexdigest()
            for name in ("predictions.json", "summary.json")}})
    print("PASS", checks, "independent metric groups", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--receipt", required=True)
    a = p.parse_args()
    verify(Path(a.source).resolve(), Path(a.receipt).resolve())
