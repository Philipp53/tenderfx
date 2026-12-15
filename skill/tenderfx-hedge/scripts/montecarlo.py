"""montecarlo.py - run one company's tender book over N simulated EUR/USD paths.

Why: a single historical backtest is one draw of the FX path, so it cannot
say whether a hedging policy is good or just lucky. Here the company's real
bid stream (amounts, letting dates, award outcomes and dates) is kept fixed
and only the FX path is simulated, N times. Every policy runs on the same
paths, so the per-path difference "policy - no_hedge" isolates the hedge
effect.

Bid outcomes (--outcomes):
  simulated : each path draws won/lost per bid from the model's p_base
              (calibrated by construction -> proof of concept, default)
  real      : the actual award outcomes (stress test: shows the cost of a
              mis-calibrated win probability)

FX path model (simple, documented for the presentation):
  * history up to the window start is the real ECB series (so the first
    60-day vol estimates are real);
  * from the window start on, daily log returns of USD-per-EUR are drawn
      gbm       : N(-s^2/2, s^2) per day, s = realised vol of the
                  calibration window / sqrt(252)  (zero drift, no view)
      bootstrap : resampled (demeaned) real daily returns from the
                  calibration window (keeps fat tails, no vol clustering);
  * interest rates (ESTR / SOFR) stay the real historical ones, so forwards
    use real carry; option prices use realised vol + cfg.vol_premium.

Outputs (per run folder under output/montecarlo/):
  paths.csv    one row per (path, policy)
  summary.csv  per-policy statistics (see summarize())
  pnl_hist.png histogram of the FX effect per policy (if matplotlib exists)

CLI examples (from the project root):
  python scripts/montecarlo.py --vendor "AUSTIN BRIDGE & ROAD SERVICES, LP" --paths 1000
  python scripts/montecarlo.py --random --min-bids 20 --paths 200 --workers 8
  python scripts/montecarlo.py --demo --paths 500
"""

import argparse
import bisect
import csv
import math
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import backtest as bt          # noqa: E402
import company_data as cd      # noqa: E402
import optimizer as o          # noqa: E402

POLICIES = bt.POLICIES
TRADING_DAYS = o.TRADING_DAYS_PER_YEAR


# ---------------------------------------------------------------------------
# Simulated market
# ---------------------------------------------------------------------------

class PathMarket(o.Market):
    """Market whose FX series is real history up to `start`, simulated after.

    Inherits forward / rate / put pricing from Market; overrides spot and
    vol_ann (O(1) rolling vol via prefix sums). Rates reuse the base market's
    snapshot cache (only ESTR/SOFR are read from it)."""

    def __init__(self, base, start, rng, model="gbm", calib_days=504, drift="zero"):
        self.root = base.root
        self.fx_path = base.fx_path
        self.vol_window_days = base.vol_window_days
        self.vol_min_returns = base.vol_min_returns
        self._snap_cache = base._snap_cache
        self._vol_cache = {}
        self.vol_premium = 0.0
        hist = [(d, s) for d, s in base._fx if d < start]
        if len(hist) < calib_days + 1:
            calib_days = len(hist) - 1
        sim_dates = [d for d in base.fx_dates if d >= start]
        h_fx = np.array([s for _, s in hist])
        h_ret = np.diff(np.log(h_fx))[-calib_days:]
        self.calib_vol = float(h_ret.std(ddof=1) * math.sqrt(TRADING_DAYS))
        n = len(sim_dates)
        if model == "gbm":
            sd = self.calib_vol / math.sqrt(TRADING_DAYS)
            r = rng.normal(-0.5 * sd * sd, sd, size=n)
        elif model == "bootstrap":
            r = rng.choice(h_ret - h_ret.mean(), size=n, replace=True)
        else:
            raise ValueError(f"unknown path model {model}")
        if drift == "carry":
            r = r + _carry(base, tuple(sim_dates))
        elif drift != "zero":
            raise ValueError(f"unknown drift {drift}")
        sim_fx = h_fx[-1] * np.exp(np.cumsum(r))
        self.dates = [d for d, _ in hist] + sim_dates
        self.fx_dates = self.dates
        fx = np.r_[h_fx, sim_fx]
        self._fx = list(zip(self.dates, fx.tolist()))
        self._spot_eur = (1.0 / fx).tolist()           # EUR per USD
        lr = np.r_[0.0, np.diff(np.log(fx))]            # lr[i]: return into day i
        self._c1 = np.cumsum(lr)
        self._c2 = np.cumsum(lr * lr)
        self.start = start

    def _idx(self, t):
        i = bisect.bisect_right(self.dates, t) - 1
        if i < 0:
            raise ValueError(f"no FX data on or before {t}")
        return i

    def spot(self, t):
        return self._spot_eur[self._idx(t)]

    def vol_ann(self, t):
        i = self._idx(t)
        n = min(self.vol_window_days, i)          # returns available: 1..i
        if n < self.vol_min_returns:
            raise ValueError(f"only {n} returns available as of {t}")
        s1 = self._c1[i] - self._c1[i - n]
        s2 = self._c2[i] - self._c2[i - n]
        var = (s2 - s1 * s1 / n) / (n - 1)
        return math.sqrt(max(var, 0.0) * TRADING_DAYS)

    def path_stats(self, end):
        i0, i1 = self._idx(self.start), self._idx(end)
        return {"spot_start": self._spot_eur[i0], "spot_end": self._spot_eur[i1],
                "spot_min": min(self._spot_eur[i0:i1 + 1]),
                "spot_max": max(self._spot_eur[i0:i1 + 1])}


