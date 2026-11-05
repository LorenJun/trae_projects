"""联赛整包制品资格；配置开关、文件时间和历史重抓不产生激活资格。"""
from copy import deepcopy
from pathlib import Path

from domain.prediction_evidence import BEIJING, parse_time
from storage.revisions import RevisionRepository, digest


COMPONENTS = ("model", "fusion", "calibration", "features", "similarity", "risk")
WINDOWS = ("training", "fusion_oof", "calibration", "evaluation")


def _validate_manifest(manifest, *, league, as_of, base_dir=None, repository=None):
    errors = []
    clock = parse_time(as_of)
    if not isinstance(manifest, dict):
        return {"passed": False, "errors": ["model_manifest_missing"]}
    if manifest.get("league") != league:
        errors.append("manifest_league_mismatch")
    if not manifest.get("version") or not manifest.get("input_schema"):
        errors.append("manifest_schema_missing")
    activated = parse_time(manifest.get("activated_at"))
    cutoff = parse_time(manifest.get("label_availability_cutoff"))
    if not clock or not activated or not cutoff or not cutoff < activated <= clock:
        errors.append("manifest_not_available_as_of")
    acceptance = manifest.get("acceptance") or {}
    if acceptance.get("passed") is not True or not acceptance.get("evaluation_plan_id"):
        errors.append("manifest_not_qualified")
    if acceptance.get("mode") not in ("LIVE_FROZEN", "CANDIDATE_FROZEN"):
        errors.append("manifest_no_live_qualification")
    from domain.model_acceptance import verify_acceptance
    independent = verify_acceptance(manifest, base_dir=base_dir, repository=repository, as_of=as_of)
    errors.extend(independent["errors"])
    if base_dir is None:
        errors.append("manifest_artifact_root_unavailable")
    # Research provenance stays immutable. Qualification comes from the
    # independent proof for these exact components, never a registry boolean.
    if "training_candidate" in manifest:
        reference = manifest.get("training_candidate")
        if base_dir is None:
            errors.append("manifest_candidate_registry_unavailable")
        else:
            try:
                from domain.training_candidates import TrainingCandidateRegistry
                registry = TrainingCandidateRegistry(base_dir)
                candidate = registry.resolve(reference)
                if candidate["record"]["payload"].get("league") != league:
                    errors.append("manifest_candidate_league_mismatch")
                if independent.get("passed") is not True:
                    errors.append("manifest_candidate_not_live_qualified")
                artifact = manifest.get("training_candidate_artifact")
                if not artifact:
                    raise ValueError("candidate_artifact_name_missing")
                adapted = registry.candidate_documents(
                    reference, artifact_name=artifact, input_schema=manifest["input_schema"])
                import json
                root = Path(base_dir).resolve()
                for name in COMPONENTS:
                    component = (manifest.get("components") or {}).get(name) or {}
                    path = (root / component["path"]).resolve()
                    if not path.is_relative_to(root):
                        raise ValueError("outside_artifact_root")
                    if digest(json.loads(path.read_text())) != digest(adapted["documents"][name]):
                        errors.append("manifest_candidate_component_mismatch:" + name)
                if (not clock or not parse_time(candidate["record"]["recorded_at"])
                        or parse_time(candidate["record"]["recorded_at"]) > clock
                        or (activated and parse_time(candidate["record"]["recorded_at"]) > activated)):
                    errors.append("manifest_candidate_not_available_as_of")
            except (ValueError, OSError, TypeError, KeyError):
                errors.append("manifest_candidate_reference_invalid")
    end = None
    for name in WINDOWS:
        window = (manifest.get("windows") or {}).get(name) or {}
        start, finish = parse_time(window.get("start")), parse_time(window.get("end"))
        if (not start or not finish or start >= finish
                or (end and start.astimezone(BEIJING).date()
                    <= end.astimezone(BEIJING).date())):
            errors.append(f"manifest_window_invalid:{name}")
        if finish and cutoff and finish > cutoff:
            errors.append(f"manifest_window_after_cutoff:{name}")
        end = finish
    for name in COMPONENTS:
        item = (manifest.get("components") or {}).get(name) or {}
        if not item.get("version") or not item.get("sha256") or not item.get("algorithm"):
            errors.append(f"manifest_component_missing:{name}")
        if base_dir is not None:
            import hashlib
            try:
                root = Path(base_dir).resolve()
                path = (root / item["path"]).resolve()
                if not path.is_relative_to(root):
                    raise ValueError("outside_artifact_root")
                actual = hashlib.sha256(path.read_bytes()).hexdigest()
                if actual != item.get("sha256"):
                    errors.append(f"manifest_hash_mismatch:{name}")
            except (OSError, KeyError, ValueError):
                errors.append(f"manifest_artifact_unavailable:{name}")
    return {"passed": not errors, "errors": errors, "manifest_hash": digest(manifest)}


