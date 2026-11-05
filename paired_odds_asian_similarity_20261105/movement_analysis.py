"""Reproducible descriptive study; does not import or write prediction code."""
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
import math

OUT = Path(__file__).parent
SOURCE = OUT / "evidence.json"
data = json.loads(SOURCE.read_text())
aliases = data["bookmaker_aliases"]
cache = {}
excluded = []
settlements = ["full_win", "half_win", "push", "half_loss", "full_loss"]
inverse = dict(zip(settlements, reversed(settlements)))
win_fraction = dict(zip(settlements, [1, .5, 0, 0, 0]))
loss_fraction = dict(zip(settlements, [0, 0, 0, .5, 1]))


def movement(a, b, down="降赔", up="升赔"):
    if a is None or b is None:
        return "未知"
    return down if b < a - 1e-8 else up if b > a + 1e-8 else "不变"


def bucket(w):
    return "低水" if w <= .85 + 1e-8 else "高水" if w >= 1 - 1e-8 else "中水"


def settle(goal_diff, handicap):
    q = int(round(handicap * 4))
    legs = [q, q] if q % 2 == 0 else [q - 1, q + 1]
    signs = [1 if goal_diff * 4 + leg > 0 else -1 if goal_diff * 4 + leg < 0 else 0 for leg in legs]
    return {2: "full_win", 1: "half_win", 0: "push", -1: "half_loss", -2: "full_loss"}[sum(signs)]


def read_snapshot(r):
    p = r["source_path"]
    if p not in cache:
        raw = Path(p).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == r["snapshot_sha256"], p
        cache[p] = json.loads(raw)
    return cache[p]


def euro_initial(r, s):
    values = set()
    for c in s["欧赔"].get("companies", []):
        if aliases.get(c.get("company"), c.get("company")) == r["company"]:
            row = c.get("initial") or {}
            try:
                values.add(tuple(float(row[k]) for k in ("home", "draw", "away")))
            except (KeyError, TypeError, ValueError):
                pass
    return next(iter(values)) if len(values) == 1 else None


def initial_upper_water(r, s, upper_side):
    values = set()
    for c in s.get("亚值", {}).get("companies", []):
        if aliases.get(c.get("company"), c.get("company")) != r["company"]:
            continue
        row = c.get("initial") or {}
        try:
            h, a = float(row["home_water"]), float(row["away_water"])
            fmt = row.get("format") or row.get("water_format") or c.get("format") or c.get("water_format")
            decimal = fmt == "decimal" if fmt else max(h, a) > 1.2
            values.add((h if upper_side == "home" else a) - (1 if decimal else 0))
        except (KeyError, TypeError, ValueError):
            pass
    return next(iter(values)) if len(values) == 1 else None


rows = []
for original in data["observations"]:
    if original["phase"] != "final":
        continue
    r = dict(original)
    h = r["quoted_side_handicap"]
    hg, ag = r["score"]
    diff = hg - ag if r["side"] == "home" else ag - hg
    assert settle(diff, h) == r["asian_settlement"]
    s = read_snapshot(r)
    initial = euro_initial(r, s)
    i = 0 if r["side"] == "home" else 2
    r["initial_euro"] = initial[i] if initial else None
    r["euro_delta"] = round(float(r["price"]) - initial[i], 6) if initial else None
    r["line_delta"] = round(h - r["initial_quoted_side_handicap"], 6) if r["initial_quoted_side_handicap"] is not None else None
    r["water_delta"] = round(r["quoted_side_hk_water"] - r["initial_quoted_side_hk_water"], 6) if r["initial_quoted_side_hk_water"] is not None else None
    r["quoted_orientation"] = "上盘" if h < 0 else "下盘" if h > 0 else "平手"
    # Flag contradictions; never infer a corrected sign from favorite identity.
    r["direction_review_required"] = bool(r["is_favorite"] and h > 0)
    if r["direction_review_required"]:
        excluded.append({k: r[k] for k in ("cohort", "match_id", "company", "side", "price", "quoted_side_handicap", "source_path")})
    if h:
        upper = r["side"] if h < 0 else ("away" if r["side"] == "home" else "home")
        ui = 0 if upper == "home" else 2
        r["upper_side"] = upper
        r["upper_handicap"] = -abs(h)
        r["upper_settlement"] = r["asian_settlement"] if h < 0 else inverse[r["asian_settlement"]]
        r["lower_settlement"] = inverse[r["upper_settlement"]]
        assert r["upper_settlement"] == settle(hg - ag if upper == "home" else ag - hg, -abs(h))
        r["upper_hk_water"] = r["quoted_side_hk_water"] if h < 0 else r["opposite_hk_water"]
        r["upper_water_bucket"] = bucket(r["upper_hk_water"])
        r["upper_euro_initial"] = initial[ui] if initial else None
        r["upper_euro_final"] = float(r["triplet"][ui])
        r["upper_euro_movement"] = movement(r["upper_euro_initial"], r["upper_euro_final"])
        ih = r["initial_quoted_side_handicap"]
        oriented_initial = ih if h < 0 else -ih if ih is not None else None
        r["upper_line_movement"] = movement(oriented_initial, -abs(h), "升盘", "退盘")
        iw = initial_upper_water(r, s, upper)
        r["upper_water_movement"] = movement(iw, r["upper_hk_water"], "降水", "升水")
        r["upper_water_initial"] = iw
        r["line_switched_orientation"] = bool(oriented_initial is not None and oriented_initial > 0)
    rows.append(r)


