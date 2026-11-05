"""旧三盘绑定、超预期状态、完整指标与逐日重拟合的复核。"""
import argparse
import ast
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from domain.direction_market_cohort import reparse_asian
from domain.market_quality import assess_full_real_market
from scripts.research_native_walkforward import native_time, BEIJING
from scripts.research_change_joint_markets import fit_predict


def read(path):
    return json.loads(Path(path).read_text())


def check_hashes(path):
    for p, digest in read(path).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p


def verify_old(old, source):
    check_hashes(old/"source_hashes.json")
    native = {r["id"]: r for r in read(source/"features.json")}
    aliases = read(ROOT/"okooo_team_aliases.json")
    maps = {}
    for file, variable in (("sync_other_leagues_players_from_understat.py", "LEAGUES"),
                           ("enrich_premier_league_players_from_live_stats.py", "TEAM_EN_TO_CN")):
        nodes = ast.parse((ROOT/file).read_text()).body
        for n in nodes:
            ts = n.targets if isinstance(n, ast.Assign) else (
                [n.target] if isinstance(n, ast.AnnAssign) else [])
            if any(isinstance(t, ast.Name) and t.id == variable for t in ts):
                v = ast.literal_eval(n.value)
                if variable == "LEAGUES":
                    maps.update({league: config["team_map"] for league, config in v.items()})
                else:
                    maps["premier_league"].update(v)

    def name(league, text):
        text = maps[league].get(text, text)
        groups = [c for c, ns in aliases[league].items() if text in [c]+ns]
        assert len(groups) <= 1
        return groups[0] if groups else text

    ids = set()
    schedule_dates = read(old/"summary.json")["policy"].get("schedule_date_binding", False)
    source_schedules = {}
    if schedule_dates:
        for sp in read(old/"source_hashes.json"):
            if "/.okooo-scraper/schedules/" not in sp:
                continue
            sd = read(sp)
            for sm in sd.get("matches", []):
                source_schedules.setdefault(
                    (sd.get("league_code"), str(sm.get("match_id"))), []).append((sd, sm))
    for r in read(old/"features.json"):
        assert r["id"] not in ids
        ids.add(r["id"])
        for k, value in native[r["id"]].items():
            assert r[k] == value
        e = r["market_evidence"]
        path = Path(e["path"])
        assert hashlib.sha256(path.read_bytes()).hexdigest() == e["sha256"]
        s, _ = reparse_asian(read(path))
        assert assess_full_real_market(s)["passed"]
        league = r["league"]
        if schedule_dates:
            assert e["binding_date"] == r["date"]
            assert e["snapshot_date"] == s["match_date"]
            assert e["snapshot_argument_date_corrected"] == (s["match_date"] != r["date"])
            source_days = set()
            for sd, sm in source_schedules.get((r["league"], e["match_id"]), []):
                if (sd.get("league_code") == r["league"] and sd.get("league") == s["league"]
                            and sd["date"] in sm.get("raw_text", "")
                            and [name(r["league"], sm[k]) for k in ("home_team", "away_team")] ==
                                [name(r["league"], r[k]) for k in ("home", "away")]
                            and re.search(r"MatchID="+re.escape(e["match_id"])+r"(?:&|$)",
                                          sm.get("history_url", ""))
                            and sm.get("status") in ("已结束", "完", "finished")):
                    source_days.add(sd["date"])
            assert source_days == {r["date"]}
        else:
            assert s["match_date"] == r["date"]
        assert [name(league, s[k]) for k in ("home_team", "away_team")] == [
            name(league, r[k]) for k in ("home", "away")]
        clock = native_time(r["kickoff"]).astimezone(BEIJING).strftime("%H:%M")
        assert e["native_clock"] == clock
        assert not s.get("match_time") or s["match_time"] == clock
        assert str(s["match_id"]) == e["match_id"]
        matched = 0
        for receipt in e["schedule_evidence"]:
            p = Path(receipt["path"])
            assert hashlib.sha256(p.read_bytes()).hexdigest() == receipt["sha256"]
            d = read(p)
            m = receipt["match"]
            assert m in d["matches"]
            if receipt["identity"]:
                assert d["date"] == r["date"] and d["league_code"] == league
                assert str(m["match_id"]) == e["match_id"]
                assert [name(league, m[k]) for k in ("home_team", "away_team")] == [
                    name(league, r[k]) for k in ("home", "away")]
                assert [m["home_score"], m["away_score"]] == r["goals"]
                matched += 1
        assert matched
        euro, asian, totals = [s[k] for k in ("欧赔", "亚值", "大小球")]
        def probability(v):
            p = np.array([1/v[k] for k in ("home", "draw", "away")])
            return p/p.sum()
        mp = probability(euro["final"])
        initial = euro.get("initial") or {}
        change = mp-probability(initial) if all(initial.get(k, 0) > 0
                                               for k in ("home", "draw", "away")) else [np.nan]*3
        af, ai = asian["final"], asian.get("initial") or {}
        tf, ti = totals["final"], totals.get("initial") or {}
        ah = af.get("handicap_value")
        ah = float(ah) if isinstance(ah, (int, float)) else np.nan
        ou = tf.get("line")
        ou = float(ou) if isinstance(ou, (int, float)) else np.nan
        ahi = ai.get("handicap_value")
        oui = ti.get("line")
        companies = [probability(c["final"]) for c in euro.get("companies") or []
                     if all((c.get("final") or {}).get(k, 0) > 0 for k in ("home", "draw", "away"))]
        dispersion = np.std(companies, axis=0) if companies else [np.nan]*3
        vector = [*mp, *change, ah, ah-ahi if isinstance(ahi, (float, int)) else np.nan,
                  ou, ou-oui if isinstance(oui, (float, int)) else np.nan,
                  *dispersion, abs(mp[0]-mp[2]), mp[1]/max(mp[0], mp[2])]
        np.testing.assert_allclose(vector, r["market_features"], equal_nan=True, atol=1e-12)
        np.testing.assert_allclose(mp, r["arms"]["market"], atol=1e-12)
    print(len(ids), "old market independent identity and arithmetic PASS", flush=True)
    return len(ids)


