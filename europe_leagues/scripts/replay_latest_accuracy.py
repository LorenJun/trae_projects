"""Repeat the current formal CLI on audited historical inputs, without network or writeback.

This is a dated reconstruction, not certified prospective performance. Frozen prices and
the original audit remain immutable; the output records the executing code and source hashes.
"""
import os
os.environ.update(PYTHONDONTWRITEBYTECODE="1", ENABLE_PREDICTION_CACHE="0",
                  OKOOO_REFRESH_LIVE="0", ENABLE_TEAM_CONTEXT="0")
import argparse
import copy
import csv
import gzip
import hashlib
import json
import logging
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime
from types import MethodType, SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LEAGUES = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def dump(path, value):
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, default=str)


def source_files():
    paths = []
    for pattern in ("config/*.json", "data/*.json", "*/teams_*.md", "*/players/*.json",
                    "*/team_xg_understat.json", "*/season_fixtures_understat.json",
                    "*/analysis/odds/*_odds.json", "okooo_team_aliases.json"):
        paths.extend(ROOT.glob(pattern))
    paths.append(ROOT/".okooo-scraper/runtime/prediction_archive.json")
    return sorted(set(p for p in paths if p.is_file()))


def code_files():
    return sorted(p for p in ROOT.rglob("*.py")
                  if not p.name.startswith("test_")
                  and not any(x in p.parts for x in ("venv_browser", ".venv", "__pycache__", ".cleanup_archive")))