_CARRY = {}


def _carry(base, sim_dates):
    """Daily log drift of USD-per-EUR under covered interest parity:
    (r_USD - r_EUR) / 252 with the real overnight rates of each day, so the
    simulated spot drifts like the forward (hedges then have ~zero expected
    payoff apart from costs). Cached per date list."""
    key = (sim_dates[0], sim_dates[-1], len(sim_dates))
    if key not in _CARRY:
        out, last = [], 0.0
        for d in sim_dates:
            try:
                last = (base.rate(d, "USD", 0.0) - base.rate(d, "EUR", 0.0)) / TRADING_DAYS
            except Exception:
                pass                                   # keep previous day's carry
            out.append(last)
        _CARRY[key] = np.array(out)
    return _CARRY[key]


# ---------------------------------------------------------------------------
# Worker (one path, all policies) - module level so Windows 'spawn' can pickle
# ---------------------------------------------------------------------------

_W = {}
LAST_ERRORS = []     # (path, message) of paths skipped in the last run_mc call


def _init_worker():
    _W["mkt"] = o.Market()
    _W["z"] = {}
    _W["u"] = {}


def _demo_events(cfg, mkt):
    """Demo bid stream (backtest.demo_setup) priced on the path market."""
    _, _, events, _, start, end = bt.demo_setup(cfg=cfg, market=mkt)
    return events, start, end


def simulate_outcomes(events, rng):
    """Replace the real award events by outcomes drawn from the model's own
    win probabilities: each bid is won with probability p_base, announced at
    its expected award date (snapped to a business day; bids whose award date
    falls after the window stay open, as with real data). With outcomes
    drawn this way p is calibrated by construction, so the run tests the
    optimiser on its own assumptions. Same draw for every policy on a path."""
    out = {}
    subs = []
    for d, evs in events.items():
        for e in evs:
            if e["type"] == "award_announced":
                continue
            out.setdefault(d, []).append(e)
            if e["type"] == "bid_submitted":
                subs.append((d, e["bid"]))
    subs.sort(key=lambda x: (x[0], x[1].bid_id))
    for d, b in subs:
        won = bool(rng.random() < b.p_base)
        ad = cd._snap_bday(b.expected_award_date or d)
        if ad <= d:                      # award must follow submission
            ad = d
        out.setdefault(ad, []).append(
            {"type": "award_announced", "bid_id": b.bid_id, "won": won})
    return out


def run_path(job):
    """Simulate one FX path and run every requested policy on it.
    Returns (rows, error): a failing path is reported, not fatal."""
    try:
        return _run_path(job), None
    except Exception as e:                       # noqa: BLE001
        return [], (job[0] + 1, f"{type(e).__name__}: {e}")


