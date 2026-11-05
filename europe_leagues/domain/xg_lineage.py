"""xG实际消费的比分、别名与变换字节引用；旧事实时钟未知，不授予在线资格。"""
import base64
import hashlib
import json
from pathlib import Path

from storage.input_objects import load_input_object, store_input_object
from storage.revisions import RevisionRepository, digest


def _load_observation(repository, reference):
    item = repository.get_record((reference or {}).get("record_id"))
    if (not item or item["kind"] != "feature_input_observation"
            or item["payload_hash"] != reference.get("payload_hash")):
        raise ValueError("xg_lineage_input_reference_invalid")
    body = item["payload"]
    text = load_input_object(repository, body["body_object"])
    raw = (text.encode("utf-8") if body["body_codec"] == "utf8"
           else base64.b64decode(text, validate=True))
    if (hashlib.sha256(raw).hexdigest() != body["raw_sha256"]
            or len(raw) != body["byte_length"]):
        raise ValueError("xg_lineage_input_bytes_invalid")
    return item, raw


def record_xg_lineage(base_dir, league, rows, observation, mapping, aliases):
    """绑定实际读取hash；登记前文件变化则拒绝，不以当前内容替代已消费内容。"""
    from domain.source_capture import record_file_read_package
    from datetime import datetime, timezone
    repository = RevisionRepository(base_dir)
    root = Path(base_dir).resolve()
    # 测试/隔离实例仍执行项目实现，代码路径以实现根为界，逐字节另存；
    # 数据观察限定base_dir，不能把别处事实表误绑给本实例。
    code_root = Path(__file__).resolve().parents[1]
    observed_data, code_objects = {}, {}
    for name, entry in observation["files"].items():
        path = Path(name).resolve()
        if path.is_relative_to(root):
            observed_data[name] = entry
        elif path.is_relative_to(code_root) and path.suffix == ".py":
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                raise ValueError("xg_lineage_transform_changed")
            with repository.transaction() as connection:
                code_objects[str(path.relative_to(code_root))] = store_input_object(
                    repository, raw.decode("utf-8"), connection=connection)
        else:
            raise ValueError("xg_lineage_input_scope_invalid")
    package = record_file_read_package(repository, {
        "file_inputs": observed_data, "read_gaps": observation["gaps"]})
    if not package["complete"]:
        raise ValueError("xg_lineage_actual_reads_incomplete")
    inputs = {}
    for ref in package["references"]:
        item, _ = _load_observation(repository, ref)
        inputs[item["entity"]] = ref
    # 在真实实例代码也属于base_dir，仍从相同观察对象抽取明确的变换原文引用。
    for name in observation["files"]:
        path = Path(name).resolve()
        if path.is_relative_to(code_root) and path.suffix == ".py":
            relative = str(path.relative_to(code_root))
            if relative in inputs:
                code_objects[relative] = inputs[relative]
    now = datetime.now(timezone.utc).isoformat()
    derived = {r["source_id"]: {k: r[k] for k in (
        "date", "home", "away", "hg", "ag", "xh", "xa", "source_datetime",
        "source_path", "source_row")} for r in rows}
    body = {
        "schema": "xg_lineage_v1", "league": league, "rows": derived, "inputs": inputs,
        "transform_sources": code_objects, "mapping": mapping, "aliases": aliases,
        "event_time": now, "first_seen_at": now, "available_at": None, "verified": False,
        "native_score_available_at": None, "native_alias_available_at": None,
        "qualification_scope": "actual_bytes_and_derived_identity_only",
        "alias_input_mode": ("original_bytes" if "okooo_team_aliases.json" in inputs
                             else "missing_file_empty_mapping"),
        "deployment_authorized": False,
    }
    # 逐行从原观察比分表复读；调用者不能用row内容冒充原行。
    for row in rows:
        _verify_score_row(repository, body, row)
    return repository.append("xg_lineage", league + ":" + digest(derived), body)


def load_xg_lineage(repository, reference):
    item = repository.get_record((reference or {}).get("record_id"))
    body = (item or {}).get("payload") or {}
    if (not item or item["kind"] != "xg_lineage"
            or item["payload_hash"] != reference.get("payload_hash")
            or body.get("schema") != "xg_lineage_v1"
            or item["entity"] != body.get("league", "") + ":" + digest(body.get("rows"))
            or body.get("verified") is not False or body.get("available_at") is not None
            or body.get("deployment_authorized") is not False):
        raise ValueError("xg_lineage_reference_invalid")
    if not body.get("inputs") or not body.get("transform_sources"):
        raise ValueError("xg_lineage_inputs_or_transform_missing")
    for ref in body["inputs"].values():
        _load_observation(repository, ref)
    alias_ref = body["inputs"].get("okooo_team_aliases.json")
    if alias_ref:
        from collectors.aliasing import parse_team_alias_map
        _, alias_raw = _load_observation(repository, alias_ref)
        if parse_team_alias_map(json.loads(alias_raw)) != body["aliases"]:
            raise ValueError("xg_lineage_alias_bytes_mismatch")
    elif body.get("alias_input_mode") != "missing_file_empty_mapping" or body.get("aliases"):
        raise ValueError("xg_lineage_alias_missing_branch_invalid")
    for ref in body["transform_sources"].values():
        item = repository.get_record(ref.get("record_id"))
        if item and item["kind"] == "feature_input_observation":
            _load_observation(repository, ref)
        else:
            load_input_object(repository, ref)
    for row in body["rows"].values():
        _verify_score_row(repository, body, row)
    return body


def _verify_score_row(repository, body, row):
    source = row["source_row"]
    root_suffix = str(Path(row["source_path"]).name)
    league_path = body["league"] + "/" + root_suffix
    reference = body["inputs"].get(league_path)
    if not reference or source.get("league") != body["league"]:
        raise ValueError("xg_lineage_score_source_missing")
    _, raw = _load_observation(repository, reference)
    expected = [source[key] for key in (
        "match_date", "match_time", "home_team", "score_text", "away_team", "note")]
    count = sum([part.strip() for part in line.strip().strip("|").split("|")] == expected
                for line in raw.decode("utf-8").splitlines() if line.strip().startswith("|"))
    if not count:
        raise ValueError("xg_lineage_score_row_not_in_original")
    from result_manager import ResultManager
    from collectors.aliasing import normalize_team_name
    pair = ResultManager._parse_completed_score(source["score_text"])
    if (pair != (row["hg"], row["ag"]) or source["match_date"] != row["date"]
            or normalize_team_name(body["league"], source["home_team"], body["aliases"]) != row["home"]
            or normalize_team_name(body["league"], source["away_team"], body["aliases"]) != row["away"]):
        raise ValueError("xg_lineage_score_identity_mismatch")


def verify_xg_lineage_row(repository, body, league, row, native):
    from collectors.aliasing import normalize_team_name
    recorded = body["rows"].get(str(row["source_id"]))
    if (not recorded or body["league"] != league
            or recorded != {key: row[key] for key in recorded}):
        raise ValueError("xg_lineage_derived_row_mismatch")
    try:
        names = tuple(normalize_team_name(league, body["mapping"][native[s]["title"]],
                                          body["aliases"]) for s in ("h", "a"))
    except (KeyError, TypeError):
        raise ValueError("xg_lineage_native_team_mapping_missing") from None
    if names != (row["home"], row["away"]):
        raise ValueError("xg_lineage_native_team_identity_mismatch")
