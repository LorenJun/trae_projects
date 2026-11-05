"""第139轮1433条真实市场偏置、原文身份及冻结暴露特征预检；不拟合。"""
import ast
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from domain.direction_market_cohort import reparse_asian
from domain.market_quality import assess_full_real_market
from scripts.research_native_walkforward import native_time, BEIJING
from scripts.research_change_market_residual import snapshot_index
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback

FOLDER = WORK/"change_direction_round139_2026-11-01"
RECEIPT = WORK/"change_direction_round139_input_verification_2026-11-01.json"


def aliases():
    maps = {}
    for file, variable in (("sync_other_leagues_players_from_understat.py", "LEAGUES"),
            ("enrich_premier_league_players_from_live_stats.py", "TEAM_EN_TO_CN")):
        for node in ast.parse((ROOT/file).read_text()).body:
            targets = node.targets if isinstance(node, ast.Assign) else (
                [node.target] if isinstance(node, ast.AnnAssign) else [])
            if any(isinstance(t, ast.Name) and t.id == variable for t in targets):
                value = ast.literal_eval(node.value)
                if variable == "LEAGUES":
                    maps.update({l: c["team_map"] for l, c in value.items()})
                else:
                    maps["premier_league"].update(value)
    groups = load(ROOT/"okooo_team_aliases.json")

    def name(league, text):
        text = maps[league].get(text, text)
        matches = [c for c, ns in groups[league].items() if text in [c]+ns]
        assert len(matches) <= 1
        return matches[0] if matches else text
    return name


def assemble():
    feature = load(WORK/"change_direction_round138_2026-11-01/features.json")
    fi = {r["id"]: r for r in feature}
    priced = load(WORK/"change_direction_round39_2026-10-31/features.json")
    rows = [{**fi[r["id"]], "arms": {"market": r["arms"]["market"]}} for r in priced]
    assert len(rows) == len({r["id"] for r in rows}) == 1433
    return rows


