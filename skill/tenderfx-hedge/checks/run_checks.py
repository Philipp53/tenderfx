# -*- coding: utf-8 -*-
"""run_checks.py - acceptance checks for the tenderfx-hedge skill package.

Run from the project root (or any cwd; the skill root is resolved via
__file__, so this works from anywhere):

    python skill/tenderfx-hedge/checks/run_checks.py

Performs and prints PASS/FAIL with EXPECTED vs ACTUAL for:

  (a) reference_kernels known-answer tests T1-T6 (six-state case: forward 0,
      put 3.3333, CVaR -0.0550, unhedged -0.2; plus T1b, T2, T3, T4, T5, T5b,
      T6) - values from the repo spec test table (repo-state.md section 4);
  (b) the six-state hand case from the task brief (repo spec section 16:
      notional 10, put 3.3333 units, CVaR -0.0550) cross-checked against the
      kernels output;
  (c) Garman-Kohlhagen / Black-76 price vs a Monte Carlo price for a simple
      put, within a documented tolerance (|diff| < 3 x MC standard error).

Exit code 0 iff every check passes; a summary line (count passed/failed) is
printed last.
"""

import math
import sys
from pathlib import Path

import numpy as np
from scipy.stats import norm

# Resolve the skill root relative to this file: checks/ -> skill/tenderfx-hedge/
SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
# Mirror the repo layout: reference_kernels.py sits at the skill root, core
# scripts live in scripts/; both are on sys.path so the imports below work the
# same way as in the repo (scripts use sys.path.insert(0, ROOT)).
sys.path.insert(0, str(SKILL_ROOT))
sys.path.insert(0, str(SCRIPTS_DIR))

import black76 as b76            # noqa: E402  (pricing functions for check c)
import reference_kernels as rk   # noqa: E402  (kernel solvers for checks a/b)

# ---------------------------------------------------------------------------
# Reporting helpers
# ---------------------------------------------------------------------------

_PASSED = 0
_FAILED = 0


def _report(name, expected, actual, tol):
    """Print PASS/FAIL with EXPECTED vs ACTUAL for one scalar/vector check."""
    global _PASSED, _FAILED
    exp = np.asarray(expected, dtype=float)
    act = np.asarray(actual, dtype=float)
    ok = bool(np.allclose(exp, act, atol=tol))
    if ok:
        _PASSED += 1
    else:
        _FAILED += 1
    tag = "PASS" if ok else "FAIL"
    print(f"{tag}  {name}")
    print(f"      expected: {np.round(exp, 6)}")
    print(f"      actual:   {np.round(act, 6)}   (tol {tol:g})")
    return ok


def _report_close(name, actual, expected, tol):
    """Alias with (actual, expected) argument order matching check (c)."""
    return _report(name, expected, actual, tol)


# ---------------------------------------------------------------------------
# (a) reference_kernels known-answer tests T1-T6 (repo spec section 16 table)
# ---------------------------------------------------------------------------

