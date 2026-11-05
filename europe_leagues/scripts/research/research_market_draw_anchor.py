"""第147轮概率恒等式；不拟合模型、不选择阈值。"""
import math


def anchor_draw(market, forecast):
    assert len(market) == len(forecast) == 3
    assert all(math.isfinite(v) and v > 0 for v in market+forecast)
    assert abs(math.fsum(market)-1.) < 1e-10
    assert abs(math.fsum(forecast)-1.) < 1e-10
    denominator = forecast[0]+forecast[2]
    remaining = 1-market[1]
    result = [remaining*forecast[0]/denominator, market[1],
              remaining*forecast[2]/denominator]
    assert all(v > 0 and math.isfinite(v) for v in result)
    assert abs(math.fsum(result)-1.) < 1e-10
    return result


def independent_anchor(market, forecast):
    ratio = math.log(forecast[0])-math.log(forecast[2])
    if ratio >= 0:
        e = math.exp(-ratio)
        home, away = 1/(1+e), e/(1+e)
    else:
        e = math.exp(ratio)
        home, away = e/(1+e), 1/(1+e)
    return [(1-market[1])*home, market[1], (1-market[1])*away]


def mix_anchored(market, anchored, weight):
    assert 0 <= weight <= 1 and anchored[1] == market[1]
    if weight == 0:
        return list(market)
    result = [(1-weight)*market[0]+weight*anchored[0], market[1],
              (1-weight)*market[2]+weight*anchored[2]]
    assert abs(math.fsum(result)-1.) < 1e-10
    assert all(v > 0 and math.isfinite(v) for v in result)
    return result
