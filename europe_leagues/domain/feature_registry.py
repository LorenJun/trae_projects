"""线上与训练共享特征契约。未知来源与缺失值显式保留。"""
from dataclasses import asdict, dataclass
import math

from domain.evidence_records import evidence_eligible
from storage.revisions import digest


@dataclass(frozen=True)
class FeatureSpec:
    name: str
    unit: str
    transform_version: str
    source_family: str
    missing_branch_qualified: bool = False


class FeatureRegistry:
    def __init__(self, specs):
        self.specs = {spec.name: spec for spec in specs}
        if len(self.specs) != len(specs):
            raise ValueError("duplicate_feature")

    def _missing_branches(self, manifest, *, repository, base_dir, as_of, provider_version):
        """缺失分支只来自已独立验收、不可变激活的特征整包。"""
        if not isinstance(manifest, dict) or repository is None or base_dir is None:
            return {}
        try:
            from domain.prediction_evidence import parse_time
            clock = parse_time(as_of)
            entries = repository.history("model_activation", manifest.get("league"))
            activation = next((item for item in reversed(entries)
                               if item["payload_hash"] == digest(manifest)
                               and parse_time(item["recorded_at"]) and clock
                               and parse_time(item["recorded_at"]) <= clock), None)
            if activation is None:
                return {}
            from domain.model_manifest import validate_manifest
            if not validate_manifest(manifest, league=manifest.get("league"), as_of=as_of,
                                     base_dir=base_dir, repository=repository)["passed"]:
                return {}
            from pathlib import Path
            import json
            from storage.frozen_inputs import read_text
            root = Path(base_dir).resolve()
            component = manifest["components"]["features"]
            path = (root / component["path"]).resolve()
            if not path.is_relative_to(root):
                return {}
            text = read_text(path)
            import hashlib
            if hashlib.sha256(text.encode("utf-8")).hexdigest() != component["sha256"]:
                return {}
            contract = json.loads(text)
            if (contract.get("schema") != "feature_contract_v1"
                    or contract.get("input_schema") != provider_version
                    or provider_version != manifest.get("input_schema")):
                return {}
            branches = {}
            plan_id = (manifest.get("acceptance") or {}).get("evaluation_plan_id")
            for name, spec in self.specs.items():
                entry = (contract.get("features") or {}).get(name) or {}
                branch = entry.get("missing_branch") or {}
                if (entry.get("unit") == spec.unit
                        and entry.get("transform_version") == spec.transform_version
                        and entry.get("source_family") == spec.source_family
                        and branch.get("strategy") == "explicit_mask"
                        and branch.get("evaluation_plan_id") == plan_id
                        and plan_id and branch.get("mask_feature")
                        and branch["mask_feature"] != name
                        and branch["mask_feature"] in self.specs
                        and branch["mask_feature"] in (contract.get("features") or {})):
                    branches[name] = {
                        "activation_id": activation["record_id"],
                        "activation_hash": activation["payload_hash"],
                        "component_sha256": component["sha256"],
                        "evaluation_plan_id": plan_id, "strategy": "explicit_mask",
                        "mask_feature": branch["mask_feature"]}
            return branches
        except (ValueError, OSError, TypeError, KeyError, AttributeError):
            return {}

    def snapshot(self, values, evidence, *, as_of, cutoff_date, provider_version,
                 repository=None, fixture_id=None, manifest=None, base_dir=None):
        output, errors = {}, []
        branches = self._missing_branches(
            manifest, repository=repository, base_dir=base_dir, as_of=as_of,
            provider_version=provider_version)
        for name, spec in self.specs.items():
            value = values.get(name)
            reference = evidence.get(name)
            record = None
            closure = {"passed": False, "errors": ["feature_reference_missing"]}
            if repository is not None and isinstance(reference, dict):
                try:
                    item = repository.get_record(reference.get("record_id"))
                    candidate = (item or {}).get("payload") or {}
                    from domain.evidence_dependencies import feature_dependency_gate
                    closure = feature_dependency_gate(repository, reference, as_of=as_of,
                                                      cutoff_date=cutoff_date)
                    from domain.prediction_evidence import parse_time
                    recorded_at, clock = parse_time((item or {}).get("recorded_at")), parse_time(as_of)
                    if (item and item["kind"] == "feature_evidence"
                            and item["payload_hash"] == reference.get("payload_hash")
                            and recorded_at and clock and recorded_at <= clock
                            and candidate.get("feature_name") == name
                            and candidate.get("source_family") == spec.source_family
                            and candidate.get("transform_version") == spec.transform_version
                            and candidate.get("unit") == spec.unit
                            and candidate.get("provider_version") == provider_version
                            and candidate.get("value") == value
                            and fixture_id and candidate.get("fixture_id") == fixture_id
                            and closure["passed"]):
                        record = {**candidate, "record_id": item["record_id"]}
                except (ValueError, OSError, TypeError):
                    pass
            available = isinstance(record, dict) and evidence_eligible(
                record, as_of=as_of, cutoff_date=cutoff_date)
            valid = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
            missing = not valid or not available
            # FeatureSpec中的旧布尔只保留兼容序列化，不授予分支资格。
            authorization = branches.get(name)
            if missing and authorization:
                mask = values.get(authorization["mask_feature"])
                if isinstance(mask, bool) or mask != 1:
                    authorization = None
            if missing and not authorization:
                errors.append(name + ":unqualified_missing_branch")
            output[name] = {**asdict(spec), "value": value if not missing else None,
                            "missing": missing, "evidence_id": (record or {}).get("record_id"),
                            "event_time": (record or {}).get("event_time"),
                            "available_at": (record or {}).get("available_at"),
                            "dependency_gate": closure,
                            "target_fixture": (record or {}).get("target_fixture"),
                            "missing_branch_binding": authorization,
                            "provider_version": provider_version}
        for name, item in output.items():
            authorization = item["missing_branch_binding"]
            if item["missing"] and authorization:
                mask = output.get(authorization["mask_feature"]) or {}
                if mask.get("missing") or mask.get("value") != 1:
                    item["missing_branch_binding"] = None
                    errors.append(name + ":missing_mask_evidence_unqualified")
        payload = {"as_of": as_of, "cutoff_exclusive": cutoff_date, "features": output,
                   "passed": not errors, "errors": errors}
        return {**payload, "snapshot_hash": digest(payload)}


