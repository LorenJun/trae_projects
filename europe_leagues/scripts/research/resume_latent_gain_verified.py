"""第135轮正确第97轮对照与多方案风险恢复；冻结原源代码保持不变。"""
import copy
import os
from pathlib import Path
import shutil
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research import research_latent_gain_gate as gate
from scripts.research.diagnose_scheme_gain_results import execute as diagnose

W = ROOT.parent


def readback(hashes):
    for p, sha in hashes.items():
        assert digest(p) == sha, p


def verified_report():
    folder = W/"change_direction_round135_2026-10-31"
    vp = W/"change_direction_round135_verification_2026-10-31.json"
    op = W/"change_direction_round135_oof_verification_2026-11-01.json"
    mp = W/"change_direction_round135_metrics_2026-10-31.json"
    rp = W/"change_direction_round135_day_risk_audit_2026-10-31.json"
    pipeline = W/"change_direction_round135_pipeline_2026-11-01.json"
    v, o, m, r = [load(p) for p in (vp, op, mp, rp)]
    assert load(pipeline)["status"] == "PASS"
    assert v["status"] == o["status"] == m["status"] == "PASS"
    assert v["choices"] == 1548 and v["all_fold_target_pollution_checks"] == 528
    assert v["legacy_control_round"] == 97
    assert o["independent_local_checks"] == 3384 and o["independent_bfgs_fits"] == 2610
    assert o["reused_verified_target_fits"] == 774
    assert m["independent_probability_metric_groups"] == 936
    assert r["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    risk = r["rounds"]["135"]
    assert risk["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    assert risk["independent_fold_coverage"]["independent_scheme_training_sets"] == 528
    rows, summary = load(folder/"predictions.json"), load(folder/"summary.json")["overall"]
    parent = {q["id"]: q for q in load(W/"change_direction_round134_2026-10-31/predictions.json")}
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(summary) == 117
    for q in rows:
        assert all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items())
    for n, value in summary.items():
        assert metrics(rows, n) == value
    best = max(gate.SPECS, key=lambda n: summary[n]["hits"])
    historical = max(value["hits"] for n, value in summary.items() if n not in gate.SPECS)
    folds = load(folder/"folds.json")
    paired, top = {}, lambda p: max(range(3), key=lambda k: p[k])
    for ridge in (.3, 3.):
        n, c = f"gain_expanded9_ridge{ridge}", f"gain_matched6_ridge{ridge}"
        for f in folds:
            assert f["schemes"][n]["training_ids"] == f["schemes"][c]["training_ids"]
        gains = [q["id"] for q in rows if top(q["arms"][n]) == q["label"] and top(q["arms"][c]) != q["label"]]
        losses = [q["id"] for q in rows if top(q["arms"][n]) != q["label"] and top(q["arms"][c]) == q["label"]]
        assert len(gains)-len(losses) == summary[n]["hits"]-summary[c]["hits"]
        paired[n] = {"control": c, "gain_ids": gains, "loss_ids": losses}
    text = ["# 第135轮：全历史潜变量OOF与条件收益门控", "",
        f"完整258场88联赛日折，六项新门控与111项父对照完整核验；"
        f"新增最高{summary[best]['hits']}/258（{summary[best]['accuracy']:.4f}%）；"
        f"历史最高{historical}/258，超过65%需168命中。",
        f"全1433场保留，可用{o['eligible_rows']}、冷启动{o['cold_rows']}；"
        "新增2610份历史局部拟合经独立BFGS核验，774份目标拟合精确复用第132轮。",
        "旧六原资格精确恢复实际第97轮；原第96轮引用及核验字段名称错误已显式纠正。"
        "失败状态、原日志、部分输出和原源图保留；原冻结脚本及已核验历史OOF不修改。",
        "多方案风险审计核对528个训练集合，不把不同资格集合伪装为共同训练列表。",
        "较早历史基准为市场、258场为实际第94轮；收益迁移假设仍未独立证实。",
        "", "| 固定方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | 对94新增/丢失 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for n, value in summary.items():
        rr = risk["overall"]["all"][n]
        text.append(f"| {n} | {value['hits']} | {value['accuracy']:.4f} | {value['nll']:.6f} | "
            f"{value['brier']:.6f} | {rr['ece10_descriptive']:.6f} | "
            f"{rr['gain_vs_round94']}/{rr['loss_vs_round94']} |")
    text += ["", "| 联赛 | 新方案 | 分母 | 命中 |", "|---|---|---:|---:|"]
    for league in sorted({q["league"] for q in rows}):
        for n in gate.SPECS:
            value = metrics([q for q in rows if q["league"] == league], n)
            text.append(f"| {league} | {n} | {value['samples']} | {value['hits']} |")
    text += ["", "| 九候选对匹配六候选 | 新增 | 丢失 | 净命中 |", "|---|---:|---:|---:|"]
    for n, value in paired.items():
        gain, loss = len(value["gain_ids"]), len(value["loss_ids"])
        text.append(f"| {n} | {gain} | {loss} | {gain-loss:+d} |")
    interval = risk["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    text += ["", f"最高新方案{best}；混淆矩阵{summary[best]['confusion_actual_rows']}；"
        f"整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%。",
        f"全历史独立投影差{o['max_geometry_error']:.3e}，概率差{o['max_probability_error']:.3e}；"
        f"第97轮恢复概率差{v['legacy97_probability_error']:.3e}。",
        "研究队列已反复查看，没有未触碰留出集，多轮搜索未校正；不拼接事后联赛赢家，"
        "不把历史研究称为线上冻结验收，不自动启用生产。", ""]
    hashes = dict(load(folder/"source_hashes.json"))
    hashes.update(m["source_hashes"])
    hashes.update(r["source_hashes"])
    for p in [pipeline, vp, op, mp, rp,
            *[folder/(n+".json") for n in ("predictions", "summary", "folds", "policy", "source_hashes")]]:
        hashes[str(p)] = digest(p)
    readback(hashes)
    path = W/"change_direction_round135_method_2026-11-01.md"
    assert not path.exists()
    path.write_text("\n".join(text))
    assert path.read_text() == "\n".join(text)
    research = W/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round135:start -->"
    assert marker not in original
    block = marker+"\n"+"\n".join(text)+"\n<!-- trend-round135:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(path)] = digest(path)
    readback(hashes)
    final = W/"change_direction_round135_final_audit_2026-11-01.json"
    assert not final.exists()
    save(final, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "report_rows": 117, "candidate_best_hits": summary[best]["hits"],
        "historical_best_hits": historical, "goal_required_hits": 168,
        "goal_achieved": max(historical, summary[best]["hits"]) >= 168,
        "sources_rechecked": len(hashes), "source_hashes": hashes,
        "paired_matched_control": paired, "legacy_control_round": 97,
        "untouched_holdout": False, "production_activation": False})
    readback(load(final)["source_hashes"])
    print("FINAL135_RECOVERY_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    pipeline = W/"change_direction_round135_pipeline_2026-11-01.json"
    original = load(pipeline)
    assert original["status"] == "FAILED" and original["stage"] == "conditional_gain_training"
    oofreceipt = W/"change_direction_round135_oof_verification_2026-11-01.json"
    assert load(oofreceipt)["status"] == "PASS"
    round97 = W/"change_direction_round97_2026-10-31"
    receipt97 = W/"change_direction_round97_verification_2026-10-31.json"
    assert load(receipt97)["status"] == "PASS"
    controls = load(round97/"predictions.json")
    assert len(controls) == 258 and all("expanded_gain_ridge0.3" in q["arms"]
        and "expanded_gain_ridge3" in q["arms"] for q in controls)
    inherited_hashes = gate.sources(W)
    readback(inherited_hashes)
    archive = W/"change_direction_round135_failed_attempt02_2026-11-01"
    assert not archive.exists()
    archive.mkdir()
    log = Path("/Users/bytedance/Library/Application Support/Trae CN/ModularData/ai-agent/command-execution/2de36382f98d3055dee0a03f7e26f078/output.log")
    copied = {}
    files = [pipeline, oofreceipt, log,
        *[ROOT/"scripts/research"/n for n in ("research_latent_gain_gate.py",
            "research_latent_gain_pipeline.py", "build_latent_gain_verified_report.py")]]
    for p in files:
        dest = archive/p.name
        assert not dest.exists()
        shutil.copy2(p, dest)
        assert digest(p) == digest(dest)
        copied[str(p)] = {"copy": str(dest), "sha256": digest(dest)}
    partial = W/"change_direction_round135_2026-10-31"
    assert partial.exists() and not (partial/"predictions.json").exists()
    shutil.move(str(partial), str(archive/"partial_gate"))
    manifest = archive/"manifest.json"
    save(manifest, {"original_pipeline_state": original, "files": copied,
        "frozen_source_hashes": inherited_hashes, "correct_control_round": 97,
        "error": "KeyError: expanded_gain_ridge0.3", "history_oof_modified": False})
    original_load, original_sources = gate.load, gate.sources

    def corrected_load(path):
        if Path(path).resolve() == W/"change_direction_round96_2026-10-31/predictions.json":
            return copy.deepcopy(controls)
        return original_load(path)

    def corrected_sources(workspace):
        hashes = original_sources(workspace)
        hashes.update(load(round97/"source_hashes.json"))
        extras = [receipt97, manifest, Path(__file__).resolve(),
            ROOT/"scripts/research/diagnose_scheme_gain_results.py",
            W/"change_direction_round135_control_recovery_2026-11-01.md",
            *[round97/(n+".json") for n in ("predictions", "folds", "policy", "source_hashes")]]
        hashes.update({str(p): digest(p) for p in extras})
        for info in copied.values():
            hashes[info["copy"]] = info["sha256"]
        readback(hashes)
        return hashes

    gate.load, gate.sources = corrected_load, corrected_sources
    state = {**original, "status": "RUNNING", "pid": os.getpid(),
        "stage": "recovered_gate_training", "correct_control_round": 97,
        "preserved_failed_attempt": str(manifest)}
    try:
        save(pipeline, state)
        gate.execute(W, False)
        state["stage"] = "recovered_gate_verification"
        save(pipeline, state)
        gate.execute(W, True)
        vp = W/"change_direction_round135_verification_2026-10-31.json"
        v = load(vp)
        v.update(legacy_control_round=97, legacy97_probability_error=v["legacy96_probability_error"],
            legacy96_field_deprecated=True, failure_recovery_manifest=str(manifest))
        save(vp, v)
        state["stage"] = "probability_metrics"
        save(pipeline, state)
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
            VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable, "-B", "scripts/verify_change_probability_metrics.py",
            "--source", str(W/"change_direction_round135_2026-10-31"),
            "--receipt", str(W/"change_direction_round135_metrics_2026-10-31.json")],
            cwd=ROOT, env=env, check=True)
        state["stage"] = "independent_per_scheme_risk"
        save(pipeline, state)
        diagnose(W, [135], W/"change_direction_round135_day_risk_audit_2026-10-31.json")
        state.update(status="PASS", stage="complete", original_failure_preserved=True)
        save(pipeline, state)
        verified_report()
    except Exception as error:
        state.update(status="FAILED", recovery_error=f"{type(error).__name__}: {error}")
        save(pipeline, state)
        traceback.print_exc()
        raise


if __name__ == "__main__":
    execute()
