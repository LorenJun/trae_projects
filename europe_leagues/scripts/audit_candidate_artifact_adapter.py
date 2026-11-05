#!/usr/bin/env python3
"""只读真实研究原字节，导出六组件并独立复算；不登记队列或激活模型。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domain.candidate_execution import calculate_candidate, EXECUTOR
from domain.market_capture import decode_current_quotes
from domain.training_candidates import TrainingCandidateRegistry
from storage.input_objects import load_input_object
from storage.revisions import RevisionRepository


def audit(base_dir, output):
    output = Path(output)
    if output.exists():
        raise ValueError("audit_output_already_exists")
    output.mkdir(parents=True)
    repository = RevisionRepository(base_dir)
    registry = TrainingCandidateRegistry(base_dir)
    selected = {}
    for record in repository.list_records("training_candidate"):
        if record["payload"].get("producer") == "observed_native_four_stage_research_raw_utc_v3":
            selected[record["payload"]["league"]] = record
    report = {"scope": "research_only", "production_activation_authorized": False,
              "leagues": {}, "markets": [],
              "counts": {kind: len(repository.list_records(kind)) for kind in
                         ("candidate_plan", "candidate_attempt", "candidate_receipt",
                          "candidate_acceptance", "model_activation")}}
    for league, record in sorted(selected.items()):
        names = record["payload"]["artifacts"]
        if len(names) != 1:
            raise ValueError("research_artifact_ambiguous")
        artifact_name = next(iter(names))
        adapted = registry.candidate_documents(record, artifact_name=artifact_name,
                                               input_schema="native_history_v1")
        artifact = json.loads(load_input_object(repository, names[artifact_name]))
        documents = adapted["documents"]
        maximum = 0.
        count = 0
        for row in artifact["evaluated"]:
            # Independent original producer formula, with the intercept in
            # column zero. No producer Python is executed.
            original = artifact["model"]
            vector = [1.] + [(value - mean) / scale for value, mean, scale in
                            zip(row["features"], original["means"], original["scales"])]
            logits = [math.fsum(value * coefficient for value, coefficient in zip(vector, weights))
                      for weights in original["coefficients"]]
            exponentials = [math.exp(value - max(logits)) for value in logits]
            probabilities = [value / math.fsum(exponentials) for value in exponentials]
            fused = [artifact["fusion_weight"] * value + (1 - artifact["fusion_weight"]) * prior
                     for value, prior in zip(probabilities, original["prior"])]
            logits = [math.log(max(value, 1e-12)) / artifact["calibration_temperature"] for value in fused]
            exponentials = [math.exp(value - max(logits)) for value in logits]
            independent = [value / math.fsum(exponentials) for value in exponentials]
            features = dict(zip(documents["model"]["features"], row["features"]))
            calculated = calculate_candidate(documents, [.4, .3, .3], {
                "passed": True, "features": {name: {"value": value} for name, value in features.items()}})
            error = max(abs(value - target) for value, target in zip(
                calculated["candidate"], independent))
            stored_error = max(abs(value - target) for value, target in zip(
                calculated["candidate"], row["prob"]))
            maximum = max(maximum, error, stored_error)
            if error > 1e-12 or stored_error > 1e-12:
                raise ValueError("research_formula_mismatch:" + league + ":" + row["id"])
            count += 1
        destination = output / league
        destination.mkdir()
        components = {}
        for name, document in documents.items():
            raw = (json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
            path = destination / (name + ".json")
            path.write_bytes(raw)
            components[name] = {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
                                "algorithm": EXECUTOR, "version": "research_adapter_v1"}
        binding = {key: value for key, value in adapted.items() if key != "documents"}
        binding["components"] = components
        (destination / "binding.json").write_text(
            json.dumps(binding, ensure_ascii=False, indent=2) + "\n")
        report["leagues"][league] = {"rows": count, "max_absolute_error": maximum,
                                    "temperature": artifact["calibration_temperature"],
                                    "calibration_fit_method": artifact["calibration_method"],
                                    "source_reference": adapted["source_reference"],
                                    "native_feature_qualified": False}
    for record in repository.list_records("raw_market_capture"):
        payload = record["payload"].get("payload") or {}
        for market in ("欧赔", "亚值", "大小球"):
            document = (payload.get(market) or {}).get("current_quote_document")
            if document is None:
                continue
            entry = {"raw_record_id": record["record_id"], "match_id": payload.get("match_id"),
                     "market": market}
            try:
                decoded = decode_current_quotes(document, match_id=payload.get("match_id"), market=market)
                entry.update(rows=len(decoded["rows"]),
                             company_ids=sum(row["provider_company_id"] is not None for row in decoded["rows"]),
                             errors=sorted({error for row in decoded["rows"]
                                            for error in row["qualification_errors"]}))
            except (TypeError, AttributeError, ValueError) as exc:
                entry.update(rows=0, errors=[str(exc)])
            report["markets"].append(entry)
    report["status"] = "PASS" if len(report["leagues"]) == 5 else "INCOMPLETE"
    (output / "audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(ROOT, args.output)
    print(json.dumps({"status": report["status"], "leagues": report["leagues"],
                      "markets": report["markets"], "counts": report["counts"]}, ensure_ascii=False))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
