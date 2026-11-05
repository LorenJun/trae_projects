"""独立复读143/144最终来源、报告表行及全队列继承；不重跑拟合。"""
import argparse
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_tree_core import library_sources


def verify(round_number):
    assert round_number in (143, 144)
    new_count, total, refits = (12, 198, 352) if round_number == 143 else (24, 222, 704)
    prefix = "market_tree143_" if round_number == 143 else "market_chronotree144_"
    folder = WORK/f"change_direction_round{round_number}_2026-11-01"
    final_path = WORK/f"change_direction_round{round_number}_final_audit_2026-11-01.json"
    report_path = WORK/f"change_direction_round{round_number}_method_2026-11-01.md"
    vpath = WORK/f"change_direction_round{round_number}_verification_2026-11-01.json"
    mpath = WORK/f"change_direction_round{round_number}_metrics_2026-11-01.json"
    rpath = WORK/f"change_direction_round{round_number}_day_risk_audit_2026-11-01.json"
    state_path = WORK/f"change_direction_round{round_number}_pipeline_2026-11-01.json"
    out = WORK/f"change_direction_round{round_number}_report_readback_2026-11-01.json"
    assert not out.exists()
    final, v, m, r = (load(p) for p in (final_path, vpath, mpath, rpath))
    assert final["status"] == "PASS_FINAL_READBACK"
    assert v["status"] == m["status"] == "PASS"
    assert r["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    assert load(state_path)["status"] == "PASS" and load(state_path)["stage"] == "complete"
    assert v["refits"] == v["target_pollution_checks"] == refits
    assert m["independent_probability_metric_groups"] == total*8
    assert r["independent_scalar_metric_groups"] == total*8
    hashes = dict(final["source_hashes"])
    hashes_readback(hashes)
    for key, value in library_sources().items():
        assert hashes[key] == value
    rows, summary = load(folder/"predictions.json"), load(folder/"summary.json")
    assert len(rows) == len({a["id"] for a in rows}) == 258
    names = list(summary["overall"])
    new = [name for name in names if name.startswith(prefix)]
    assert len(names) == total and len(new) == new_count
    prior = {a["id"]: a for a in load(
        WORK/f"change_direction_round{round_number-1}_2026-11-01/predictions.json")}
    assert set(prior) == {a["id"] for a in rows}
    for row in rows:
        assert len(row["arms"]) == total and set(row["arms"]) == set(names)
        assert all(row["arms"][name] == value for name, value in prior[row["id"]]["arms"].items())
        assert summary["overall"] and all(row[k] == prior[row["id"]][k] for k in
            ("date", "league", "label", "goals", "home", "away"))
    detail = r["rounds"][str(round_number)]
    assert detail["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    text = report_path.read_text()
    # New-model table is identified by exact arm name and seven numeric columns.
    parsed = {}
    for line in text.splitlines():
        cols = [part.strip() for part in line.split("|")[1:-1]]
        if len(cols) == 7 and cols[0] in new:
            assert cols[0] not in parsed
            parsed[cols[0]] = cols[1:]
    assert set(parsed) == set(new)
    for name in new:
        q = metrics(rows, name)
        assert q == summary["overall"][name]
        a = parsed[name]
        d = detail["overall"]["all"][name]
        high = d["high_confidence_errors"]["0.7"]
        assert a == [str(q["hits"]), f"{q['accuracy']:.4f}", f"{q['nll']:.6f}",
            f"{q['brier']:.6f}", f"{d['ece10_descriptive']:.6f}",
            f"{high['errors']}/{high['samples']}"]
    research = (WORK/"change_direction_research_2026-10-31.md").read_text()
    block = f"<!-- trend-round{round_number}:start -->\n"+text+(
        f"\n<!-- trend-round{round_number}:end -->")
    assert research.count(f"<!-- trend-round{round_number}:start -->") == 1 and block in research
    best = max(summary["overall"][n]["hits"] for n in new)
    historical = max(summary["overall"][n]["hits"] for n in names if n not in new)
    assert final["candidate_best_hits"] == best and final["historical_best_hits"] == historical
    assert final["full_target_denominator"] == 258 and final["goal_required_hits"] == 168
    assert final["goal_achieved"] == (max(best, historical) >= 168)
    assert final["untouched_holdout"] is False and final["production_activation"] is False
    for p in (final_path, vpath, mpath, rpath, state_path, Path(__file__).resolve()):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    save(out, {"status": "PASS_REPORT_AND_FINAL_SOURCE_READBACK", "round": round_number,
        "report_rows": new_count, "full_target_denominator": 258, "inherited_arms_preserved": total-new_count,
        "candidate_best_hits": best, "historical_best_hits": historical,
        "sources_rechecked": len(hashes), "source_hashes": hashes,
        "scope": "report_artifact_integrity_not_additional_refitting",
        "production_activation": False})
    print("REPORT_FINAL_READBACK_PASS", round_number, best, historical, len(hashes), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round", type=int, required=True, choices=(143, 144))
    args = parser.parse_args()
    verify(args.round)
