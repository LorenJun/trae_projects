"""严格目标日前的动态攻防、进球转化率及独立事件残差；仅研究使用。"""
from datetime import date
import math

STATE_POLICY = {"half_life_days": 30, "strength_pseudo_games": 6,
                "venue_pseudo_games": 4, "conversion_pseudo_xg": 8,
                "conversion_bounds": [.5, 2.]}
HEAD_POLICY = {"minimum_rows": 20, "minimum_each_class": 4, "ridge": 1.,
               "steps": 240, "shrink_pseudo_rows": 60}


def weighted_mean(values, weights):
    return math.fsum(v*w for v, w in zip(values, weights))/math.fsum(weights)


def dynamic_state(row, finished):
    """用目标日前同联赛事实和原生ID；任何目标赛果或盘口均不消费。"""
    day = row["date"]
    past = [r for r in finished if r["date"] < day]
    if not past or any(r["league"] != row["league"] for r in past):
        raise ValueError("missing_or_cross_league_dynamic_history")
    def weight(r):
        age = (date.fromisoformat(day)-date.fromisoformat(r["date"])).days
        return 2**(-age/STATE_POLICY["half_life_days"])
    weights = [weight(r) for r in past]
    league = [max(.3, weighted_mean([r["xg"][s] for r in past], weights)) for s in (0, 1)]
    conversion = (sum(weight(r)*sum(r["goals"]) for r in past)+8) / (
                  sum(weight(r)*sum(r["xg"]) for r in past)+8)
    histories = {}
    for r in past:
        for s, team in enumerate((r["home_id"], r["away_id"])):
            histories.setdefault(team, []).append((r, s))
    # Opponent raw relative rates are shrunk, known by the target cutoff.
    raw = {}
    for team, history in histories.items():
        n = sum(weight(r) for r, _ in history)
        raw[team] = [
            (sum(weight(r)*r["xg"][s ^ against]/league[s ^ against]
                 for r, s in history)+6)/(n+6) for against in (0, 1)]
    states = []
    for s, key in enumerate(("home", "away")):
        team = row[key+"_id"]
        history = histories.get(team, [])
        if len(history) < 3:
            raise ValueError("insufficient_dynamic_team_history")
        venue = [(r, side) for r, side in history if side == s]
        n, vn = sum(weight(r) for r, _ in history), sum(weight(r) for r, _ in venue)
        rates, shifts = [], []
        for against in (0, 1):
            def observations(entries):
                return [(r["xg"][side ^ against]/league[side ^ against]) /
                        raw[r["away_id"] if side == 0 else r["home_id"]][1 ^ against]
                        for r, side in entries]
            obs = observations(history)
            rate = (sum(v*weight(r) for v, (r, _) in zip(obs, history))+6)/(n+6)
            long_rate = (sum(obs)+6)/(len(obs)+6)
            venue_rate = (sum(v*weight(r) for v, (r, _) in
                              zip(observations(venue), venue))+4*rate)/(vn+4)
            rates.append(venue_rate)
            shifts.append(math.log(rate/long_rate))
        conversions = []
        for against in (0, 1):
            xg = sum(weight(r)*r["xg"][side ^ against] for r, side in history)
            goals = sum(weight(r)*r["goals"][side ^ against] for r, side in history)
            value = (goals+8*conversion)/(xg+8)
            conversions.append(max(.5*conversion, min(2*conversion, value)))
        low = (sum(weight(r)*int(sum(r["goals"]) <= 2) for r, _ in history)+
               4*weighted_mean([int(sum(r["goals"]) <= 2) for r in past], weights))/(n+4)
        states.append({"team_id": team, "attack": rates[0], "defense": rates[1],
                       "attack_shift": shifts[0], "defense_shift": shifts[1],
                       "finishing": conversions[0], "conceding": conversions[1],
                       "low_score_rate": low, "effective_matches": n,
                       "history_ids": [r["id"] for r, _ in history],
                       "venue_ids": [r["id"] for r, _ in venue]})
    h, a = states
    xg_offsets = [league[0]*h["attack"]*a["defense"],
                  league[1]*a["attack"]*h["defense"]]
    xg_offsets = [max(.15, min(5., v)) for v in xg_offsets]
    goal_offsets = [xg_offsets[0]*math.sqrt(h["finishing"]*a["conceding"]),
                    xg_offsets[1]*math.sqrt(a["finishing"]*h["conceding"])]
    goal_offsets = [max(.15, min(5., v)) for v in goal_offsets]
    return {"states": states, "league_xg": league, "league_conversion": conversion,
            "xg_offsets": xg_offsets, "goal_offsets": goal_offsets,
            "denominator_ids": [r["id"] for r in past],
            "max_day": max(r["date"] for r in past)}


