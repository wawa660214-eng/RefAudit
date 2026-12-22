"""stats.py -- the few interval and agreement estimators used in this folder (standard library only)."""
import math
import random


def wilson(k, n, z=1.959964):
    if n == 0:
        return (float("nan"), float("nan"))
    p, d = k / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - h) / d), min(1.0, (c + h) / d))


def cluster_boot(rows, key, stat, reps=2000, seed=20261221):
    """Percentile interval, resampling whole clusters (all items that share key(row))."""
    groups = {}
    for r in rows:
        groups.setdefault(key(r), []).append(r)
    g, rng, out = list(groups.values()), random.Random(seed), []
    for _ in range(reps):
        s = [x for c in rng.choices(g, k=len(g)) for x in c]
        v = stat(s)
        if v == v:
            out.append(v)
    out.sort()
    return (out[int(0.025 * len(out))], out[min(len(out) - 1, int(0.975 * len(out)))]) if out else (float("nan"),) * 2


def prop(k, n):
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "p": round(k / n, 4) if n else None, "lo": round(lo, 4), "hi": round(hi, 4)}


def kappa(a, b):
    cats, n = sorted(set(a) | set(b)), len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)
