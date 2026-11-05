"""Causal perturbation and output-contract checks against actual research inputs."""

import argparse
import copy
import json
from pathlib import Path

import research_draw_changes as research
from domain.draw_research import (draw_observation, historical_features,
                                  history_from_fixtures, market_features)
from domain.actuarial_calibration import actuarial_display
from scripts.build_league_daily_html import render_card
from result_manager import ResultManager
from feishu_enhanced_cards import FeishuEnhancedCardBuilder
from feishu_card_sender import FeishuCardBuilder


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows, _, _, _ = research.build_rows(args.source, args.output, "2026-10-28", False)
    checks = []
    for league in research.LEAGUES:
        lr = [r for r in rows if r["league"] == league]
        original, _ = research.walk(lr)
        # Use an actual validation date, so the check cannot pass on an empty warmup prefix.
        days = sorted({r["date"] for r in original})
        cutoff = days[len(days)//2]
        altered = copy.deepcopy(lr)
        for r in altered:
            if r["date"] >= cutoff:
                r["y"] = (r["y"]+1) % 3
        changed, _ = research.walk(altered)
        def prefix(rs):
            return [{k: r[k] for k in research.ARM_FEATURES} for r in rs if r["date"] <= cutoff]
        assert prefix(original) == prefix(changed) and prefix(original)
        checks.append({"league": league, "check": "same_day_future_labels",
                       "predictions_unchanged": len(prefix(original))})
        for r in lr:
            for group in r["history_audit"].values():
                for summary in group.values():
                    if summary:
                        assert summary["last_date"] < r["date"]
        checks.append({"league": league, "check": "all_history_cutoffs", "rows": len(lr)})
        fixtures = [{"date": r["date"], "home": r["home"], "away": r["away"],
                     "hg": r["hg"], "ag": r["ag"], "xh": 1.2, "xa": 1.1} for r in lr]
        history = history_from_fixtures(fixtures)
        target = next(r for r in lr if r["date"] == cutoff)
        before = historical_features(history, history, target["home"], target["away"], cutoff)
        mutated = copy.deepcopy(history)
        for hs in mutated.values():
            for h in hs:
                if h["date"] >= cutoff:
                    h.update(gf=99, ga=0, xf=99, xa=0)
        assert historical_features(mutated, mutated, target["home"], target["away"], cutoff) == before
        checks.append({"league": league, "check": "same_day_future_goal_xg_history"})
    jobs = research.load(args.source/"inputs/audited_inputs.json.gz")["jobs"]
    snapshot = copy.deepcopy(next(j["after"] for j in jobs if j["record"]["prematch_capture"]
                                 and j["record"]["after_gate"]["passed"]))
    before = copy.deepcopy(snapshot)
    o = draw_observation(snapshot, league_code="la_liga")
    assert snapshot == before and o["applied"] is False
    checks.append({"check": "observation_read_only"})
    invalid = copy.deepcopy(snapshot)
    invalid["欧赔"]["final"]["draw"] = float("nan")
    assert not draw_observation(invalid)["available"]
    checks.append({"check": "invalid_quotes_blocked"})
    moved = copy.deepcopy(snapshot)
    for block, key in ((moved["亚值"], "handicap_value"), (moved["大小球"], "line")):
        for r in block.get("companies", []):
            if r.get("initial") and r.get("final"):
                r["initial"][key], r["final"][key] = 0, 1
                r["initial"]["format"] = r["final"]["format"] = "decimal"
    _, f, _ = market_features(moved)
    assert f["under_support_change"] is None and f["asian_home_support_change"] is None
    checks.append({"check": "changed_line_water_excluded"})
    o["signals"] = ["低总球盘口且主客概率均衡"]
    p = {"home_team": "主队", "away_team": "客队", "match_date": "2026-10-29",
         "match_time": "03:00", "prediction": "主胜", "confidence": .4,
         "all_probabilities": {"主胜": .4, "平局": .3, "客胜": .3},
         "final_probabilities": {"home_win": .4, "draw": .3, "away_win": .3},
         "top_scores": [["1-0", .12], ["1-1", .11], ["0-0", .1]],
         "over_under": {"line": 2.5, "over": .5, "under": .5},
         "draw_condition_observation": o}
    assert "防平观察" in actuarial_display(p)
    assert "重要提示" in actuarial_display(p)
    assert "防平观察" in render_card("la_liga", p, "03:00", None)
    for builder, method in ((FeishuEnhancedCardBuilder, "build_enhanced_prediction_card"),
                             (FeishuCardBuilder, "build_prediction_card")):
        card = getattr(builder, method)(match_date="2026-10-29", league_name="西甲", matches=[p])
        assert "防平观察" in json.dumps(card, ensure_ascii=False)
    frozen = ResultManager._prediction_version_snapshot(p)
    assert frozen["draw_condition_observation"] == o
    checks.append({"check": "text_html_both_cards_and_frozen_archive"})
    metrics = research.load(args.output/"metrics.json")
    assert metrics["input_hashes_unchanged"]
    for path, sha in metrics["input_sha256"].items():
        assert research.digest(path) == sha
    checks.append({"check": "research_input_hashes_unchanged"})
    result = {"passed": True, "check_n": len(checks), "checks": checks}
    (args.output/"verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
