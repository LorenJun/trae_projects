"""描述射门及人员变化信号的跨季稳定性，不据此声称样本外效果。"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.metrics import roc_auc_score
from scripts.research_change_shots import build_features, NAMES


def run(capture, source, output):
    capture, source, output = map(lambda p: Path(p).resolve(), (capture, source, output))
    raw = json.loads((capture/"enriched_raw.json").read_text())
    old = json.loads((source/"features.json").read_text())
    features = build_features(raw, old)
    width = len(NAMES)
    names = [state+"_"+mode+"_"+name for state in ("level", "recent", "venue")
             for mode in ("for", "against") for name in NAMES]
    names += ["pace_"+mode+"_"+name for mode in ("for", "against") for name in NAMES]
    report = {}
    for league in sorted({r["league"] for r in features}):
        groups = {season: [r for r in features if r["league"] == league and
                           r["season"] == season] for season in ("2025", "2026")}
        stats = {}
        for task in ("draw", "direction"):
            records = []
            for j, name in enumerate(names):
                effects, sizes = {}, {}
                for season, rows in groups.items():
                    rows = [r for r in rows if task == "draw" or r["label"] != 1]
                    y = [r["label"] == (1 if task == "draw" else 0) for r in rows]
                    x = [abs(r["shot_features"][j]) if task == "draw" and j < 6*width
                         else r["shot_features"][j] for r in rows]
                    effects[season] = float(roc_auc_score(y, x))-.5
                    sizes[season] = {"rows": len(rows), "positive": sum(y)}
                stable = effects["2025"]*effects["2026"] > 0
                records.append({"feature": name, "column": j, "auc_minus_half": effects,
                                "same_direction": stable, "denominators": sizes,
                                "minimum_absolute_effect": min(abs(v) for v in effects.values())
                                if stable else 0.})
            stats[task] = sorted(records, key=lambda r: r["minimum_absolute_effect"], reverse=True)
        report[league] = stats
    result = {"scope": "posthoc_descriptive_auc_not_validation_or_feature_selection",
              "features": len(features), "leagues": report}
    assert output.parent.is_dir() and not output.exists()
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    for league, stats in report.items():
        print(league, {task: [(r["feature"], r["auc_minus_half"]) for r in values[:5]]
                       for task, values in stats.items()}, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("capture", "source", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.source, a.output)
