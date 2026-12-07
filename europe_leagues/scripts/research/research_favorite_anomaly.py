"""Read-only frozen replay diagnosis; never registers retrospective inference."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from domain.favorite_anomaly import observe, POLICY, KEYS
from domain.league_trial_delivery import receipt
from domain.market_settlement import settle_market
from storage.revisions import RevisionRepository, digest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    repository = RevisionRepository(root)
    source = json.loads(args.input.read_text())
    rows = []
    for row in source["rows"]:
        refs = row["candidate_trial_refs"]
        direction = receipt(repository, refs["direction"], "league_market_inference_receipt")["payload"]
        projection = {"candidate_trial_refs": refs, "market_snapshot": direction["inputs"]["snapshot"],
                      "final_probabilities": dict(zip(KEYS, row["model_probabilities"]))}
        anomaly = observe(root, projection)
        actual = None
        if anomaly["available"]:
            q = anomaly["primary_quote"]
            home, away = map(int, row["actual"].split("-"))
            actual = settle_market(home, away, market="AH", side=q["side"],
                                   line=q["line"], decimal_odds=q[q["side"]])
        rows.append({"match": row["match"], "actual": row["actual"], "league": row["league"],
                     "kickoff": row["kickoff"], "diagnostic": anomaly, "actual_handicap": actual})
        print(json.dumps({"match": row["match"], "available": anomaly["available"],
                          "joint_signal": anomaly.get("joint_signal"),
                          "price_gap": (anomaly.get("primary_quote") or {}).get("price_gap"),
                          "settlement": actual["label"] if actual else None}, ensure_ascii=False), flush=True)
    available = [r for r in rows if r["diagnostic"]["available"]]
    summary = {}
    for name, predicate in (("all", lambda a: True), ("strong_favorites", lambda a: a["strong_favorite"]),
                            ("pricing_tension", lambda a: a["pricing_tension"]),
                            ("win_cover_divergence", lambda a: a["win_cover_divergence"]),
                            ("form_price_conflict", lambda a: a["form_price_conflict"]),
                            ("joint_signal", lambda a: a["joint_signal"])):
        selected = [r for r in available if predicate(r["diagnostic"])]
        summary[name] = {"n": len(selected), "settlements": dict(Counter(
            r["actual_handicap"]["label"] for r in selected))}
    body = {"schema": POLICY["schema"], "source_sha256": digest(source), "policy": POLICY,
            "mode": "retrospective_frozen_replay_not_prospective_validation",
            "national_causality_verified": False, "online_store_modified": False,
            "formal_probabilities_changed": False, "summary": summary, "rows": rows}
    args.output.write_text(json.dumps(body, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
