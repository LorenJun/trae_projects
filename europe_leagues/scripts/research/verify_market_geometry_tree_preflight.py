"""第153轮双输入头合成验收与真实字段复算；没有真实模型拟合。"""
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_geometry_tree import (
    SPECS, draw_vector, independent_vectors, full_fit, full_checks)

OUTPUT = WORK / "change_direction_round153_tree_preflight_2026-11-01.json"


def swap_summary(row):
    other = copy.deepcopy(row)
    v = other["change_features"]
    v[60:84], v[84:108] = v[84:108], v[60:84]
    v[108:132] = [-value for value in v[108:132]]
    e = other["exposure_features"]
    e[:48] = [-value for value in e[:48]]
    return other


def reject(action):
    try:
        action()
    except (AssertionError, ValueError):
        return
    raise AssertionError("invalid_geometry_was_accepted")


def run():
    assert not OUTPUT.exists()
    parent_path = WORK / "change_direction_round152_full_source_freeze_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_FULL_SOURCE_FREEZE_BEFORE_REAL_FIT"
    hashes = dict(parent["source_hashes"])
    for path in (
        parent_path, Path(__file__).resolve(),
        ROOT / "scripts/research/research_market_geometry_tree.py",
        WORK / "change_direction_round153_preregistration_2026-11-01.md"):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    rng = np.random.default_rng(153)
    past = []
    for i in range(144):
        v = rng.normal(size=132).tolist()
        v[108:132] = [v[60+j]-v[84+j] for j in range(24)]
        market = [.65, .2, .15] if i % 2 else [.1, .3, .6]
        past.append({
            "id": f"synthetic153:{i}", "label": i % 3,
            "season": "2025" if i < 96 else "2026",
            "change_features": v, "exposure_features": rng.normal(size=64).tolist(),
            "arms": {"market": market}})
    targets = []
    for i, row in enumerate(past[:3]):
        other = copy.deepcopy(row)
        other["id"] = f"synthetic153:target:{i}"
        other["season"] = "2026"
        targets.append(other)
    checks = []
    geometry_controls = negative_controls = constant_controls = zero_controls = 0
    for name, spec in SPECS.items():
        probabilities, meta, extra = full_fit(past, targets, spec)
        check = full_checks(past, targets, spec, probabilities, meta, extra)
        checks.append({"name": name, "scenario": "full80", **check})
        for row in past+targets:
            assert draw_vector(row, spec["design"]) == draw_vector(
                swap_summary(row), spec["design"])
            geometry_controls += 1
        for invalid in ("contrast", "nonfinite"):
            changed = copy.deepcopy(targets[0])
            if invalid == "contrast":
                changed["change_features"][108] += 1
            else:
                changed["change_features"][60] = float("inf")
                changed["change_features"][108] = (
                    changed["change_features"][60]-changed["change_features"][84])
            reject(lambda: draw_vector(changed, spec["design"]))
            negative_controls += 1
        bad = copy.deepcopy(meta)
        bad["head_widths"][0] += 1
        reject(lambda: full_checks(past, targets, spec, probabilities, bad, extra, poison=False))
        negative_controls += 1
        pp, mm, ee = full_fit(past, targets, spec, steps=0)
        assert pp == [row["arms"]["market"] for row in targets]
        checks.append({"name": name, "scenario": "zero",
                       **full_checks(past, targets, spec, pp, mm, ee, steps=0)})
        zero_controls += 1
        constant = copy.deepcopy(past)
        constant_targets = copy.deepcopy(targets)
        for row in constant+constant_targets:
            row["change_features"] = [0.] * 132
            row["exposure_features"] = [0.] * 64
        cp, cm, ce = full_fit(constant, constant_targets, spec, steps=5)
        assert all(len(head["left"]) == 1
                   for step in cm["steps"] for head in step["heads"])
        checks.append({"name": name, "scenario": "constant",
                       **full_checks(constant, constant_targets, spec, cp, cm, ce, steps=5)})
        constant_controls += 1
        for kind, cold in (
            ("few", past[:12]),
            ("missing_draw", [{**row, "label": 0 if row["label"] == 1 else row["label"]}
                              for row in past])):
            cp, cm, ce = full_fit(cold, targets, spec)
            assert cp == [row["arms"]["market"] for row in targets]
            checks.append({"name": name, "scenario": kind,
                           **full_checks(cold, targets, spec, cp, cm, ce)})
    features = load(WORK / "change_direction_round139_2026-11-01/features.json")
    assert len(features) == len({row["id"] for row in features}) == 1433
    real_checks = real_exchange = 0
    for row in features:
        for design in ("compact", "expanded"):
            draw, conditional = independent_vectors(row, design)
            assert (len(draw), len(conditional)) == (
                (54, 58) if design == "compact" else (118, 122))
            assert draw == draw_vector(swap_summary(row), design)
            real_checks += 2
            real_exchange += 1
    assert len(checks) == 20
    assert geometry_controls == 588 and negative_controls == 12
    assert real_checks == 5732 and real_exchange == 2866
    hashes_readback(hashes)
    save(OUTPUT, {
        "status": "PASS_DUAL_HEAD_GEOMETRY_SYNTHETIC_AND_REAL_FIELDS_NO_REAL_FIT",
        "no_real_model_fit": True, "synthetic_seed": 153,
        "synthetic_checks": checks, "synthetic_process_exchange_checks": geometry_controls,
        "invalid_input_and_head_width_controls": negative_controls,
        "constant_controls": constant_controls, "zero_step_controls": zero_controls,
        "real_feature_rows": 1433, "real_head_vector_checks": real_checks,
        "real_summary_exchange_checks": real_exchange,
        "exchange_scope": "process_summary_algebra_not_real_fixture_or_final_probability_invariance",
        "source_hashes": hashes, "production_activation": False,
    })
    print("GEOMETRY153_TREE_PREFLIGHT_PASS", len(checks), real_checks, real_exchange,
          len(hashes), max(check["max_probability_error"] for check in checks), flush=True)


if __name__ == "__main__":
    run()