def verify_states(source, expanded):
    old = read(source/"features.json")
    new = read(expanded/"features.json")
    assert len(old) == len(new)
    byid = {r["id"]: r for r in old}
    for r in new:
        original = byid[r["id"]]
        for k, v in original.items():
            if k != "style_features":
                np.testing.assert_equal(r[k], v)
        dependencies, parts = set(), []
        for team in (r["home_id"], r["away_id"]):
            past = []
            for q in old:
                delta = (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days
                if q["league"] == r["league"] and team in (q["home_id"], q["away_id"]) and (
                    delta >= (2 if r["season"] == "2025" else 1)):
                    side = int(q["away_id"] == team)
                    past.append((q, side))
            past.sort(key=lambda pair: (pair[0]["date"], pair[0]["id"]))
            past = past[-20:]
            values = []
            for q, side in past:
                dependencies.add(q["id"])
                p = list(q["arms"]["market"])
                truth = [float(q["label"] == i) for i in range(3)]
                if side:
                    p, truth = p[::-1], truth[::-1]
                errors = [t-v for t, v in zip(truth, p)]
                ah = q["market_features"][6]*(1 if side == 0 else -1)
                ou = q["market_features"][8]
                values.append(errors+[3*errors[0]+errors[1],
                    q["goals"][side]-q["goals"][1-side]+ah,
                    sum(q["goals"])-ou, errors[0]*(1-p[0])])
            if not values:
                parts.append(np.zeros(30))
                continue
            n = len(values)
            means, recent, trends, volatility = [], [], [], []
            coverage = 0
            for c in range(7):
                known = [(i, v[c]) for i, v in enumerate(values) if np.isfinite(v[c])]
                coverage += len(known)
                mean = sum(v for _, v in known)/(len(known)+5)
                means.append(mean)
                recent_known = [v[c] for v in values[-3:] if np.isfinite(v[c])]
                recent.append(sum(recent_known)/(len(recent_known)+3)-mean)
                short = sum(.8**(n-1-i)*v for i, v in known)/(
                    sum(.8**(n-1-i) for i, _ in known)+3)
                long = sum(.96**(n-1-i)*v for i, v in known)/(
                    sum(.96**(n-1-i) for i, _ in known)+3)
                trends.append(short-long)
                volatility.append((sum(v*v for _, v in known)/(len(known)+5))**.5)
            parts.append(np.array(means+recent+trends+volatility+[n/20, coverage/(n*7)]))
        v = np.r_[parts[0]-parts[1], (parts[0]+parts[1])/2]
        np.testing.assert_allclose(v, r["expectation_features"], atol=1e-12, rtol=0)
        np.testing.assert_allclose(original["style_features"]+v.tolist(),
                                   r["style_features"], atol=1e-12)
        assert sorted(dependencies) == r["expectation_dependency_ids"]
    print(len(new), "independent expectation scalar and cutoff PASS", flush=True)


def verify_round(path, predictor=fit_predict, feature_source=None, neighbor_receipts=False):
    check_hashes(path/"source_hashes.json")
    rows, folds, summary, policy = [
        read(path/(n+".json")) for n in ("predictions", "folds", "summary", "policy")]
    features = read((feature_source or path)/"features.json")
    assert len(rows) == 258 and len(folds) == 88 and len({r["id"] for r in rows}) == 258
    for arm, expected in summary["overall"].items():
        probs = np.array([r["arms"][arm] for r in rows])
        y = np.array([r["label"] for r in rows])
        assert np.isfinite(probs).all() and (probs > 0).all()
        np.testing.assert_allclose(probs.sum(axis=1), 1., atol=1e-12)
        pred = probs.argmax(axis=1)
        matrix = [[sum((y == a)&(pred == b)) for b in range(3)] for a in range(3)]
        assert matrix == expected["confusion_actual_rows"]
        hits = int((pred == y).sum())
        assert hits == expected["hits"] and round(hits/258*100, 4) == expected["accuracy"]
        nll = float(-np.log(probs[np.arange(258), y]).mean())
        brier = float(((probs-np.eye(3)[y])**2).sum(axis=1).mean())
        assert round(nll, 6) == expected["nll"] and round(brier, 6) == expected["brier"]
    fi = {r["id"]: r for r in features}
    refits = 0
    probes = []
    for fold in folds:
        day, league = fold["date"], fold["league"]
        past = [r for r in features if r["league"] == league and r["date"] < day]
        assert [r["id"] for r in past] == fold["training_ids"]
        targets = [r for r in rows if r["league"] == league and r["date"] == day]
        ft = [fi[r["id"]] for r in targets]
        for name, spec in policy["specs"].items():
            fitted = predictor(past, ft, spec)
            if neighbor_receipts:
                p, receipts = fitted
                assert receipts == fold["neighbors"][name]
                for row, info in zip(ft, receipts):
                    weight = np.array(info["weights"])
                    residual = np.array([
                        np.eye(3)[fi[mid]["label"]]-np.array(fi[mid]["arms"]["market"])
                        for mid in info["neighbor_ids"]])
                    assert all(fi[mid]["date"] < day and fi[mid]["league"] == league
                               for mid in info["neighbor_ids"])
                    correction = (weight[:, None]*residual).sum(axis=0)/(sum(weight)+spec[2])
                    effective = sum(weight)**2/sum(weight**2)
                    if effective < 8:
                        correction *= effective/8
                    np.testing.assert_allclose(correction, info["residual"], atol=1e-12)
                    independent = np.maximum(.01, np.array(row["arms"]["market"])+
                                              np.clip(correction, -.3, .3))
                    np.testing.assert_allclose(independent/independent.sum(),
                                               p[receipts.index(info)], atol=1e-12)
            else:
                p = fitted
            refits += 1
            np.testing.assert_allclose(p, [r["arms"][name] for r in targets], atol=1e-11, rtol=0)
            for j, row in enumerate(targets):
                best = row["arms"]["round13_best"]
                cond = np.array(p[j])[[0, 2]]/sum(np.array(p[j])[[0, 2]])
                np.testing.assert_allclose(
                    [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]],
                    row["arms"][name+"_old_draw"], atol=1e-11)
                cond = np.array(best)[[0, 2]]/sum(np.array(best)[[0, 2]])
                np.testing.assert_allclose([(1-p[j][1])*cond[0], p[j][1], (1-p[j][1])*cond[1]],
                    row["arms"][name+"_old_direction"], atol=1e-11)
                if name+"_blend50" in row["arms"]:
                    np.testing.assert_allclose(.5*np.array(p[j])+.5*np.array(row["arms"]["market"]),
                        row["arms"][name+"_blend50"], atol=1e-11)
        if league not in probes:
            spec = next(iter(policy["specs"].values()))
            mutated = [{**r, "label": (r["label"]+1)%3, "goals": [77, 88], "xg": [99., 99.]}
                       for r in ft]
            base, changed = predictor(past, ft, spec), predictor(past, mutated, spec)
            if neighbor_receipts:
                base, changed = base[0], changed[0]
            np.testing.assert_allclose(base, changed, atol=1e-12)
            probes.append(league)
        print(path.name, day, league, "refit PASS", flush=True)
    return {"status": "PASS", "samples": 258, "folds": 88, "arms": len(summary["overall"]),
            "refits": refits, "target_score_pollution": probes}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("old", "source", "round29", "round30", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    old_count = verify_old(Path(a.old), Path(a.source))
    verify_states(Path(a.round29), Path(a.round30))
    results = {"old_market_rows": old_count,
               "expectation_scalar_rows": len(read(Path(a.round30)/"features.json")),
               "round29": verify_round(Path(a.round29)), "round30": verify_round(Path(a.round30)),
               "scope": "postmatch_refetch_research"}
    output = Path(a.output)
    assert not output.exists()
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(results, ensure_ascii=False, indent=2))
