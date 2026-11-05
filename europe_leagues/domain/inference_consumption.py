"""实际推理入参与代码包观察；记录不授予事实时钟或生产资格。"""
from contextvars import ContextVar
from contextlib import contextmanager
from copy import deepcopy
from functools import wraps
import hashlib
from inspect import signature
import json
import marshal
import sys
from types import CodeType
from pathlib import Path

from storage.frozen_inputs import observe_reads, snapshot_state
from storage.input_objects import load_input_object, store_input_object
from storage.revisions import RevisionConflict

FUSION_ARGUMENTS = (
    "home_team", "away_team", "home_strength", "away_strength", "home_form", "away_form",
    "home_injuries", "away_injuries", "h2h_home_wins", "h2h_away_wins", "h2h_draws",
    "home_motivation", "away_motivation", "home_xg", "away_xg", "home_attack", "home_defense",
    "away_attack", "away_defense", "market_probs", "market_alpha", "expert_signals",
    "model_accuracy", "historical_ratings", "per_team_baseline", "home_advantage",
    "xg_input_origin", "expected_goals",
)
_consumption = ContextVar("inference_consumption", default=None)


def _code_fingerprint(code):
    """比较实际加载字节码与同版本解释器编译原文，包含闭包和嵌套代码。"""
    def constant(value):
        if isinstance(value, CodeType):
            return describe(value)
        if isinstance(value, tuple):
            return ["tuple", [constant(item) for item in value]]
        if isinstance(value, frozenset):
            return ["frozenset", sorted((constant(item) for item in value), key=repr)]
        return [type(value).__name__, repr(value)]

    def describe(item):
        return [item.co_code.hex(), [constant(value) for value in item.co_consts],
                item.co_names, item.co_varnames, item.co_freevars, item.co_cellvars,
                item.co_argcount, item.co_posonlyargcount, item.co_kwonlyargcount,
                item.co_flags, item.co_firstlineno, item.co_name, item.co_qualname,
                item.co_linetable.hex(), item.co_exceptiontable.hex()]
    return hashlib.sha256(_json_text(describe(code)).encode("utf-8")).hexdigest()


@contextmanager
def observe_workflow_consumption():
    """冻结后才观察；保存实际执行的项目代码，恢复当前线程原有profiler。"""
    code = _code_bundle()
    expected, gaps, loaded, cache = {}, [], {}, {}

    def index(item, output):
        output.add(_code_fingerprint(item))
        for value in item.co_consts:
            if isinstance(value, CodeType):
                index(value, output)

    for name, text in code.items():
        fingerprints = set()
        try:
            index(compile(text, name, "exec", dont_inherit=True,
                          optimize=sys.flags.optimize), fingerprints)
        except (SyntaxError, ValueError):
            gaps.append("transform_source_compile_failed:" + name)
        expected[name] = fingerprints
    previous = sys.getprofile()

    def profile(frame, event, arg):
        if previous is not None:
            previous(frame, event, arg)
        if event != "call":
            return
        item = frame.f_code
        name = item.co_filename
        if name not in expected:
            return
        fingerprint = cache.get(item)
        if fingerprint is None:
            fingerprint = cache[item] = _code_fingerprint(item)
        key = name + ":" + item.co_qualname + ":" + str(item.co_firstlineno)
        entry = loaded.setdefault(key, {"source_path": name, "qualname": item.co_qualname,
                                        "first_line": item.co_firstlineno, "hashes": []})
        if fingerprint not in entry["hashes"]:
            entry["hashes"].append(fingerprint)
        if fingerprint not in expected[name]:
            gap = "loaded_transform_source_mismatch:" + key
            if gap not in gaps:
                gaps.append(gap)

    state = {"code": code, "loaded_transforms": loaded, "loaded_transform_gaps": gaps}
    with observe_reads() as trace:
        state["trace"] = trace
        sys.setprofile(profile)
        try:
            yield state
        finally:
            if sys.getprofile() is not profile:
                gaps.append("transform_profiler_replaced")
            sys.setprofile(previous)
            state["code_drift"] = []
            for name, text in code.items():
                try:
                    if Path(name).read_bytes() != text.encode("utf-8"):
                        state["code_drift"].append(name)
                except OSError:
                    state["code_drift"].append(name)


def _json_text(value):
    # 不把认证参数混入特征证据；不支持的对象不得用repr伪装为实际参数。
    def check(item):
        if isinstance(item, dict):
            pairs = []
            for key, child in item.items():
                if (not isinstance(key, (str, int)) or isinstance(key, bool)
                        or isinstance(key, str) and any(word in key.lower() for word in (
                            "credential", "password", "authorization", "access_token", "jwt", "secret"))):
                    raise ValueError("consumption_sensitive_or_invalid_key")
                pairs.append(["str" if isinstance(key, str) else "int", key, check(child)])
            # 数字总球桶键不能悄悄转成字符串；保留原键类型与原值。
            if any(not isinstance(key, str) for key in item) or "_observed_mapping_v1" in item:
                return {"_observed_mapping_v1": pairs}
            return {key: child for _, key, child in pairs}
        elif isinstance(item, (list, tuple)):
            return [check(child) for child in item]
        return item
    return json.dumps(check(value), ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":"))


