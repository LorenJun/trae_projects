"""Run the paired-pressure challenger through the unchanged formal CLI in isolation."""

import argparse
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent/"europe_leagues"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent/"tools"))
from domain import draw_market_model as module
from domain.draw_classifier import predict, outcome_probabilities
from validate_draw_pressure import paired_features, fit_scaled, PRESSURE_KEYS
from scripts.replay_latest_accuracy import worker

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)
cards = json.loads((Path(__file__).parent/"paired_evidence.json").read_text())
paired = {r["id"]: r["features"] for r in cards}
native_features, native_candidate = module.features, module.candidate


def features(snapshot):
    market, _, _ = native_features(snapshot)
    values, audit, _ = paired_features(snapshot)
    return market, values, audit


def candidate(rows, *, league, cutoff, values, baseline):
    enriched = [{**r, "features": paired.get(r["id"], r["features"])} for r in rows]
    _, diag = native_candidate(enriched, league=league, cutoff=cutoff,
                               values=values, baseline=baseline)
    artifact = fit_scaled(enriched, league, cutoff, PRESSURE_KEYS)
    if artifact is None:
        return None, diag
    q = predict(values, artifact, league=league, cutoff=cutoff)
    p = outcome_probabilities(q, baseline)
    diag.update(draw_probability=q, probabilities=dict(zip(("home_win", "draw", "away_win"), p)),
                features=values, artifact=artifact, research_arm="paired_pressure",
                allow_flip=diag["adjustment_eligible"] and max(range(3), key=p.__getitem__) == 1)
    return p, diag


module.features, module.candidate = features, candidate
worker(SimpleNamespace(
    inputs=ROOT.parent/"latest_code_accuracy_2026-10-28/inputs/audited_inputs.json.gz",
    output=args.output, league="la_liga", limit=0, draw_model_reconstruction=True))
