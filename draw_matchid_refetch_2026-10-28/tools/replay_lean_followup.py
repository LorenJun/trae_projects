"""Capture the current formal-chain baseline in an isolated historical reconstruction."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2] / "europe_leagues"
sys.path.insert(0, str(ROOT))
from scripts.replay_latest_accuracy import worker, code_files

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--league", required=True)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)
manifest = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in code_files()}
worker(SimpleNamespace(inputs=ROOT.parent / "latest_code_accuracy_2026-10-28/inputs/audited_inputs.json.gz",
                       output=args.output, league=args.league, limit=0,
                       draw_model_reconstruction=True))
assert manifest == {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in code_files()}
(args.output / f"code_manifest_{args.league}.json").write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2))
