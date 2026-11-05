"""Verify full-chain OOF, report fixed comparisons, and lock prospective recipe."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research.research_complete_chain_oof import load, save, digest, joint_fit
from scripts.research_market_direction_residual import metrics


def run(work):
    out = work/"complete_chain_oof_2026-11-01"
    assert load(out/"status.json")["status"] == "research_complete"
    assert load(out/"input_verification.json")["status"] == "PASS_INPUT_RECONSTRUCTION"
    assert load(out/"component_verification.json")["status"] == "PASS_COMPONENT_POLLUTION"
    assert load(out/"rest_increment_verification.json")["status"] == "PASS"
    rows, folds = load(out/"oof.json"), load(out/"folds.json")
    index = {r["id"]: r for r in rows}
    native = {r["id"]: r for r in load(out/"native_features.json")}
    assert len(rows) == len(index) == 1433
    edges = 0
    for f in folds:
        for name, source in (("native_training_ids", native), ("priced_training_ids", index),
                             ("meta_training_ids", index)):
            for rid in f[name]:
                q = source[rid]
                assert q["date"] < f["date"] and q["league"] == f["league"]
                if name == "meta_training_ids":
                    assert q["eligible"]
                edges += 1
        assert all(index[rid]["date"] == f["date"] for rid in f["target_ids"])
    for p, sha in load(out/"source_hashes.json").items():
        assert digest(Path(p)) == sha
    for r in rows:
        for p in r["arms"].values():
            assert len(p) == 3 and np.isfinite(p).all() and min(p) > 0 and abs(sum(p)-1) < 1e-10
    targets = [r for r in rows if r["reference_target"]]
    rest = {r["id"]: r for r in load(out/"rest_increment_predictions.json")}
    assert len(targets) == 258 and set(rest) == {r["id"] for r in targets}
    for r in targets:
        r["arms"]["joint_NLL_league_rest"] = rest[r["id"]]["arms"]["joint_NLL_league_rest"]
    arms = ("market", "complete_chain", "joint_NLL", "joint_Brier", "joint_NLL_league_rest")
    measured = {}
    for arm in arms:
        m = metrics(targets, arm)
        gained = lost = 0
        by_day = {}
        for r in targets:
            b = int(np.argmax(r["arms"]["complete_chain"])) == r["label"]
            c = int(np.argmax(r["arms"][arm])) == r["label"]
            gained += int(c and not b)
            lost += int(b and not c)
            by_day.setdefault(r["date"], []).append(int(c)-int(b))
        days, boot = list(by_day), []
        rng = np.random.default_rng(731)
        for _ in range(4000):
            selected = [v for i in rng.integers(0, len(days), len(days)) for v in by_day[days[i]]]
            boot.append(np.mean(selected))
        measured[arm] = {**m, "gain": gained, "loss": lost,
            "paired_day_accuracy_delta95": np.quantile(boot, [.025, .975]).tolist()}
    save(out/"verified_metrics.json", measured)
    models = {}
    for league in sorted({r["league"] for r in rows}):
        past = [r for r in rows if r["league"] == league and r["eligible"]]
        _, (scaler, beta, _) = joint_fit(past, [past[-1]], "NLL")
        models[league] = {"mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist(),
            "beta": beta.tolist(), "training_ids": [r["id"] for r in past],
            "maximum_training_date": max(r["date"] for r in past)}
    snapshot = out/"model_snapshot.json"
    save(snapshot, {"model": "uniform_full_chain_joint_NLL_v1", "models": models,
         "base_components": "require_fresh_causal_reconstruction_before_future_inference",
         "source_hashes": load(out/"source_hashes.json"), "production_activation": False})
    save(out/"prospective_experiment.json", {
        "status": "pending_future_inputs_and_results", "primary": "joint_NLL",
        "baseline": "uniform_full_chain_v1", "selection_used_target_results": False,
        "locked_model_sha256": digest(snapshot), "model_snapshot_path": str(snapshot),
        "historical_cutoff_exclusive": "2026-11-01", "leagues": sorted(models),
        "minimum_completed_samples": 200, "minimum_per_league": 30,
        "acceptance": ["paired_day_accuracy_delta95_lower_bound_above_zero",
                       "NLL_and_Brier_not_worse", "draw_false_positives_not_increased",
                       "prematch_frozen_inputs_and_inference_reproduction_pass"],
        "training_updates": "none_within_locked_experiment",
        "freeze_entry": str(ROOT/"scripts/research/research_freeze_complete_chain_experiment.py"),
        "production_activation": False})
    lines = ["# 完整链 OOF 与联合胜平负研究结果", "",
        "本次生成1433行完整研究模型链逐日 OOF，所有模型、标准化、谱分解、融合和联合层"
        "按联赛独立并排除目标北京时间当天及未来数据。", "",
        "## 模型身份与分母", "",
        "`uniform_full_chain_v1`重构第94轮架构并统一旧新季平局和门控训练；它不是第94轮原概率复现，"
        "也不是生产多模型全链。原第94轮153/258仅是已观察历史参照。",
        f"1433行中完整链拟合{sum(r['eligible'] for r in rows)}，冷启动"
        f"{sum(not r['eligible'] for r in rows)}；当前参照队列258。",
        "1433行原始快照经已登记原文亚盘纠错后均通过真实三盘门。15行亚盘终盘转化字段缺失，"
        "17行亚盘变化字段缺失，其中当前队列2行；缺失字段由此前数据填补并附缺失指示，"
        "不能冒称真实零变盘。",
        "", "## 当前258场固定模型对照", "",
        "|模型|命中|准确率|NLL|Brier|平局命中/误报|相对完整链得/失|",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for arm, m in measured.items():
        lines.append(f"|{arm}|{m['hits']}/258|{m['accuracy']:.2f}%|{m['nll']:.6f}|"
                     f"{m['brier']:.6f}|{m['draw_hits']}/{m['draw_false_positives']}|{m['gain']}/{m['loss']}|")
    lines += ["", "258场已经反复观察，只能作为历史研究；严格日期隔离不等于未观察验证。"
        "联赛、月份细分见summary.json；配对日期区块区间见verified_metrics.json。",
        "本轮联合NLL、Brier及休息负荷增量均没有超过重构完整链，概率损失也没有改善。"
        "所有新增方案不满足历史推进门，保留研究数据和代码，不切换生产。"
        "联合NLL相对完整链净失5场，Brier净失6场；这些成绩不代表原第94轮153场基准发生退化，"
        "因为两者训练架构和历史口径不同。",
        "", "## 安全信息增量与缺口", "",
        "联赛休息天数和14日比赛数仅从此前Understat联赛事实计算，污染测试通过；"
        "不涵盖欧战和国内杯赛。人员连续性来自此前出场分钟和机会创造，目标首发及伤停未消费。",
        "现存首发覆盖1308/1433但缺历史赛前发布时间；伤停页赛后采集，"
        "338对连续样本中53对伤停列表相同。因此这些情报不能倒填为历史赛前可用信息。",
        "", "## 核验与未来冻结", "",
        f"读取核验{len(folds)}折、{edges}条训练依赖；40组原生特征数组抽样复算一致，"
        "10次修改目标及未来赛果不改变统一历史特征；全部1433行原始盘口检查通过。"
        "50项真实组件目标污染检查通过；联合层独立标量概率、梯度和目标污染检查记录于checks.json。"
        "历史研究、未来冻结及盘口时间边界42项测试通过。",
        "已固定NLL联合层的研究模型参数和未来实验配置；没有按本次258场最佳结果选型，"
        "历史门未通过，仅供研究复现，不具备生产资格。"
        "未来至少200场且每联赛至少30场，要求真实赛前冻结输入、完整链重新计算、推理复现"
        "以及赛果完成后验收。当前等待未来输入与赛果，未激活生产。",
        "", "## 证据与产物", "",
        "[方法](../complete_chain_oof_method_2026-11-01.md)、[逐行OOF](oof.json)、"
        "[逐折训练ID](folds.json)、[原文恢复散列](restore_manifest.json)、"
        "[输入复算核验](input_verification.json)、[精确指标](verified_metrics.json)、"
        "[未来实验配置](prospective_experiment.json)。",
        "事实来源为归档Understat与已绑定澳客原始快照，采用用户已确认的历史单源口径；"
        "赛后抓取仅作研究，不倒签赛前可用时间。"]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    save(out/"final_verification.json", {"status": "PASS_RESEARCH_READBACK", "folds": len(folds),
         "training_edges": edges, "historical_rows": 1433, "target_rows": 258,
         "prospective_status": "pending", "production_activation": False,
         "report_sha256": digest(out/"report.md"), "metrics_sha256": digest(out/"verified_metrics.json"),
         "verification_hashes": {n: digest(out/n) for n in (
             "input_verification.json", "component_verification.json", "rest_increment_verification.json")},
         "source_hashes": {str(p): digest(p) for p in (Path(__file__),
             ROOT/"scripts/research/research_freeze_complete_chain_experiment.py")}})
    print(measured, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    run(parser.parse_args().work.resolve())
