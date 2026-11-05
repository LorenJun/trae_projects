#!/usr/bin/env python3
"""Chronological shadow evaluation for the betting decision layer."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from domain.betting_decision import build_betting_decision
from domain.prediction_evidence import certified_prediction
from result_manager import ResultManager


def _decision_payload(sample: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "league_code": sample.get("league"),
        "league_name": sample.get("league_name"),
        "prediction": {"home": "主胜", "draw": "平局", "away": "客胜"}.get(
            str(sample.get("predicted_winner") or ""),
            "",
        ),
        "final_probabilities": sample.get("final_probabilities"),
        "market_snapshot": sample.get("market_snapshot"),
        "market_quality_gate": sample.get("market_quality_gate"),
        "selection_policy": sample.get("selection_policy"),
        "market_grade": sample.get("market_grade"),
        "recommended_market": sample.get("recommended_market"),
        "recommended_secondary_markets": sample.get("recommended_secondary_markets"),
        "market_caution": sample.get("market_caution"),
        "market_avoid": sample.get("market_avoid"),
    }


def _settle_decision(manager: ResultManager, sample: Dict[str, Any], decision: Dict[str, Any]) -> tuple[Optional[float], Optional[float]]:
    if decision.get("action") not in {"bet", "shadow"}:
        return None, None
    score = manager._parse_completed_score(str(sample.get("actual_score") or ""))
    predicted = str(sample.get("predicted_winner") or "")
    actual = str(sample.get("actual_winner") or "")
    if not score or predicted not in {"home", "draw", "away"}:
        return None, None
    closing = sample.get("closing_prices") if isinstance(sample.get("closing_prices"), dict) else {}
    market = str(decision.get("recommended_market") or "1x2")
    if market == "1x2":
        euro = closing.get("euro") if isinstance(closing.get("euro"), dict) else {}
        try:
            price = float(euro.get(predicted))
        except (TypeError, ValueError):
            return None, None
        return (price - 1.0 if predicted == actual else -1.0, price) if price > 1.01 else (None, None)
    if market == "ah":
        asian = closing.get("asian") if isinstance(closing.get("asian"), dict) else {}
        try:
            line = float(asian.get("line"))
            side = manager._predicted_cover_from_winner(predicted, line)
            price = float(asian.get(side)) if side else 0.0
            profit = manager._asian_flat_profit(score[0] - score[1], line, side, price)
        except (TypeError, ValueError):
            return None, None
        return (profit, price) if price > 0.0 else (None, None)
    if market == "over_under":
        predicted_ou = manager._normalize_predicted_ou_value(sample.get("predicted_ou"))
        totals = closing.get("totals") if isinstance(closing.get("totals"), dict) else {}
        if not predicted_ou:
            return None, None
        side = "over" if predicted_ou.get("side") == "大" else "under"
        try:
            line = float(totals.get("line"))
            price = float(totals.get(side))
            if abs(line - float(predicted_ou.get("line"))) > 1e-9:
                return None, None
            profit = manager._totals_flat_profit(score[0] + score[1], line, side, price)
        except (TypeError, ValueError):
            return None, None
        return (profit, price) if price > 0.0 else (None, None)
    return None, None


def evaluate_walk_forward(
    samples: Dict[str, Dict[str, Any]],
    *,
    base_dir: str,
) -> Dict[str, Any]:
    manager = ResultManager(base_dir=base_dir)
    exclusions = Counter()
    certified_samples = []
    for sample in samples.values():
        if sample.get("actual_winner") not in {"home", "draw", "away"}:
            continue
        version, reason = certified_prediction(sample)
        if version is None:
            exclusions[reason] += 1
            continue
        snapshot = version.get("market_snapshot") or {}
        asian = (snapshot.get("亚值") or {}).get("final") or {}
        totals = (snapshot.get("大小球") or {}).get("final") or {}
        decision = version.get("betting_decision") or {}
        frozen = {
            key: sample.get(key) for key in (
                "match_id", "match_date", "match_time", "league", "league_name",
                "actual_winner", "actual_score",
            )
        }
        frozen.update(version)
        frozen["predicted_winner"] = version.get("predicted_winner") or {
            "主胜": "home", "平局": "draw", "客胜": "away",
        }.get(version.get("prediction"), "")
        for key in ("market_grade", "market_avoid", "market_caution", "recommended_market"):
            frozen[key] = version.get(key, decision.get(key))
        frozen["closing_prices"] = {
            "euro": (snapshot.get("欧赔") or {}).get("final") or {},
            "asian": {"line": asian.get("handicap_value", asian.get("handicap")),
                      "home": asian.get("home_water"), "away": asian.get("away_water")},
            "totals": totals,
        }
        ou = version.get("over_under") or {}
        if ou.get("line") is not None and ou.get("over") is not None and ou.get("under") is not None:
            frozen["predicted_ou"] = {"line": ou["line"], "side": "大" if ou["over"] > ou["under"] else "小"}
        certified_samples.append(frozen)
    ordered = sorted(
        certified_samples,
        key=lambda item: (
            str(item.get("match_date") or ""),
            str(item.get("match_time") or ""),
            str(item.get("match_id") or ""),
        ),
    )
    prior_counts: Dict[str, int] = defaultdict(int)
    records: List[Dict[str, Any]] = []
    for day, day_samples in groupby(ordered, key=lambda sample: sample["match_date"]):
        pending_counts = Counter()
        for sample in day_samples:
            league = str(sample.get("league") or "")
            decision = build_betting_decision(
                _decision_payload(sample),
                base_dir=base_dir,
                evaluation_mode="walk_forward_shadow",
                evidence_sample_override=prior_counts[league],
            )
            profit, price = _settle_decision(manager, sample, decision)
            records.append({
            "match_id": str(sample.get("match_id") or ""),
            "match_date": str(sample.get("match_date") or ""),
            "league": league,
            "action": decision.get("action"),
            "selection_action": decision.get("selection_action"),
            "market": decision.get("recommended_market"),
            "odds_bucket": manager._decision_odds_bucket(
                str(decision.get("recommended_market") or ""),
                price,
            ),
            "profit": profit,
            "evaluation_mode": "walk_forward_shadow",
            "prior_league_samples": prior_counts[league],
            })
            pending_counts[league] += 1
        for league, count in pending_counts.items():
            prior_counts[league] += count

    split = int(len(records) * 0.6)
    if split < len(records):
        boundary = records[split]["match_date"]
        split = next(index for index, record in enumerate(records) if record["match_date"] == boundary)
    return {
        "schema_version": "2026-10-15.v1",
        "method": "match_date_grouped_expanding_certified_evidence",
        "guardrails": [
            "decision uses archived prematch fields only",
            "league sample readiness uses prior completed matches only",
            "all same-day results are withheld until the next match date",
            "routing policy is frozen and not tuned on holdout results",
            "results are diagnostic shadow evidence, not causal proof",
        ],
        "sample_count": len(records),
        "excluded_evidence": dict(exclusions),
        "records": records,
        "train_window": manager._summarize_betting_decisions(records[:split]),
        "holdout_window": manager._summarize_betting_decisions(records[split:]),
        "overall": manager._summarize_betting_decisions(records),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-dir", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--days", type=int, default=3650)
    parser.add_argument("--output", default="")
    args = parser.parse_args()
    manager = ResultManager(base_dir=args.base_dir)
    report = evaluate_walk_forward(
        manager._build_unified_prediction_samples(days=args.days),
        base_dir=args.base_dir,
    )
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        output = Path(args.output).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
