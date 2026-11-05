"""第121轮独立标量特征复读、全历史标签扰动与全部同规格父轮比较。"""
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_pressure_territory_history import PressureTerritoryHistory


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def execute(workspace):
    output = workspace/"change_direction_round121_pressure_comparison_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    directory = workspace/"change_direction_round121_2026-10-31"
    assert load(workspace/"change_direction_round121_pipeline_2026-11-01.json")["status"] == "PASS"
    receipt = load(workspace/"change_direction_round121_verification_2026-10-31.json")
    assert receipt["status"] == "PASS" and receipt["complete_refits"] == 264
    hashes = dict(load(directory/"source_hashes.json"))
    paths = [directory/(n+".json") for n in ("features", "causal_history", "predictions", "summary",
                                            "folds", "policy", "source_hashes")]
    paths += [workspace/f"change_direction_round121_{suffix}.json" for suffix in (
        "verification_2026-10-31", "metrics_2026-10-31", "day_risk_audit_2026-10-31",
        "pipeline_2026-11-01")]
    paths += [Path(__file__).resolve()]
    hashes.update({str(p): digest(p) for p in paths})
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    features, audit, rows = (load(directory/(n+".json")) for n in (
        "features", "causal_history", "predictions"))
    raw = load(workspace/"change_direction_recovered_history_2026-10-31/raw.json")
    native = load(workspace/"change_direction_recovered_history_2026-10-31/features.json")
    residuals = {(o["id"], o["side"]): o["residual"] for o in audit["observations"]}
    ri, ni = {q["id"]: q for q in raw}, {q["id"]: q for q in native}
    coordinates = 0
    max_error = 0.
    for q in features:
        assert all(q[k] == v for k, v in ni[q["id"]].items())
        parts = []
        for team, tail in zip((q["home_id"], q["away_id"]), q["cp_dependency_ids"]):
            vs = [residuals[ident, int(ri[ident]["away_id"] == team)] for ident in tail]
            n = len(vs)
            k = min(3, n)
            old = vs[:-k]
            part = [sum(v[j] for v in vs)/(n+3) for j in range(4)]
            part += [(sum(v[j] for v in vs[-k:])-k*sum(v[j] for v in old)/(len(old)+3))/
                     (k+3) for j in range(4)]
            part += [vs[-1][j]-sum(v[j] for v in vs[:-1])/(n-1+3) for j in range(4)]
            parts.append(part)
        expected = [parts[0][j]-parts[1][j] for j in range(12)]
        expected += [(parts[0][j]+parts[1][j])/2 for j in range(12)]
        err = float(np.max(abs(np.array(expected)-q["cp_features"])))
        assert err < 1e-12
        max_error = max(max_error, err)
        coordinates += 24
    assert coordinates == 88464
    print("SCALAR_PRESSURE_COORDINATES_PASS", coordinates, max_error, flush=True)
    # Perturb every historical label, score and xG, including preceding dates.
    # Pressure/territory features must be unchanged across all 3686 native rows.
    count = 0
    for league in sorted({q["league"] for q in features}):
        changed = copy.deepcopy([q for q in raw if q["league"] == league])
        for q in changed:
            q.update(label=2, goals=[99, 88], xg=[77., 66.])
        targets = [q for q in features if q["league"] == league]
        rebuilt = PressureTerritoryHistory(changed).build(targets)
        for a, b in zip(targets, rebuilt):
            for field in ("cp_features", "cp_dependency_ids", "pressure_nested_dependency_ids"):
                assert a[field] == b[field]
        count += len(targets)
        print("FULL_PAST_LABEL_POLLUTION_PASS", league, len(targets), count, flush=True)
    assert count == 3686
    comparisons = {}
    y = np.array([r["label"] for r in rows])
    for stem in ("native", "offset", "joint_offset"):
        for suffix in ("", "_market25", "_round94_25"):
            name = "pressure_territory_"+stem+suffix
            parent = "round120_quadratic_fixture_"+stem+suffix
            current = np.array([r["arms"][name] for r in rows]).argmax(axis=1)
            original = np.array([r["arms"][parent] for r in rows]).argmax(axis=1)
            gain = [r["id"] for r, a, b, label in zip(rows, current, original, y)
                    if a == label and b != label]
            loss = [r["id"] for r, a, b, label in zip(rows, current, original, y)
                    if a != label and b == label]
            comparisons[name] = {"parent": parent, "samples": 258,
                                 "hits": int(sum(current == y)), "parent_hits": int(sum(original == y)),
                                 "gain": len(gain), "loss": len(loss), "net": len(gain)-len(loss),
                                 "gain_ids": gain, "loss_ids": loss}
            assert comparisons[name]["hits"]-comparisons[name]["parent_hits"] == comparisons[name]["net"]
    assert len(comparisons) == 9 and len(rows) == 258
    text = ["# 第121轮压迫创新独立比较", "",
            "全部88464项特征坐标另用标量历史窗重算通过；全3686行历史标签、比分、xG扰动不改变压迫/推进特征。",
            "264模型重拟合、264目标扰动、88未来扰动、真实三盘、概率与整日风险由完整流水线另行核验。",
            "以下完整比较全部9项固定新规格与120同规格；不按有利差异挑选。", "",
            "| 方案 | 命中/258 | 120同规格 | 新增 | 丢失 | 净变化 |",
            "|---|---:|---:|---:|---:|---:|"]
    for name, v in comparisons.items():
        text.append(f"| {name} | {v['hits']} | {v['parent_hits']} | {v['gain']} | {v['loss']} | {v['net']:+d} |")
    text += ["", "此队列已被多轮查看；所有差异为历史探索。已核验最佳153/258，65%以上需168场，未激活生产。", ""]
    report.write_text("\n".join(text))
    result = {"status": "PASS_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
              "independent_scalar_coordinates": coordinates, "max_scalar_error": max_error,
              "all_history_label_score_xg_pollution_rows": count, "comparisons": comparisons,
              "source_hashes": hashes, "report_sha256": digest(report),
              "production_activation": False}
    for p, sha in hashes.items():
        assert digest(p) == sha
    save(output, result)
    assert load(output) == result and digest(report) == result["report_sha256"]
    print("PRESSURE_COMPARISON_PASS", {n: (v["hits"], v["net"]) for n, v in comparisons.items()}, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