def _restore_argument_types(value):
    if isinstance(value, list):
        return [_restore_argument_types(item) for item in value]
    if isinstance(value, dict):
        if set(value) == {"_observed_mapping_v1"}:
            output = {}
            for kind, key, child in value["_observed_mapping_v1"]:
                if kind not in ("str", "int") or isinstance(key, bool):
                    raise RevisionConflict("consumption_mapping_type_invalid")
                if not isinstance(key, str if kind == "str" else int):
                    raise RevisionConflict("consumption_mapping_key_invalid")
                if key in output:
                    raise RevisionConflict("consumption_mapping_duplicate_key")
                output[key] = _restore_argument_types(child)
            return output
        return {key: _restore_argument_types(child) for key, child in value.items()}
    return value


def capture_fusion_inputs(arguments):
    state = _consumption.get()
    if state is not None:
        # 消费前复制，防止下游原地修改入参污染证据。
        state["fusion_calls"].append(deepcopy(arguments))


def _code_bundle():
    root = Path(__file__).resolve().parents[1]
    paths = [p for p in root.glob("*.py") if not p.name.startswith("test_")]
    for directory in ("domain", "models", "runtime", "storage", "collectors", "app", "harness", "scripts", "presentation"):
        paths.extend((root / directory).rglob("*.py"))
    registry = root.parent / "agent_runtime_registry.py"
    if registry.is_file():
        paths.append(registry)
    return {str(path): path.read_bytes().decode("utf-8") for path in sorted(set(paths))}


def observed_inference(function):
    @wraps(function)
    def wrapped(self, *args, **kwargs):
        # 不改变离线研究接口；正式冻结run才登记本包。
        frozen = snapshot_state()
        if frozen is None:
            return function(self, *args, **kwargs)
        state = {"fusion_calls": []}
        token = _consumption.set(state)
        try:
            code = _code_bundle()
            binding = signature(function).bind(self, *args, **kwargs)
            binding.apply_defaults()
            core_arguments = deepcopy({key: value for key, value in binding.arguments.items() if key != "self"})
            with observe_reads() as trace:
                result = function(self, *args, **kwargs)
            drift = [path for path, text in code.items()
                     if hashlib.sha256(Path(path).read_bytes()).hexdigest()
                     != hashlib.sha256(text.encode("utf-8")).hexdigest()]
            result["inference_consumption_observation"] = {
                "fusion_calls": state["fusion_calls"], "file_inputs": trace["files"],
                "core_arguments": core_arguments,
                "read_gaps": sorted(set(trace["gaps"])), "code": code,
                "code_drift": drift, "loaded_run_hash": hashlib.sha256(
                    marshal.dumps(function.__code__)).hexdigest(),
                "snapshot_id": frozen["snapshot_id"],
                "scopes": ["core_intelligence_and_strength", "fusion", "core_adjustments"],
                "uncovered_scopes": ["workflow_postprocess", "native_fact_and_alias_dependencies",
                                     "loaded_dependency_bytecode"],
            }
            return result
        finally:
            _consumption.reset(token)
    return wrapped


