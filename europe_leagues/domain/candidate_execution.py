"""命名候选执行器：固定数学合同，无生产激活或动态代码入口。"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone, timedelta
import ast
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import platform
import sys
import sysconfig
from types import CodeType, FunctionType

from domain.feature_registry import FeatureRegistry, FeatureSpec, market_residual_probabilities
from domain.market_chain import assess_market_chain, assess_current_market
from domain.market_quality import assess_full_real_market
from domain.model_manifest import COMPONENTS, WINDOWS
from domain.prediction_evidence import parse_time
from storage.input_objects import load_input_object, store_input_object
from storage.revisions import RevisionRepository, digest

EXECUTOR = "market_linear_residual_v1"
MODE = "CANDIDATE_FROZEN"
BEIJING = timezone(timedelta(hours=8))
# These are the explicitly named, local implementation dependencies. Artifacts
# cannot add an import, command, executable or function name to this list.
SOURCES = (
    "domain/candidate_execution.py", "domain/candidate_evaluation.py",
    "domain/feature_registry.py", "domain/evidence_dependencies.py",
    "domain/evidence_records.py", "domain/market_chain.py",
    "domain/market_capture.py", "domain/market_quality.py",
    "domain/model_manifest.py", "domain/prediction_evidence.py",
    "domain/source_capture.py", "domain/totals_settlement.py", "domain/market_water.py",
    "domain/native_qualification.py", "domain/native_source_facts.py", "domain/feature_transforms.py",
    "domain/historical_native.py",
    "domain/okooo_native.py", "domain/native_name_registry.py",
    "domain/training_candidates.py",
    "domain/direction_training.py",
    "domain/odds.py", "collectors/okooo.py", "storage/frozen_inputs.py",
    "runtime/evidence_clock.py",
    "storage/revisions.py", "storage/input_objects.py", "storage/fixtures.py",
)


def _code_signature(code):
    """Semantic loaded bytecode identity, including nested executable objects."""
    def constant(value):
        if isinstance(value, CodeType):
            return {"code": _code_signature(value)}
        if isinstance(value, frozenset):
            return {"frozenset": sorted(digest(constant(item)) for item in value)}
        if isinstance(value, tuple):
            return {"tuple": [constant(item) for item in value]}
        return {"type": type(value).__name__, "repr": repr(value)}

    return digest({
        "code": code.co_code.hex(), "names": code.co_names, "vars": code.co_varnames,
        "free": code.co_freevars, "cells": code.co_cellvars,
        "args": (code.co_argcount, code.co_posonlyargcount, code.co_kwonlyargcount),
        "flags": code.co_flags,
        "constants": [constant(value) for value in code.co_consts],
    })


def _loaded_execution_codes(root):
    """Only fixed modules; no evaluator name or import path comes from a plan."""
    signatures = {}
    for name in ("domain.candidate_execution", "domain.candidate_evaluation",
                 "domain.candidate_commands", "domain.candidate_workflow",
                 "domain.native_inference",
                 "domain.feature_registry", "domain.evidence_dependencies",
                 "domain.evidence_records", "domain.market_chain", "domain.market_capture",
                 "domain.market_quality", "domain.source_capture", "domain.native_source_facts",
                 "domain.native_qualification", "domain.feature_transforms",
                 "domain.historical_native",
                 "domain.okooo_native", "domain.native_name_registry",
                 "domain.training_candidates",
                 "domain.direction_training",
                 "domain.model_manifest", "domain.model_acceptance",
                 "domain.market_water",
                 "domain.odds", "domain.prediction_evidence", "domain.totals_settlement",
                 "runtime.evidence_clock",
                 "storage.input_objects", "storage.revisions", "storage.fixtures",
                 "storage.candidate_backup", "storage.run_dag"):
        module = importlib.import_module(name)
        path = root / (name.replace(".", "/") + ".py")
        raw = path.read_bytes()
        tree = ast.parse(raw)
        defaults = {}

        def constant_binding(value):
            if isinstance(value, timezone):
                return {"timezone": value.tzname(None),
                        "offset_seconds": value.utcoffset(None).total_seconds()}
            if isinstance(value, (set, frozenset)):
                return {"set": sorted(digest(constant_binding(item)) for item in value)}
            if isinstance(value, dict):
                return {key: constant_binding(item) for key, item in value.items()}
            if isinstance(value, (tuple, list)):
                return {"type": type(value).__name__,
                        "items": [constant_binding(item) for item in value]}
            return {"type": type(value).__name__, "value": value}

        # Evaluate only literal declarations and the fixed timezone constructor.
        # Never execute module text or an artifact-provided expression.
        for node in tree.body:
            if not isinstance(node, ast.Assign) or len(node.targets) != 1:
                continue
            target = node.targets[0]
            if not isinstance(target, ast.Name) or not target.id.isupper():
                continue
            try:
                declared = ast.literal_eval(node.value)
            except (ValueError, TypeError):
                if ast.dump(node.value) == ast.dump(ast.parse(
                        "timezone(timedelta(hours=8))", mode="eval").body):
                    declared = timezone(timedelta(hours=8))
                elif target.id == "MAX_INPUT_BYTES" and ast.dump(node.value) == ast.dump(
                        ast.parse("1024 ** 3", mode="eval").body):
                    declared = 1024 ** 3
                else:
                    continue
            actual = vars(module).get(target.id)
            if constant_binding(actual) != constant_binding(declared):
                raise ValueError("candidate_constant_binding_mismatch:" + name + "." + target.id)
            signatures[name + ":constant:" + target.id] = constant_binding(actual)

        def declarations(nodes, owner, prefix=""):
            for node in nodes:
                declared_name = prefix + node.name if isinstance(
                    node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) else None
                if declared_name is None:
                    continue
                value = vars(owner).get(node.name)
                if isinstance(node, ast.ClassDef):
                    if (not isinstance(value, type) or value.__module__ != name
                            or value.__qualname__ != declared_name):
                        raise ValueError("candidate_class_declaration_mismatch:" + name + "." + declared_name)
                    declarations(node.body, value, declared_name + ".")
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if isinstance(value, (staticmethod, classmethod)):
                        value = value.__func__
                    if (not isinstance(value, FunctionType) or value.__module__ != name
                            or value.__qualname__ != declared_name):
                        raise ValueError("candidate_function_declaration_mismatch:" + name + "." + declared_name)
                    defaults[declared_name] = {
                        "positional": tuple(ast.literal_eval(value) for value in node.args.defaults) or None,
                        "keyword": {arg.arg: ast.literal_eval(value)
                                    for arg, value in zip(node.args.kwonlyargs, node.args.kw_defaults)
                                    if value is not None} or None}

        declarations(tree.body, module)
        # Bind the actual consumer aliases, including imported classes and
        # contract constants. Canonical provider code is checked below too.
        for node in tree.body:
            if not isinstance(node, ast.ImportFrom) or not node.module:
                continue
            if not node.module.startswith(("domain.", "storage.", "collectors.", "runtime.")):
                continue
            provider = importlib.import_module(node.module)
            for alias in node.names:
                local = alias.asname or alias.name
                try:
                    canonical = getattr(provider, alias.name)
                except AttributeError:
                    raise ValueError("candidate_import_provider_missing:" + node.module + "." + alias.name) from None
                if vars(module).get(local) is not canonical:
                    raise ValueError("candidate_import_binding_mismatch:" + name + "." + local)
                if isinstance(canonical, FunctionType):
                    binding = {"provider": canonical.__module__, "name": canonical.__qualname__,
                               "code": _code_signature(canonical.__code__)}
                elif isinstance(canonical, type):
                    binding = {"provider": canonical.__module__, "name": canonical.__qualname__}
                elif isinstance(canonical, timezone):
                    binding = {"timezone": canonical.tzname(None),
                               "offset_seconds": canonical.utcoffset(None).total_seconds()}
                else:
                    binding = {"value_hash": digest(canonical)}
                signatures[name + ":import:" + local] = binding
        compiled = compile(raw, str(path), "exec", dont_inherit=True,
                           optimize=sys.flags.optimize)
        expected = {}

        def collect(code):
            expected[code.co_qualname] = _code_signature(code)
            for value in code.co_consts:
                if isinstance(value, CodeType):
                    collect(value)

        collect(compiled)
        generated_wrappers = {}
        if name == "domain.feature_registry":
            # Dataclass methods have generated bytecode, absent from the module
            # AST. Compare them to a freshly generated fixed contract, rather
            # than skipping missing functions or trusting the loaded class.
            from dataclasses import make_dataclass
            generated = make_dataclass("FeatureSpec", [
                ("name", str), ("unit", str), ("transform_version", str),
                ("source_family", str), ("missing_branch_qualified", bool, False),
            ], frozen=True)
            for method_name, generated_method in vars(generated).items():
                if isinstance(generated_method, FunctionType):
                    generated_wrappers["FeatureSpec." + method_name] = generated_method
                    while hasattr(generated_method, "__wrapped__"):
                        generated_method = generated_method.__wrapped__
                    expected["FeatureSpec." + method_name] = _code_signature(generated_method.__code__)
                    defaults["FeatureSpec." + method_name] = {
                        "positional": generated_method.__defaults__,
                        "keyword": generated_method.__kwdefaults__}
        candidates = list(vars(module).values())
        for value in list(candidates):
            if isinstance(value, type) and value.__module__ == name:
                candidates.extend(vars(value).values())
        for value in candidates:
            if isinstance(value, (staticmethod, classmethod)):
                value = value.__func__
            if not isinstance(value, FunctionType) or value.__module__ != name:
                continue
            # Contextmanager wrapping is fixed stdlib code; bind the underlying
            # business function and the wrapper's actual code separately.
            wrapper = value
            seen = set()
            while hasattr(value, "__wrapped__"):
                if id(value) in seen or len(seen) >= 8:
                    raise ValueError("candidate_wrapper_chain_invalid:" + name)
                seen.add(id(value))
                value = value.__wrapped__
                if not isinstance(value, FunctionType):
                    raise ValueError("candidate_wrapper_target_invalid:" + name)
            signature = _code_signature(value.__code__)
            if expected.get(wrapper.__qualname__) != signature:
                raise ValueError("candidate_loaded_code_mismatch:" + name + "." + wrapper.__qualname__)
            actual_defaults = {"positional": value.__defaults__, "keyword": value.__kwdefaults__}
            if defaults.get(wrapper.__qualname__) != actual_defaults:
                raise ValueError("candidate_function_defaults_mismatch:" + name + "." + wrapper.__qualname__)
            if wrapper is not value:
                # These fixed modules only use contextlib.contextmanager.
                # Bind its runtime closure to the same underlying function.
                from contextlib import contextmanager
                template = generated_wrappers.get(wrapper.__qualname__) or contextmanager(lambda: None)
                closure = wrapper.__closure__ or ()
                expected_closure = template.__closure__ or ()
                closure_valid = len(closure) == len(expected_closure)
                if closure_valid:
                    for actual, original in zip(closure, expected_closure):
                        expected_cell = original.cell_contents
                        actual_cell = actual.cell_contents
                        if isinstance(expected_cell, FunctionType):
                            closure_valid = closure_valid and actual_cell is value
                        elif isinstance(expected_cell, set):
                            closure_valid = closure_valid and isinstance(actual_cell, set)
                        else:
                            closure_valid = closure_valid and actual_cell == expected_cell
                if (_code_signature(wrapper.__code__) != _code_signature(template.__code__)
                        or not closure_valid
                        or wrapper.__defaults__ is not None or wrapper.__kwdefaults__ is not None):
                    raise ValueError("candidate_wrapper_binding_mismatch:" + name + "." + wrapper.__qualname__)
            signatures[name + "." + wrapper.__qualname__] = {
                "business": signature, "wrapper": _code_signature(wrapper.__code__),
                "defaults": digest(actual_defaults)}
    return signatures


def _stdlib_hashes(library):
    """Prune excluded packages before traversal; still reread every included byte."""
    library = Path(library)
    paths = []
    for directory, children, files in os.walk(library, followlinks=False):
        children[:] = [name for name in children if name != "site-packages"]
        for name in files:
            path = Path(directory) / name
            if path.suffix in (".py", ".so") and path.is_file():
                paths.append(path)
    paths.sort()
    with ThreadPoolExecutor(max_workers=16) as pool:
        hashes = pool.map(lambda path: hashlib.sha256(path.read_bytes()).hexdigest(), paths)
        return dict(zip((str(path.relative_to(library)) for path in paths), hashes))


def execution_fingerprint():
    root = Path(__file__).resolve().parents[1]
    paths = set(SOURCES)
    # Bind indirect local imports too, including lazy imports. This broader
    # source tree deliberately invalidates a plan after any business-code edit.
    for directory in ("domain", "storage", "collectors", "runtime", "app", "harness", "presentation"):
        paths.update(str(path.relative_to(root)) for path in (root / directory).rglob("*.py"))
    paths.update(path.name for path in root.glob("*.py") if not path.name.startswith("test_"))
    sources = {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
               for name in sorted(paths)}
    # Only stdlib and explicitly named local code are used by this executor.
    # Bind executable bytes as well as its implementation/version.
    binary = Path(sys.executable).resolve()
    environment = {"python": sys.version, "implementation": platform.python_implementation(),
                   "platform": platform.platform(), "executable": str(binary),
                   "executable_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                   "stdlib": {}}
    library = Path(sysconfig.get_path("stdlib")).resolve()
    environment["stdlib"] = _stdlib_hashes(library)
    return {"executor": EXECUTOR, "sources": sources, "environment": environment,
            "loaded_codes": _loaded_execution_codes(root)}


def reference_record(repository, reference, kind, *, before=None):
    if not isinstance(reference, dict):
        raise ValueError("candidate_reference_missing:" + kind)
    row = repository.get_record(reference.get("record_id"))
    recorded = parse_time((row or {}).get("recorded_at"))
    clock = parse_time(before) if before is not None else None
    if (not row or row["kind"] != kind or row["payload_hash"] != reference.get("payload_hash")
            or not recorded or (before is not None and (not clock or recorded > clock))):
        raise ValueError("candidate_reference_invalid:" + kind)
    return row


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate_documents(documents, *, input_schema):
    """Version 1 consumes every supported component; unknown transformations fail."""
    if set(documents) != set(COMPONENTS):
        raise ValueError("candidate_six_components_required")
    for name, body in documents.items():
        if not isinstance(body, dict) or body.get("schema") != name + "_candidate_v1":
            raise ValueError("candidate_component_schema_invalid:" + name)
    contract = documents["features"]
    entries = contract.get("features")
    if (set(contract) != {"schema", "input_schema", "features"}
            or contract["input_schema"] != input_schema or not isinstance(entries, dict)
            or not entries):
        raise ValueError("candidate_feature_contract_invalid")
    for name, item in entries.items():
        if (not isinstance(name, str) or not name or not isinstance(item, dict)
                or set(item) != {"unit", "transform_version", "source_family"}
                or not all(isinstance(value, str) and value for value in item.values())):
            raise ValueError("candidate_feature_spec_invalid")
    model = documents["model"]
    offset = model.get("algorithm") == "multinomial_market_offset_l2_v1"
    standardized = offset or model.get("algorithm") == "multinomial_softmax_l2_v1"
    model_keys = {"schema", "features", "coefficients", "intercept"}
    if standardized:
        model_keys |= {"algorithm", "means", "scales"}
        if (any(not isinstance(model.get(key), list) or len(model[key]) != len(entries)
                or not all(_number(value) for value in model[key])
                for key in ("means", "scales"))
                or any(value <= 0 for value in model["scales"])):
            raise ValueError("candidate_standardization_invalid")
    if (set(model) != model_keys
            or model["features"] != list(entries)
            or not isinstance(model["coefficients"], list)
            or len(model["coefficients"]) != 3
            or not isinstance(model["intercept"], list) or len(model["intercept"]) != 3
            or not all(_number(value) for value in model["intercept"])):
        raise ValueError("candidate_model_invalid")
    if any(not isinstance(row, list) or len(row) != len(entries)
           or not all(_number(value) for value in row) for row in model["coefficients"]):
        raise ValueError("candidate_coefficients_invalid")
    fusion = documents["fusion"]
    if offset:
        valid_fusion = fusion == {"schema": "fusion_candidate_v1",
                                  "method": "real_market_log_offset", "devig": "power"}
    elif standardized:
        prior = fusion.get("prior")
        valid_fusion = (
            set(fusion) == {"schema", "method", "weight", "prior"}
            and fusion.get("method") == "empirical_league_prior_not_market"
            and _number(fusion.get("weight")) and 0 <= fusion["weight"] <= 1
            and isinstance(prior, list) and len(prior) == 3
            and all(_number(value) and 0 <= value <= 1 for value in prior)
            and math.isclose(math.fsum(prior), 1, abs_tol=1e-12))
    else:
        valid_fusion = (set(fusion) == {"schema", "market_offset", "scale"}
                        and fusion.get("market_offset") == "normalized_inverse_decimal"
                        and _number(fusion.get("scale")) and fusion["scale"] >= 0)
    if not valid_fusion:
        raise ValueError("candidate_fusion_invalid")
    calibration = documents["calibration"]
    if calibration != {"schema": "calibration_candidate_v1", "method": "identity"}:
        if (set(calibration) != {"schema", "method", "temperature"}
                or calibration.get("method") != "temperature"
                or not _number(calibration.get("temperature")) or calibration["temperature"] <= 0):
            raise ValueError("candidate_unsupported_transform:calibration")
    for name, expected in (
        ("similarity", {"schema": "similarity_candidate_v1", "method": "disabled"}),
        ("risk", {"schema": "risk_candidate_v1", "method": "internal_only", "stake_fraction": 0}),
    ):
        if documents[name] != expected:
            raise ValueError("candidate_unsupported_transform:" + name)
    return FeatureRegistry([FeatureSpec(name, **item) for name, item in entries.items()])


def read_documents(base_dir, components):
    root = Path(base_dir).resolve()
    if not isinstance(components, dict) or set(components) != set(COMPONENTS):
        raise ValueError("candidate_six_components_required")
    documents, originals = {}, {}
    for name in COMPONENTS:
        item = components[name]
        if (not isinstance(item, dict) or set(item) != {"path", "sha256", "version", "algorithm"}
                or not all(isinstance(value, str) and value for value in item.values())):
            raise ValueError("candidate_component_binding_invalid")
        path = (root / item["path"]).resolve()
        if not path.is_relative_to(root):
            raise ValueError("candidate_component_outside_root")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError("candidate_component_hash_mismatch:" + name)
        originals[name] = raw.decode("utf-8")
        documents[name] = json.loads(originals[name])
    return documents, originals


def plan_schema(plan):
    if (not isinstance(plan, dict) or plan.get("schema") != 1
            or plan.get("mode") != MODE or plan.get("executor") != EXECUTOR
            or not plan.get("plan_id") or not plan.get("league") or not plan.get("input_schema")
            or type(plan.get("max_trials")) is not int or plan.get("max_trials") != 1
            or plan.get("method") != "expanding_walk_forward_same_day_exclusive"
            or plan.get("stopping_rule") != "complete_frozen_queue"
            or plan.get("baseline") != "market"
            or plan.get("champion") is not None):
        raise ValueError("candidate_plan_schema_invalid")
    # First implementation is a market-paired first package. A champion path
    # is refused until the immutable production counterpart is implemented.
    previous = None
    for name in WINDOWS:
        window = (plan.get("windows") or {}).get(name) or {}
        start, end = parse_time(window.get("start")), parse_time(window.get("end"))
        if (not start or not end or start >= end
                or (previous and start.astimezone(BEIJING).date()
                    <= previous.astimezone(BEIJING).date())):
            raise ValueError("candidate_window_invalid:" + name)
        previous = end
    queue = plan.get("queue")
    if not isinstance(queue, list) or not queue:
        raise ValueError("candidate_queue_empty")
    seen = set()
    start = parse_time(plan["windows"]["evaluation"]["start"])
    end = parse_time(plan["windows"]["evaluation"]["end"])
    for entry in queue:
        if (not isinstance(entry, dict)
                or set(entry) != {"fixture_id", "fixture", "checkpoint_at", "deadline"}
                or not isinstance(entry["fixture_id"], str) or not entry["fixture_id"]
                or entry["fixture_id"] in seen):
            raise ValueError("candidate_queue_identity_invalid")
        checkpoint, deadline = parse_time(entry["checkpoint_at"]), parse_time(entry["deadline"])
        if not checkpoint or not deadline or not start <= checkpoint <= deadline <= end:
            raise ValueError("candidate_checkpoint_invalid")
        seen.add(entry["fixture_id"])
    for key in ("min_samples", "min_days", "min_block_days"):
        if type(plan.get(key)) is not int or plan[key] < 1:
            raise ValueError("candidate_support_invalid")
    limits = plan.get("limits")
    required = {"top1_accuracy_min", "nll_max", "brier_max", "top1_delta_min",
                "nll_delta_max", "brier_delta_max", "draw_fp_delta_max",
                "draw_fn_delta_max", "upset_fp_delta_max", "upset_fn_delta_max"}
    if (not isinstance(limits, dict) or set(limits) != required
            or not all(_number(value) for value in limits.values())
            or not 0 <= limits["top1_accuracy_min"] <= 100
            or not 0 <= limits["brier_max"] <= 2 or limits["nll_max"] < 0):
        raise ValueError("candidate_limits_invalid")
    if plan.get("interval_method") != "contiguous_matchday_blocks_range_v1":
        raise ValueError("candidate_interval_method_invalid")
    policy = plan.get("market_chain_policy") or {}
    # Check policy separately; quotes are verified at the fixed checkpoint.
    age_key = ("max_capture_age_seconds" if policy.get("mode") == "first_seen_snapshot_v1"
               else "max_quote_age_seconds")
    if (policy.get("qualified") is not True or not policy.get("policy_version")
            or policy.get("mode") not in (None, "source_opening", "first_seen_snapshot_v1")
            or not _number(policy.get(age_key))
            or policy[age_key] <= 0
            or not _number(policy.get("max_market_skew_seconds"))
            or policy["max_market_skew_seconds"] < 0):
        raise ValueError("candidate_market_policy_invalid")
    return plan


class CandidatePlanRegistry:
    def __init__(self, base_dir):
        self.base_dir = Path(base_dir)
        self.repository = RevisionRepository(base_dir)

    def register(self, plan):
        plan = deepcopy(plan_schema(plan))
        clock = datetime.now(timezone.utc)
        if clock >= parse_time(plan["windows"]["evaluation"]["start"]):
            raise ValueError("candidate_plan_not_preregistered")
        if plan.get("execution_fingerprint") != execution_fingerprint():
            raise ValueError("candidate_execution_root_mismatch")
        documents, originals = read_documents(self.base_dir, plan["components"])
        validate_documents(documents, input_schema=plan["input_schema"])
        for entry in plan["queue"]:
            row = reference_record(self.repository, entry["fixture"], "fixture", before=clock)
            fixture = row["payload"]
            if (row["entity"] != entry["fixture_id"] or fixture.get("league") != plan["league"]
                    or fixture.get("fixture_id") != entry["fixture_id"]
                    or not parse_time(fixture.get("kickoff"))
                    or parse_time(entry["deadline"]) >= parse_time(fixture["kickoff"])
                    or fixture.get("status") not in ("scheduled", "upcoming", "not_started")):
                raise ValueError("candidate_preregistered_fixture_invalid")
        with self.repository.transaction() as connection:
            old = connection.execute(
                "SELECT payload FROM revisions WHERE kind='candidate_plan' AND entity=?",
                (plan["plan_id"],)).fetchall()
            refs = {name: store_input_object(self.repository, text, connection=connection)
                    for name, text in originals.items()}
            # Revision numbers are not part of content-object identity.
            refs = {name: {key: value for key, value in ref.items() if key != "revision"}
                    for name, ref in refs.items()}
            payload = {**plan, "artifact_objects": refs}
            if old and (len(old) != 1 or json.loads(old[0][0]) != payload):
                raise ValueError("candidate_plan_already_frozen")
            return self.repository.append_in_transaction(
                connection, "candidate_plan", plan["plan_id"], payload, idempotency_key=plan["plan_id"])

    def resolve(self, reference, *, before):
        row = reference_record(self.repository, reference, "candidate_plan", before=before)
        plan = plan_schema(row["payload"])
        history = self.repository.history("candidate_plan", plan["plan_id"])
        if (row["entity"] != plan["plan_id"] or len(history) != 1
                or parse_time(row["recorded_at"]) >= parse_time(plan["windows"]["evaluation"]["start"])
                or plan["execution_fingerprint"] != execution_fingerprint()):
            raise ValueError("candidate_plan_root_or_history_invalid")
        documents = {}
        if set(plan.get("artifact_objects") or {}) != set(COMPONENTS):
            raise ValueError("candidate_artifact_objects_missing")
        for name in COMPONENTS:
            text = load_input_object(self.repository, plan["artifact_objects"][name])
            reference_record(self.repository, plan["artifact_objects"][name],
                             "input_object", before=row["recorded_at"])
            if hashlib.sha256(text.encode()).hexdigest() != plan["components"][name]["sha256"]:
                raise ValueError("candidate_frozen_artifact_mismatch")
            documents[name] = json.loads(text)
        validate_documents(documents, input_schema=plan["input_schema"])
        return row, documents


def calculate_candidate(documents, market, feature_snapshot):
    """Independent recalculation never accepts precomputed probabilities."""
    values = [feature_snapshot["features"][name]["value"]
              for name in documents["model"]["features"]]
    if (feature_snapshot.get("passed") is not True
            or any(not _number(value) for value in values)):
        raise ValueError("candidate_feature_snapshot_unqualified")
    model = documents["model"]
    offset = model.get("algorithm") == "multinomial_market_offset_l2_v1"
    standardized = offset or model.get("algorithm") == "multinomial_softmax_l2_v1"
    if standardized:
        values = [(value - mean) / scale
                  for value, mean, scale in zip(values, model["means"], model["scales"])]
    residual = [intercept + math.fsum(value * coefficient for value, coefficient in zip(values, row))
                for intercept, row in zip(model["intercept"], model["coefficients"])]
    if not all(_number(value) for value in residual):
        raise ValueError("candidate_logits_nonfinite")
    if offset:
        from domain.direction_training import validate_prior
        validate_prior(market)
        result = _softmax([math.log(p)+r for p, r in zip(market, residual)])
    elif standardized:
        probabilities = _softmax(residual)
        fusion = documents["fusion"]
        result = [fusion["weight"] * probability + (1 - fusion["weight"]) * prior
                  for probability, prior in zip(probabilities, fusion["prior"])]
    else:
        result = market_residual_probabilities(market, residual, scale=documents["fusion"]["scale"])
    calibration = documents["calibration"]
    if calibration["method"] == "temperature":
        result = _softmax([math.log(max(value, 1e-12)) / calibration["temperature"]
                          for value in result])
    return {"candidate": result, "market": market, "residual": residual}


def _softmax(logits):
    if not all(_number(value) for value in logits):
        raise ValueError("candidate_logits_nonfinite")
    exponentials = [math.exp(value - max(logits)) for value in logits]
    total = math.fsum(exponentials)
    return [value / total for value in exponentials]


def candidate_inputs(repository, plan, documents, entry, market_ref, feature_refs, *, as_of):
    """Re-read evidence and clocks; candidate identity does not lower data gates."""
    from domain.market_capture import attach_captured_chain
    clock = parse_time(as_of)
    if (not clock or not parse_time(entry["checkpoint_at"]) <= clock <= parse_time(entry["deadline"])):
        raise ValueError("candidate_fixture_checkpoint_invalid")
    return native_model_inputs(repository, plan, documents, entry, market_ref, feature_refs, as_of=as_of)


def native_model_inputs(repository, plan, documents, entry, market_ref, feature_refs, *, as_of):
    """共同原生数据校验；在线模型无需复用已结束的验收队列检查点。"""
    from domain.evidence_records import evidence_eligible
    from domain.market_capture import attach_captured_chain
    clock = parse_time(as_of)
    fixture_row = reference_record(repository, entry["fixture"], "fixture", before=clock)
    fixture = fixture_row["payload"]
    if (fixture_row["entity"] != entry["fixture_id"] or fixture.get("league") != plan["league"]
            or not clock
            or not clock < parse_time(fixture.get("kickoff"))
            or fixture.get("status") not in ("scheduled", "upcoming", "not_started")):
        raise ValueError("candidate_fixture_checkpoint_invalid")
    eligible = [row for row in repository.history("fixture", entry["fixture_id"])
                if parse_time(row["recorded_at"]) <= clock]
    if not eligible or eligible[-1]["record_id"] != fixture_row["record_id"]:
        raise ValueError("candidate_fixture_revision_changed")
    proof = repository.get_record(fixture.get("evidence_id"))
    if fixture.get("evidence_id") is not None and (not proof or proof["kind"] != "fixture_evidence"
            or not parse_time(proof["recorded_at"]) or parse_time(proof["recorded_at"]) > clock
            or not evidence_eligible(proof["payload"], as_of=as_of)
            or any(proof["payload"].get("fixture", {}).get(key) != fixture.get(key)
                   for key in ("league", "season", "home_team", "away_team", "kickoff", "status"))):
        raise ValueError("candidate_fixture_evidence_invalid")
    market_row = reference_record(repository, market_ref, "market_evidence", before=clock)
    evidence = market_row["payload"]
    payload = evidence.get("payload") or {}
    if not evidence_eligible(evidence, as_of=as_of):
        raise ValueError("candidate_market_unavailable")
    provider_id = str((proof or {}).get("payload", {}).get("provider_id")
                      or fixture.get("provider_id") or "")
    market_provider = (proof or {}).get("payload", {}).get("provider") or fixture.get("provider")
    from domain.native_qualification import IDENTITY_SCHEMA_V2, verify_native_identity
    if proof and proof["payload"].get("schema") == IDENTITY_SCHEMA_V2:
        checked = verify_native_identity(repository,
            {"record_id": proof["record_id"], "payload_hash": proof["payload_hash"]},
            fixture, before=clock.isoformat())
        if checked["provider"] == "okooo":
            provider_id = checked["fact"]["native_event_id"]
        elif checked["corroborating_provider"] == "okooo":
            provider_id = checked["corroborating_fact"]["native_event_id"]
        else:
            raise ValueError("candidate_market_provider_mapping_invalid")
        market_provider = "okooo"
    if (not provider_id or market_row["entity"] != provider_id
            or str(payload.get("match_id")) != provider_id
            or payload.get("identity_verified") is not True
            or (payload.get("home_team"), payload.get("away_team")) !=
               (fixture.get("home_team"), fixture.get("away_team"))
            or payload.get("league_code") != plan["league"]
            or payload.get("match_date") != parse_time(fixture["kickoff"]).astimezone(BEIJING).date().isoformat()):
        raise ValueError("candidate_market_identity_invalid")
    raw_id = (payload.get("market_chain_capture") or {}).get("raw_record_id")
    raw = repository.get_record(raw_id)
    if (not raw or raw["kind"] != "raw_market_capture" or raw["entity"] != provider_id
            or not parse_time(raw["recorded_at"]) or parse_time(raw["recorded_at"]) > clock
            or raw["payload"].get("provider") != market_provider
            or raw["payload"].get("payload_hash") != digest(raw["payload"].get("payload"))):
        raise ValueError("candidate_market_raw_invalid")
    reconstructed = deepcopy(raw["payload"]["payload"])
    if payload.get("market_capture_mode") == "first_seen_snapshot_v1":
        from domain.market_capture import first_seen_reference, reconstruct_snapshot_capture
        baseline = payload["market_chain_capture"].get("baseline_reference")
        if baseline != first_seen_reference(repository, raw["payload"]["payload"],
                                            before=raw["payload"]["first_seen_at"],
                                            exclude_record_id=raw_id):
            raise ValueError("candidate_market_first_seen_changed")
        reconstructed = reconstruct_snapshot_capture(repository, raw, baseline_reference=baseline)
        if raw["payload"]["first_seen_at"] != evidence["first_seen_at"]:
            raise ValueError("candidate_market_capture_clock_mismatch")
    else:
        attach_captured_chain(reconstructed,
                              raw_reference={"record_id": raw_id, "payload_hash": raw["payload_hash"]},
                              captured_at=evidence["first_seen_at"])
    if digest(reconstructed) != digest(payload):
        raise ValueError("candidate_market_chain_not_reproducible")
    chain = assess_current_market(payload, as_of=as_of, policy=plan["market_chain_policy"])
    if not assess_full_real_market(payload)["passed"] or not chain["passed"]:
        raise ValueError("candidate_three_market_gate_failed")
    registry = validate_documents(documents, input_schema=plan["input_schema"])
    if not isinstance(feature_refs, dict) or set(feature_refs) != set(registry.specs):
        raise ValueError("candidate_feature_queue_incomplete")
    values = {}
    for name, reference in feature_refs.items():
        row = reference_record(repository, reference, "feature_evidence", before=clock)
        if row["payload"].get("league") != plan["league"]:
            raise ValueError("candidate_feature_league_mismatch")
        values[name] = row["payload"].get("value")
    snapshot = registry.snapshot(values, feature_refs, as_of=as_of,
        cutoff_date=parse_time(fixture["kickoff"]).astimezone(BEIJING).date().isoformat(),
        provider_version=plan["input_schema"], repository=repository, fixture_id=entry["fixture_id"])
    if not snapshot["passed"]:
        raise ValueError("candidate_features_unqualified:" + ",".join(snapshot["errors"]))
    for feature in snapshot["features"].values():
        target = feature.get("target_fixture") or {}
        if (target.get("record_id") != fixture_row["record_id"]
                or target.get("payload_hash") != fixture_row["payload_hash"]):
            raise ValueError("candidate_feature_target_revision_mismatch")
    euro = payload["欧赔"]["final"]
    prices = [float(euro[key])
              for key in ("home", "draw", "away")]
    inverse = [1 / value for value in prices]
    market = [value / sum(inverse) for value in inverse]
    if documents["model"].get("algorithm") == "multinomial_market_offset_l2_v1":
        from domain.market_devig import power
        market = power(prices)
    return {"fixture": fixture, "feature_snapshot": snapshot,
            "market_chain_gate": chain, **calculate_candidate(documents, market, snapshot)}