def stats(group, orient="quoted"):
    # Equal weight per match/side/line within each displayed group, not per company.
    units = defaultdict(list)
    for r in group:
        side = r["side"] if orient == "quoted" else r["upper_side"]
        units[(r["match_id"], side, r["quoted_side_handicap"] if orient == "quoted" else r["upper_handicap"])].append(r)
    selected = [g[0] for g in units.values()]
    key = "asian_settlement" if orient == "quoted" else orient + "_settlement"
    assert all(len({r[key] for r in g}) == 1 for g in units.values())
    counts = Counter(r[key] for r in selected)
    n = len(selected)
    positive = counts["full_win"] + counts["half_win"]
    p = positive / n if n else 0
    z = 1.95996398454
    center = (p + z*z/(2*n))/(1+z*z/n) if n else 0
    half = z * math.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n) if n else 0
    return {
        "n_match_side_lines": n, "unique_matches": len({r["match_id"] for r in selected}),
        "company_rows": len(group), "settlements": {k: counts[k] for k in settlements},
        "positive_rate": p, "positive_wilson95_descriptive": [center-half, center+half],
        "winning_stake_fraction": sum(win_fraction[r[key]] for r in selected)/n if n else 0,
        "losing_stake_fraction": sum(loss_fraction[r[key]] for r in selected)/n if n else 0,
        "outcomes_quoted": dict(Counter(r["outcome"] for r in selected)),
        "latest_prematch_n": sum(r["timing"] == "prematch" for r in selected),
        "by_league": dict(Counter(r["league"] for r in selected)),
        "examples": [{k: r.get(k) for k in (
            "match_id", "date", "home", "away", "company", "price", "side", "score",
            "initial_euro", "euro_delta", "quoted_side_handicap", "initial_quoted_side_handicap",
            "quoted_side_hk_water", "initial_quoted_side_hk_water", "asian_settlement",
            "upper_settlement", "lower_settlement", "captured_at", "timing", "source_path"
        )} for r in sorted(selected, key=lambda r: (r["date"], r["match_id"]))[:5]],
    }


