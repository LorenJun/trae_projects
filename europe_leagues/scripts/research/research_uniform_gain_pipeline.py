"""第136轮独立核验先于消费，完整概率与整日风险报告。"""
import os
from pathlib import Path
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research.research_uniform_gain import SPECS, BASE, sources, hashes_readback


def report():
    w = ROOT.parent
    folder = w/"change_direction_round136_2026-10-31"
    pipeline = w/"change_direction_round136_pipeline_2026-11-01.json"
    assert load(pipeline)["status"] == "PASS"
    vp = w/"change_direction_round136_verification_2026-10-31.json"
    bp = w/"change_direction_round136_baseline_verification_2026-11-01.json"
    mp = w/"change_direction_round136_metrics_2026-10-31.json"
    rp = w/"change_direction_round136_day_risk_audit_2026-10-31.json"
    v, b, m, r = [load(p) for p in (vp, bp, mp, rp)]
    assert v["status"] == b["status"] == m["status"] == "PASS"
    assert v["choices"] == 1032 and v["all_fold_target_pollution_checks"] == 352
    assert b["choices"] == 1433 and b["target_pollution_checks"] == 583
    assert m["independent_probability_metric_groups"] == 976
    assert r["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    risk = r["rounds"]["136"]
    assert risk["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    rows = load(folder/"predictions.json")
    summary = load(folder/"summary.json")["overall"]
    parent = {q["id"]: q for q in load(w/"change_direction_round135_2026-10-31/predictions.json")}
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(summary) == 122
    for q in rows:
        assert all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items())
    for n, value in summary.items():
        assert value == metrics(rows, n)
    names = [BASE, *SPECS]
    best = max(names, key=lambda n: summary[n]["hits"])
    historical = max(value["hits"] for n, value in summary.items() if n not in names)
    folds = load(folder/"folds.json")
    paired = {}
    top = lambda p: max(range(3), key=lambda k: p[k])
    for ridge in (.3, 3.):
        n, c = f"uniform_expanded9_ridge{ridge}", f"uniform_matched6_ridge{ridge}"
        for fold in folds:
            assert fold["schemes"][n]["training_ids"] == fold["schemes"][c]["training_ids"]
        gains = [q["id"] for q in rows if top(q["arms"][n]) == q["label"] and top(q["arms"][c]) != q["label"]]
        losses = [q["id"] for q in rows if top(q["arms"][n]) != q["label"] and top(q["arms"][c]) == q["label"]]
        assert len(gains)-len(losses) == summary[n]["hits"]-summary[c]["hits"]
        paired[n] = {"control": c, "gain_ids": gains, "loss_ids": losses}
    text = ["# 第136轮：全历史统一基准收益门控", "",
        f"固定258场、88联赛日折，五个新方案与117个父对照完整核验。新增最高"
        f"{summary[best]['hits']}/258；历史最高{historical}/258；超过65%需至少168命中。",
        "统一基准全1433场583折按同一个市场起点光谱门控定义逐日前生成，"
        "历史和目标不按队列成员身份切换基准。该基准是新模型，不冒称恢复原第94轮。",
        f"基准学习折{b['learned_folds']}，其余折按固定模型冷启动保留市场；所有行保留。",
        "第二层六候选与九候选共同资格训练ID逐折完全一致，原始选择概率保留。",
        "", "| 固定方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | 对94新增/丢失 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for n, value in summary.items():
        rr = risk["overall"]["all"][n]
        text.append(f"| {n} | {value['hits']} | {value['accuracy']:.4f} | {value['nll']:.6f} | "
            f"{value['brier']:.6f} | {rr['ece10_descriptive']:.6f} | "
            f"{rr['gain_vs_round94']}/{rr['loss_vs_round94']} |")
    text += ["", "| 联赛 | 新方案 | 分母 | 命中 |", "|---|---|---:|---:|"]
    for league in sorted({q["league"] for q in rows}):
        for n in names:
            value = metrics([q for q in rows if q["league"] == league], n)
            text.append(f"| {league} | {n} | {value['samples']} | {value['hits']} |")
    text += ["", "| 九候选对匹配六候选 | 新增 | 丢失 | 净命中 |", "|---|---:|---:|---:|"]
    for n, value in paired.items():
        gain, loss = len(value["gain_ids"]), len(value["loss_ids"])
        text.append(f"| {n} | {gain} | {loss} | {gain-loss:+d} |")
    interval = risk["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    text += ["", f"新增最高固定方案{best}；混淆矩阵{summary[best]['confusion_actual_rows']}；"
        f"整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%。",
        "研究队列已反复查看，无未触碰留出集，多轮搜索未校正。"
        "不拼接事后联赛赢家，不把历史研究称为线上冻结验收，不自动启用生产。", ""]
    hashes = dict(load(folder/"source_hashes.json"))
    hashes.update(m["source_hashes"])
    hashes.update(r["source_hashes"])
    for p in [pipeline, vp, bp, mp, rp,
            *[folder/(n+".json") for n in ("predictions", "summary", "folds", "policy", "source_hashes")]]:
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    path = w/"change_direction_round136_method_2026-11-01.md"
    assert not path.exists()
    path.write_text("\n".join(text))
    assert path.read_text() == "\n".join(text)
    research = w/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round136:start -->"
    assert marker not in original
    block = marker+"\n"+"\n".join(text)+"\n<!-- trend-round136:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    final = w/"change_direction_round136_final_audit_2026-11-01.json"
    assert not final.exists()
    save(final, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "report_rows": 122, "candidate_best_hits": summary[best]["hits"],
        "historical_best_hits": historical, "goal_required_hits": 168,
        "goal_achieved": max(historical, summary[best]["hits"]) >= 168,
        "sources_rechecked": len(hashes), "source_hashes": hashes,
        "paired_matched_control": paired, "untouched_holdout": False, "production_activation": False})
    print("FINAL136_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    w = ROOT.parent
    sources()  # Includes final parent readback and synthetic source graph.
    path = w/"change_direction_round136_pipeline_2026-11-01.json"
    assert not path.exists()
    state = {"status": "RUNNING", "stage": "baseline", "pid": os.getpid(),
        "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    import json
    with path.open("x") as stream:
        json.dump(state, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    script = "scripts/research/research_uniform_gain.py"
    directory = str(w/"change_direction_round136_2026-10-31")
    stages = [
        ("baseline", [script, "--phase", "baseline"]),
        ("baseline_verification", [script, "--phase", "baseline", "--verify"]),
        ("gate", [script, "--phase", "gate"]),
        ("gate_verification", [script, "--phase", "gate", "--verify"]),
        ("metrics", ["scripts/verify_change_probability_metrics.py", "--source", directory,
            "--receipt", str(w/"change_direction_round136_metrics_2026-10-31.json")]),
        ("risk", ["scripts/research/diagnose_scheme_gain_results.py", "--rounds", "136", "--output",
            str(w/"change_direction_round136_day_risk_audit_2026-10-31.json")])]
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    try:
        for stage, args in stages:
            state["stage"] = stage
            save(path, state)
            print("STAGE136", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        state.update(status="PASS", stage="complete")
        save(path, state)
        report()
    except Exception as error:
        state.update(status="FAILED", error=f"{type(error).__name__}: {error}")
        save(path, state)
        traceback.print_exc()
        raise


if __name__ == "__main__":
    execute()