def record_inference_consumption(repository, frozen, observation, *, fixture_id):
    """同事务保存实际调用与代码原文，实际读取逐一绑定既有run快照。"""
    snapshot = frozen["snapshot"]
    stored = repository.get_record(frozen["record_id"])
    if (not stored or stored["kind"] != "run_snapshot"
            or stored["payload_hash"] != frozen["payload_hash"]
            or stored["entity"] != snapshot["run_id"]):
        raise RevisionConflict("consumption_snapshot_reference_invalid")
    files = {str(Path(entry["source_path"]).resolve()): entry
             for entry in stored["payload"]["files"].values()}
    errors = list(observation.get("read_gaps") or [])
    calls = observation.get("fusion_calls") or []
    if len(calls) != 1 or set(calls[0]) != set(FUSION_ARGUMENTS):
        errors.append("fusion_argument_coverage_invalid")
    if observation.get("snapshot_id") != frozen["record_id"]:
        errors.append("consumption_snapshot_mismatch")
    if observation.get("code_drift"):
        errors.append("transform_code_changed")
    errors.extend(observation.get("loaded_transform_gaps") or [])
    inputs = {}
    for name, read in observation.get("file_inputs", {}).items():
        entry = files.get(name)
        if not entry or read.get("sha256") != entry["sha256"]:
            errors.append("consumed_file_snapshot_mismatch")
        else:
            inputs[name] = {"sha256": entry["sha256"], "input_object": entry.get("input_object"),
                            "available_at": entry.get("available_at")}
    argument_text = _json_text({
        "fusion_calls": calls, "core_arguments": observation.get("core_arguments"),
        "postprocess_arguments": observation.get("postprocess_arguments"),
        "workflow_arguments": observation.get("workflow_arguments"),
        "joint_arguments": observation.get("joint_arguments"),
        "risk_arguments": observation.get("risk_arguments")})
    code = observation.get("code") or {}
    if not code:
        errors.append("transform_code_package_missing")
    for name, text in code.items():
        if Path(name).is_absolute():
            try:
                if Path(name).read_bytes() != text.encode("utf-8"):
                    errors.append("transform_code_changed_before_binding")
            except OSError:
                errors.append("transform_code_unavailable_before_binding")
    with repository.transaction() as connection:
        def store(text):
            reference = store_input_object(repository, text, connection=connection)
            return {key: reference[key] for key in ("record_id", "payload_hash", "raw_sha256", "raw_bytes")}
        arguments = store(argument_text)
        transforms = {name: store(text) for name, text in code.items()}
        payload = {
            "schema": "inference_consumption_v1", "run_id": snapshot["run_id"],
            "snapshot_id": frozen["record_id"], "snapshot_hash": frozen["payload_hash"],
            "run_as_of": snapshot["run_as_of"], "fixture_id": fixture_id,
            "league": snapshot["league"], "match_date": snapshot["match_date"],
            "arguments": arguments, "argument_names": sorted(calls[0]) if len(calls) == 1 else [],
            "consumed_files": inputs, "transforms": transforms,
            "loaded_run_hash": observation.get("loaded_run_hash"),
            "loaded_transforms": observation.get("loaded_transforms") or {},
            "loaded_transform_gaps": observation.get("loaded_transform_gaps") or [],
            "scopes": observation.get("scopes") or [],
            "uncovered_scopes": observation.get("uncovered_scopes") or [],
            "observation_complete": not errors, "errors": sorted(set(errors)),
            "upstream_qualification_gaps": sorted(set(
                observation.get("upstream_qualification_gaps") or [])),
            "all_inputs_bound": False, "deployment_authorized": False,
            "qualification_scope": "run_bound_derived_observation",
            "source_published_at": None, "available_at": None, "verified": False,
            "note": "入账发生于推理后；源时钟及完整变换资格未经证明，不倒填run_as_of。",
        }
        return repository.append_in_transaction(connection, "inference_consumption", snapshot["run_id"],
                                                 payload, idempotency_key=snapshot["run_id"])


def resolve_inference_consumption(repository, reference, *, run_id, snapshot_id):
    item = repository.get_record(reference.get("record_id"))
    payload = (item or {}).get("payload") or {}
    if payload.get("schema") == "native_model_consumption_v1":
        from domain.native_inference import resolve_native_inference
        return resolve_native_inference(repository, reference, run_id=run_id, snapshot_id=snapshot_id)
    snapshot = repository.get_record(snapshot_id)
    if (not item or item["kind"] != "inference_consumption" or item["entity"] != run_id
            or item["payload_hash"] != reference.get("payload_hash")
            or payload.get("run_id") != run_id or payload.get("snapshot_id") != snapshot_id
            or not snapshot or snapshot["kind"] != "run_snapshot"
            or snapshot["entity"] != run_id or snapshot["payload_hash"] != payload.get("snapshot_hash")):
        raise RevisionConflict("consumption_run_binding_invalid")
    arguments = _restore_argument_types(json.loads(load_input_object(repository, payload["arguments"])))
    calls = arguments["fusion_calls"]
    if len(calls) != 1 or set(calls[0]) != set(FUSION_ARGUMENTS):
        raise RevisionConflict("consumption_arguments_invalid")
    stored_files = {str(Path(entry["source_path"]).resolve()): entry
                    for entry in snapshot["payload"]["files"].values()}
    for name, entry in payload["consumed_files"].items():
        original = stored_files.get(name)
        if (not original or original.get("sha256") != entry["sha256"]
                or original.get("input_object") != entry.get("input_object")):
            raise RevisionConflict("consumption_file_binding_invalid")
        text = load_input_object(repository, entry["input_object"])
        if hashlib.sha256(text.encode("utf-8")).hexdigest() != entry["sha256"]:
            raise RevisionConflict("consumption_file_hash_invalid")
    transforms = {name: load_input_object(repository, entry)
                  for name, entry in payload["transforms"].items()}
    qualification_errors = list(payload.get("errors") or [])
    qualification_errors.extend(payload.get("upstream_qualification_gaps") or [])
    qualification_errors.extend("uncovered_scope:" + scope
                                for scope in payload.get("uncovered_scopes") or [])
    if payload.get("qualification_scope") != "native_recomputed_full_workflow":
        qualification_errors.append("full_workflow_native_transform_not_registered")
    # Legacy observations cannot acquire the named native executor by editing scope.
    qualification_errors.append("native_workflow_schema_not_supported:inference_consumption_v1")
    return {"payload": payload, "arguments": calls[0], "call_boundaries": arguments,
            "transforms": transforms, "production_qualified": not qualification_errors,
            "qualification_errors": sorted(set(qualification_errors))}