def grouped(cohort, fields, orient="quoted", balanced=False):
    buckets = defaultdict(list)
    for r in rows:
        if r["cohort"] != cohort or r["direction_review_required"]:
            continue
        if balanced and not all(.7 - 1e-8 <= r[k] <= 1.2 + 1e-8 for k in ("quoted_side_hk_water", "opposite_hk_water")):
            continue
        if orient != "quoted" and (not r["quoted_side_handicap"] or r["line_switched_orientation"]):
            continue
        buckets[tuple(r[f] for f in fields)].append(r)
    output = []
    for key, group in buckets.items():
        d = dict(zip(fields, key))
        d.update(stats(group, orient))
        # Date halves are diagnostic only; not a train/test split or weight acceptance.
        dates = sorted({r["date"] for r in group})
        midpoint = dates[(len(dates)-1)//2]
        d["date_split"] = midpoint
        d["earlier"] = stats([r for r in group if r["date"] <= midpoint], orient)
        d["later"] = stats([r for r in group if r["date"] > midpoint], orient)
        output.append(d)
    return sorted(output, key=lambda d: -d["n_match_side_lines"])


result = {
    "generated_at": datetime.now().isoformat(),
    "research_only": True, "automatic_weight_changes": False,
    "source_evidence_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
    "source_snapshots_verified": len(cache),
    "orientation_review_exclusions": excluded,
    "counts": {c: stats([r for r in rows if r["cohort"] == c]) for c in ("latest", "prematch", "other_prematch")},
    "quoted_patterns": {},
    "quoted_line_water": {},
    "upper_patterns": {},
    "upper_patterns_balanced": {},
    "upper_patterns_current_line": {},
    "upper_patterns_water_change": {},
    "upper_by_league": {},
    "rows": rows,
}
for cohort in ("latest", "prematch", "other_prematch"):
    result["quoted_patterns"][cohort] = grouped(cohort, [
        "price", "quoted_side_handicap", "water_bucket", "euro_movement", "handicap_movement", "water_movement"])
    result["quoted_line_water"][cohort] = grouped(cohort, [
        "price", "quoted_side_handicap", "water_bucket"])
    result["upper_patterns"][cohort] = grouped(cohort, [
        "upper_line_movement", "upper_euro_movement", "upper_water_bucket"], "upper")
    result["upper_patterns_balanced"][cohort] = grouped(cohort, [
        "upper_line_movement", "upper_euro_movement", "upper_water_bucket"], "upper", balanced=True)
    result["upper_patterns_current_line"][cohort] = grouped(cohort, [
        "upper_line_movement", "upper_euro_movement", "upper_water_bucket", "upper_handicap"], "upper")
    result["upper_patterns_water_change"][cohort] = grouped(cohort, [
        "upper_line_movement", "upper_euro_movement", "upper_water_bucket", "upper_water_movement"], "upper")
    result["upper_by_league"][cohort] = grouped(cohort, [
        "league", "upper_line_movement", "upper_euro_movement", "upper_water_bucket"], "upper")
(OUT / "movement_evidence.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")

LEAGUES = {"premier_league": "英超", "la_liga": "西甲", "serie_a": "意甲", "bundesliga": "德甲", "ligue_1": "法甲"}
pattern_fields = ("upper_line_movement", "upper_euro_movement", "upper_water_bucket")
focus = [("退盘", "升赔", "高水"), ("退盘", "升赔", "中水"),
         ("升盘", "降赔", "高水"), ("升盘", "降赔", "低水"),
         ("不变", "降赔", "中水")]


def sequence(d, reverse=False):
    ns = [d["settlements"][k] for k in settlements]
    return "/".join(map(str, reversed(ns) if reverse else ns))


def percent(p):
    return f"{p:.1%}"


def find(typ, cohort, pattern):
    return next((x for x in result[typ][cohort] if tuple(x[f] for f in pattern_fields) == pattern), None)


report = [
    "# 对子欧赔的变盘：上盘、下盘实际打出与共同特点",
    "",
    f"生成时间：{result['generated_at']}。本地澳客单源历史机制研究；没有修改预测权重。",
    "",
    "## 先看结论与风险",
    "",
    "最值得防下盘的候选形态是：①上盘升赔且退盘，退盘后的降水不能单独解释为恢复支持；②上盘降赔且升盘，但升盘后仍为高水。前者包含支持减弱，后者包含让球门槛抬高后仍未得到低水确认。两者都只能作为风险观察，不能直接认定诱盘、真实资金流或必出下盘。",
    "",
    "上盘更值得继续观察的形态是降赔、升盘且保持低水，但赛前保存样本只有3个比赛方向/盘口记录，无法认定已经形成可靠的打出规律。固定盘口降赔中水在赛前小表较好、在全体较差，也不能列为稳定规则。",
    "",
    "下盘打出有三种不同来源：弱方直接赢球；弱方打平；弱方小负但受让后赢盘或走水。欧赔低的热门方赢球，并不保证能够穿过让球盘；把弱方未赢率当下盘输盘率会造成方向性错误。",
    "",
    "## 分母、时间与结算",
    "",
    "本次只分析同一快照、同一公司当前对子欧赔对应的真实亚盘，变动对比使用该公司页面标为initial/final的两组报价。它们不是连续盘口路径，也不证明是原生首次开盘和官方封盘。",
    "",
    "最新快照原表为798场、1270条公司报价；最新赛前保存快照为184场、307条公司报价；其他赛事合格赛前三盘补充为9场、14条报价。最新快照多数来自赛后采集。赛前保存快照独立重选，不能与最新快照表相加，也不是不可变线上预测验收。",
    "",
    "保守移出上/下盘规律统计的方向待核验报价共28条：最新26条、赛前2条。筛选条件是欧赔对应方为该公司最短价但亚盘记录为受让；这只是方向张力筛选，不判定每条都错误，更不猜测反转。包含门兴—拜仁、比萨—国米的1.22低赔受让异常。最新表保留1244条报价、784场。平手盘不定义上盘下盘；初盘受让、当前变为让球的跨方向记录也不并入升退盘候选统计。",
    "",
    "每个展示分组内按比赛/实际方向/当前盘口去重，同组多家公司不增加场数；不同盘口和不同组合可能仍来自同场，分组不能相加。表内n称“比赛方向/盘口记录”，另列独立比赛数。上下盘整体视角会把受让报价对应的另一队定为上盘，反号盘口，并读取上盘自己的欧赔变化，避免把弱方升赔错误解释成热门升赔。",
    "",
    "水位为港水，低水≤0.85，中水(0.85,1.00)，高水≥1.00。旧快照水位格式含legacy_pair_inference推断，不能视作独立格式证明。双方港水同时在[0.70,1.20]的子表仅做敏感性观察。",
    "",
    "结算顺序统一为全赢/半赢/走水/半输/全输。赢盘率=(全赢+半赢)/n；赢注份额=(全赢+0.5×半赢)/n。走水包含在分母，不能把这些数字冒称剔除走水后的准确率；赢注份额也不是ROI。四分之一盘口按两条相邻半球线等额拆注。",
    "",
    "## 重点组合：上下盘同时结算",
    "",
    "| 上盘变盘组合 | 最新n/独立比赛 | 上盘五档结算 | 下盘五档结算 | 上盘赢盘率 | 上盘赢注份额 | 赛前n/独立比赛 | 赛前上盘五档 |",
    "|---|---:|---|---|---:|---:|---:|---|",
]
for p in focus:
    a, b = find("upper_patterns", "latest", p), find("upper_patterns", "prematch", p)
    report.append(f"| {' + '.join(p)} | {a['n_match_side_lines']}/{a['unique_matches']} | {sequence(a)} | {sequence(a, True)} | {percent(a['positive_rate'])} | {percent(a['winning_stake_fraction'])} | {b['n_match_side_lines']}/{b['unique_matches']} | {sequence(b)} |")
report += [
    "",
    "### 1. 退盘、升赔：降水并不能抵消让球能力减弱",
    "",
    "退盘+升赔+高水：最新上盘仅5/18有正结算，下盘13/18有正结算；赛前上盘2/9，下盘7/9。退盘+升赔+中水：最新下盘30/52有正结算，赛前9/11。这两组赛前与最新表的倾向相同，但各联赛小样本和置信区间仍很宽。",
    "",
    "其中退盘+升赔+中水+上盘降水，最新38条去重方向/盘口记录，上盘12全赢、1半赢、1走水、4半输、20全输；赛前10条，上盘1全赢、1半输、8全输。降水发生在让球减轻之后，不能和原来的较深盘口价格直接等价比较。观察重点是上盘净胜球能力是否仍支撑新盘口，而非看到降水就认定有真支持。",
    "",
    "也有明确反例：退盘+升赔+低水，最新上盘28/52有正结算，赛前7/11。因此不能把“退盘+升赔”单独写成必选下盘规则；水位、盘口深度、联赛和基本面都影响解释。",
    "",
    "### 2. 降赔、升盘、高水：胜率支持与穿盘支持分离",
    "",
    "最新85条记录，上盘30全赢、3半赢、3走水、8半输、41全输；下盘49/85有正结算。赛前16条，上盘5全赢、1半赢、1走水、2半输、7全输；下盘9/16有正结算。最新表上盘赢盘率38.8%，赛前37.5%。这些是观察比例，不是未来概率。",
    "",
    "这一组最新82条记录伴随上盘升水，赛前16条全部伴随上盘升水。即欧赔在压低，但亚盘升高让球门槛后，上盘价格也变得更高。它可以表示对胜负支持与对净胜球幅度支持不一致；仅靠这两点不能证明庄家造热或真实资金进出。",
    "",
    "盘口深度差别明显：最新让半球13条，上盘2全赢、11全输；让球半10条，上盘2全赢、8全输；让半一19条，上盘9全赢、3半赢、7全输。相同外观在让半一上并非同样偏下盘，说明必须保留具体盘线。",
    "",
    "水位平衡敏感性：最新56条，上盘20全赢、2半赢、2走水、5半输、27全输；赛前仅7条，上盘3全赢、1走水、2半输、1全输。赛前平衡子表上、下盘正结算各3/7，原表偏下盘的外观没有在该小子表形成清晰优势。",
    "",
    "### 3. 上盘真实打出的候选：降赔、升盘、低水",
    "",
    "最新16条，上盘10全赢、1半输、5全输；赛前仅3条，2全赢、1半输。最新拆日期两段为6/8与4/8全赢，后段减弱；水位平衡最新14条，上盘10全赢、1半输、3全输。方向上比升盘高水更值得继续观察，证据量不足以认定稳定优胜。",
    "",
    "共同的市场表象是胜负报价下降、让球加深，同时新盘口上盘仍保持低水，胜负与让球两个市场的支持方向更一致。但两次报价不能证明持续压水、多家公司共识、阵容利好或历史同类正收益；这些仍需要逐场核查。",
    "",
    "固定盘口+降赔+中水的赛前小表上盘9/13有正结算，但最新只有28/65。英超最新仅3/18，法甲8/12。这组不能作为跨联赛通用的“真支持”。",
    "",
    "## 具体对子价位：相同数字，打出的方式不一样",
    "",
    "| 当前对子价位/对应方盘口 | 对应方水位与变化 | n | 对应方五档结算 | 该方正结算率 | 最新快照赛前n |",
    "|---|---|---:|---|---:|---:|",
]
selected_quoted = [
    ("1.44", -1.5, "降赔", "不变", "降水"),
    ("1.44", -1.5, "升赔", "不变", "升水"),
    ("1.44", -1.5, "降赔", "加深让步", "升水"),
    ("1.44", -1.25, "降赔", "加深让步", "升水"),
    ("1.88", -.5, "升赔", "减轻让步", "降水"),
    ("1.88", -.5, "降赔", "不变", "降水"),
    ("3.55", .5, "升赔", "不变", "升水"),
    ("3.55", .5, "升赔", "减轻让步", "降水"),
    ("4.33", .5, "降赔", "加深让步", "升水"),
    ("4.33", .5, "升赔", "不变", "升水"),
]
for t in selected_quoted:
    for x in result["quoted_patterns"]["latest"]:
        if (x["price"], x["quoted_side_handicap"], x["euro_movement"], x["handicap_movement"], x["water_movement"]) == t and x["n_match_side_lines"] >= 5:
            report.append(f"| {x['price']} / {x['quoted_side_handicap']:+g} | {x['water_bucket']} / {x['euro_movement']} / {x['handicap_movement']} / {x['water_movement']} | {x['n_match_side_lines']} | {sequence(x)} | {percent(x['positive_rate'])} | {x['latest_prematch_n']} |")
report += [
    "",
    "本表正盘口表示报价方受让，负盘口表示报价方让球，零表示平手。“加深让步”是报价方盘口数值下降：下盘受让减少也算这个方向，不能一概解释成热门升盘。",
    "",
    "1.44让球半高水：固定盘口降赔降水的11条，上盘6全赢5全输；固定盘口升赔升水的11条，上盘4全赢7全输；降赔且加深让步、升水的6条，上盘1全赢5全输。对这个重点低赔价位，关键差别在让球门槛与水位，不能仅凭1.44自动判冷。",
    "",
    "3.55受让半球、中水、升赔、盘口不变、升水：6条全部下盘全赢，实际为3胜3平；最新快照仅1条赛前。这是最直观的“弱方欧赔升高仍能走下盘”例子，但6/6的描述性Wilson区间仍约61.0%–100%，并且是多组合探索后挑出的结果，不能包装成100%命中规律。受让半球只需不败，平局足以打出。",
    "",
    "3.55受让半球、低水、升赔、受让增加、降水：8条实际0胜4平4负，下盘4全赢4全输。它的100%未赢率并不对应100%下盘输盘；低水也没有在这一小组提供稳定优势。",
    "",
    "4.33受让半球、中水、降赔、受让减少、升水：6条下盘5全赢1全输；升赔、不变、升水另一组6条也是5全赢1全输。对子欧赔方向不同但都可能凭不败赢受让盘，说明单独看欧赔升降解释不够。两组最新快照赛前数均为0。",
    "",
    "## 赛前保存的真实实例",
    "",
    "以下仅证明这些结算确实出现在保存的赛前盘口和后续赛果中，不把个例当规则。原文、SHA、采集时间和赛果来源均可在movement_evidence.json逐条追溯。",
    "",
    "| 比赛 / 日期 / 公司 | 欧赔初→当前 | 该方亚盘初→当前 | 港水初→当前 | 赛果 | 解释 |",
    "|---|---|---|---|---|---|",
]
examples = [
    ("1328135", "立博", "热门赢2:1，但让球半上盘全输；下盘全赢。双方水位并非始终平衡，保留原文异常报价影响。"),
    ("1328143", "澳门彩票", "主队升赔退盘且降水，最终2:4；上盘全输、下盘全赢。"),
    ("1335521", "伟德", "降赔升盘仍低水，4:0，上盘让一/球半全赢。"),
    ("1328512", "澳门彩票", "降赔升盘仍低水，3:1，上盘让一/球半全赢。"),
    ("1331839", "10bet", "客胜升赔3.35→3.55，受让半球不变，最终客队2:0，下盘全赢。"),
]
for mid, company, explanation in examples:
    r = next(r for r in rows if r["cohort"] == "prematch" and r["match_id"] == mid and r["company"] == company)
    report.append(f"| {r['home']}—{r['away']} / {r['date']} / {company} | {r['initial_euro']:g}→{r['price']}（{r['side']}） | {r['initial_quoted_side_handicap']:+g}→{r['quoted_side_handicap']:+g} | {r['initial_quoted_side_hk_water']:.2f}→{r['quoted_side_hk_water']:.2f} | {r['score'][0]}:{r['score'][1]} | {explanation} |")
report += [
    "",
    "## 联赛独立复查：不能一刀切",
    "",
    "| 组合 | 联赛 | 最新n | 上盘五档结算 | 上盘正结算率 | 赛前n | 赛前上盘五档 |",
    "|---|---|---:|---|---:|---:|---|",
]
for p in focus[:3]:
    for x in result["upper_by_league"]["latest"]:
        if tuple(x[f] for f in pattern_fields) != p:
            continue
        b = next((b for b in result["upper_by_league"]["prematch"] if tuple(b[f] for f in pattern_fields) == p and b["league"] == x["league"]), None)
        report.append(f"| {'+'.join(p)} | {LEAGUES.get(x['league'], x['league'])} | {x['n_match_side_lines']} | {sequence(x)} | {percent(x['positive_rate'])} | {b['n_match_side_lines'] if b else 0} | {sequence(b) if b else '无样本'} |")
report += [
    "",
    "降赔升盘高水：意甲最新上盘正结算1/13，英超5/15，法甲11/19，联赛倾向并不完全相同。退盘升赔中水：英超2/10、德甲6/10，也存在方向差异。不能用合并表自动调整所有联赛。",
    "",
    "其他赛事仍独立：9场14条严格赛前三盘公司报价，任何同组合只有1–3条去重方向/盘口记录。目前只能逐条展示，无法认定欧冠、欧联或非顶级联赛已有共同统计规律。",
    "",
    "## 日期稳定性与不确定性",
    "",
    "| 组合 | 最新前段n/上盘正结算率 | 最新后段n/上盘正结算率 | 最新上盘95%描述区间 | 赛前上盘95%描述区间 |",
    "|---|---|---|---|---|",
]
for p in focus:
    a, b = find("upper_patterns", "latest", p), find("upper_patterns", "prematch", p)
    ai, bi = a["positive_wilson95_descriptive"], b["positive_wilson95_descriptive"]
    report.append(f"| {'+'.join(p)} | {a['earlier']['n_match_side_lines']}/{percent(a['earlier']['positive_rate'])} | {a['later']['n_match_side_lines']}/{percent(a['later']['positive_rate'])} | {percent(ai[0])}–{percent(ai[1])} | {percent(bi[0])}–{percent(bi[1])} |")
report += [
    "",
    "日期前后段按组内不同比赛日期中位点划分，同一天不拆；这只是描述性复查，不是扩展窗口回测或训练/验证隔离。Wilson区间以方向/盘口记录作名义分母，没有处理同场多线相关性，也未校正多重组合探索；仅显示样本不确定性，不能作为通过统计显著性或上线验收的依据。",
    "",
    "没有构造同联赛、同公司、同阶段、同盘口且非对子赔率的匹配对照，因此不能把所见差异归因于“重复数字”本身。没有真实连续资金流、盘口交易量、阵容与大小球共同变化的联合检验，因此本文不能证明诱盘机制。未来正式结论仍须真实三盘、当前赛事匹配和严格同日排除。",
    "",
    "## 可用于逐场复核的观察顺序",
    "",
    "1. 确认哪个公司、哪个报价方、当前让球方向与初终采集时点；检查有无方向冲突。",
    "2. 上盘退盘且升赔时，先核查净胜球能力与阵容，再看退盘后水位；不把降水单独当恢复支持。",
    "3. 上盘降赔升盘时，区分新盘低水与高水，并核查具体让球深度；高水时同时考虑热门小胜但不穿盘。",
    "4. 分清防平、直接防对手胜、亚洲受让保护三个策略。防热门输盘不等于胜负彩必须选对手胜，深盘小胜风险也不等于热门不胜。",
    "5. 同联赛、同公司、同阶段、同盘线和严格早于目标北京比赛日的历史样本不充足时，保留风险提示，不迁移概率。",
    "",
    "这些是研究观察，尚未新增生产规则；也未改变现有对子调权门槛：同联赛至少20场对子样本、30场邻近非重叠对照、两个日期区间信号一致，迁移上限2个百分点。本次上下盘机制表不等价于满足该规则，亚洲盘提示也不自动改变1X2概率。",
    "",
    "## 附表：所有至少5条的完整六维对子组合",
    "",
    "| 欧赔 | 报价方盘口 | 水位 | 欧赔变化 | 盘口值变化 | 水位变化 | n | 五档结算 | 最新赛前n |",
    "|---|---:|---|---|---|---|---:|---|---:|",
]
for x in result["quoted_patterns"]["latest"]:
    if x["n_match_side_lines"] >= 5:
        report.append(f"| {x['price']} | {x['quoted_side_handicap']:+g} | {x['water_bucket']} | {x['euro_movement']} | {x['handicap_movement']} | {x['water_movement']} | {x['n_match_side_lines']} | {sequence(x)} | {x['latest_prematch_n']} |")
report += [
    "",
    "## 证据文件与核验",
    "",
    f"- 输入evidence.json SHA256：`{result['source_evidence_sha256']}`。",
    f"- 当前研究读取的859个不同快照原文散列全部匹配；所有{len(rows)}条当前盘记录均独立复算报价方结算与上/下盘方向。",
    "- movement_evidence.json：逐条原文来源、变盘幅度、方向待核验名单、联赛/日期/盘口/水位敏感性分层。",
    "- movement_analysis.py：可重复生成本报告与证据；只读采集原文，不访问预测写入入口。",
    "- movement_verification.json：额外使用Decimal四分之一盘拆注复算结算、核对实际来源文件散列与分组计数。",
    "",
]
(OUT / "movement_report.md").write_text("\n".join(report))
print(json.dumps({k: v for k, v in result.items() if k not in (
    "rows", "quoted_patterns", "quoted_line_water", "upper_patterns", "upper_by_league", "counts",
    "upper_patterns_balanced", "upper_patterns_current_line", "upper_patterns_water_change")},
    ensure_ascii=False, indent=2))
for cohort in ("latest", "prematch"):
    print("\nUPPER", cohort)
    for d in result["upper_patterns"][cohort]:
        if d["n_match_side_lines"] >= (12 if cohort == "latest" else 5):
            print({k:d[k] for k in ("upper_line_movement", "upper_euro_movement", "upper_water_bucket", "n_match_side_lines", "settlements", "winning_stake_fraction", "latest_prematch_n")})
print("\nQUOTED n>=5")
for d in result["quoted_patterns"]["latest"]:
    if d["n_match_side_lines"] >= 5:
        print({k:d[k] for k in ("price", "quoted_side_handicap", "water_bucket", "euro_movement", "handicap_movement", "water_movement", "n_match_side_lines", "settlements", "latest_prematch_n")})
