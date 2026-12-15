"""black76.py - Black-76 pricing + bisection implied volatility (4000H project).

Role in the project
-------------------
First step of the self-built implied-vol source: invert listed CME 6E
(EUR/USD futures) European option settlement prices into implied volatility.
Black-76 is the correct model here because the option is written on a FUTURES
contract: the underlying F is observed in the market (futures settle) and the
payoff is discounted once. Garman-Kohlhagen (scripts/optimizer.py) is only used
downstream for the tender hedge, not to build this surface.

Units (project rule: explicit everywhere)
-----------------------------------------
    F, K      USD per EUR      (same units as the 6E futures settle)
    T         years, ACT/365F  (T = (expiry - quote_date).days / 365)
    r         annualised DECIMAL (0.043 = 4.3%), USD leg (SOFR)
    sigma     annualised DECIMAL (0.063 = 6.3%) - vol POINTS only in reports
    price     USD per EUR per unit of notional

Formulas
--------
    d1  = (ln(F/K) + 0.5*sigma^2*T) / (sigma*sqrt(T))
    d2  = d1 - sigma*sqrt(T)
    DF  = exp(-r*T)
    call = DF * (F*N(d1)  - K*N(d2))
    put  = DF * (K*N(-d2) - F*N(-d1))          (equivalently, by parity)

Inversion policy
----------------
Bisection, not Newton: the price is monotone in sigma, so bid bisection on a
fixed bracket (IV_LOW .. IV_HIGH, IV_ITER steps) cannot diverge, and 200
iterations of a 200-point bracket reaches IV_TOL = 1e-10 in sigma. `None` is
returned whenever the quoted price carries no vol information:
    price <= 0, price <= discounted intrinsic + INTRINSIC_TOL, or the price is
    outside the bracket (i.e. the bracket failed).
Callers must treat None as "no IV", never as zero vol.

Discounting
-----------
sofr_rate(t) reads the NEWEST data/SOFR_full_*.csv and returns the last SOFR
value PUBLISHED as of decision date t, i.e. value-dated <= t-1 (FRED publishes
value date d on the next US morning - same D+1 rule as market_calendar.sofr_asof).
The rate is applied FLAT over [t, expiry]. A full SOFR curve bootstrap buys
about 0.0-0.05 vol pt at ATM, far less than the listed-vs-OTC basis, so the flat
average is used - logged here, recorded in docs/decisions.md.
check_rate_sensitivity() measures it on real prices: the ATM IV difference
between r and r = 0 must be under RATE_SENS_TOL = 0.05 vol pts, ELSE it must be
reproduced by the discount-factor arithmetic sigma*r*T to within 15%. A gap
that satisfies neither is a bug in the discounting or in the T convention, not
a modelling choice. (Measured 2026-12: the pure DF effect is 0.019 vol pt at
1M but 0.059 at 3M with sigma 6.5% / r 3.6%, so the 0.05 budget is a 1M-scale
criterion - see check_rate_sensitivity().)

Self-tests
----------
    python scripts/black76.py      # price -> IV -> price round trip, None cases,
                                   # exact-price parity gap, plus the r vs r=0
                                   # sensitivity on synthetic prices (no data needed)
"""

import csv
import glob
import math
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOFR_GLOB = "data/SOFR_full_*.csv"      # newest file wins (names carry ISO dates)

# --- Constants ---------------------------------------------------------------
DAYS_PER_YEAR = 365.0       # ACT/365F convention for T
IV_LOW = 1e-4               # bisection bracket, decimal vol
IV_HIGH = 5.0               # 500 vol pts - deliberately far above any FX IV
IV_ITER = 200               # bisection steps
IV_TOL = 1e-10              # absolute tolerance in sigma
INTRINSIC_TOL = 1e-9        # price below intrinsic + this => no vol information
RATE_SENS_TOL = 0.0005      # 0.05 vol pt: r vs r=0 ATM IV difference budget
# -----------------------------------------------------------------------------

SQRT2 = math.sqrt(2.0)


# ---------------------------------------------------------------------------
# Normal distribution helpers (stdlib only: math.erf)
# ---------------------------------------------------------------------------

def norm_cdf(x):
    """Standard normal CDF."""
    return 0.5 * (1.0 + math.erf(x / SQRT2))


def norm_pdf(x):
    """Standard normal PDF."""
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


# ---------------------------------------------------------------------------
# Conventions
# ---------------------------------------------------------------------------

def year_fraction(quote_date, expiry):
    """T in years, ACT/365F. 0.0 when expiry <= quote_date."""
    return (expiry - quote_date).days / DAYS_PER_YEAR