def market_residual_probabilities(market, residual, *, scale):
    """市场logit offset；scale/残差由独立验收制品提供，不在推理期拟合。"""
    if len(market) != 3 or len(residual) != 3 or not math.isfinite(scale) or scale < 0:
        raise ValueError("residual_schema_invalid")
    if any(not math.isfinite(p) or p <= 0 for p in market) or abs(sum(market) - 1) > 1e-8:
        raise ValueError("market_baseline_invalid")
    if any(not math.isfinite(x) for x in residual):
        raise ValueError("residual_invalid")
    logits = [math.log(p) + scale * value for p, value in zip(market, residual)]
    peak = max(logits)
    exp = [math.exp(value - peak) for value in logits]
    return [value / sum(exp) for value in exp]


def resolve_native_strengths(repository, *, fixture_id, fixture_record_id, league,
                             as_of, cutoff_date, provider_version, evidence=None):
    """独立复算四项原生相对强度；同一目标版本、窗口和总体才可原子消费。"""
    from domain.feature_transforms import RATE_SPECS, RATE_VERSION
    from domain.prediction_evidence import parse_time
    specs = [FeatureSpec(name, definition[3], RATE_VERSION, "native_league_history")
             for name, definition in RATE_SPECS.items()]
    references, values, bodies = {}, {}, {}
    clock = parse_time(as_of)
    for spec in specs:
        reference = (evidence or {}).get(spec.name)
        if reference is None and fixture_id and clock:
            rows = repository.history("feature_evidence", fixture_id + ":" + spec.name)
            rows = [row for row in rows if parse_time(row["recorded_at"])
                    and parse_time(row["recorded_at"]) <= clock
                    and row["payload"].get("transform_version") == RATE_VERSION
                    and row["payload"].get("provider_version") == provider_version]
            if rows:
                row = rows[-1]
                reference = {key: row[key] for key in ("record_id", "payload_hash")}
        if isinstance(reference, dict):
            row = repository.get_record(reference.get("record_id"))
            body = (row or {}).get("payload") or {}
            references[spec.name], values[spec.name] = reference, body.get("value")
            bodies[spec.name] = body
    snapshot = FeatureRegistry(specs).snapshot(
        values, references, as_of=as_of, cutoff_date=cutoff_date,
        provider_version=provider_version, repository=repository, fixture_id=fixture_id)
    if snapshot["passed"]:
        populations = {digest({key: body.get(key) for key in (
            "target_fixture", "target_identity", "population_source", "parameters",
            "dependencies")}) for body in bodies.values()}
        if (len(populations) != 1 or not fixture_record_id
                or any((body.get("target_fixture") or {}).get("record_id") != fixture_record_id
                       or body.get("league") != league for body in bodies.values())):
            snapshot["passed"] = False
            snapshot["errors"].append("native_strength_target_revision_or_population_mismatch")
    snapshot["snapshot_hash"] = digest({key: value for key, value in snapshot.items()
                                       if key != "snapshot_hash"})
    return {"passed": snapshot["passed"], "snapshot": snapshot,
            "references": references, "values": values if snapshot["passed"] else {},
            "errors": snapshot["errors"]}


