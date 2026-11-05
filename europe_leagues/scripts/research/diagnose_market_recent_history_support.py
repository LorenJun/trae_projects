"""第155轮历史窗口支持度诊断；只使用目标日严格更早的数据，不读取预测。"""
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import statistics

WORK = Path(__file__).resolve().parents[3]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def spread(values):
    return [min(values), statistics.median(values), max(values)]


def segment(rows, conditional=False):
    kept = [r for r in rows if not conditional or r["label"] != 1]
    assert kept
    weights = [.25 if r["season"] == "2025" else 1. for r in kept]
    assert all(r["season"] in ("2025", "2026") for r in kept)
    total = math.fsum(weights)
    classes = [math.fsum(w for w, r in zip(weights, kept) if r["label"] == c)
               for c in range(3)]
    return {
        "rows": len(kept), "old_rows": sum(r["season"] == "2025" for r in kept),
        "current_rows": sum(r["season"] == "2026" for r in kept),
        "effective_weight": total,
        "effective_sample_size": total * total / math.fsum(w*w for w in weights),
        "weighted_class_probability": [w / total for w in classes],
        "class_support": [sum(r["label"] == c for r in kept) for c in range(3)],
        "current_weight_fraction": math.fsum(
            w for w, r in zip(weights, kept) if r["season"] == "2026") / total}