def discount_factor(T, r):
    """DF = exp(-r*T); 1.0 for T <= 0."""
    if T <= 0:
        return 1.0
    return math.exp(-r * T)


def discounted_intrinsic(F, K, T, r, is_call):
    """DF * max(F-K, 0) for a call, DF * max(K-F, 0) for a put."""
    df = discount_factor(T, r)
    return df * (max(F - K, 0.0) if is_call else max(K - F, 0.0))


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------

def black76_price(F, K, T, r, sigma, is_call):
    """Black-76 price per unit of notional, in USD per EUR.

    Returns the discounted intrinsic value when T <= 0 or sigma <= 0.
    Raises ValueError for F <= 0 or K <= 0 (a non-positive strike is a data
    error, not a model input).
    """
    if F <= 0:
        raise ValueError(f"forward F must be > 0, got {F!r}")
    if K <= 0:
        raise ValueError(f"strike K must be > 0, got {K!r}")
    if T <= 0 or sigma <= 0:
        return discounted_intrinsic(F, K, T, r, is_call)
    srt = sigma * math.sqrt(T)
    d1 = (math.log(F / K) + 0.5 * sigma * sigma * T) / srt
    d2 = d1 - srt
    df = math.exp(-r * T)
    if is_call:
        return df * (F * norm_cdf(d1) - K * norm_cdf(d2))
    return df * (K * norm_cdf(-d2) - F * norm_cdf(-d1))


def black76_vega(F, K, T, r, sigma):
    """d(price)/d(sigma), per unit of vol (1.00 = 100 vol pts). Same for both
    option types (put-call parity). 0.0 in the degenerate cases."""
    if T <= 0 or sigma <= 0:
        return 0.0
    srt = sigma * math.sqrt(T)
    d1 = (math.log(F / K) + 0.5 * sigma * sigma * T) / srt
    return math.exp(-r * T) * F * math.sqrt(T) * norm_pdf(d1)


# ---------------------------------------------------------------------------
# Inversion
# ---------------------------------------------------------------------------

def black76_implied_vol(price, F, K, T, r, is_call):
    """Implied vol (annualised decimal) from a Black-76 price, by bisection.

    Returns None when the price carries no information:
      - price <= 0
      - price <= discounted intrinsic + INTRINSIC_TOL
      - the bracket IV_LOW..IV_HIGH fails to contain the solution
    """
    if price is None or price <= 0:
        return None
    if F <= 0 or K <= 0 or T <= 0:
        return None
    floor = discounted_intrinsic(F, K, T, r, is_call)
    if price <= floor + INTRINSIC_TOL:
        return None
    lo, hi = IV_LOW, IV_HIGH
    if black76_price(F, K, T, r, lo, is_call) > price:
        return None     # below the smallest price the bracket can produce
    if black76_price(F, K, T, r, hi, is_call) < price:
        return None     # above the largest price the bracket can produce
    for _ in range(IV_ITER):
        mid = 0.5 * (lo + hi)
        if black76_price(F, K, T, r, mid, is_call) < price:
            lo = mid
        else:
            hi = mid
        if hi - lo < IV_TOL:
            break
    return 0.5 * (lo + hi)


# ---------------------------------------------------------------------------
# Put-call parity checks
# ---------------------------------------------------------------------------

def put_call_parity_gap(call_px, put_px, F, K, T, r, sigma_ref=None):
    """Parity residual C - P - DF*(F-K) of a quoted (call, put) pair.

    Returns (gap_price, gap_volpts): gap_price in USD per EUR per unit of
    notional; gap_volpts converts it to vol POINTS through vega so the number
    can be read against the G3 tolerance. gap_volpts is None when vega is ~0
    (deep ITM/OTM or T -> 0), where the conversion carries no information.
    sigma_ref, when given, sets the vega used for the conversion; otherwise the
    IV implied by the call (then the put) is used.
    """
    if call_px is None or put_px is None:
        return None, None
    df = discount_factor(T, r)
    gap_price = call_px - put_px - df * (F - K)
    if sigma_ref is None:
        sigma_ref = black76_implied_vol(call_px, F, K, T, r, True)
        if sigma_ref is None:
            sigma_ref = black76_implied_vol(put_px, F, K, T, r, False)
    if sigma_ref is None or sigma_ref <= 0:
        return gap_price, None
    vega = black76_vega(F, K, T, r, sigma_ref)
    if vega <= 1e-12:
        return gap_price, None
    return gap_price, gap_price / vega * 100.0