def _run_path(job):
    if "mkt" not in _W:
        _init_worker()
    i, source, vendor, start, end, cfg, policies, model, drift, outcomes, seed, solver = job
    rng = np.random.default_rng([seed, i])
    pm = PathMarket(_W["mkt"], start, rng, model=model, drift=drift)
    if source == "demo":
        events, start, end = _demo_events(cfg, pm)
    else:
        events, _ = cd.build_events(vendor, pm, start, end, cfg)
    if outcomes == "simulated":
        events = simulate_outcomes(events, np.random.default_rng([seed, i, 1]))
    elif outcomes != "real":
        raise ValueError(f"unknown outcomes {outcomes}")
    ps = pm.path_stats(end)
    out = []
    for p in policies:
        _, _, s = bt.run_simulation(p, o.Book(), pm, cfg, events, start, end,
                                    solver=solver, z_cache=_W["z"], u_cache=_W["u"])
        out.append({"path": i + 1, "policy": p, "pnl": s["pnl_total"],
                    "planned": s["pnl_planned"], "fx_effect": s["pnl_fx_effect"],
                    "premium": s["premium_paid"], "trading_cost": s["trading_cost"],
                    "trade_days": s["trade_days"], "bids_won": s["bids_won"],
                    "fx_move_pct": (ps["spot_end"] / ps["spot_start"] - 1) * 100,
                    "calib_vol": pm.calib_vol})
    return out


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def run_mc(source, vendor, start, end, cfg, n_paths, policies=POLICIES,
           model="gbm", drift="zero", outcomes="simulated", seed=20261116,
           workers=None, solver="cuts",
           progress_cb=None):
    """Run n_paths paths; returns a flat list of row dicts (path x policy).

    progress_cb(done, total) is called in the calling process. workers=1
    runs in-process (no multiprocessing), handy for debugging."""
    cfg = o.Config(**{**cfg.__dict__, "stress_recompute": False})
    if source == "demo":
        start, end = bt.demo_setup(cfg=cfg)[4:6]     # demo window
    else:
        start, end = o.normalize_window(start, end, o.Market())
    jobs = [(i, source, vendor, start, end, cfg, tuple(policies), model, drift,
             outcomes, seed, solver)
            for i in range(n_paths)]
    rows, done = [], 0
    LAST_ERRORS.clear()
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    if workers == 1:
        for j in jobs:
            r, err = run_path(j)
            rows.extend(r)
            if err:
                LAST_ERRORS.append(err)
            done += 1
            if progress_cb:
                progress_cb(done, n_paths)
    else:
        with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker) as ex:
            futs = [ex.submit(run_path, j) for j in jobs]
            for f in as_completed(futs):
                r, err = f.result()
                rows.extend(r)
                if err:
                    LAST_ERRORS.append(err)
                done += 1
                if progress_cb:
                    progress_cb(done, n_paths)
    rows.sort(key=lambda r: (r["path"], list(policies).index(r["policy"])))
    if not rows:
        raise RuntimeError("all paths failed; first error: "
                           + (LAST_ERRORS[0][1] if LAST_ERRORS else "unknown"))
    return rows


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def _cvar_low(a, alpha=0.95):
    """Mean of the worst (1-alpha) share of outcomes (lower tail)."""
    k = max(1, int(math.ceil((1 - alpha) * len(a))))
    return float(np.sort(a)[:k].mean())


