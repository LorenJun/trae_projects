"""最新代码复算视图；指纹失配时阻断，禁止回退到混合版本历史统计。"""

import gzip
import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from domain.totals_settlement import settle_totals, totals_pick
from runtime.paths import current_season

ROOT = Path(__file__).resolve().parents[1]
LEAGUES = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")
WINNERS = {"主胜": "home", "平局": "draw", "客胜": "away"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_status(base_dir=None):
    """Expose the actual manifest timestamp/counts without certifying old research."""
    root = Path(base_dir or ROOT).resolve()
    pointer = json.loads((root / "runtime/latest_accuracy_source.json").read_text())
    result = {"status": pointer["status"], "season": pointer["season"],
              "reason": pointer.get("reason"), "legacy_directory_fallback": False,
              "production_qualified": False}
    if pointer.get("fetch_manifest"):
        path = (root.parent / pointer["fetch_manifest"]).resolve()
        if not path.is_relative_to(root.parent):
            raise ValueError("accuracy_manifest_outside_workspace")
        manifest = json.loads(path.read_text())
        counts = dict(Counter(r["status"] for r in manifest["matches"]))
        if (sum(counts.values()) != manifest["target_count"]
                or counts != manifest["counts"]):
            raise ValueError("accuracy_fetch_manifest_denominator_conflict")
        result["historical_refetch"] = {
            "source": pointer["fetch_manifest"], "manifest_sha256": sha(path),
            "updated_at": manifest["updated_at"], "counts": counts,
            "target_count": manifest["target_count"],
            "stop_reason": manifest.get("stop_reason"),
            "evaluation_mode": manifest["evaluation_mode"],
            "current_v2_acceptance_evidence": False}
    return result


class LatestAccuracyView:
    def __init__(self, base_dir=None):
        self.root = Path(base_dir or ROOT).resolve()
        pointer_path = self.root / "runtime/latest_accuracy_source.json"
        if not pointer_path.is_file():
            raise ValueError("最新准确率数据源未指定；禁止自动回退旧批次")
        pointer = json.loads(pointer_path.read_text())
        if pointer.get("season") != current_season():
            raise ValueError("最新准确率数据源赛季不匹配")
        if pointer.get("status") != "complete":
            status = source_status(self.root)
            historical = status.get("historical_refetch")
            detail = (f"；历史研究队列截至 {historical['updated_at']}：{historical['counts']}，"
                      "不是当前v2真实赛前验收样本" if historical else "")
            raise ValueError(f"最新准确率待重算：{status['reason']}{detail}")
        self.source = (self.root.parent / pointer["source"]).resolve()
        if not self.source.is_relative_to(self.root.parent):
            raise ValueError("最新准确率数据源必须位于工作区")
        if sha(self.source / "presentation_manifest.json") != pointer["manifest_sha256"]:
            raise ValueError("最新准确率批次认证指纹失配；禁止回退旧批次")
        self.metrics = json.loads((self.source / "metrics.json").read_text())
        if self.metrics["season"] != pointer["season"]:
            raise ValueError("指定复算批次赛季不匹配")
        manifest_path = self.source / "presentation_manifest.json"
        if not manifest_path.exists():
            raise ValueError("最新复算尚未完成代码与输入一致性认证")
        manifest = json.loads(manifest_path.read_text())
        for name, expected in manifest["code_hashes"].items():
            path = self.root / name
            if not path.is_file() or sha(path) != expected:
                raise ValueError(f"代码已变化，最新准确率待重新验证：{name}")
        for name, expected in manifest["input_hashes"].items():
            path = self.source / name
            if not path.is_file() or sha(path) != expected:
                raise ValueError(f"复算证据已变化：{name}")
        for name, expected in manifest.get("source_hashes", {}).items():
            path = self.root / name
            if not path.is_file() or sha(path) != expected:
                raise ValueError(f"赛果或输入已变化，准确率待重算：{name}")
        for name, expected in manifest.get("refetched_source_hashes", {}).items():
            path = (self.root.parent / name).resolve()
            if (not path.is_relative_to(self.root.parent)
                    or not path.is_file() or sha(path) != expected):
                raise ValueError(f"重抓原始证据已变化，准确率待重算：{name}")
        self.evaluation_mode = self.metrics["evaluation_mode"]
        self.design_mode = "POSTHOC_EXPLORATION"
        if self.evaluation_mode in ("LIVE_FROZEN", "ASOF_REPLAY"):
            raise ValueError("旧批次认证不证明2.0模型及交付资格；需通过mode/checkpoint证据账本重新计分")
        self.samples = {}
        for league in LEAGUES:
            with gzip.open(self.source / f"latest_{league}.json.gz", "rt") as f:
                payload = json.load(f)
            if payload["failures"]:
                raise ValueError(f"复算执行失败：{league}")
            for match in payload["matches"]:
                record = match["record"]
                if not record.get("after_gate", {}).get("passed"):
                    continue
                core = match["arms"]["after"]["core"]
                hg, ag = map(int, record["actual"].split("-"))
                winner = WINNERS.get(core["main_prediction"], core["main_prediction"])
                scores = [s[0] for s in core["top_scores"][:3]]
                self.samples[record["match_id"]] = {
                    "match_id": record["match_id"], "league": league,
                    "match_date": record["date"], "match_time": record.get("match_time", ""),
                    "home_team": record["home"], "away_team": record["away"],
                    "actual_score": record["actual"],
                    "actual_winner": "home" if hg > ag else "draw" if hg == ag else "away",
                    "predicted_winner": winner, "predicted_scores": scores,
                    "predicted_ou": totals_pick(core["over_under"]),
                    "final_probabilities": core["final_probabilities"],
                }
        formal = self.metrics["formal_quality_gate"]
        if (len(self.samples) != formal["n"]
                or sum(s["predicted_winner"] == s["actual_winner"]
                       for s in self.samples.values()) != formal["single_direction_hits"]):
            raise ValueError("最新逐场复算与汇总计数不一致")

    def _build_unified_prediction_samples(self, days=0):
        if not days:
            return self.samples
        cutoff = (datetime.now().date() - timedelta(days=int(days))).isoformat()
        return {k: s for k, s in self.samples.items() if s["match_date"] >= cutoff}

    def _iter_teams_rows(self):
        from result_manager import ResultManager
        return ResultManager(str(self.root))._iter_teams_rows()

    def calculate_asian_handicap_report(self, days=0):
        return {"available": False, "reason": "latest_replay_does_not_certify_ah_cover"}

    def calculate_accuracy(self, league=None, days=0):
        rows = [s for s in self._build_unified_prediction_samples(days).values()
                if league is None or s["league"] == league]
        n = len(rows)
        hits = sum(s["predicted_winner"] == s["actual_winner"] for s in rows)
        score_rows = [s for s in rows if s["predicted_scores"]]
        score_hits = sum(s["actual_score"] in s["predicted_scores"] for s in score_rows)
        ou_results = [
            settle_totals(sum(map(int, s["actual_score"].split("-"))),
                          s["predicted_ou"]["line"], s["predicted_ou"]["side"])["units"]
            for s in rows if s["predicted_ou"]
        ]
        settled = [v for v in ou_results if v != 0]
        ou_hits = sum(v > 0 for v in settled)
        return {
            "total_predictions": n, "correct_predictions": hits,
            "win_accuracy": round(100 * hits / n, 2) if n else 0,
            "total_score_predictions": len(score_rows), "correct_score_predictions": score_hits,
            "score_accuracy": round(100 * score_hits / len(score_rows), 2) if score_rows else 0,
            "total_ou_predictions": len(settled), "correct_ou_predictions": ou_hits,
            "ou_accuracy": round(100 * ou_hits / len(settled), 2) if settled else 0,
            "ou_push_excluded": len(ou_results) - len(settled),
            "win_scope": self.evaluation_mode,
            "model_accuracy": {}, "model_accuracy_source": "unavailable_from_aggregate",
            "league_weight_factor": 1.0, "confidence_adjustment": 0.0,
        }

    def report(self):
        return {
            "overall": self.calculate_accuracy(),
            "by_league": {l: self.calculate_accuracy(league=l) for l in LEAGUES},
            "season": self.metrics["season"], "date_range": self.metrics["date_range"],
            "generated_at": self.metrics["generated_at"],
            "source": str(self.source), "evaluation_mode": self.evaluation_mode,
            "mode": self.design_mode, "live_qualified_samples": 0,
            "blocked_count": self.metrics["cohort_n"] - len(self.samples),
            "code_and_input_verified": True,
            "draw_statistics": self.metrics["formal_quality_gate"],
            "input_provenance": self.metrics.get("input_provenance", {}),
            "note": self.metrics["note"],
        }