def implied_from_both(call_px, put_px, F, K, T, r):
    """IV from the call and from the put of the same strike.

    Returns (iv_put, iv_call, gap_volpts). Each IV is None when that side has no
    usable price; gap_volpts is the parity residual in vol points (None when it
    cannot be converted).
    """
    iv_call = black76_implied_vol(call_px, F, K, T, r, True)
    iv_put = black76_implied_vol(put_px, F, K, T, r, False)
    _, gap_volpts = put_call_parity_gap(call_px, put_px, F, K, T, r)
    return iv_put, iv_call, gap_volpts


# ---------------------------------------------------------------------------
# SOFR discount rate (point-in-time, flat over the tenor)
# ---------------------------------------------------------------------------

_SOFR_CACHE = {}


def newest_sofr_path():
    """Newest data/SOFR_full_*.csv (names carry ISO dates, so max() is right)."""
    pats = sorted(glob.glob(str(ROOT / SOFR_GLOB)))
    return pats[-1] if pats else None


def load_sofr(path=None):
    """sorted [(value_date, rate_decimal), ...] from the FRED SOFR full history."""
    path = path or newest_sofr_path()
    if path is None or not os.path.exists(path):
        return []
    if path in _SOFR_CACHE:
        return _SOFR_CACHE[path]
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            v = (r.get("SOFR") or "").strip()
            if v:
                rows.append((date.fromisoformat(r["observation_date"]), float(v) / 100.0))
    rows.sort(key=lambda x: x[0])
    _SOFR_CACHE[path] = rows
    return rows


def sofr_rate(t, sofr=None):
    """SOFR (annualised decimal) usable at decision date t: last value DATED
    <= t-1, because value date d is published on the next US morning.

    Applied flat over [t, expiry] (see module docstring: a full curve buys
    <0.05 vol pt at ATM and would cost a 30+ line bootstrap). Returns None when
    no SOFR value is available that early (before 2018-04-03).
    """
    rows = load_sofr() if sofr is None else sofr
    best = None
    for d, v in rows:
        if d < t:           # d <= t-1 (date comparison; also covers weekends)
            best = v
        else:
            break
    return best


def check_rate_sensitivity(F, K, T, price=False, is_call=True, t=None,
                           sigma=0.065, tol_volpts=0.05, verbose=True):
    """Mandatory discounting sanity check: price the same option with the
    point-in-time SOFR rate and with r = 0, then compare ATM IVs.

    Two modes:
      - real prices: pass price=..., t=... (the SOFR as-of fixes r).
      - code-path mode: pass price=False -> the price is generated from sigma
        at r = 0 and inverted both ways. This proves the machinery is wired
        correctly; it is NOT a data result.

    Reading the result. For an ATM (K = F) option the whole price scales by
    DF = exp(-r*T), so inverting with r = 0 recovers approximately
    sigma*(1 - r*T) instead of sigma, i.e. a gap of about sigma*r*T vol:
    0.019 pt at 1M but 0.059 pt at 3M with sigma = 6.5% and r = 3.6%. So the
    brief's 0.05 vol pt budget is only attainable at the short end (or with
    near-zero rates). This function therefore classifies the outcome:
        PASS      diff <= tol_volpts                     (brief criterion)
        EXPLAINED diff matches sigma*r*T within max(0.005 pt, 15%)
                  -> pure discount-factor arithmetic, nothing else is wrong
        FAIL      anything else -> a bug in discounting or in the T convention
    Returns (diff_volpts, r_used, iv_with_r, iv_without_r, expected_volpts, status).
    """
    r = sofr_rate(t) if t is not None else 0.0
    if r is None:
        return None, None, None, None, None, "NO-SOFR"
    if price is False:
        price = black76_price(F, K, T, 0.0, sigma, is_call)
        note = "code-path mode (price generated at r=0, sigma=%.4f)" % sigma
    else:
        note = "real settlement price"
    iv_r = black76_implied_vol(price, F, K, T, r, is_call)
    iv_0 = black76_implied_vol(price, F, K, T, 0.0, is_call)
    if iv_r is None or iv_0 is None:
        return None, r, iv_r, iv_0, None, "NO-IV"
    diff = abs(iv_r - iv_0) * 100.0
    base = iv_0 if iv_0 > 0 else sigma
    expected = base * r * T * 100.0        # leading-order DF effect, vol pts
    if diff <= tol_volpts:
        status = "PASS"
    elif abs(diff - expected) <= max(0.005, 0.15 * expected):
        status = "EXPLAINED"
    else:
        status = "FAIL"
    if verbose:
        print(f"rate check ({note}): F={F:.4f} K={K:.4f} T={T:.4f} "
              f"({T * DAYS_PER_YEAR:.0f}d) r={r:.5f} price={price:.6f}")
        print(f"  iv with r = {iv_r * 100:.4f} vol pts, iv with r=0 = "
              f"{iv_0 * 100:.4f} vol pts")
        print(f"  diff = {diff:.5f} vol pts; expected sigma*r*T = {expected:.5f}; "
              f"tol {tol_volpts:.2f} -> {status}")
    return diff, r, iv_r, iv_0, expected, status


