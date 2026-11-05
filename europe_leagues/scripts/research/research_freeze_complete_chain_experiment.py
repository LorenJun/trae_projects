"""Freeze a research candidate record before kickoff; never publishes production."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from domain.market_quality import assess_full_real_market
from scripts.research.research_complete_chain_oof import load, digest
from scripts.research.research_complete_chain_oof import joint_vector
from scripts.research_change_three_seasons import save
import numpy as np
from scipy.special import softmax

BEIJING = ZoneInfo("Asia/Shanghai")


def clock(value):
    d = datetime.fromisoformat(value)
    return d.replace(tzinfo=BEIJING) if d.tzinfo is None else d.astimezone(BEIJING)


def freeze(work, request):
    out = work/"complete_chain_oof_2026-11-01"
    experiment = load(out/"prospective_experiment.json")
    r = load(request)
    now = datetime.now(BEIJING)
    kickoff, generated = clock(r["kickoff"]), clock(r["generated_at"])
    assert now < kickoff and generated <= now and generated < kickoff
    assert kickoff.date().isoformat() > experiment["historical_cutoff_exclusive"]
    assert r["league"] in experiment["leagues"]
    market_path = Path(r["market_snapshot_path"]).resolve()
    features_path = Path(r["feature_snapshot_path"]).resolve()
    model_path = Path(r["model_snapshot_path"]).resolve()
    market, features = load(market_path), load(features_path)
    assert assess_full_real_market(market)["passed"]
    assert generated >= clock(market["captured_at"])
    assert str(market["match_id"]) == str(r["match_id"])
    assert market["league"] == r["league"]
    assert clock(features["kickoff"]) == kickoff and features["league"] == r["league"]
    assert str(features["match_id"]) == str(r["match_id"])
    assert clock(features["generated_at"]) <= generated
    assert features["home_id"] == r["home_id"] and features["away_id"] == r["away_id"]
    assert all(str(d["date"]) < kickoff.date().isoformat() for d in features["historical_dependencies"])
    model_sha = digest(model_path)
    assert model_sha == experiment["locked_model_sha256"], "model_not_locked"
    model = load(model_path)["models"][r["league"]]
    assert model["maximum_training_date"] < kickoff.date().isoformat()
    inp = features["model_input"]
    assert inp["id"] == features["native_match_id"]
    market_probability = np.array([1/market["欧赔"]["final"][k] for k in ("home", "draw", "away")])
    market_probability /= market_probability.sum()
    np.testing.assert_allclose(inp["arms"]["market"], market_probability, atol=1e-10, rtol=0)
    for p in inp["arms"].values():
        assert len(p) == 3 and all(0 < v < 1 for v in p) and abs(sum(p)-1) < 1e-10
    x = np.r_[1., (np.array(joint_vector(inp))-model["mean"])/model["scale"]]
    candidate = softmax(np.log(inp["arms"]["complete_chain"])+
                        .6*np.tanh(x@np.array(model["beta"])/.6)).tolist()
    probabilities = {"baseline": inp["arms"]["complete_chain"], "candidate": candidate}
    record = {**r, "frozen_at": now.isoformat(), "scope": "prospective_research",
              "probabilities": probabilities,
              "input_hashes": {str(p): digest(p) for p in (market_path, features_path, model_path)},
              "qualification": "frozen_record_requires_inference_reproduction_before_acceptance"}
    content = json.dumps(record, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    record["record_sha256"] = hashlib.sha256(content).hexdigest()
    directory = out/"prospective_records"
    assert directory.parent.is_dir()
    directory.mkdir(exist_ok=True)
    target = directory/(str(r["match_id"])+".json")
    assert not target.exists(), "record_already_frozen"
    save(target, record)
    print(target)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    p.add_argument("--request", type=Path, required=True)
    args = p.parse_args()
    freeze(args.work.resolve(), args.request.resolve())