def worker(args):
    logging.disable(logging.CRITICAL)
    if args.candidate_arbitration:
        from domain.candidate_arbitration import CandidateArbitrationLedger
        import domain.inference as inference_module
        inference_module.AdjustmentLedger = CandidateArbitrationLedger
    from app import cli
    from collectors.aliasing import normalize_team_name
    from domain.predictor import DomainPredictor
    from domain.review_bias import ReviewBiasService
    from domain.league_strategies import LeagueStrategyRegistry
    from domain.market_quality import assess_full_real_market
    from result_manager import ResultManager
    inputs = load(args.inputs)
    jobs = [j for j in inputs["jobs"] if j["record"]["league"] == args.league]
    if args.limit:
        jobs = jobs[:args.limit]
    hashes = {str(p.relative_to(ROOT)): sha(p) for p in source_files()}
    with tempfile.TemporaryDirectory(prefix="dated-formal-replay-") as temp:
        # paths.memory_file is base.parent/MEMORY.md; isolate the entire project,
        # so another test's /tmp/MEMORY.md can never enter historical retrieval.
        base = Path(temp)/"europe_leagues"
        base.mkdir()
        for relative in hashes:
            dest = base/relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT/relative, dest)
        runtime = base/".okooo-scraper/runtime"
        runtime.mkdir(parents=True, exist_ok=True)
        # Only original certified freezes are eligible for learning. Never feed replay outputs back.
        archive = {e["match_id"]: {**e, "prematch_prediction": v, "full_prediction": {}}
                   for e, v in inputs.get("certified", [])}
        archive_path = runtime/"prediction_archive.json"
        archive_path.write_text(json.dumps(archive, ensure_ascii=False))
        archive_hash = sha(archive_path)
        if args.draw_model_reconstruction:
            # Explicit historical counterfactual in isolated copies only. The production
            # availability dates remain intact; this cannot certify prospective gains.
            for name in ("draw_market_model.json", "draw_market_training_2026-27.json"):
                path = base/"config"/name
                config = json.loads(path.read_text())
                config["available_from"] = min(j["record"]["date"] for j in jobs)
                path.write_text(json.dumps(config, ensure_ascii=False))
        if args.draw_model_arm == "market":
            path = base/"config/draw_market_model.json"
            config = json.loads(path.read_text())
            config.update(joint_model_enabled=False, adjustment_leagues=["la_liga"])
            path.write_text(json.dumps(config, ensure_ascii=False))
        for strategy in LeagueStrategyRegistry._strategies.values():
            for obj in (strategy, getattr(strategy, "config_loader", None)):
                if obj is not None and hasattr(obj, "review_bias_service"):
                    obj.review_bias_service = ReviewBiasService({}, str(base))
        facade = DomainPredictor(str(base))
        predictor = facade._predictor
        intervention = {
            "disabled_model": args.disable_model,
            "disabled_source": args.disable_source,
            "candidate_arbitration": args.candidate_arbitration,
            "evaluation_only": True,
        }
        if args.disable_model:
            fusion = predictor.model_fusion
            native_predict = fusion.predict

            def ablated_predict(*pos, **kw):
                weights = dict(fusion.model_weights)
                weights[args.disable_model] = 0.0
                fusion.set_model_weights(weights)
                result = native_predict(*pos, **kw)
                assert args.disable_model not in result["component_audit"]["active_components"]
                return result

            fusion.predict = ablated_predict
        if args.disable_source:
            from domain.adjustment_ledger import AdjustmentLedger
            native_apply = AdjustmentLedger.apply
            native_decision = AdjustmentLedger.arbitrate_decision

            def ablated_apply(ledger, **kw):
                disabled = kw["source_group"] == args.disable_source
                if disabled:
                    kw["candidate"] = dict(ledger.current)
                value, entry = native_apply(ledger, **kw)
                if disabled:
                    entry["reason"] = "research_source_disabled"
                return value, entry

            def ablated_decision(ledger, **kw):
                disabled = kw["source_group"] == args.disable_source
                if disabled:
                    kw["candidate_top"] = ledger.decision_top
                value, entry = native_decision(ledger, **kw)
                if disabled:
                    entry["reason"] = "research_source_disabled"
                return value, entry

            AdjustmentLedger.apply = ablated_apply
            AdjustmentLedger.arbitrate_decision = ablated_decision
        predictor.weight_adjuster.history_file = str(runtime/"accuracy_stats.json")
        predictor.weight_adjuster.accuracy_history = {}
        manager = ResultManager(str(base))
        facts = list(manager._iter_teams_rows())
        active = {}

        def table(engine, league):
            result = {}
            for row in facts:
                score = manager._parse_completed_score(row["score_text"])
                if row["league"] != league or row["match_date"] >= active["date"] or not score:
                    continue
                for team, gf, ga in ((row["home_team"], *score),
                                     (row["away_team"], score[1], score[0])):
                    team = normalize_team_name(league, team, inputs["aliases"])
                    item = result.setdefault(team, dict(team=team, played=0, wins=0, draws=0,
                        losses=0, gf=0, ga=0, gd=0, points=0))
                    item["played"] += 1
                    item["gf"] += gf
                    item["ga"] += ga
                    item["gd"] = item["gf"]-item["ga"]
                    item["wins"] += gf > ga
                    item["draws"] += gf == ga
                    item["losses"] += gf < ga
                    item["points"] += 3 if gf > ga else int(gf == ga)
            for rank, item in enumerate(sorted(result.values(),
                    key=lambda r: (-r["points"], -r["gd"], -r["gf"])), 1):
                item["rank"] = rank
            return result

        predictor.match_intelligence_engine._load_league_table = MethodType(
            table, predictor.match_intelligence_engine)
        predictor.live_refresh_service.hydrate_existing_snapshot_odds = lambda **kw: kw["current_odds"]
        native = facade.predict_match

        def injected(**kw):
            kw.update(current_odds=copy.deepcopy(active["market"]), force_refresh_odds=False)
            kw["analysis_context"]["as_of_date"] = active["date"]
            assert kw["persist"] is False
            return native(**kw)

        facade.predict_match = injected
        import domain.predictor as module
        module.DomainPredictor = lambda: facade
        emitted = {}
        cli.emit_response = lambda payload, as_json=False: emitted.update(payload=payload)
        service = predictor.inference_service
        native_run = service.run
        captured = {}

        def capture(**kw):
            core = native_run(**kw)
            captured["core"] = copy.deepcopy({k: core.get(k) for k in (
                "main_prediction", "final_probabilities", "top_scores", "over_under",
                "home_lambda", "away_lambda", "fusion_result")})
            return core

        service.run = capture

        def no_network(*unused, **kwargs):
            raise RuntimeError("Historical replay prohibits network access")

        socket.socket.connect = no_network
        socket.create_connection = no_network
        matches, failures = [], []
        for i, job in enumerate(jobs, 1):
            record = job["record"]
            active.update(date=record["date"], market=job["after"])
            captured.clear()
            emitted.clear()
            try:
                cli.run_openclaw_predict_match(SimpleNamespace(
                    home_team=record["home"], away_team=record["away"], league=args.league,
                    date=record["date"], match_id=record.get("external_match_id") or record["match_id"],
                    match_time=record.get("match_time") or "", context_file="", json=True, no_write=True))
                response = emitted["payload"]
                result = response["data"]
                context = (result.get("realtime") or {}).get("context_applied") or {}
                assert result["persisted"]["enabled"] is False
                assert result["market_quality_gate"]["passed"] == assess_full_real_market(job["after"])["passed"]
                for form in (context.get("ewma_form") or {}).values():
                    assert all(r["date"] < record["date"] for r in form.get("recent_matches") or [])
                shadow = context.get("conditional_outcome") or {}
                if shadow.get("training_max_date"):
                    assert shadow["training_max_date"] < record["date"]
                if result["market_quality_gate"]["passed"]:
                    assert captured.get("core"), "qualified replay did not execute inference"
                matches.append({"record": record, "arms": {"after": {
                    "core": captured.get("core", {}), "formal": {k: result.get(k) for k in (
                        "prediction", "final_probabilities", "top_scores", "over_under",
                        "market_quality_gate", "blocked_reason", "persisted")},
                    "context_audit": context, "cli_command": response["command"]}}})
            except Exception as exc:
                failures.append({"match_id": record["match_id"], "error": str(exc),
                                 "traceback": traceback.format_exc()})
            if i % 10 == 0 or i == len(jobs):
                print("REPLAY", args.league, i, len(jobs), "failures", len(failures), flush=True)
        checks = {"sources_unchanged": all(sha(ROOT/p) == h for p, h in hashes.items()),
                  "isolated_archive_unchanged": sha(archive_path) == archive_hash}
        assert all(checks.values()), checks
        dump(args.output/f"latest_{args.league}.json.gz",
             {"matches": matches, "failures": failures, "checks": checks,
              "source_hashes": hashes, "research_intervention": intervention})
        if failures:
            raise RuntimeError(f"{args.league}: {len(failures)} replay failures")