# ---------------------------------------------------------------------------
# Self-tests
# ---------------------------------------------------------------------------

SIGMAS = (0.02, 0.05, 0.10, 0.20)
MATURITIES = (30.0 / 365.0, 0.5, 2.0)
MONEYNESS = (0.90, 0.95, 1.00, 1.05, 1.10)
TEST_F = 1.1000
TEST_R = 0.043


def _fail(msg):
    print(f"FAIL  {msg}")
    raise AssertionError(msg)


def run_self_tests():
    """Price -> IV -> price round trip, None cases, parity gap."""
    print("black76.py self-tests")
    print(f"F={TEST_F} r={TEST_R} sigmas={SIGMAS} T={MATURITIES} K/F={MONEYNESS}")

    # 1. Round trip on the full grid (both option types).
    #    Corner cases (low vol, short T, deep ITM/OTM) price AT their discounted
    #    intrinsic to machine precision - such a price genuinely carries no vol
    #    information, so the contract (and this test) requires None there. Those
    #    cases are counted and listed, never silently skipped.
    worst_sig, worst_case = 0.0, None
    worst_px, worst_px_case = 0.0, None
    n, no_info = 0, []
    for sigma in SIGMAS:
        for T in MATURITIES:
            for m in MONEYNESS:
                K = TEST_F * m
                for is_call in (True, False):
                    px = black76_price(TEST_F, K, T, TEST_R, sigma, is_call)
                    floor = discounted_intrinsic(TEST_F, K, T, TEST_R, is_call)
                    iv = black76_implied_vol(px, TEST_F, K, T, TEST_R, is_call)
                    if px - floor <= INTRINSIC_TOL:
                        if iv is not None:
                            _fail(f"intrinsic-only price inverted to {iv}: "
                                  f"sigma={sigma} T={T:.4f} K/F={m} call={is_call}")
                        no_info.append(f"sigma={sigma} T={T:.3f} K/F={m} "
                                       f"call={is_call} time value={px - floor:.1e}")
                        continue
                    if iv is None:
                        _fail(f"round trip returned None: sigma={sigma} T={T:.4f} "
                              f"K/F={m} call={is_call} px={px:.8f}")
                    err = abs(iv - sigma)
                    if err > worst_sig:
                        worst_sig, worst_case = err, (sigma, T, m, is_call)
                    px2 = black76_price(TEST_F, K, T, TEST_R, iv, is_call)
                    err2 = abs(px2 - px)
                    if err2 > worst_px:
                        worst_px, worst_px_case = err2, (sigma, T, m, is_call)
                    n += 1
    if worst_sig >= 1e-6:
        _fail(f"max abs IV error {worst_sig:.3e} >= 1e-6 at {worst_case}")
    print(f"PASS  round trip {n} informative cases: max abs IV error "
          f"{worst_sig:.3e} (case sigma/T/K-over-F/call = {worst_case})")
    print(f"PASS  price round trip: max abs price error {worst_px:.3e} "
          f"(case {worst_px_case})")
    print(f"NOTE  {len(no_info)} grid case(s) priced at intrinsic to <{INTRINSIC_TOL} "
          f"USD (no vol information, correctly None):")
    for line in no_info:
        print(f"        {line}")

    # 2. Degenerate prices carry no vol information.
    T = 0.25
    cases = [
        ("zero price", 0.0, True),
        ("negative price", -0.001, True),
        ("price at intrinsic (call)", black76_price(TEST_F, 1.00, T, TEST_R, 1e-4, True), True),
        ("price at intrinsic (put)", black76_price(TEST_F, 1.20, T, TEST_R, 1e-4, False), False),
    ]
    for label, px, is_call in cases:
        iv = black76_implied_vol(px, TEST_F, 1.00 if is_call else 1.20, T, TEST_R, is_call)
        if iv is not None:
            _fail(f"{label}: expected None, got iv={iv}")
    print("PASS  zero/negative/intrinsic-only prices -> None (4 cases)")

    # 3. Bracket failure: a price beyond the IV_HIGH cap must be None, not a
    #    silently clamped 500 vol pts.
    K = 1.00
    px_big = black76_price(TEST_F, K, 2.0, TEST_R, IV_HIGH, True) * 1.5
    if black76_implied_vol(px_big, TEST_F, K, 2.0, TEST_R, True) is not None:
        _fail("price above the bracket should return None")
    print("PASS  price outside the IV bracket -> None")

    # 4. Exact-price parity: generated call/put from the same sigma have a zero
    #    gap in price AND in vol points. The intrinsic-only corners are checked
    #    for the price gap only (their IV is legitimately None).
    worst_g, worst_gv, n_par = 0.0, 0.0, 0
    for sigma in SIGMAS:
        for T in MATURITIES:
            for m in MONEYNESS:
                K = TEST_F * m
                c = black76_price(TEST_F, K, T, TEST_R, sigma, True)
                p = black76_price(TEST_F, K, T, TEST_R, sigma, False)
                g, gv = put_call_parity_gap(c, p, TEST_F, K, T, TEST_R)
                worst_g = max(worst_g, abs(g))
                if gv is not None:
                    worst_gv = max(worst_gv, abs(gv))
                ivp, ivc, gv2 = implied_from_both(c, p, TEST_F, K, T, TEST_R)
                if ivp is None or ivc is None:
                    continue        # no-information corner (see test 1)
                n_par += 1
                if abs(ivp - sigma) >= 1e-6 or abs(ivc - sigma) >= 1e-6:
                    _fail(f"implied_from_both IV wrong: sigma={sigma} T={T} m={m} "
                          f"put={ivp} call={ivc}")
    if worst_g >= 1e-6:
        _fail(f"parity gap {worst_g:.3e} >= 1e-6 on exact prices")
    print(f"PASS  exact-price parity gap on all {len(SIGMAS) * len(MATURITIES) * len(MONEYNESS)}"
          f" pairs: max |gap| = {worst_g:.3e} USD, max {worst_gv:.3e} vol pts")
    print(f"PASS  implied_from_both agrees with sigma on {n_par} informative pairs")

    # 5. Monotonicity in sigma and T (the property bisection relies on).
    prev = -1.0
    for sigma in (0.01, 0.02, 0.05, 0.10, 0.20, 0.50):
        px = black76_price(TEST_F, TEST_F, 0.5, TEST_R, sigma, True)
        if px <= prev:
            _fail(f"price not increasing in sigma at sigma={sigma}")
        prev = px
    print("PASS  price monotone in sigma (bisection precondition)")

    # 6. SOFR wiring + the r vs r=0 sensitivity check (code path only).
    rows = load_sofr()
    if rows:
        print(f"PASS  SOFR loaded: {len(rows)} values, "
              f"{rows[0][0]} .. {rows[-1][0]}, latest {rows[-1][1] * 100:.3f}%")
        sample_t = date(2026, 8, 17)
        r = sofr_rate(sample_t)
        if r is None:
            _fail("sofr_rate returned None for a date inside SOFR coverage")
        print(f"      sofr_rate({sample_t}) = {r * 100:.4f}% (last value dated < {sample_t})")
        for tenor_days in (30, 91):
            T = tenor_days / DAYS_PER_YEAR
            diff, r_used, iv_r, iv_0, exp_pt, status = check_rate_sensitivity(
                TEST_F, TEST_F, T, t=sample_t, sigma=0.065)
            if status == "FAIL":
                _fail(f"rate sensitivity at {tenor_days}d: diff {diff:.4f} vol pts "
                      f"is not explained by the discount factor (expected "
                      f"{exp_pt:.4f}) - check discounting / the T convention")
            print(f"PASS  rate sensitivity at {tenor_days}d: {status} "
                  f"(diff {diff:.5f} vs brief tol 0.05 vol pts, "
                  f"DF effect {exp_pt:.5f})")
    else:
        print("WARN  no data/SOFR_full_*.csv found - SOFR wiring not exercised")

    # 7. T convention.
    if abs(year_fraction(date(2024, 9, 6), date(2024, 10, 11)) - 35.0 / 365.0) > 1e-15:
        _fail("year_fraction ACT/365F mismatch")
    print("PASS  year_fraction ACT/365F (2024-09-06 -> 2024-10-11 = 35/365)")

    print("ALL black76 SELF-TESTS PASSED")


def main():
    run_self_tests()
    if len(sys.argv) > 1 and sys.argv[1] not in ("-h", "--help", "test"):
        sys.exit("error: black76.py takes no arguments beyond 'test' "
                 "(try: python scripts/black76.py)")


if __name__ == "__main__":
    main()