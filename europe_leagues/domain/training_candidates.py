"""训练候选的不可变研究登记；导出、研究通过和正式激活是不同状态。"""
from copy import deepcopy
import ast
import hashlib
import json

from storage.input_objects import load_input_object, store_input_object
from storage.revisions import RevisionRepository, RevisionConflict, digest


class TrainingCandidateRegistry:
    def __init__(self, base_dir):
        self.repository = RevisionRepository(base_dir)

    def register_research(self, *, league, producer, artifacts, inputs, metadata):
        """保存实际传入的UTF-8原字节；未知输入闭包永远不提升在线资格。"""
        if not isinstance(league, str) or not league or not isinstance(producer, str) or not producer:
            raise ValueError("training_candidate_identity_missing")
        if not isinstance(artifacts, dict) or not artifacts:
            raise ValueError("training_candidate_artifacts_missing")
        if not isinstance(inputs, dict) or not inputs or not isinstance(metadata, dict):
            raise ValueError("training_candidate_inputs_missing")
        packages = {}
        for category, documents in (("artifacts", artifacts), ("inputs", inputs)):
            packages[category] = {}
            for name, raw in documents.items():
                if not isinstance(name, str) or not name or not isinstance(raw, bytes):
                    raise ValueError("training_candidate_document_invalid")
                # All current training outputs are JSON/CSV/Python. Do not reserialize
                # JSON before saving: original whitespace and bytes remain auditable.
                packages[category][name] = raw.decode("utf-8")
        with self.repository.transaction() as connection:
            references = {}
            for category, documents in packages.items():
                references[category] = {}
                for name, text in documents.items():
                    reference = store_input_object(self.repository, text, connection=connection)
                    # Store returns revision on insertion but not on reuse. It
                    # is not part of content identity and must not alter a bundle.
                    references[category][name] = {
                        key: reference[key] for key in
                        ("record_id", "payload_hash", "raw_sha256", "raw_bytes")}
            payload = {
                "schema": 1, "league": league, "producer": producer,
                "evidence_mode": "POSTHOC_EXPLORATION",
                "deployment_authorized": False, "all_inputs_bound": False,
                "qualification_reason": "research_registration_is_not_live_acceptance",
                "metadata": deepcopy(metadata), **references,
            }
            identity = digest(payload)
            return self.repository.append_in_transaction(
                connection, "training_candidate", league + ":" + identity,
                payload, idempotency_key=identity)

    def resolve(self, reference):
        if not isinstance(reference, dict):
            raise RevisionConflict("training_candidate_reference_invalid")
        item = self.repository.get_record(reference.get("record_id"))
        body = item["payload"] if item else {}
        if (not item or item["kind"] != "training_candidate"
                or item["payload_hash"] != reference.get("payload_hash")
                or item["entity"] != body.get("league", "") + ":" + digest(body)
                or body.get("schema") != 1
                or body.get("evidence_mode") != "POSTHOC_EXPLORATION"
                or body.get("deployment_authorized") is not False
                or body.get("all_inputs_bound") is not False):
            raise RevisionConflict("training_candidate_reference_invalid")
        documents = {}
        for category in ("artifacts", "inputs"):
            entries = body.get(category)
            if not isinstance(entries, dict) or not entries:
                raise RevisionConflict("training_candidate_documents_missing")
            documents[category] = {}
            for name, linked in entries.items():
                text = load_input_object(self.repository, linked)
                if hashlib.sha256(text.encode("utf-8")).hexdigest() != linked["raw_sha256"]:
                    raise RevisionConflict("training_candidate_content_invalid")
                documents[category][name] = text.encode("utf-8")
        return {"record": item, "documents": documents, "deployment_authorized": False}

    def candidate_documents(self, reference, *, artifact_name, input_schema):
        """导出已知研究数学包；保持原字节引用，导出不授予任何在线资格。"""
        from domain.candidate_execution import validate_documents
        resolved = self.resolve(reference)
        record = resolved["record"]
        if record["payload"]["producer"] in ("independent_league_direction_training_v1",
                                             "independent_league_market_score_training_v1"):
            return self._direction_documents(resolved, artifact_name=artifact_name,
                                             input_schema=input_schema)
        if record["payload"]["producer"] != "observed_native_four_stage_research_raw_utc_v3":
            raise ValueError("training_candidate_adapter_unsupported")
        originals = resolved["documents"]
        if artifact_name not in originals["artifacts"] or "producer.py" not in originals["inputs"]:
            raise ValueError("training_candidate_adapter_document_missing")
        # Only a literal feature-order declaration is read. Producer code is
        # never imported, evaluated or invoked.
        tree = ast.parse(originals["inputs"]["producer.py"])
        declarations = [node for node in tree.body if isinstance(node, ast.Assign)
                        and any(isinstance(target, ast.Name) and target.id == "FEATURES"
                                for target in node.targets)]
        features = ["home_xg_for_mean", "home_xg_against_mean",
                    "away_xg_for_mean", "away_xg_against_mean"]
        if len(declarations) != 1 or ast.literal_eval(declarations[0].value) != features:
            raise ValueError("training_candidate_adapter_feature_order_invalid")
        artifact = json.loads(originals["artifacts"][artifact_name])
        if (artifact.get("status") != "RESEARCH_READY"
                or artifact.get("league") != record["payload"]["league"]
                or artifact.get("evidence_mode") != "POSTHOC_EXPLORATION"
                or artifact.get("production_activation_authorized") is not False
                or artifact.get("native_feature_qualified") is not False):
            raise ValueError("training_candidate_adapter_boundary_invalid")
        model = artifact.get("model") or {}
        coefficients = model.get("coefficients")
        if (model.get("algorithm") != "multinomial_softmax_l2_v1"
                or not isinstance(coefficients, list) or len(coefficients) != 3
                or any(not isinstance(row, list) or len(row) != 5 for row in coefficients)
                or artifact.get("calibration_method") not in (
                    "league_temperature_nll_plus_brier",
                    "global_temperature_plus_ligue1_shrunk_residual")):
            raise ValueError("training_candidate_adapter_model_invalid")
        documents = {
            "model": {"schema": "model_candidate_v1", "algorithm": model["algorithm"],
                      "features": features, "means": model.get("means"), "scales": model.get("scales"),
                      "intercept": [row[0] for row in coefficients],
                      "coefficients": [row[1:] for row in coefficients]},
            "features": {"schema": "features_candidate_v1", "input_schema": input_schema,
                         "features": {name: {"unit": "expected_goals_per_match",
                                            "transform_version": "native_history_mean_v1",
                                            "source_family": "native_team_history"}
                                      for name in features}},
            "fusion": {"schema": "fusion_candidate_v1",
                       "method": "empirical_league_prior_not_market",
                       "weight": artifact.get("fusion_weight"), "prior": model.get("prior")},
            "calibration": {"schema": "calibration_candidate_v1", "method": "temperature",
                            "temperature": artifact.get("calibration_temperature")},
            "similarity": {"schema": "similarity_candidate_v1", "method": "disabled"},
            "risk": {"schema": "risk_candidate_v1", "method": "internal_only", "stake_fraction": 0},
        }
        validate_documents(documents, input_schema=input_schema)
        return {"documents": deepcopy(documents), "deployment_authorized": False,
                "evidence_mode": "POSTHOC_EXPLORATION",
                "source_reference": {key: record[key] for key in ("record_id", "payload_hash")},
                "source_artifact": deepcopy(record["payload"]["artifacts"][artifact_name]),
                "source_inputs": deepcopy(record["payload"]["inputs"]),
                "calibration_fit_method": artifact["calibration_method"]}

    def _direction_documents(self, resolved, *, artifact_name, input_schema):
        """按可信版本固定适配；不执行制品携带的Python，不创建生产资格。"""
        from domain.direction_training import FEATURES, INPUT_SCHEMA, SETTINGS, documents
        offset = resolved["record"]["payload"]["producer"] == "independent_league_market_score_training_v1"
        if offset:
            from domain.direction_market_training import FEATURES, INPUT_SCHEMA, SETTINGS, documents
        from domain.candidate_execution import validate_documents
        record, originals = resolved["record"], resolved["documents"]
        if artifact_name not in originals["artifacts"] or "producer.py" not in originals["inputs"]:
            raise ValueError("training_candidate_adapter_document_missing")
        tree = ast.parse(originals["inputs"]["producer.py"])
        declared = [node for node in tree.body if isinstance(node, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "FEATURES" for t in node.targets)]
        if len(declared) != 1 or ast.literal_eval(declared[0].value) != FEATURES:
            raise ValueError("training_candidate_adapter_feature_order_invalid")
        artifact = json.loads(originals["artifacts"][artifact_name])
        model = artifact.get("model") or {}
        if (input_schema != INPUT_SCHEMA or artifact.get("status") != "TRAINED_CANDIDATE"
                or artifact.get("league") != record["payload"]["league"]
                or artifact.get("evidence_mode") != "POSTHOC_EXPLORATION"
                or artifact.get("production_activation_authorized") is not False
                or artifact.get("native_feature_qualified") is not False
                or model.get("settings") != SETTINGS or model.get("features") != FEATURES
                or model.get("algorithm") != ("multinomial_market_offset_l2_v1" if offset
                                              else "multinomial_softmax_l2_v1")
                or not isinstance(model.get("coefficients"), list)
                or len(model["coefficients"]) != 3
                or any(not isinstance(row, list) or len(row) != len(FEATURES)+1 for row in model["coefficients"])):
            raise ValueError("training_candidate_adapter_boundary_invalid")
        exported = documents(model, input_schema=input_schema)
        validate_documents(exported, input_schema=input_schema)
        return {"documents": deepcopy(exported), "deployment_authorized": False,
                "evidence_mode": "POSTHOC_EXPLORATION",
                "source_reference": {key: record[key] for key in ("record_id", "payload_hash")},
                "source_artifact": deepcopy(record["payload"]["artifacts"][artifact_name]),
                "source_inputs": deepcopy(record["payload"]["inputs"]),
                "calibration_fit_method": "identity_no_fit"}
