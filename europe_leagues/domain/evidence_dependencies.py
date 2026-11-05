"""全链共享依赖与候选证据审计；independent声明不能代替证据。"""
from itertools import combinations
from storage.revisions import digest


def feature_dependency_gate(repository, reference, *, as_of, cutoff_date):
    """逐层重读散列和双时间；派生特征不能用顶层verified代替上游证据。"""
    from domain.evidence_records import evidence_eligible
    from domain.prediction_evidence import parse_time
    errors, visiting, checked = [], set(), {}
    clock = parse_time(as_of)

    def visit(ref, league=None, parent_available=None):
        if not isinstance(ref, dict) or not ref.get("record_id") or not ref.get("payload_hash"):
            errors.append("dependency_reference_invalid")
            return
        record_id = ref["record_id"]
        if record_id in visiting:
            errors.append("dependency_cycle")
            return
        if record_id in checked and checked[record_id] != ref["payload_hash"]:
            errors.append("dependency_hash_conflict")
            return
        if ((record_id not in checked and len(checked) + len(visiting) >= 10000)
                or len(visiting) >= 64):
            errors.append("dependency_limit_exceeded")
            return
        item = repository.get_record(record_id)
        payload = (item or {}).get("payload") or {}
        recorded = parse_time((item or {}).get("recorded_at"))
        if (not item or item.get("payload_hash") != ref["payload_hash"]
                or any(key in ref and ref[key] != item.get(key) for key in ("kind", "entity"))
                or not recorded or not clock or recorded > clock):
            errors.append("dependency_binding_or_recorded_time_invalid")
            return
        if item["kind"] not in ("feature_evidence", "result_evidence", "xg_evidence"):
            errors.append("dependency_kind_unqualified")
            return
        if league and payload.get("league") != league:
            errors.append("dependency_league_mismatch")
        if item["kind"] in ("feature_evidence", "xg_evidence") and not payload.get("league"):
            errors.append("dependency_league_missing")
        available = parse_time(payload.get("available_at"))
        if parent_available and available and available > parent_available:
            errors.append("dependency_available_after_parent")
        if payload.get("verified") is not True or not evidence_eligible(payload, as_of=as_of,
                                                                      cutoff_date=cutoff_date):
            errors.append("dependency_unavailable")
        if item["kind"] in ("result_evidence", "xg_evidence"):
            from domain.native_qualification import verify_native_leaf
            try:
                native = verify_native_leaf(repository, item, as_of=as_of, cutoff_date=cutoff_date)
                for binding in native["bindings"]:
                    if binding["record_id"] not in checked and len(checked) + len(visiting) >= 10000:
                        errors.append("dependency_limit_exceeded")
                        break
                    existing = checked.get(binding["record_id"])
                    if existing and existing != binding["payload_hash"]:
                        errors.append("dependency_hash_conflict")
                    checked[binding["record_id"]] = binding["payload_hash"]
            except (ValueError, TypeError, KeyError, OSError, AttributeError, OverflowError) as exc:
                errors.append("dependency_native_leaf_unqualified:" + str(exc))
        # Only recursion is cached: ownership, league and parent clock belong
        # to each edge and must be checked even for an already visited object.
        if record_id in checked:
            return
        if item["kind"] == "feature_evidence":
            from domain.feature_transforms import verify_feature_transform
            try:
                transformed = verify_feature_transform(
                    repository, item, as_of=as_of, cutoff_date=cutoff_date)
                for binding in transformed["bindings"]:
                    existing = checked.get(binding["record_id"])
                    if existing and existing != binding["payload_hash"]:
                        errors.append("dependency_hash_conflict")
                    if binding["record_id"] not in checked and len(checked) + len(visiting) >= 10000:
                        errors.append("dependency_limit_exceeded")
                        break
                    checked[binding["record_id"]] = binding["payload_hash"]
            except (ValueError, TypeError, KeyError, OSError, AttributeError, OverflowError) as exc:
                errors.append("dependency_feature_transform_unqualified:" + str(exc))
        dependencies = payload.get("dependencies", [])
        if (not isinstance(dependencies, list)
                or (item["kind"] == "feature_evidence" and not dependencies)):
            errors.append("dependency_closure_missing")
            return
        visiting.add(record_id)
        for child in dependencies:
            visit(child, league=league or payload.get("league"), parent_available=available)
        visiting.remove(record_id)
        checked[record_id] = item["payload_hash"]

    try:
        visit(reference)
    except (ValueError, TypeError, OSError, AttributeError):
        errors.append("dependency_read_failed")
    bindings = [{"record_id": key, "payload_hash": checked[key]} for key in sorted(checked)]
    return {"passed": not errors, "errors": sorted(set(errors)), "bindings": bindings,
            "closure_hash": digest(bindings)}


def dependency_audit(graph):
    if not isinstance(graph, dict):
        raise ValueError("dependency_graph_invalid")
    leaves, visiting = {}, set()

    def resolve(name):
        if name in visiting:
            raise ValueError("dependency_graph_cycle")
        if name in leaves:
            return leaves[name]
        if name not in graph:
            raise ValueError("dependency_node_missing")
        visiting.add(name)
        node = graph[name]
        references = node.get("evidence_ids") or []
        dependencies = node.get("depends_on") or []
        if (not isinstance(references, list) or not isinstance(dependencies, list)
                or not all(isinstance(ref, str) and ref for ref in references + dependencies)):
            raise ValueError("dependency_node_invalid")
        value = set(references)
        for dependency in dependencies:
            value.update(resolve(dependency))
        visiting.remove(name)
        leaves[name] = value
        return value

    for name in graph:
        resolve(name)
    pairs = [{"left": left, "right": right, "shared_evidence_count": len(leaves[left] & leaves[right]),
              "declared_inputs_disjoint": bool(leaves[left] and leaves[right]
                                               and not (leaves[left] & leaves[right])),
              "independent_proven": False,
              "reason": "conditional_errors_and_evidence_bindings_not_verified"}
             for left, right in combinations(sorted(graph), 2)]
    return {"graph_hash": digest(graph),
            "nodes": {name: {"evidence_count": len(leaves[name]), "evidence_ids": sorted(leaves[name])}
                      for name in sorted(graph)}, "pairs": pairs,
            "unknown_nodes": [name for name in sorted(graph) if not leaves[name]],
            "independence_is_metadata": False, "probability_adjustment_authorized": False}


def candidate_evidence_audit(entries, *, baseline, manifest, evidence_bindings):
    policy = ((manifest or {}).get("parameters") or {}).get("candidate_arbitration") or {}
    output = []
    for entry in entries:
        refs = entry.get("evidence") or []
        bound = isinstance(refs, list) and bool(refs) and all(ref in evidence_bindings for ref in refs)
        output.append({"stage": entry.get("stage"), "source_group": entry.get("source_group"),
                       "baseline_hash": digest(baseline), "evidence_ids": refs,
                       "evidence_bound": bound, "retained_reason": entry.get("reason"),
                       "artifact_version": (manifest or {}).get("version"),
                       "qualified_for_new_arbitration": bool(bound and policy.get("qualified") is True),
                       "evaluation_only": True})
    return {"candidates": output, "policy_version": policy.get("version"),
            "baseline_hash": digest(baseline), "production_arbitration_changed": False}