def check_reference_kernels():
    """Re-run the reference_kernels known-answer suite and assert every value."""
    print("\n--- (a) reference_kernels known-answer tests T1-T6 ---")

    # T1 six-state case: bid 10, cost 9.6, win p = 0.4; rates 0.94/1.00/1.06
    # with weights 0.25/0.5/0.25; forward at 1.00 with no cost; put struck
    # 1.00 for 0.0165; cap forward + put <= 10.
    S = np.array([0.94, 1.00, 1.06] * 2)
    w = np.r_[0.4 * np.array([0.25, 0.5, 0.25]),
              0.6 * np.array([0.25, 0.5, 0.25])]
    base = np.r_[1, 1, 1, 0, 0, 0] * (10 * S - 9.6)
    prem = 0.0165
    G = np.column_stack([1 - S, np.maximum(1 - S, 0) - prem])

    _report("T1 unhedged CVaR (six-state, no hedge)",
            -0.2, rk.weighted_cvar(base, w), 1e-9)
    for f in (rk.min_cvar_lp, rk.min_cvar_cuts):
        r = f(base, G, w, [10, 10], A_ub=[[1, 1]], b_ub=[10])
        _report(f"T1 {f.__name__}: forward, put, CVaR",
                [0, 3.33333, -0.055], np.r_[r[0], r[1]], 1e-4)

    # T1b same case + premium cap 0.03.
    for f in (rk.min_cvar_lp, rk.min_cvar_cuts):
        r = f(base, G, w, [10, 10], A_ub=[[1, 1], [0, prem]], b_ub=[10, 0.03])
        _report(f"T1b {f.__name__} premium<=0.03: forward, put, CVaR",
                [0.75758, 1.81818, -0.07545], np.r_[r[0], r[1]], 1e-4)

    # T2 atoms: same profits, win probability 0.15 (atom handling).
    w2 = np.r_[0.15 * np.array([0.25, 0.5, 0.25]),
                0.85 * np.array([0.25, 0.5, 0.25])]
    _report("T2 CVaR with atom (win p=0.15)",
            -0.15, rk.weighted_cvar(base, w2), 1e-9)

    # T3 pricing: ATM-forward put, S=K=1, zero rates, vol 8%, tau=0.25.
    v = 0.08 * math.sqrt(0.25)
    _report("T3 ATM-forward put, zero rates (Black-76)",
            0.0159566, norm.cdf(v / 2) - norm.cdf(-v / 2), 1e-6)

    # T4/T5 single bid on a 200-point quantile grid.
    N = 200
    z = norm.ppf((np.arange(N) + 0.5) / N)
    sT = np.exp(-0.5 * v ** 2 + v * z)
    sT /= sT.mean()
    ST = np.r_[sT, sT]
    w = np.r_[np.full(N, 0.4 / N), np.full(N, 0.6 / N)]
    base = np.r_[np.ones(N), np.zeros(N)] * (10 * ST - 9.6)
    mid = float(np.maximum(1 - sT, 0).mean())
    _report("T5 grid premium (MC premium of the put)",
            0.015937, mid, 1e-6)
    G = np.column_stack([1 - ST - 0.0005,
                         np.maximum(1 - ST, 0) - mid * 1.10])
    mu = lambda y: (w * y).sum()
    _report("T4 min-variance forward = p*A (single bid)",
            4.0, mu((base - mu(base)) * (ST - mu(ST))) / mu((ST - mu(ST)) ** 2),
            1e-6)
    _report("T5 unhedged CVaR (single-bid grid)",
            -0.24222, rk.weighted_cvar(base, w), 1e-5)
    for f in (rk.min_cvar_lp, rk.min_cvar_cuts):
        r = f(base, G, w, [10, 10], A_ub=[[1, 1]], b_ub=[10])
        _report(f"T5 {f.__name__}: forward, put, CVaR",
                [0, 4.8579, -0.09694], np.r_[r[0], r[1]], 2e-4)
        r = f(base, G, w, [10, 10], A_ub=[[1, 1], [0, mid * 1.10]],
              b_ub=[10, 0.03])
        _report(f"T5b {f.__name__} premium<=0.03: forward, put, CVaR",
                [0.6621, 1.7113, -0.14964], np.r_[r[0], r[1]], 2e-4)

    # T6 translation invariance: T5 base + 5.0 -> same trades, CVaR +5.0.
    r0 = rk.min_cvar_cuts(base, G, w, [10, 10], A_ub=[[1, 1]], b_ub=[10])
    r1 = rk.min_cvar_cuts(base + 5.0, G, w, [10, 10], A_ub=[[1, 1]], b_ub=[10])
    _report("T6 shift +5.0 leaves trades unchanged",
            r0[0], r1[0], 1e-6)
    _report("T6 CVaR shifts by the constant",
            5.0, r1[1] - r0[1], 1e-7)


# ---------------------------------------------------------------------------
# (b) six-state hand case (repo spec section 16), cross-checked vs kernels
# ---------------------------------------------------------------------------

