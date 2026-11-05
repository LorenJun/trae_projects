"""方向模型自身盘口队列：原始冻结绑定独立于旧模型能否生成预测。"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

from domain.odds import parse_handicap_value


def frozen_bindings(base_dir):
    """同批原生基线先绑盘口后执行冷启动；excluded仍保存完整绑定证据。"""
    root = Path(base_dir).parent/"native_walkforward_2026-10-31/completed"
    bindings = {}
    for name in ("excluded.json", "predictions.json"):
        path = root/name
        raw = path.read_bytes()
        source_hash = hashlib.sha256(raw).hexdigest()
        for row in json.loads(raw):
            if "market_binding" not in row:
                continue
            key = (row["league"], row["id"])
            if key in bindings:
                raise ValueError("direction_market_binding_duplicate")
            bindings[key] = {"row": row, "binding": deepcopy(row["market_binding"]),
                             "source_path": str(path),
                             "source_sha256": source_hash}
    return bindings


def binding_for(row, bindings):
    entry = bindings.get((row["league"], row["id"]))
    if not entry:
        return {"passed": False, "reason": "direction_original_market_binding_missing"}
    original = entry["row"]
    if any(original[key] != row[key] for key in
           ("league", "id", "date", "kickoff", "home_id", "away_id", "goals")):
        raise ValueError("direction_original_market_identity_changed:"+row["id"])
    return {**deepcopy(entry["binding"]),
            "original_binding_source": entry["source_path"],
            "original_binding_source_sha256": entry["source_sha256"]}


def reparse_asian(snapshot):
    """明确原始双盘口行重算全部公司，再重算众数线与水位；保留原字节在调用层。"""
    changed = deepcopy(snapshot)
    block = changed.get("亚值")
    if not isinstance(block, dict):
        return changed, []
    pattern = re.compile(r"(\d+(?:\.\d+)?)\s*([\u4e00-\u9fff/]+)\s*(\d+(?:\.\d+)?)"
                         r"\s*(\d+(?:\.\d+)?)\s*([\u4e00-\u9fff/]+)\s*(\d+(?:\.\d+)?)")
    corrections = []
    for company in block.get("companies") or []:
        text = str(company.get("_matched_line") or "").replace("／", "/")
        matches = list(pattern.finditer(text))
        if len(matches) != 1:
            continue
        match = matches[0]
        for phase, offset in (("initial", 0), ("final", 3)):
            label = match.group(2+offset)
            line = parse_handicap_value(label)
            if line is None:
                raise ValueError("direction_asian_raw_unparseable")
            current = company.get(phase) or {}
            if current.get("handicap_value") != line or current.get("handicap_text") != label:
                corrections.append({"company": company.get("company"), "phase": phase,
                    "original": deepcopy(current), "raw_line": text, "line": line, "label": label})
            current.update(home_water=float(match.group(1+offset)), away_water=float(match.group(3+offset)),
                           handicap_text=label, handicap_value=line, handicap=line)
            company[phase] = current
        company["delta"] = {key: round(company["final"][key]-company["initial"][key], 4)
                            for key in ("home_water", "away_water", "handicap_value")}
    if corrections:
        from collections import Counter
        for phase in ("initial", "final"):
            valid = [c[phase] for c in block.get("companies") or []
                     if isinstance(c.get(phase), dict) and c[phase].get("handicap_value") is not None]
            counts = Counter(c["handicap_value"] for c in valid)
            if not counts:
                raise ValueError("direction_asian_no_reparsed_companies")
            line = max(counts, key=lambda value: (counts[value], -abs(value)))
            selected = [c for c in valid if c["handicap_value"] == line]
            representative = deepcopy(selected[0])
            for key in ("home_water", "away_water"):
                representative[key] = round(sum(c[key] for c in selected)/len(selected), 4)
            block[phase] = representative
            block.setdefault("consensus", {}).update({
                phase+"_handicap": line, phase+"_handicap_text": representative["handicap_text"]})
        block["delta"] = {key: round(block["final"][key]-block["initial"][key], 4)
                          for key in ("home_water", "away_water", "handicap_value")}
    return changed, corrections
