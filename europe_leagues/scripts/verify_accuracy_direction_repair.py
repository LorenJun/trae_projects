"""只读复核冻结研究证据，保存五联赛研究候选及准确率修复报告。"""
import argparse
from collections import Counter
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_score_calibration_direction import fit as calibration_fit


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def close(actual, expected):
    if isinstance(actual, list):
        assert len(actual) == len(expected)
        for a, b in zip(actual, expected):
            close(a, b)
    else:
        assert abs(actual - expected) <= 1e-10, (actual, expected)


def probabilities(rates, rho=0.):
    # Independent joint-score summation, including all four DC cells.
    rho = max(-.99 / max(rates), min(.99 / math.prod(rates), rho))
    result = [0., 0., 0.]
    for h in range(31):
        for a in range(31):
            mass = math.exp(-sum(rates) + h * math.log(rates[0])
                            + a * math.log(rates[1])
                            - math.lgamma(h + 1) - math.lgamma(a + 1))
            factor = {(0, 0): 1 - math.prod(rates) * rho,
                      (0, 1): 1 + rates[0] * rho,
                      (1, 0): 1 + rates[1] * rho,
                      (1, 1): 1 - rho}.get((h, a), 1.)
            result[0 if h > a else 1 if h == a else 2] += mass * factor
    return [p / sum(result) for p in result]


def independent_state(past, day):
    observations = []
    for r in past:
        weight = math.exp(-math.log(2) * (date.fromisoformat(day)
                          - date.fromisoformat(r["date"])).days / 60)
        observations.extend([(r["home_id"], r["away_id"], 0, r["xg"][0], weight),
                             (r["away_id"], r["home_id"], 1, r["xg"][1], weight)])
    base = [max(.3, math.fsum(o[3] * o[4] for o in observations if o[2] == side)
                / math.fsum(o[4] for o in observations if o[2] == side)) for side in (0, 1)]
    teams = sorted({o[0] for o in observations})
    attack, defense = {t: 1. for t in teams}, {t: 1. for t in teams}
    prior = 6 * sum(base) / 2
    for _ in range(24):
        next_a, next_d = {}, {}
        for t in teams:
            offense = [o for o in observations if o[0] == t]
            resistance = [o for o in observations if o[1] == t]
            ar = (prior + math.fsum(o[3]*o[4] for o in offense)) / (
                prior + math.fsum(o[4]*base[o[2]]*defense[o[1]] for o in offense))
            dr = (prior + math.fsum(o[3]*o[4] for o in resistance)) / (
                prior + math.fsum(o[4]*base[o[2]]*attack[o[0]] for o in resistance))
            next_a[t] = .5*attack[t] + .5*max(.4, min(2.5, ar))
            next_d[t] = .5*defense[t] + .5*max(.4, min(2.5, dr))
        attack, defense = next_a, next_d
    return base, attack, defense


def metric(rows, arm):
    matrix = [[0]*3 for _ in range(3)]
    logs, errors = [], []
    for row in rows:
        p, y = row["arms"][arm], row["label"]
        assert len(p) == 3 and all(math.isfinite(v) and 0 < v < 1 for v in p)
        close(sum(p), 1.)
        matrix[y][max(range(3), key=lambda k: p[k])] += 1
        logs.append(-math.log(p[y]))
        errors.append(math.fsum((p[k] - (k == y))**2 for k in range(3)))
    hits = sum(matrix[k][k] for k in range(3))
    return dict(samples=len(rows), hits=hits, accuracy=round(100*hits/len(rows), 4),
                nll=round(math.fsum(logs)/len(rows), 6),
                brier=round(math.fsum(errors)/len(rows), 6),
                confusion_actual_rows=matrix, draw_hits=matrix[1][1],
                draw_false_positives=matrix[0][1]+matrix[2][1],
                away_hits=matrix[2][2], away_false_positives=matrix[0][2]+matrix[1][2])