def measure(rows, field="final_probabilities"):
    from domain.prediction_evidence import metrics, probabilities
    data, hits, actual_draws, picks, draw_hits, score1, score3 = [], 0, 0, 0, 0, 0, 0
    for match in rows:
        record = match["record"]
        arm = match["arms"]["after"]
        core = arm["core"]
        p = probabilities(core.get(field)) if field == "final_probabilities" else probabilities(
            (arm["context_audit"].get("conditional_outcome") or {}).get("probabilities"))
        if p is None:
            continue
        hg, ag = map(int, record["actual"].split("-"))
        y = 0 if hg > ag else 1 if hg == ag else 2
        chosen = max(range(3), key=lambda j: p[j])
        data.append((p, y))
        hits += chosen == y
        actual_draws += y == 1
        picks += chosen == 1
        draw_hits += chosen == y == 1
        scores = [str(s[0]).replace(":", "-") for s in core.get("top_scores") or []]
        score1 += bool(scores and scores[0] == record["actual"])
        score3 += record["actual"] in scores[:3]
    result = metrics(data)
    result.update(n=len(data), single_direction_hits=hits,
        single_direction_accuracy=hits/len(data) if data else None,
        actual_draws=actual_draws, draw_picks=picks, draw_hits=draw_hits,
        draw_precision=draw_hits/picks if picks else None,
        draw_recall=draw_hits/actual_draws if actual_draws else None,
        score_top1_hits=score1, score_top3_hits=score3)
    return result