def validate_manifest(manifest, *, league, as_of, base_dir=None, repository=None):
    try:
        return _validate_manifest(manifest, league=league, as_of=as_of, base_dir=base_dir,
                                  repository=repository)
    except (ValueError, TypeError, AttributeError, KeyError):
        return {"passed": False, "errors": ["manifest_schema_invalid"]}


class ManifestRegistry:
    def __init__(self, base_dir):
        self.base_dir = base_dir
        self.repository = RevisionRepository(base_dir)

    def activate(self, manifest, *, now):
        gate = validate_manifest(manifest, league=manifest.get("league"), as_of=now,
                                 base_dir=self.base_dir)
        if not gate["passed"]:
            raise ValueError(";".join(gate["errors"]))
        return self.repository.append("model_activation", manifest["league"], deepcopy(manifest),
                                      idempotency_key=manifest["version"] + ":" + manifest["activated_at"])

    def resolve(self, league, *, as_of):
        clock = parse_time(as_of)
        entries = self.repository.history("model_activation", league)
        eligible = [entry for entry in entries if clock and
                    parse_time(entry["payload"].get("activated_at")) and
                    parse_time(entry["recorded_at"]) and parse_time(entry["recorded_at"]) <= clock and
                    parse_time(entry["payload"]["activated_at"]) <= clock]
        if not eligible:
            return None
        manifest = max(eligible, key=lambda entry: (
            parse_time(entry["payload"]["activated_at"]), entry["revision"]))["payload"]
        gate = validate_manifest(manifest, league=league, as_of=as_of, base_dir=self.base_dir)
        return deepcopy(manifest) if gate["passed"] else None

    def admission_status(self, league, *, as_of):
        """区分不存在激活与独立验收拒绝；不把导出模型或测试通过当作验收。"""
        clock = parse_time(as_of)
        records = self.repository.history("model_activation", league)
        eligible = [row for row in records if clock
                    and parse_time(row["recorded_at"])
                    and parse_time(row["recorded_at"]) <= clock
                    and parse_time(row["payload"].get("activated_at"))
                    and parse_time(row["payload"]["activated_at"]) <= clock]
        if not eligible:
            kinds = ("candidate_plan", "candidate_attempt", "candidate_receipt",
                     "candidate_acceptance", "evaluation_plan", "model_acceptance")
            counts = {kind: sum(
                row["payload"].get("league") == league for row in self.repository.list_records(kind))
                for kind in kinds}
            return {"passed": False, "reason": "model_activation_missing",
                    "errors": ["model_manifest_missing"], "league": league,
                    "activation_count": len(records), "direct_league_record_counts": counts}
        latest = max(eligible, key=lambda row: (
            parse_time(row["payload"]["activated_at"]), row["revision"]))
        gate = validate_manifest(latest["payload"], league=league, as_of=as_of,
                                 base_dir=self.base_dir, repository=self.repository)
        return {**gate, "reason": "model_qualified" if gate["passed"] else "model_acceptance_rejected",
                "league": league, "activation_count": len(records),
                "activation_record_id": latest["record_id"]}

    def rollback(self, league, *, version, now):
        entries = self.repository.history("model_activation", league)
        previous = next((entry["payload"] for entry in reversed(entries)
                         if entry["payload"]["version"] == version), None)
        if previous is None:
            raise ValueError("rollback_version_missing")
        restored = deepcopy(previous)
        restored.update(activated_at=now, rollback_of=entries[-1]["payload"]["version"])
        return self.activate(restored, now=now)