def calculate(pool, folds):
    index = {r["id"]: r for r in pool}
    assert len(index) == len(pool) == 1433
    results = []
    covered = []
    for f in folds:
        targets = [index[key] for key in f["target_ids"]]
        assert all(r["date"] == f["date"] and r["league"] == f["league"] for r in targets)
        past = [r for r in pool if r["league"] == f["league"] and r["date"] < f["date"]]
        assert f["training_ids"] == [r["id"] for r in past]
        dates = sorted({r["date"] for r in past})[-20:]
        boundary = dates[3*len(dates)//4]
        selected = sorted((r for r in past if r["date"] in dates),
                          key=lambda r: (r["date"], r["id"]))
        selection = [r for r in selected if r["date"] < boundary]
        calibration = [r for r in selected if r["date"] >= boundary]
        assert dates == f["recent_history_days"] and boundary == f["boundary"]
        assert [r["id"] for r in selection] == f["selection_ids"]
        assert [r["id"] for r in calibration] == f["calibration_ids"]
        stats = {
            "selection": segment(selection), "calibration": segment(calibration),
            "conditional_selection": segment(selection, conditional=True)}
        for name, values in stats.items():
            stored = f["segment_season_counts"][name]
            assert all(values[key] == stored[key] for key in (
                "old_rows", "current_rows", "effective_weight", "current_weight_fraction"))
        gaps = [(date.fromisoformat(b)-date.fromisoformat(a)).days
                for a, b in zip(dates, dates[1:])]
        age = (date.fromisoformat(f["date"])-date.fromisoformat(dates[0])).days
        newest_age = (date.fromisoformat(f["date"])-date.fromisoformat(dates[-1])).days
        assert age == f["oldest_selected_day_age_days"]
        covered.extend(f["target_ids"])
        results.append({
            "date": f["date"], "league": f["league"], "targets": len(targets),
            "target_ids": f["target_ids"], "segments": stats,
            "oldest_age_days": age, "newest_age_days": newest_age,
            "largest_internal_gap_days": max(gaps), "learned": f["learned"]})
    assert len(covered) == len(set(covered)) == 258 and len(results) == 88
    return results


def execute():
    output = WORK / "change_direction_round155_history_support_2026-11-01"
    assert not output.with_suffix(".json").exists()
    paths = [
        WORK / "change_direction_round139_2026-11-01/features.json",
        WORK / "change_direction_round155_eligibility_2026-11-01.json",
        Path(__file__).resolve()]
    hashes = {str(p): digest(p) for p in paths}
    pool, eligibility = [json.loads(p.read_text()) for p in paths[:2]]
    assert eligibility["status"] == "PASS_RECENT_HISTORY_IDENTITY_ELIGIBILITY_NO_FIT"
    assert eligibility["source_hashes"][str(paths[0])] == hashes[str(paths[0])]
    folds = eligibility["folds"]
    results = calculate(pool, folds)
    # 每一外层日单独污染自身及未来监督，验证历史诊断严格不消费它们。
    isolation_checks = 0
    for f, expected in zip(folds, results):
        poisoned = [{**r, "label": (r["label"]+1) % 3}
                    if r["date"] >= f["date"] else r for r in pool]
        assert calculate_one(poisoned, f) == expected
        isolation_checks += 1
    summary = {}
    for league in sorted({r["league"] for r in results}):
        group = [r for r in results if r["league"] == league]
        summary[league] = {
            "folds": len(group), "targets": sum(r["targets"] for r in group),
            "old_only_selection_folds": sum(
                r["segments"]["selection"]["current_rows"] == 0 for r in group),
            "old_only_selection_targets": sum(
                r["targets"] for r in group if r["segments"]["selection"]["current_rows"] == 0),
            "old_only_calibration_folds": sum(
                r["segments"]["calibration"]["current_rows"] == 0 for r in group),
            "selection_current_weight_fraction": spread([
                r["segments"]["selection"]["current_weight_fraction"] for r in group]),
            "selection_effective_sample_size": spread([
                r["segments"]["selection"]["effective_sample_size"] for r in group]),
            "calibration_effective_sample_size": spread([
                r["segments"]["calibration"]["effective_sample_size"] for r in group]),
            "oldest_age_days": spread([r["oldest_age_days"] for r in group]),
            "largest_internal_gap_days": spread([r["largest_internal_gap_days"] for r in group])}
    assert sum(v["targets"] for v in summary.values()) == 258
    old_only = sum(v["old_only_selection_targets"] for v in summary.values())
    record = {
        "status": "PASS_PRIOR_ONLY_HISTORY_SUPPORT_DIAGNOSTIC_NO_FIT",
        "full_target_denominator": 258, "folds": results, "by_league": summary,
        "old_only_selection_targets": old_only,
        "target_and_future_label_nonconsumption_checks": isolation_checks,
        "source_hashes": hashes, "production_activation": False,
        "scope": "input_layout_and_prior_support_only_not_model_accuracy",
        "risk": "uniform_old_season_weight_cancels_in_normalized_selection_loss"}
    text = [
        "# 第155轮历史支持度独立诊断", "",
        "仅复算已冻结特征与资格文件；不读取第154/155轮预测，不重新训练，也不声称完成原始盘口来源审计。",
        f"完整258场、88个外层窗口；{isolation_checks}项自身及未来标签污染检查通过。"
        f"其中{old_only}场的选轮窗口完全没有本季监督。", "",
        "全为旧季时统一0.25权重在归一化损失中抵消，有效样本量等于实际行数。"
        "它不能单独降低选轮信心；混合季时才改变相对权重。最近20个可用比赛日可能跨越休赛期，"
        "需要和本季占比、日期间隔一起解释。", "",
        "| 联赛 | 分母 | 旧季独占选轮场数 | 本季选轮权重占比范围 | 选轮ESS范围 | 校准ESS范围 | 最老日年龄范围 | 最大内部间隔范围 |",
        "|---|---:|---:|---|---|---|---|---|"]
    for league, q in summary.items():
        def fmt(key):
            return "/".join(f"{x:.4g}" for x in q[key])
        text.append(
            f"| {league} | {q['targets']} | {q['old_only_selection_targets']} | "
            f"{fmt('selection_current_weight_fraction')} | {fmt('selection_effective_sample_size')} | "
            f"{fmt('calibration_effective_sample_size')} | {fmt('oldest_age_days')} | "
            f"{fmt('largest_internal_gap_days')} |")
    text += ["", "范围顺序为最小/中位/最大。ESS=(Σw)²/Σw²，旧季w=0.25、本季w=1。"
             "本诊断不据此删减评估目标、改写既有预注册或调整已冻结模型；真实命中率仍须等待完整训练与独立复算。"]
    assert hashes == {str(p): digest(p) for p in paths}
    output.with_suffix(".json").write_text(json.dumps(record, ensure_ascii=False, indent=2)+"\n")
    output.with_suffix(".md").write_text("\n".join(text)+"\n")
    print("HISTORY_SUPPORT_PASS", 258, isolation_checks, "old_only_targets", old_only, flush=True)


def calculate_one(pool, fold):
    # 单折污染对照独立组装，与全队列结果比较，不修改全队列规模要求。
    past = [r for r in pool if r["league"] == fold["league"] and r["date"] < fold["date"]]
    dates = sorted({r["date"] for r in past})[-20:]
    boundary = dates[3*len(dates)//4]
    chosen = sorted((r for r in past if r["date"] in dates), key=lambda r: (r["date"], r["id"]))
    selection = [r for r in chosen if r["date"] < boundary]
    calibration = [r for r in chosen if r["date"] >= boundary]
    return {
        "date": fold["date"], "league": fold["league"], "targets": len(fold["target_ids"]),
        "target_ids": fold["target_ids"],
        "segments": {"selection": segment(selection), "calibration": segment(calibration),
                     "conditional_selection": segment(selection, conditional=True)},
        "oldest_age_days": (date.fromisoformat(fold["date"])-date.fromisoformat(dates[0])).days,
        "newest_age_days": (date.fromisoformat(fold["date"])-date.fromisoformat(dates[-1])).days,
        "largest_internal_gap_days": max(
            (date.fromisoformat(b)-date.fromisoformat(a)).days for a, b in zip(dates, dates[1:])),
        "learned": fold["learned"]}


if __name__ == "__main__":
    execute()
