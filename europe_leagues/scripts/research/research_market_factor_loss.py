"""第142轮二项NLL及独立标量概率/梯度，程序检查不作为真实成绩。"""
import math
import numpy as np
from scipy.special import expit


def objective(beta, x, y, w, penalty, offset):
    z = offset+x@beta
    loss = np.logaddexp(0., z)-y*z
    value = np.average(loss, weights=w)+.5*np.sum(penalty*beta*beta)
    gradient = x.T@(w*(expit(z)-y))/w.sum()+penalty*beta
    return float(value), gradient


def independent_objective(beta, x, y, w, penalty, offset):
    losses, probabilities = [], []
    for row, label, off in zip(x, y, offset):
        z = float(off)+math.fsum(float(a)*float(b) for a, b in zip(row, beta))
        loss = max(0., z)+math.log1p(math.exp(-abs(z)))-float(label)*z
        probability = 1/(1+math.exp(-z)) if z >= 0 else math.exp(z)/(1+math.exp(z))
        losses.append(loss)
        probabilities.append(probability)
    value = math.fsum(float(ww)*v for ww, v in zip(w, losses))/math.fsum(w)
    value += .5*math.fsum(float(p)*float(b)**2 for p, b in zip(penalty, beta))
    gradient = [math.fsum(float(row[j])*float(ww)*(p-float(label))
        for row, ww, p, label in zip(x, w, probabilities, y))/math.fsum(w)+penalty[j]*beta[j]
        for j in range(len(beta))]
    return value, np.asarray(gradient)


def sigmoid(z):
    return 1/(1+math.exp(-z)) if z >= 0 else math.exp(z)/(1+math.exp(z))


def scalar_probabilities(targets, spec, mean, scale, betas, vector):
    out = []
    for r in targets:
        xx = [1.]+[(v-m)/s for v, m, s in zip(vector(r, spec["design"]), mean, scale)]
        ph, pd, pa = r["arms"]["market"]
        dz = math.log(pd/(ph+pa))+math.fsum(a*b for a, b in zip(xx, betas[0]))
        hz = math.log(ph/pa)+math.fsum(a*b for a, b in zip(xx, betas[1]))
        d, h = sigmoid(dz), sigmoid(hz)
        out.append([(1-d)*h, d, (1-d)*(1-h)])
    return out
