"""固定分支消融：检验平局修正与条件方向修正各自的净贡献。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research import research_incumbent_residual as engine


def run(source, output, verify):
    original_fit = engine.fit
    base_policy = dict(engine.POLICY)
    for head, suffix in (("draw", "draw_only"), ("home_given_not_draw", "direction_only")):
        engine.POLICY = {
            **base_policy, "active_head": head,
            "ablation": "two_fixed_branches_same_ridges_not_target_selected",
            "ablation_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        }
        def fit(past, fitted_head, ridge, active=head):
            return original_fit(past, fitted_head, ridge) if fitted_head == active else (None, None)
        engine.fit = fit
        engine.execute(source, output.with_name(output.name+"_"+suffix), verify)
    engine.fit = original_fit
    engine.POLICY = base_policy


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output-prefix", required=True, type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    run(args.source.resolve(), args.output_prefix.resolve(), args.verify)
