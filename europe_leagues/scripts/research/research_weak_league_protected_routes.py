"""逐联赛有效分支路由，并保留原基础模型已选出的平局方向。"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research import research_weak_league_routes as routes

original_inputs = routes.inputs


def inputs():
    rows, bindings, hashes = original_inputs()
    for row in rows:
        if routes.top(row["arms"]["base"]) != 1:
            continue
        for name in bindings:
            if routes.top(row["arms"][name]) != 1:
                row["arms"][name] = list(row["arms"]["base"])
    hashes[str(Path(__file__))] = routes.digest(__file__)
    return rows, bindings, hashes


def main(out, verify):
    routes.inputs = inputs
    routes.POLICY = routes.POLICY | {
        "schema": "weak_league_original_draw_protected_routes_v1",
        "original_draw_top1_guard": "if_base_top1_draw_and_candidate_top1_not_draw_preserve_base_probability",
        "guard_depends_on_target_outcome": False,
        "guard_fixed_after_unprotected_route_diagnosis": True,
        "hypothesis_registration_not_untouched_acceptance": True,
    }
    (routes.verify if verify else routes.run)(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    main(args.output, args.verify)