def paired(rows, before, after):
    gained, lost = [], []
    for r in rows:
        hit = lambda arm: max(range(3), key=r["arms"][arm].__getitem__) == r["label"]
        if hit(after) and not hit(before):
            gained.append(r["id"])
        if hit(before) and not hit(after):
            lost.append(r["id"])
    n = len(gained) + len(lost)
    p = min(1., 2 * sum(math.comb(n, k) for k in range(min(len(gained), len(lost)) + 1))
            / 2**n) if n else 1.
    return dict(gained=gained, lost=lost, net=len(gained)-len(lost),
                mcnemar_exact_p=p, inference_limit="posthoc_multiple_comparisons_not_confirmatory")


def run(workspace, output):
    assert not output.exists() and output.parent.is_dir()
    output.mkdir()
    directories = [workspace / ("accuracy_" + name + "_2026-10-31") for name in
                   ("market_residual", "opponent_adjusted", "score_calibrated")]
    hashes, summaries = {}, {}
    for directory in directories:
        for path, expected in read(directory/"source_hashes.json").items():
            assert digest(Path(path)) == expected, path
            hashes[path] = expected
        rows, summary = read(directory/"predictions.json"), read(directory/"summary.json")
        assert len(rows) == len({r["id"] for r in rows}) == 258
        for arm, expected in summary["overall"].items():
            assert metric(rows, arm) == expected, (directory.name, arm)
        for group, key in (("by_league", "league"), ("by_month", "date")):
            for value, arms in summary[group].items():
                subset = [r for r in rows if (r[key][:7] if key == "date" else r[key]) == value]
                for arm, expected in arms.items():
                    assert metric(subset, arm) == expected
        summaries[directory.name] = summary["overall"]
    print("全部研究分组指标及源指纹复算通过", flush=True)
    raw = read(workspace/"direction_market_repair_2026-10-31/training/raw_rows.json")
    features = read(directories[1]/"features.json")
    indexed, states, eligible_ids = {}, {}, []
    for r in sorted(raw, key=lambda r: (r["date"], r["league"], r["id"])):
        key = r["league"], r["season"], r["date"]
        if key not in states:
            gap = 2 if r["season"] == "2025" else 1
            past = [x for x in raw if x["league"] == r["league"] and x["season"] == r["season"]
                    and (date.fromisoformat(r["date"])-date.fromisoformat(x["date"])).days >= gap]
            states[key] = (past, independent_state(past, r["date"]) if past else None)
        past, state = states[key]
        if not state or any(sum(t in (x["home_id"], x["away_id"]) for x in past) < 3
                            for t in (r["home_id"], r["away_id"])):
            continue
        eligible_ids.append(r["id"])
        indexed[r["id"]] = r
    assert eligible_ids == [r["id"] for r in features] and len(features) == 1390
    for r in features:
        past, (base, attack, defense) = states[r["league"], r["season"], r["date"]]
        assert r["opponent_dependency_ids"] == [x["id"] for x in past]
        assert r["maximum_dependency_date"] == max(x["date"] for x in past)
        rates = [max(.15, min(5., base[0]*attack[r["home_id"]]*defense[r["away_id"]])),
                 max(.15, min(5., base[1]*attack[r["away_id"]]*defense[r["home_id"]]))]
        close(rates, r["lambdas"])
        gap = math.log(rates[0]/rates[1])
        close([gap, sum(rates), abs(gap), math.exp(-sum(rates))], r["opponent_features"])
        close(probabilities(rates), r["offset"])
    print("1390场依赖队列、对手校正强度与比分分布独立复算通过", flush=True)
    feature_index = {r["id"]: r for r in features}
    for directory in directories[1:]:
        packages = read(directory/"packages.json")
        for p in packages:
            expected = [r["id"] for r in features if r["league"] == p["league"] and r["date"] < p["date"]]
            assert p["model"]["training_ids"] == expected
            assert p["model"]["maximum_training_date"] < p["date"]
    score_packages = read(directories[2]/"packages.json")
    for i, p in enumerate(score_packages):
        past = [r for r in features if r["league"] == p["league"] and r["date"] < p["date"]]
        replay = calibration_fit(past)
        close(replay["parameters"], p["model"]["parameters"])
        close(replay["rho"], p["model"]["rho"])
        if i % 10 == 0:
            print("校准训练重复验证", i+1, "/", len(score_packages), flush=True)
    packages = {(p["league"], p["date"]): p["model"] for p in score_packages}
    score_rows = read(directories[2]/"predictions.json")
    opponent_rows = read(directories[1]/"predictions.json")
    for r in score_rows:
        model = packages[r["league"], r["date"]]
        f = feature_index[r["id"]]
        rates = [max(.15, min(5., math.exp(model["parameters"][s]
                 + model["parameters"][2]*math.log(f["lambdas"][s])))) for s in (0, 1)]
        close(rates, r["lambdas"])
        close(probabilities(rates), r["arms"]["goal_calibrated"])
        close(probabilities(rates, model["rho"]), r["arms"]["goal_calibrated_dc"])
        close([.85*m+.15*p for m, p in zip(r["arms"]["market"], r["arms"]["goal_calibrated_dc"])],
              r["arms"]["calibrated_market_blend"])
    # Target outcomes are absent from independent_state inputs; mutate an
    # entire target day and verify every affected feature state is unchanged.
    mutation_day = max(r["date"] for r in features)
    mutated = [{**r, "label": (r["label"]+1)%3, "goals": [99, 98], "xg": [90., 91.]}
               if r["date"] == mutation_day else r for r in raw]
    mutation_checks = 0
    for key, (past, original) in states.items():
        if key[2] != mutation_day or original is None:
            continue
        selected = [r for r in mutated if r["id"] in {x["id"] for x in past}]
        changed = independent_state(selected, key[2])
        close(original[0], changed[0])
        for side in (1, 2):
            for team, value in original[side].items():
                close(value, changed[side][team])
        mutation_checks += 1
    candidates = []
    for league in sorted({r["league"] for r in features}):
        training = [r for r in features if r["league"] == league and r["date"] < "2026-10-31"]
        model = calibration_fit(training)
        candidate = dict(schema="opponent_goal_calibration_research_candidate_v1",
            league=league, cutoff_exclusive="2026-10-31", training_rows=len(training),
            season_counts=dict(Counter(r["season"] for r in training)),
            old_season_weight=.25, new_season_weight=1., model=model,
            research_only=True, production_authorized=False,
            runtime_adapter_supported=False, runtime_status="not_connected",
            selected_family="goal_calibrated", low_score_correction_enabled=False,
            reference_family="opponent_poisson",
            strength_policy=read(directories[1]/"policy.json"),
            calibration_policy=read(directories[2]/"policy.json"),
            feature_source=str(directories[1]/"features.json"),
            feature_source_sha256=digest(directories[1]/"features.json"))
        path = output/(league+"_candidate.json")
        path.write_text(json.dumps(candidate, ensure_ascii=False, indent=2)+"\n")
        candidates.append(dict(league=league, path=str(path), sha256=digest(path),
                               rows=len(training)))
    comparisons = {"native_to_calibrated": paired(score_rows, "native_model", "goal_calibrated"),
                   "market_to_blended": paired(opponent_rows, "market", "opponent_market_blend")}
    hashes[str(Path(__file__))] = digest(Path(__file__))
    # Include all consumed evidence files, not just upstream source declarations.
    for directory in directories:
        for path in directory.glob("*.json"):
            hashes[str(path)] = digest(path)
    audit = dict(status="PASS", independent_metrics=True, independent_features=1390,
        independent_score_projection=258, calibration_folds_replayed=len(score_packages),
        calibration_training_verification="same_frozen_implementation_replay",
        time_queue_violations=0, target_day_mutation_checks=mutation_checks,
        untouched_holdout=False, posthoc_multiple_comparisons=True,
        candidates=candidates, paired=comparisons, summaries=summaries,
        production_authorized=False)
    (output/"verification.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps(hashes, indent=2)+"\n")
    summary = read(directories[2]/"summary.json")
    lines = [
        "# 准确率修复研究与复核（2026-10-31）", "",
        "结论：对手强度校正改善了历史预测，但准确率尚未修复到上线标准。"
        "进球校准候选为125/258（48.45%），旧模型113/258（43.80%）；"
        "盘口139/258（53.88%）。未修改线上模型或授予生产资格。", "",
        "风险优先：新候选平局命中0/63；英超命中从19/50降至16/50，"
        "客胜从7/18降至3/18。总体提升主要来自主胜，不能视作冷门识别修复。", "",
        "|方案|命中/258|准确率|NLL↓|Brier↓|平局命中|客胜命中|",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for arm in ("native_model", "opponent_poisson", "goal_calibrated", "goal_calibrated_dc", "market"):
        m = summary["overall"][arm]
        lines.append(f"|{arm}|{m['hits']}|{m['accuracy']:.2f}%|{m['nll']:.6f}|"
                     f"{m['brier']:.6f}|{m['draw_hits']}/63|{m['away_hits']}/77|")
    blend = read(directories[1]/"summary.json")["overall"]["opponent_market_blend"]
    lines += ["", f"85%盘口+15%对手方向模型：{blend['hits']}/258（{blend['accuracy']:.2f}%），"
              f"NLL {blend['nll']:.6f}，Brier {blend['brier']:.6f}。"
              "相比盘口仅多2场且概率质量变差；54.65%主要来自盘口，不能计为独立模型准确率。",
              "", "|联赛|样本|旧模型命中|进球校准命中|盘口命中|",
              "|---|---:|---:|---:|---:|"]
    for league, arms in summary["by_league"].items():
        lines.append(f"|{league}|{arms['market']['samples']}|{arms['native_model']['hits']}|"
                     f"{arms['goal_calibrated']['hits']}|{arms['market']['hits']}|")
    lines += ["", "|月份|样本|旧模型命中|进球校准命中|盘口命中|",
              "|---|---:|---:|---:|---:|"]
    for month, arms in summary["by_month"].items():
        lines.append(f"|{month}|{arms['market']['samples']}|{arms['native_model']['hits']}|"
                     f"{arms['goal_calibrated']['hits']}|{arms['market']['hits']}|")
    p = comparisons["native_to_calibrated"]
    lines += ["", f"逐场配对：新增命中{len(p['gained'])}场，丢失{len(p['lost'])}场，净增{p['net']}场；"
              f"精确McNemar p={p['mcnemar_exact_p']:.4f}。此前已多次查看同一队列，"
              "该检验仅作描述，不作为独立显著性验收。", "",
              "实现：同联赛、同赛季历史xG按对手攻防强度迭代校正，"
              "60日衰减和6场先验收缩；各联赛独立训练进球尺度及主客截距。"
              "低比分相关性修正未增加平局命中，未启用。未按事后联赛赢家拼接成绩。", "",
              "分母：1670条原始观察生成1390场合格历史特征（旧赛季1130、新赛季260）；"
              "258场有核验三盘可作共同评估，2场身份日期冲突仍排除。"
              "旧赛季权重0.25，新赛季1.0。历史原生特征排除目标同日，"
              "旧赛季留2日间隔；训练、校准均严格只读目标北京日前样本。"
              "历史补采未倒签为真实赛前冻结证据，三盘历史结果仅为研究。", "",
              f"复核：全部研究指标/分组指标和源指纹通过；1390场特征及依赖独立复算；"
              f"{len(score_packages)}个校准折用冻结原实现重复训练（不冒称独立训练算法）；"
              f"258场比分概率独立求和验证；目标日结果突变检查{mutation_checks}组通过。", "",
              "已保存五个统一方案研究候选，共1390条训练输入，"
              "同时保留未校准对手泊松参考。候选尚无运行适配器，未注册为可执行生产模型。"
              "正式入口仍使用原有资格链。", "",
              f"证据目录：[{output.name}](file://{output})",
              f"逐场核验：[{(output/'verification.json').name}](file://{output/'verification.json'})",
              "", "后续验收重点：英超客胜退化和平局排序；新增冻结样本验证可重复提升，"
              "不能继续以本队列调参结果宣称上线通过。", ""]
    (workspace/"accuracy_direction_repair_2026-10-31.md").write_text("\n".join(lines))
    print(json.dumps({k: v for k, v in audit.items() if k not in ("summaries", "paired")},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.workspace.resolve(), args.output.resolve())