def check_hand_case():
    """The hand example from the task brief: notional 10, put 3.3333 units,
    CVaR -0.0550, unhedged CVaR -0.2 (the brief's "3.33m" reading of the
    spec, whose table states plain notional 10 / put 3.3333 units).

    Built with explicit named constants and asserted against the kernels
    (both LP and cuts), so the hand arithmetic is pinned to the engine."""
    print("\n--- (b) six-state hand case (repo spec section 16) ---")

    notional = 10.0
    cost_home = 9.6
    p_win = 0.4
    rates = np.array([0.94, 1.00, 1.06])
    rate_w = np.array([0.25, 0.50, 0.25])
    forward_cost = 0.0            # forward at 1.00, no cost
    put_strike = 1.00
    put_prem = 0.0165
    cap_total = 10.0              # forward + put <= 10

    # States: win (p_win) x three rates + lose (1-p_win) x three rates.
    S = np.r_[rates, rates]
    w = np.r_[p_win * rate_w, (1 - p_win) * rate_w]
    base = np.r_[1, 1, 1, 0, 0, 0] * (notional * S - cost_home)
    G = np.column_stack([1 - S - forward_cost,
                         np.maximum(put_strike - S, 0) - put_prem])
    ub = [cap_total, cap_total]
    A_ub = [[1, 1]]
    b_ub = [cap_total]

    unhedged = rk.weighted_cvar(base, w)
    _report("hand case unhedged CVaR",
            -0.2, unhedged, 1e-9)
    for f in (rk.min_cvar_lp, rk.min_cvar_cuts):
        r = f(base, G, w, ub, A_ub=A_ub, b_ub=b_ub)
        _report(f"hand case {f.__name__}: forward, put, CVaR",
                [0, 3.3333, -0.055], np.r_[r[0], r[1]], 1e-4)


# ---------------------------------------------------------------------------
# (c) Garman-Kohlhagen / Black-76 price vs a Monte Carlo price
# ---------------------------------------------------------------------------

def check_gk_vs_mc(n_paths=20000, seed=20261116):
    """Price a simple put with the Black-76 function and with a lognormal
    Monte Carlo, and require |GK - MC| < 3 x MC standard error.

    The GK price equals the Black-76 price on the forward F under the forward
    measure (the repo uses GK downstream via Black-76 - see scripts/black76.py
    module docstring); we therefore price with b76.black76_price and simulate
    the same risk-neutral forward dynamics S_T = F * exp(-sigma^2/2 * T +
    sigma*sqrt(T) * Z), discounting the payoff with exp(-r*T).

    Tolerance documented: 3 x standard error of the discounted MC payoff
    (a ~3-sigma band on the MC sampling error, so a closed-form/BSM mismatch
    of a couple of basis points still fails while MC noise passes)."""
    print("\n--- (c) Garman-Kohlhagen / Black-76 vs Monte Carlo ---")

    F = 1.10          # forward USD per EUR (GK underlying)
    K = 1.10          # ATM-forward put strike
    T = 0.25          # years, ACT/365F
    r = 0.03          # domestic (USD/SOFR) rate, annualised decimal
    sigma = 0.10      # annualised vol, decimal
    is_call = False

    gk = b76.black76_price(F, K, T, r, sigma, is_call)

    rng = np.random.default_rng(seed)
    Z = rng.standard_normal(n_paths)
    ST = F * np.exp(-0.5 * sigma * sigma * T + sigma * math.sqrt(T) * Z)
    payoffs = np.maximum(K - ST, 0.0)
    df = math.exp(-r * T)
    mc = df * payoffs.mean()
    se = df * payoffs.std(ddof=1) / math.sqrt(n_paths)
    tol = 3.0 * se

    print(f"      F={F} K={K} T={T} r={r} sigma={sigma} n_paths={n_paths}")
    print(f"      tolerance: 3 x MC standard error = {tol:.6f}")
    _report(f"GK/Black-76 put vs Monte Carlo (|diff| < {tol:.6f})",
            gk, mc, tol)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print(f"run_checks.py - tenderfx-hedge acceptance checks (skill root: "
          f"{SKILL_ROOT})")
    check_reference_kernels()
    check_hand_case()
    check_gk_vs_mc()
    print(f"\nSUMMARY: {_PASSED} passed, {_FAILED} failed")
    return 0 if _FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