def summarize(rows, policies=None, ref="no_hedge"):
    """Per-policy statistics of the FX effect on PnL across paths.

    fx_effect = final PnL - planned margin (margin at bid-date rates). The
    hedge effect is fx_effect(policy) - fx_effect(ref) on the SAME path."""
    policies = policies or list(dict.fromkeys(r["policy"] for r in rows))
    by = {p: {} for p in policies}
    for r in rows:
        if r["policy"] in by:
            by[r["policy"]][r["path"]] = r
    paths = sorted(set.intersection(*(set(v) for v in by.values())))
    have_ref = ref in by
    refx = np.array([by[ref][k]["fx_effect"] for k in paths]) if have_ref else None
    out = []
    for p in policies:
        fx = np.array([by[p][k]["fx_effect"] for k in paths])
        pnl = np.array([by[p][k]["pnl"] for k in paths])
        n = len(fx)
        row = {"policy": p, "paths": n,
               "pnl_mean": float(pnl.mean()),
               "fx_mean": float(fx.mean()),
               "fx_se": float(fx.std(ddof=1) / math.sqrt(n)) if n > 1 else 0.0,
               "fx_std": float(fx.std(ddof=1)) if n > 1 else 0.0,
               "fx_p5": float(np.percentile(fx, 5)),
               "fx_p50": float(np.percentile(fx, 50)),
               "fx_p95": float(np.percentile(fx, 95)),
               "fx_cvar95": _cvar_low(fx),
               "fx_worst": float(fx.min()),
               "premium_mean": float(np.mean([by[p][k]["premium"] for k in paths])),
               "cost_mean": float(np.mean([by[p][k]["trading_cost"] for k in paths])),
               "trade_days_mean": float(np.mean([by[p][k]["trade_days"] for k in paths]))}
        if have_ref:
            d = fx - refx
            sd_ref = refx.std(ddof=1) if n > 1 else 0.0
            row.update({
                "hedge_effect_mean": float(d.mean()),
                "hedge_effect_se": float(d.std(ddof=1) / math.sqrt(n)) if n > 1 else 0.0,
                "std_reduction_pct": float((1 - row["fx_std"] / sd_ref) * 100) if sd_ref > 0 else 0.0,
                "cvar_gain": row["fx_cvar95"] - _cvar_low(refx),
                "share_beats_ref": float((d > 0).mean())})
        out.append(row)
    return out


def verdict(summary, policy="optimiser", ref="no_hedge"):
    """One plain-language sentence for the presentation."""
    s = {r["policy"]: r for r in summary}
    if policy not in s or ref not in s:
        return ""
    p, r = s[policy], s[ref]
    return (f"Over {p['paths']} FX paths the {policy} cuts the worst-5% FX loss "
            f"(CVaR95) from {r['fx_cvar95']:,.0f} to {p['fx_cvar95']:,.0f} EUR "
            f"and the PnL standard deviation by {p['std_reduction_pct']:.0f}%, "
            f"at an average cost of {-p['hedge_effect_mean']:,.0f} EUR per run "
            f"(+- {1.96 * p['hedge_effect_se']:,.0f}, 95% CI); it beats no "
            f"hedge on {p['share_beats_ref'] * 100:.0f}% of paths.")


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def write_outputs(rows, summary, outdir, title=""):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    for name, data in (("paths.csv", rows), ("summary.csv", summary)):
        with open(outdir / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0].keys()))
            w.writeheader()
            w.writerows(data)
    png = None
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        pols = [s["policy"] for s in summary]
        fig, ax = plt.subplots(figsize=(9, 5))
        allfx = np.array([r["fx_effect"] for r in rows])
        bins = np.linspace(np.percentile(allfx, 0.5), np.percentile(allfx, 99.5), 50)
        for p in pols:
            fx = [r["fx_effect"] for r in rows if r["policy"] == p]
            ax.hist(fx, bins=bins, histtype="step", linewidth=1.6, label=p)
        ax.axvline(0, color="#888", linewidth=0.8)
        ax.set_xlabel("FX effect on PnL (EUR) = final PnL - planned margin")
        ax.set_ylabel("paths")
        ax.set_title(title or "FX effect on PnL across simulated paths")
        ax.legend()
        fig.tight_layout()
        png = outdir / "pnl_hist.png"
        fig.savefig(png, dpi=130)
        plt.close(fig)
    except Exception:
        png = None
    return outdir, png


def slug(text):
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:40] or "run"


# ---------------------------------------------------------------------------
# Bootstrap confidence interval (diagnostics / brief E)
# ---------------------------------------------------------------------------

