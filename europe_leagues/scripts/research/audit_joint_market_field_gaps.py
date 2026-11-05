"""Read raw bound snapshots and audit market fields without changing training inputs."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from domain.market_quality import assess_full_real_market
from domain.odds import parse_handicap_value
from scripts.research_change_market_residual import snapshot_index
from scripts.research.research_joint_top1_utility import read, save, digest


def run(work):
    source = work/"complete_chain_oof_2026-11-01/oof.json"
    bindings_path = work/"direction_market_repair_2026-10-31/verified/predictions.json"
    features_path = work/"change_direction_round39_2026-10-31/features.json"
    archive = work/"early_season_training_2026-10-28/full_cli/inputs/audited_inputs.json.gz"
    paths = (source, bindings_path, features_path, archive,
             ROOT/"domain/odds.py", ROOT/"domain/market_quality.py")
    hashes = {str(p): digest(p) for p in paths}
    expected = read(work/"change_direction_round39_2026-10-31/source_hashes.json")
    assert hashes[str(archive)] == expected[str(archive)]
    targets = [r for r in read(source) if r["reference_target"]]
    assert len(targets) == 258
    bindings = {r["id"]: r["market_binding"] for r in read(bindings_path)}
    features = {r["id"]: r for r in read(features_path)}
    snapshots = snapshot_index(archive)
    checked = []
    extra_paths = {}
    for r in targets:
        b = bindings[r["id"]]
        if b.get("snapshot_sha256") in snapshots:
            snapshot = snapshots[b["snapshot_sha256"]]
            source_evidence = {"archive_canonical_sha256": b["snapshot_sha256"]}
        else:
            path = Path(b.get("repaired_snapshot") or b["retained_source_path"])
            actual = digest(path)
            assert actual == (b.get("repaired_snapshot_sha256") or b["raw_sha256"])
            snapshot = read(path)
            extra_paths[str(path)] = actual
            source_evidence = {"path": str(path), "sha256": actual}
        h = hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if b.get("snapshot_sha256"):
            assert h == b["snapshot_sha256"]
        gate = assess_full_real_market(snapshot)
        assert gate["passed"], (r["id"], gate)
        inv = [1/snapshot["欧赔"]["final"][k] for k in ("home", "draw", "away")]
        p = [v/sum(inv) for v in inv]
        assert max(abs(a-c) for a, c in zip(p, r["market_probability"])) < 1e-12
        f = features[r["id"]]["market_features"]
        gaps = [k for k, v in enumerate(f[:10]) if not math.isfinite(v)]
        assert r["market_fields_complete"] == (not gaps)
        asian = snapshot["亚值"]
        parsed = {phase: parse_handicap_value(
            asian[phase].get("handicap_value") if
            asian[phase].get("handicap_value") is not None else
            asian[phase].get("handicap_text")) for phase in ("initial", "final")}
        checked.append({
            "id": r["id"], "match_id": b["match_id"], "league": r["league"],
            "date": r["date"], "home": r["home"], "away": r["away"],
            "snapshot_sha256": h, "gate": gate, "missing_derived_indices": gaps,
            "source_evidence": source_evidence,
            "asian_initial_text": asian["initial"].get("handicap_text"),
            "asian_final_text": asian["final"].get("handicap_text"),
            "parsed_handicap": parsed,
        })
    gaps = [r for r in checked if r["missing_derived_indices"]]
    assert all(r["parsed_handicap"]["initial"] is not None and
               r["parsed_handicap"]["final"] is not None for r in gaps)
    assert hashes == {str(p): digest(p) for p in paths}
    assert all(digest(Path(p)) == h for p, h in extra_paths.items())
    hashes.update(extra_paths)
    out = work/"joint_market_field_audit_2026-11-02"
    out.mkdir(exist_ok=True)
    save(out/"audit.json", {"status": "PASS_RAW_THREE_MARKETS_DERIVED_GAP_IDENTIFIED",
        "targets": 258, "raw_three_market_passed": len(checked),
        "derived_complete": len(checked)-len(gaps), "derived_gaps": gaps,
        "rows": checked, "source_hashes": hashes, "training_inputs_changed": False,
        "scope": "postmatch_refetch_historical_research"})
    lines = ["# 真实三盘与衍生字段独立核验", "",
        f"258场绑定原始快照重新通过真实三盘质量门；{len(gaps)}场让球数字字段为空，"
        "共享中文盘口解析器可以从已采集文本恢复。当前训练输入保持原版本，固定分母258。"
        "原始快照为历史赛后研究来源，不证明赛前冻结预测能力。",
        "", "|比赛|初盘文本→数值|终盘文本→数值|缺失特征坐标|",
        "|---|---|---|---|"]
    for r in gaps:
        lines.append(f"|{r['home']} vs {r['away']}|{r['asian_initial_text']}→"
                     f"{r['parsed_handicap']['initial']}|{r['asian_final_text']}→"
                     f"{r['parsed_handicap']['final']}|{r['missing_derived_indices']}|")
    lines += ["", "根因：研究特征入口只读取数字字段，未在字段为空时调用"
              "已有的 `domain.odds.parse_handicap_value`。这两场并非没有真实亚盘。",
              "", "[全部258场质量门与源指纹](audit.json)。"]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    print("PASS_RAW_THREE_MARKETS", len(checked), "DERIVED_GAPS", len(gaps), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    run(p.parse_args().work.resolve())
