"""从原始过程单位独立复算历史对手状态；不复用xG换单位实现。"""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path


def load(path):
    return json.loads(path.read_text())


def state(past, day, column, prior_base):
    observations = []
    for q in past:
        weight = 2**(-(date.fromisoformat(day)-date.fromisoformat(q["date"])).days/60)
        for side in (0, 1):
            observations.append((q[("home_id", "away_id")[side]],
                q[("away_id", "home_id")[side]], side,
                q["process_statistics"][side][column], weight))
    base = [max(.3*prior_base/1.4,
                (6*prior_base+sum(value*weight for _, _, s, value, weight in observations if s == k))/
                (6+sum(weight for _, _, s, _, weight in observations if s == k)))
            for k in (0, 1)]
    teams = {team for team, _, _, _, _ in observations}
    attack, defense = {t: 1. for t in teams}, {t: 1. for t in teams}
    prior = 3*sum(base)
    for _ in range(24):
        af, ad, df, dd = ({t: prior for t in teams} for _ in range(4))
        for team, opponent, side, value, weight in observations:
            af[team] += weight*value
            ad[team] += weight*base[side]*defense[opponent]
            df[opponent] += weight*value
            dd[opponent] += weight*base[side]*attack[team]
        attack = {t: .5*attack[t]+.5*max(.4, min(2.5, af[t]/ad[t])) for t in teams}
        defense = {t: .5*defense[t]+.5*max(.4, min(2.5, df[t]/dd[t])) for t in teams}
    return base, attack, defense


def verify(source, raw_path, receipt):
    assert not receipt.exists() and receipt.parent.is_dir()
    raw, audit = load(raw_path), load(source/"causal_history.json")
    hashes = load(source/"source_hashes.json")
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    checks = leaves = 0
    max_error = 0.
    for saved in audit["states"]:
        gap = 1 if saved["season"] == "2026" else 2
        past = sorted([q for q in raw if q["league"] == saved["league"]
            and gap <= (date.fromisoformat(saved["date"])-date.fromisoformat(q["date"])).days <= 365],
            key=lambda q: (q["date"], q["id"]))
        assert saved["dependency_ids"] == [q["id"] for q in past]
        leaves += len(past)
        for k, (column, prior_base) in enumerate(((0, 1.4), (4, 6.))):
            base, attack, defense = state(past, saved["date"], column, prior_base)
            errors = [abs(a-b) for a, b in zip(base, saved["base"][k])]
            for values, actual in ((attack, saved["attack"][k]), (defense, saved["defense"][k])):
                assert values.keys() == actual.keys()
                errors.extend(abs(value-actual[t]) for t, value in values.items())
            error = max(errors)
            assert error < 1e-10, (saved["date"], column, error)
            max_error = max(max_error, error)
            checks += 1
    paths = [Path(__file__).resolve(), raw_path, source/"causal_history.json", source/"source_hashes.json"]
    receipt.write_text(json.dumps({"status": "PASS", "original_unit_state_checks": checks,
        "independent_dependency_leaves": leaves, "maximum_absolute_error": max_error,
        "method": "direct_raw_npxg_and_deep_units_no_projected_xg_helper",
        "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}},
        ensure_ascii=False, indent=2)+"\n")
    print("PASS", checks, "original unit opponent states", max_error, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    verify(args.source.resolve(), args.raw.resolve(), args.receipt.resolve())