def execute():
    assert not RECEIPT.exists() and not FOLDER.exists() and FOLDER.parent.is_dir()
    final = WORK/"change_direction_round138_final_audit_2026-11-01.json"
    frozen = load(final)
    assert frozen["status"] == "PASS_FINAL_READBACK"
    hashes = {**frozen["source_hashes"], str(final): digest(final)}
    feature_receipt = WORK/"change_direction_round138_feature_verification_2026-11-01.json"
    fr = load(feature_receipt)
    assert fr["status"] == "PASS_PREFIT_INDEPENDENT"
    assert fr["raw_leaves"] == 2156 and fr["feature_rows"] == 1867
    hashes.update(fr["source_hashes"])
    hashes[str(feature_receipt)] = digest(feature_receipt)
    priced_folder = WORK/"change_direction_round39_2026-10-31"
    hashes.update(load(priced_folder/"source_hashes.json"))
    paths = [priced_folder/"features.json", priced_folder/"source_hashes.json",
        WORK/"change_direction_round95_2026-10-31/oof.json",
        WORK/"direction_market_repair_2026-10-31/verified/predictions.json",
        WORK/"change_direction_round138_2026-11-01/features.json",
        WORK/"change_direction_round138_2026-11-01/predictions.json",
        WORK/"change_direction_round139_preregistration_2026-11-01.md",
        Path(__file__).resolve(), ROOT/"domain/direction_market_cohort.py",
        ROOT/"domain/market_quality.py", ROOT/"scripts/research_change_market_residual.py",
        ROOT/"scripts/research_native_walkforward.py", ROOT/"okooo_team_aliases.json",
        ROOT/"sync_other_leagues_players_from_understat.py",
        ROOT/"enrich_premier_league_players_from_live_stats.py"]
    hashes.update({str(p): digest(p) for p in paths})
    hashes_readback(hashes)
    archives = [Path(p) for p in hashes if p.endswith("audited_inputs.json.gz")]
    assert len(archives) == 1
    archive = snapshot_index(archives[0])
    priced = load(priced_folder/"features.json")
    legacy = {r["id"]: r for r in load(paths[2])}
    bindings = {r["id"]: r for r in load(paths[3])}
    targets = {r["id"]: r for r in load(paths[5])}
    rows = assemble()
    assert set(legacy) == {r["id"] for r in rows}
    name = aliases()
    checked, max_error = [], 0.
    for q, p in zip(rows, priced):
        ident, e = q["id"], p["market_evidence"]
        old = legacy[ident]
        for k in ("date", "league", "season", "label", "goals"):
            assert q[k] == p[k] == old[k], (ident, k)
        for k in ("home_id", "away_id", "kickoff", "home", "away"):
            assert q[k] == p[k], (ident, k)
        if "path" in e:
            assert digest(e["path"]) == e["sha256"]
            raw = load(Path(e["path"]))
        else:
            raw = archive[e["canonical_snapshot_sha256"]]
            b = bindings[ident]
            assert all(b[k] == q[k] for k in
                ("date", "league", "home_id", "away_id", "goals"))
            assert b["market_binding"]["snapshot_sha256"] == e["canonical_snapshot_sha256"]
            assert str(raw["match_id"]) == str(b["market_binding"]["match_id"])
        snapshot, _ = reparse_asian(raw)
        canonical = hashlib.sha256(json.dumps(snapshot, sort_keys=True,
            ensure_ascii=False).encode()).hexdigest()
        if e.get("canonical_snapshot_sha256"):
            assert hashlib.sha256(json.dumps(raw, sort_keys=True,
                ensure_ascii=False).encode()).hexdigest() == e["canonical_snapshot_sha256"]
        expected_canonical = p.get("canonical_repaired_snapshot_sha256")
        if expected_canonical:
            assert canonical == expected_canonical, ident
        if ident in bindings:
            b = bindings[ident]
            assert all(b[k] == q[k] for k in
                ("date", "league", "home_id", "away_id", "goals"))
            assert str(snapshot["match_id"]) == str(b["market_binding"]["match_id"])
            np.testing.assert_allclose(q["arms"]["market"],
                b["market_binding"]["market_prob"], atol=1e-12, rtol=0)
        gate = assess_full_real_market(snapshot)
        assert gate["passed"] and not gate["missing_markets"], (ident, gate)
        assert [name(q["league"], snapshot[k]) for k in ("home_team", "away_team")] == [
            name(q["league"], q[k]) for k in ("home", "away")], ident
        clock = native_time(q["kickoff"]).astimezone(BEIJING)
        assert clock.strftime("%Y-%m-%d") == q["date"], ident
        time_text = str(snapshot.get("match_time") or "")
        clocks = re.findall(r"(?<!\d)(?:[01]\d|2[0-3]):[0-5]\d(?!\d)", time_text)
        assert not time_text or clocks == [clock.strftime("%H:%M")], (
            ident, time_text, clock.isoformat())
        if "path" in e and e.get("schedule_evidence"):
            assert e["native_id"] == ident and e["native_team_ids"] == [q["home_id"], q["away_id"]]
            assert e["binding_date"] == q["date"]
            assert str(snapshot["match_id"]) == str(e["match_id"])
            matched = 0
            for evidence in e["schedule_evidence"]:
                assert digest(evidence["path"]) == evidence["sha256"]
                schedule = load(Path(evidence["path"]))
                m = evidence["match"]
                assert m in schedule["matches"]
                if evidence["identity"]:
                    assert schedule["date"] == q["date"] and schedule["league_code"] == q["league"]
                    assert str(m["match_id"]) == str(snapshot["match_id"])
                    assert [name(q["league"], m[k]) for k in ("home_team", "away_team")] == [
                        name(q["league"], q[k]) for k in ("home", "away")]
                    assert [m["home_score"], m["away_score"]] == q["goals"]
                    matched += 1
            assert matched
        else:
            assert snapshot["match_date"] == q["date"], ident
        values = [float(snapshot["欧赔"]["final"][k]) for k in ("home", "draw", "away")]
        assert all(math.isfinite(v) and v > 1 for v in values)
        inv = [1/v for v in values]
        probability = [v/math.fsum(inv) for v in inv]
        references = [q["arms"]["market"], old["arms"]["market"], p["market_features"][:3]]
        if ident in targets:
            references.append(targets[ident]["arms"]["market"])
        for reference in references:
            error = max(abs(a-b) for a, b in zip(probability, reference))
            assert error < 1e-12, (ident, probability, reference)
            max_error = max(max_error, error)
        checked.append({"id": ident, "date": q["date"], "league": q["league"],
            "match_id": str(snapshot["match_id"]), "euro_final": values,
            "probability": probability, "canonical_sha256": canonical, "gate": gate,
            "postmatch_research_not_online_availability": True})
    assert len(targets) == 258 and set(targets) <= {r["id"] for r in rows}
    assert Counter(r["season"] for r in rows) == {"2025": 1175, "2026": 258}
    hashes_readback(hashes)
    FOLDER.mkdir()
    save(FOLDER/"features.json", rows)
    save(FOLDER/"market_checks.json", checked)
    save(FOLDER/"source_hashes.json", hashes)
    hashes.update({str(FOLDER/(n+".json")): digest(FOLDER/(n+".json"))
        for n in ("features", "market_checks", "source_hashes")})
    save(RECEIPT, {"status": "PASS_PREFIT_INDEPENDENT", "no_real_model_fit": True,
        "priced_rows": 1433, "target_rows": 258, "raw_leaves_rechecked": 2156,
        "feature_rows_rechecked": 1867, "max_market_error": max_error,
        "league_counts": dict(Counter(r["league"] for r in rows)),
        "source_hashes": hashes, "production_activation": False})
    print("INPUT139_PASS", len(rows), max_error, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
