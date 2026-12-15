import numpy as np
from scipy.optimize import linprog
from scipy.stats import norm


def weighted_cvar(x, w, alpha=0.95):
    """Probability-weighted average of profit x over the worst (1 - alpha) mass.
    Exact when many scenarios share one value (lost bids give exactly 0)."""
    o = np.argsort(x, kind="stable")
    x, w = np.asarray(x, float)[o], np.asarray(w, float)[o]
    c = np.cumsum(w)
    k = int(np.searchsorted(c, 1 - alpha - 1e-12))
    ww = w[: k + 1].copy()
    ww[-1] -= c[k] - (1 - alpha)
    return float((x[: k + 1] * ww).sum() / (1 - alpha))


def min_cvar_lp(base, G, w, ub, A_ub=None, b_ub=None, alpha=0.95):
    """Reference solver (Rockafellar-Uryasev LP). Use for tests and small cases only."""
    n, m = G.shape
    c = np.r_[np.zeros(m), 1.0, w / (1 - alpha)]
    A = np.hstack([-G, -np.ones((n, 1)), -np.eye(n)])
    b = np.asarray(base, float)
    if A_ub is not None:
        A_ub = np.atleast_2d(A_ub)
        A = np.vstack([A, np.hstack([A_ub, np.zeros((A_ub.shape[0], 1 + n))])])
        b = np.r_[b, b_ub]
    bounds = [(0, u) for u in ub] + [(None, None)] + [(0, None)] * n
    r = linprog(c, A_ub=A, b_ub=b, bounds=bounds, method="highs")
    assert r.status == 0, r.message
    return r.x[:m], -r.fun


def min_cvar_cuts(base, G, w, ub, A_ub=None, b_ub=None, alpha=0.95, tol=1e-9, max_iter=500):
    """Production solver: same optimum as min_cvar_lp, by aggregated cuts.
    Variables: trades x (m), threshold a, tail excess theta."""
    base, w = np.asarray(base, float), np.asarray(w, float)
    m = G.shape[1]
    c = np.r_[np.zeros(m), 1.0, 1 / (1 - alpha)]
    big = np.abs(base).max() + np.abs(G).max() * float(np.sum(ub)) + 1.0
    bounds = [(0, u) for u in ub] + [(-big, big), (0, None)]
    rows = [] if A_ub is None else [np.r_[r, 0.0, 0.0] for r in np.atleast_2d(A_ub)]
    rhs = [] if b_ub is None else list(b_ub)
    for it in range(max_iter):
        r = linprog(c, A_ub=np.array(rows) if rows else None, b_ub=np.array(rhs) if rhs else None,
                    bounds=bounds, method="highs")
        assert r.status == 0, r.message
        x, a, theta = r.x[:m], r.x[m], r.x[m + 1]
        loss = -(base + G @ x)
        tail = loss > a
        excess = float((w[tail] * (loss[tail] - a)).sum())
        if excess - theta <= tol:
            return x, -(a + excess / (1 - alpha)), it + 1
        rows.append(np.r_[-(w[tail, None] * G[tail]).sum(0), -w[tail].sum(), -1.0])
        rhs.append(float((w[tail] * base[tail]).sum()))
    raise RuntimeError("cut loop did not converge")


if __name__ == "__main__":
    ok = lambda name, got, want, tol: print(f"{'PASS' if np.allclose(got, want, atol=tol) else 'FAIL'}  {name}: got {np.round(got, 5)} want {want}")
    # T1 six-state case
    S = np.array([0.94, 1.0, 1.06] * 2); w = np.r_[0.4 * np.array([.25, .5, .25]), 0.6 * np.array([.25, .5, .25])]
    base = np.r_[1, 1, 1, 0, 0, 0] * (10 * S - 9.6); prem = 0.0165
    G = np.column_stack([1 - S, np.maximum(1 - S, 0) - prem])
    ok("T1 CVaR no hedge", weighted_cvar(base, w), -0.2, 1e-9)
    for f in (min_cvar_lp, min_cvar_cuts):
        r = f(base, G, w, [10, 10], A_ub=[[1, 1]], b_ub=[10])
        ok(f"T1 {f.__name__}", np.r_[r[0], r[1]], [0, 3.33333, -0.055], 1e-4)
        r = f(base, G, w, [10, 10], A_ub=[[1, 1], [0, prem]], b_ub=[10, 0.03])
        ok(f"T1b {f.__name__} premium<=0.03", np.r_[r[0], r[1]], [0.75758, 1.81818, -0.07545], 1e-4)
    # T2 atoms
    w2 = np.r_[0.15 * np.array([.25, .5, .25]), 0.85 * np.array([.25, .5, .25])]
    ok("T2 CVaR with atom", weighted_cvar(base, w2), -0.15, 1e-9)
    # T3 pricing
    v = 0.08 * np.sqrt(0.25); ok("T3 ATM-forward put, zero rates", norm.cdf(v / 2) - norm.cdf(-v / 2), 0.0159566, 1e-6)
    # T4/T5 single bid on a 200-point quantile grid
    N = 200; z = norm.ppf((np.arange(N) + 0.5) / N); sT = np.exp(-0.5 * v**2 + v * z); sT /= sT.mean()
    ST = np.r_[sT, sT]; w = np.r_[np.full(N, 0.4 / N), np.full(N, 0.6 / N)]; base = np.r_[np.ones(N), np.zeros(N)] * (10 * ST - 9.6)
    mid = np.maximum(1 - sT, 0).mean(); ok("T5 grid premium", mid, 0.015937, 1e-6)
    G = np.column_stack([1 - ST - 0.0005, np.maximum(1 - ST, 0) - mid * 1.10])
    mu = lambda y: (w * y).sum()
    ok("T4 min-variance forward = p*A", mu((base - mu(base)) * (ST - mu(ST))) / mu((ST - mu(ST))**2), 4.0, 1e-6)
    ok("T5 CVaR no hedge", weighted_cvar(base, w), -0.24222, 1e-5)
    for f in (min_cvar_lp, min_cvar_cuts):
        r = f(base, G, w, [10, 10], A_ub=[[1, 1]], b_ub=[10]); ok(f"T5 {f.__name__}", np.r_[r[0], r[1]], [0, 4.8579, -0.09694], 2e-4)
        r = f(base, G, w, [10, 10], A_ub=[[1, 1], [0, mid * 1.10]], b_ub=[10, 0.03]); ok(f"T5b {f.__name__}", np.r_[r[0], r[1]], [0.6621, 1.7113, -0.14964], 2e-4)
    # T6 translation invariance, T7 pooling
    r0 = min_cvar_cuts(base, G, w, [10, 10], A_ub=[[1, 1]], b_ub=[10]); r1 = min_cvar_cuts(base + 5.0, G, w, [10, 10], A_ub=[[1, 1]], b_ub=[10])
    ok("T6 shift does not change trades", r1[0], r0[0], 1e-6); ok("T6 CVaR shifts by the constant", r1[1] - r0[1], 5.0, 1e-7)