def event_features(row, head):
    """弱方由残差前比分模型指定；两个事件不共享标签或残差参数。"""
    p = row["arms"]["dynamic_dc"]["prob"]
    h, a = row["dynamic_state"]["states"]
    lambdas = row["arms"]["dynamic_dc"]["lambdas"]
    if head == "draw":
        return [sum(lambdas), abs(math.log(lambdas[0]/lambdas[1])),
                (h["low_score_rate"]+a["low_score_rate"])/2,
                abs(math.log(h["finishing"]/a["finishing"]))]
    if head != "weak":
        raise ValueError("unknown_residual_event")
    weak = 2 if p[0] > p[2] else 0
    w, f = (a, h) if weak == 2 else (h, a)
    return [w["attack_shift"]-f["attack_shift"],
            f["defense_shift"]-w["defense_shift"],
            math.log(w["finishing"]/f["finishing"]),
            math.log(f["conceding"]/w["conceding"])]


def sigmoid(x):
    return 1/(1+math.exp(-max(-40., min(40., x))))


def event_offset(row, head):
    p = row["arms"]["dynamic_dc"]["prob"]
    if head == "draw":
        return math.log(p[1]/(1-p[1]))
    weak = 2 if p[0] > p[2] else 0
    return math.log(p[weak]/p[2 if weak == 0 else 0])


def fit_event(previous, head, *, league, cutoff):
    train = [r for r in previous if r["league"] == league and r["date"] < cutoff
             and (head == "draw" or r["label"] != 1)]
    if head not in ("draw", "weak"):
        raise ValueError("unknown_residual_event")
    ys = [int(r["label"] == (1 if head == "draw" else
              (2 if r["arms"]["dynamic_dc"]["prob"][0] > r["arms"]["dynamic_dc"]["prob"][2] else 0)))
          for r in train]
    if len(train) < 20 or min(sum(ys), len(ys)-sum(ys)) < 4:
        return None
    values = [event_features(r, head) for r in train]
    means = [sum(x[i] for x in values)/len(values) for i in range(4)]
    scales = [max(.1, math.sqrt(sum((x[i]-means[i])**2 for x in values)/len(values)))
              for i in range(4)]
    xs = [[1.] + [(v-m)/s for v, m, s in zip(x, means, scales)] for x in values]
    offsets = [event_offset(r, head) for r in train]
    beta = [0.]*5
    for step in range(240):
        gradient = [0.]*5
        for x, offset, y in zip(xs, offsets, ys):
            error = sigmoid(offset+sum(b*v for b, v in zip(beta, x)))-y
            for i in range(5):
                gradient[i] += error*x[i]
        rate = .1/math.sqrt(1+step/40)
        beta = [b-rate*(g/len(train)+(b if i else 0.))
                for i, (b, g) in enumerate(zip(beta, gradient))]
    return {"head": head, "league": league, "cutoff": cutoff, "means": means,
            "scales": scales, "beta": beta, "shrink": len(train)/(len(train)+60),
            "training_ids": [r["id"] for r in train],
            "max_day": max(r["date"] for r in train), "positives": sum(ys)}


def apply_events(row, heads):
    p = row["arms"]["dynamic_dc"]["prob"]
    weak = 2 if p[0] > p[2] else 0
    favorite = 2 if weak == 0 else 0
    qs = {}
    for head in ("draw", "weak"):
        artifact = heads.get(head)
        offset = event_offset(row, head)
        if artifact:
            if (artifact["league"] != row["league"] or artifact["cutoff"] != row["date"]
                    or artifact["max_day"] >= row["date"] or artifact["head"] != head):
                raise ValueError("residual_provenance_conflict")
            x = [1.] + [(v-m)/s for v, m, s in
                         zip(event_features(row, head), artifact["means"], artifact["scales"])]
            offset += artifact["shrink"]*sum(b*v for b, v in zip(artifact["beta"], x))
        qs[head] = sigmoid(offset)
    output = [0., qs["draw"], 0.]
    output[weak] = (1-qs["draw"])*qs["weak"]
    output[favorite] = (1-qs["draw"])*(1-qs["weak"])
    return output