def finalize(args, code_hashes, source_hashes):
    inputs = load(args.inputs)
    provenance = inputs.get("input_provenance", {})
    refetched_sources = provenance.get("raw_source_hashes", {})
    for name, expected in refetched_sources.items():
        assert sha(ROOT.parent/name) == expected, f"refetched source changed: {name}"
    rows = []
    for league in LEAGUES:
        payload = load(args.output/f"latest_{league}.json.gz")
        assert not payload["failures"] and all(payload["checks"].values())
        rows.extend(payload["matches"])
    formal = [r for r in rows if r["record"]["after_gate"]["passed"]]
    baseline_root = args.inputs.parent.parent
    old = {}
    for league in LEAGUES:
        path = baseline_root/f"latest_{league}.json.gz"
        if path.exists():
            old.update({r["record"]["match_id"]: r for r in load(path)["matches"]})
    paired = [r for r in formal if r["record"]["match_id"] in old]
    old_rows = [old[r["record"]["match_id"]] for r in paired]
    payload = {"season": "2026-27", "generated_at": datetime.now().isoformat(),
               "evaluation_mode": provenance.get("evaluation_mode", "historical_shadow_replay"),
               "input_provenance": provenance, "cohort_n": len(rows),
               "date_range": [min(r["record"]["date"] for r in rows), max(r["record"]["date"] for r in rows)],
               "formal_quality_gate": measure(formal),
               "by_league": {l: measure([r for r in formal if r["record"]["league"] == l]) for l in LEAGUES},
               "conditional_shadow": {l: measure([r for r in formal if r["record"]["league"] == l],
                                                "conditional") for l in LEAGUES},
               "paired_prior_reconstruction": {"n": len(paired), "before": measure(old_rows),
                                               "after": measure(paired)},
               "blocked": [{"match_id": r["record"]["match_id"],
                            "reason": r["arms"]["after"]["formal"].get("blocked_reason")}
                           for r in rows if not r["record"]["after_gate"]["passed"]],
               "note": "逐日隔离的当前代码重建；历史盘口采集和规则发现时间未全部赛前认证，不能视为实战增益。"}
    if provenance.get("evaluation_mode") == "postmatch_refetch_research":
        payload["note"] = (
            "最新重抓盘口与当前正式CLI的历史研究复算；盘口采集于赛后，"
            "不得视为赛前实战准确率或用于生产模型训练。缺盘口比赛阻断，禁止旧数据补位。")
    (args.output/"metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    assert all(sha(ROOT/p) == h for p, h in code_hashes.items()), "code changed during replay"
    assert all(sha(ROOT/p) == h for p, h in source_hashes.items()), "sources changed during replay"
    input_hashes = {str(p.relative_to(args.output)): sha(p)
                    for p in args.output.rglob("*") if p.is_file()}
    manifest = {"code_hashes": code_hashes, "source_hashes": source_hashes,
                "refetched_source_hashes": refetched_sources,
                "input_hashes": input_hashes, "evaluation_mode": payload["evaluation_mode"],
                "actual_cli_execution": True}
    manifest["research_intervention"] = {
        "disabled_model": args.disable_model, "disabled_source": args.disable_source,
        "candidate_arbitration": args.candidate_arbitration,
        "evaluation_only": True,
    }
    (args.output/"presentation_manifest.json").write_text(json.dumps(manifest, indent=2))
    report = [f"# 当前代码逐日复算\n\n{payload['note']}\n",
              f"样本 {len(rows)}；三盘合格 {len(formal)}；阻断 {len(rows)-len(formal)}。\n",
              "| 联赛 | 样本 | 单选命中 | 平局选中/命中 | 平局召回 | NLL | Brier |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for league, value in payload["by_league"].items():
        report.append(f"| {league} | {value['n']} | {value['single_direction_hits']} | "
                      f"{value['draw_picks']}/{value['draw_hits']} | "
                      f"{value['draw_recall'] or 0:.2%} | {value.get('nll', 0):.4f} | {value.get('brier', 0):.4f} |")
    report.extend(["", "三分类候选逐联赛指标见 metrics.json。候选仍须同版本认证赛前样本联合验收。",
                   f"\n总体：{json.dumps(payload['formal_quality_gate'], ensure_ascii=False)}",
                   f"\n配对旧重建：{json.dumps(payload['paired_prior_reconstruction'], ensure_ascii=False)}"])
    (args.output/"report.md").write_text("\n".join(report))
    print(json.dumps(payload["formal_quality_gate"], ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--league", choices=LEAGUES)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--candidate-arbitration", action="store_true",
                        help="Research only: compare deferred candidates before one direction commitment")
    parser.add_argument("--disable-model", default="", choices=(
        "", "poisson", "dixon_coles", "elo", "glicko", "logistic_regression",
        "random_forest", "xg", "bayesian", "expert"),
        help="Research only: remove one fusion component before every inference")
    parser.add_argument("--disable-source", default="", choices=(
        "", "historical_market_similarity", "review_learning", "match_intelligence",
        "totals_market", "market_movement", "outcome_temperature_calibration",
        "league_direction_guard", "final_direction_arbitration", "draw_market_confirmation"),
        help="Research only: suppress one posterior source throughout the full chain")
    parser.add_argument("--draw-model-reconstruction", action="store_true",
                        help="Historical counterfactual: adjust availability in isolated copies only")
    parser.add_argument("--draw-model-arm", choices=("current", "market"), default="current",
                        help="Isolated A/B reference; market restores the previous routing policy")
    args = parser.parse_args()
    if args.league:
        args.output.mkdir(parents=True, exist_ok=True)
        worker(args)
        return
    if args.limit:
        parser.error("--limit requires --league (pilot is never published)")
    if args.output.exists():
        parser.error("output already exists; choose a new path to preserve prior evidence")
    args.output.mkdir(parents=True)
    inputs_dir = args.output/"inputs"
    inputs_dir.mkdir()
    shutil.copyfile(args.inputs, inputs_dir/"audited_inputs.json.gz")
    code_hashes = {str(p.relative_to(ROOT)): sha(p) for p in code_files()}
    source_hashes = {str(p.relative_to(ROOT)): sha(p) for p in source_files()}
    workers = [subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()),
                "--inputs", str(args.inputs.resolve()), "--output", str(args.output.resolve()),
                "--league", league, *(
                    ["--draw-model-reconstruction"] if args.draw_model_reconstruction else []),
                "--draw-model-arm", args.draw_model_arm,
                "--disable-model", args.disable_model, "--disable-source", args.disable_source,
                *(["--candidate-arbitration"] if args.candidate_arbitration else [])],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True) for league in LEAGUES]
    for league, process in zip(LEAGUES, workers):
        output, _ = process.communicate()
        (args.output/f"{league}_execution.log").write_text(output)
        print(output, end="", flush=True)
        if process.returncode:
            raise RuntimeError(f"Replay failed: {league}")
    finalize(args, code_hashes, source_hashes)


if __name__ == "__main__":
    main()