def record_strength_features(base_dir, strengths, *, fixture_id, cutoff_date, provider_version,
                             input_references=None):
    """Record actual computed values; unknown upstream availability stays unqualified."""
    from datetime import datetime
    from domain.prediction_evidence import BEIJING, parse_time
    from storage.revisions import RevisionRepository
    repository = RevisionRepository(base_dir)
    now = datetime.now(BEIJING).isoformat()
    references = input_references or {}
    output = {}
    for side in ("home", "away"):
        strength = strengths.get(side) or {}
        from domain.source_capture import record_file_read_package
        read_package = record_file_read_package(repository, strength.get("feature_provenance") or {})
        for name in ("attack", "defense"):
            feature_name = side + "_" + name
            bound = references.get(feature_name) or []
            dependencies, verified = [], bool(bound)
            for reference in bound:
                if not isinstance(reference, dict):
                    verified = False
                    continue
                item = repository.get_record(reference.get("record_id"))
                payload = (item or {}).get("payload") or {}
                valid = (item is not None and item["kind"] in ("result_evidence", "feature_evidence")
                         and item["payload_hash"] == reference.get("payload_hash")
                         and parse_time(item["recorded_at"]) is not None
                         and parse_time(item["recorded_at"]) <= parse_time(now)
                         and evidence_eligible(payload, as_of=now, cutoff_date=cutoff_date))
                if valid:
                    from domain.evidence_dependencies import feature_dependency_gate
                    valid = feature_dependency_gate(
                        repository, reference, as_of=now, cutoff_date=cutoff_date)["passed"]
                verified = verified and valid
                if valid:
                    dependencies.append({**reference, "kind": item["kind"], "entity": item["entity"]})
            value = strength.get(name)
            valid_value = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
            # Every input must have a binding, including roster/player inputs.
            provenance = strength.get("feature_provenance") or {}
            # Legacy relative-strength computations have no registered
            # recomputable transform or complete league denominator.
            verified = False
            latest_day = (strength.get("attack_defense_evidence") or {}).get("latest_history_date")
            output[feature_name] = repository.append("feature_evidence", str(fixture_id) + ":" + feature_name, {
                "feature_name": feature_name, "value": value if valid_value else None,
                "league": ((strength.get("feature_provenance") or {}).get("parameters") or {}).get("league_code"),
                "fixture_id": fixture_id, "source_family": "team_strength",
                "transform_version": "v2-observed", "provider_version": provider_version,
                "match_date": latest_day, "event_time": now, "first_seen_at": now,
                "available_at": now if verified else None, "verified": bool(verified),
                "dependencies": dependencies,
                "observed_input_references": read_package["references"],
                "observed_input_package": read_package,
                "source_diagnostics": strength.get("attack_defense_evidence"),
                "feature_provenance": strength.get("feature_provenance"),
                "missing_reason": None if verified else "upstream_availability_or_transform_unproven"})
    return output