def bootstrap_ci(a, stat, n_boot=1000, alpha=0.05, seed=None):
    """Percentile bootstrap CI for a statistic of a 1-D array.

    Args:
        a: 1-D float array of per-path values (e.g. fx_effect).
        stat: callable mapping a 1-D array to a scalar (e.g. numpy.std,
              or a CVaR helper).
        n_boot: number of resamples.
        alpha: two-sided tail mass; returns the (alpha/2, 1-alpha/2)
               percentiles of the bootstrap distribution.
        seed: RNG seed; when given, the interval is reproducible.
    Returns:
        (lo, hi) tuple of float bounds.
    """
    a = np.asarray(a, float)
    if a.size == 0:
        raise ValueError("bootstrap_ci: empty array")
    rng = np.random.default_rng(seed)
    boot = np.empty(n_boot)
    for i in range(n_boot):
        s = rng.choice(a, size=a.size, replace=True)
        boot[i] = stat(s)
    q_lo = 100.0 * alpha / 2.0
    q_hi = 100.0 * (1.0 - alpha / 2.0)
    return float(np.percentile(boot, q_lo)), float(np.percentile(boot, q_hi))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--vendor", help="exact vendor name from tender_timeline.csv")
    g.add_argument("--random", action="store_true", help="pick a random qualifying company")
    g.add_argument("--demo", action="store_true", help="synthetic 3-bid demo book")
    ap.add_argument("--min-bids", type=int, default=20)
    ap.add_argument("--start", default="2024-09-06")
    ap.add_argument("--end", default="2026-09-30")
    ap.add_argument("--paths", type=int, default=1000)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--n-fx", type=int, default=50, help="optimiser scenarios per bucket")
    ap.add_argument("--mode", default="event_trigger",
                    choices=["event_only", "event_trigger", "daily"])
    ap.add_argument("--model", default="gbm", choices=["gbm", "bootstrap"])
    ap.add_argument("--outcomes", default="simulated", choices=["simulated", "real"],
                    help="simulated = wins drawn from model p per path (proof of "
                         "concept); real = actual award outcomes (stress test)")
    ap.add_argument("--drift", default="zero", choices=["zero", "carry"],
                    help="zero = random walk; carry = spot drifts like the forward")
    ap.add_argument("--policies", default=",".join(POLICIES),
                    help="comma-separated policy list (default: POLICIES); "
                         "accepts the parametric hedge names param_a{a}_b{b} "
                         "e.g. param_a0.75_b0.25 (a in {0, .25, .5, .75, 1.0, "
                         "1.25}, b in {0, .25, .5, .75, 1.0}) in addition to "
                         "the built-in baselines")
    ap.add_argument("--seed", type=int, default=20261116)
    a = ap.parse_args()

    start, end = date.fromisoformat(a.start), date.fromisoformat(a.end)
    source, vendor = ("demo", "demo") if a.demo else ("real", a.vendor)
    if a.random:
        vendor, n = cd.pick_random_company(a.min_bids, start, end)
        print(f"Picked {vendor} ({n} bids in window)")
    cfg = o.Config(trade_mode=a.mode, n_fx=a.n_fx)
    pols = [p.strip() for p in a.policies.split(",") if p.strip()]
    t0 = time.time()

    def cb(done, total):
        if done == total or done % max(1, total // 20) == 0:
            el = time.time() - t0
            print(f"  {done}/{total} paths  {el:.0f}s elapsed, "
                  f"~{el / done * (total - done):.0f}s left", flush=True)

    rows = run_mc(source, vendor, start, end, cfg, a.paths, policies=pols,
                  model=a.model, drift=a.drift, outcomes=a.outcomes, seed=a.seed,
                  workers=a.workers,
                  progress_cb=cb)
    summ = summarize(rows, pols)
    outdir = ROOT / "output" / "montecarlo" / (
        f"{slug(vendor)}_{a.outcomes}_{datetime.now():%Y%m%d_%H%M%S}")
    outdir, png = write_outputs(rows, summ, outdir,
                                title=f"{vendor}: FX effect on PnL, {a.paths} paths")
    print(f"\n{'policy':17s} {'mean FX eff':>12s} {'std':>10s} {'CVaR95':>11s} "
          f"{'hedge eff':>10s} {'std red.':>8s} {'beats NH':>8s}")
    for s in summ:
        print(f"{s['policy']:17s} {s['fx_mean']:>12,.0f} {s['fx_std']:>10,.0f} "
              f"{s['fx_cvar95']:>11,.0f} {s.get('hedge_effect_mean', 0):>10,.0f} "
              f"{s.get('std_reduction_pct', 0):>7.0f}% "
              f"{s.get('share_beats_ref', 0) * 100:>7.0f}%")
    print("\n" + verdict(summ))
    if LAST_ERRORS:
        print(f"\n{len(LAST_ERRORS)} path(s) failed and were skipped, e.g. "
              f"path {LAST_ERRORS[0][0]}: {LAST_ERRORS[0][1]}")
    print(f"\nWritten to {outdir}" + (f" (histogram {png.name})" if png else ""))


if __name__ == "__main__":
    main()
