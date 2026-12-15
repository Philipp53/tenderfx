"""run_case.py - single entry point for the tenderfx-hedge skill.

Runs the Monte Carlo machinery (scripts/montecarlo.py) for one company's tender
book over N simulated EUR/USD paths and compares the core hedging policies:
no_hedge, forward_expected, rule_50 and optimiser, plus one parametric-rule
demo policy param_a0.5_b0 (a in {0, .25, .5, .75, 1.0, 1.25}, b in
{0, .25, .5, .75, 1.0}; engine wired in scripts/backtest.py parse_param_policy).
param_a0.5_b0 is the frozen whole-window tuned rule from the repo policy search
((a*, b*) = (0.5, 0)).

Writes results.md into the --out folder with, per policy:
  * CVaR95 of the FX effect on PnL with a bootstrap 95% confidence interval
  * mean trading cost and mean number of trade days
  * every run input labelled real or synthetic (see Inputs table below).

Usage (from anywhere; paths are resolved against the skill root unless absolute):
  python scripts/run_case.py --company "MARTIN MARIETTA MATERIALS, INC." \
      --start 2024-09-06 --end 2026-09-30 --outcomes simulated \
      --paths 200 --seed 20261116 --out output/case1
  (--company also accepts --vendor as an alias; --winprob defaults to
  data/winprob_model.json, the frozen logistic model, and --winprob none
  selects the walk-forward shrinkage fallback)
"""

import argparse
import csv
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import backtest as bt          # noqa: E402
import company_data as cd      # noqa: E402
import montecarlo as mc        # noqa: E402
import optimizer as o          # noqa: E402

# Core policies always compared, plus one parametric-rule demo.
# TODO(G3): the parametric policy *search* driver (scripts/policy_search.py in
# the upstream repo) is not shipped with this skill package; only the single
# demo name below is wired here. The parametric engine itself lives in
# backtest.parse_param_policy / baseline_trades, so param_a0.5_b0 runs
# exactly like the other baselines. Ship policy_search.py alongside if the
# full grid search should be exposed through the skill.
CORE_POLICIES = ("no_hedge", "forward_expected", "rule_50", "optimiser")
PARAM_DEMO = "param_a0.5_b0"  # frozen whole-window tuned rule (a*, b*) = (0.5, 0)


def _resolve(path):
    """Resolve a user-supplied path against the skill root when relative."""
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def _label(value, kind):
    """(value, kind) -> markdown cell with a real/synthetic label."""
    return f"{value} ({kind})"


def _load_model_path(arg):
    """Return (path, label): win-probability model JSON path or None."""
    if not arg or str(arg).strip().lower() == "none":
        return None, "none"
    p = _resolve(arg)
    if not p.exists():
        raise SystemExit(f"error: winprob model file not found: {p}")
    return p, "real (frozen model JSON)"


def main():
    ap = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0].replace("\n", " "),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    ap.add_argument("--company", "--vendor", required=True,
                    help="exact vendor/company name from data/tender_timeline.csv "
                         "(--vendor is an accepted alias of --company)")
    ap.add_argument("--start", default="2024-09-06",
                    help="window start (YYYY-MM-DD)")
    ap.add_argument("--end", default="2026-09-30",
                    help="window end (YYYY-MM-DD)")
    ap.add_argument("--outcomes", default="simulated", choices=["real", "simulated"],
                    help="simulated = wins drawn from model p per path "
                         "(proof of concept); real = actual award outcomes "
                         "(stress test)")
    ap.add_argument("--paths", type=int, default=200,
                    help="number of simulated FX paths")
    ap.add_argument("--seed", type=int, default=20261116,
                    help="RNG seed (paths and bootstrap CI)")
    ap.add_argument("--out", required=True,
                    help="results folder to create; results.md is written here "
                         "(relative paths resolve against the skill root)")
    ap.add_argument("--winprob", default="data/winprob_model.json",
                    help="path to a frozen win-probability model JSON "
                         "(default: data/winprob_model.json, the frozen "
                         "logistic model); 'none' selects the walk-forward "
                         "shrinkage fallback")
    a = ap.parse_args()

    start = date.fromisoformat(a.start)
    end = date.fromisoformat(a.end)
    if end < start:
        raise SystemExit(f"error: end {end} is before start {start}")

    wp_path, wp_label = _load_model_path(a.winprob)
    if wp_path is not None:
        os.environ["TENDERFX_WINPROB"] = str(wp_path)

    cfg = o.Config(trade_mode="event_trigger")
    policies = CORE_POLICIES + (PARAM_DEMO,)
    t0 = time.time()

    def cb(done, total):
        if done == total or done % max(1, total // 20) == 0:
            el = time.time() - t0
            print(f"  {done}/{total} paths  {el:.0f}s elapsed", flush=True)

    print(f"Running {a.paths} FX paths for '{a.company}' "
          f"{start}..{end} (outcomes={a.outcomes})...")
    rows = mc.run_mc("real", a.company, start, end, cfg, a.paths,
                     policies=policies, outcomes=a.outcomes, seed=a.seed,
                     progress_cb=cb)
    summ = mc.summarize(rows, list(policies))

    # Bootstrap 95% CI of CVaR95 (FX effect on PnL) per policy.
    cvar_ci = {}
    for p in policies:
        fx = [r["fx_effect"] for r in rows if r["policy"] == p]
        lo, hi = mc.bootstrap_ci(fx, lambda x: mc._cvar_low(x), n_boot=1000,
                                 alpha=0.05, seed=a.seed)
        cvar_ci[p] = (lo, hi)

    outdir = _resolve(a.out)
    outdir.mkdir(parents=True, exist_ok=True)

    # Machine-readable artifacts (same schema as scripts/montecarlo.py).
    mc.write_outputs(rows, summ, outdir,
                     title=f"{a.company}: FX effect on PnL, {a.paths} paths")

    # ------------------------------------------------------------------ #
    # results.md
    # ------------------------------------------------------------------ #
    fx_bounds = o.fx_data_bounds(o.Market())
    lines = []
    w = lines.append
    w(f"# TenderFX hedge analysis: {a.company}")
    w("")
    w(f"Generated {datetime.now():%Y-%m-%d %H:%M} | seed {a.seed} | "
      f"{a.paths} Monte Carlo FX paths")
    w("")
    w("## Inputs (all real or synthetic as labelled)")
    w("")
    w("| input | value | type |")
    w("|---|---|---|")
    w(f"| company | {a.company} | real (data/tender_timeline.csv) |")
    w(f"| window | {start} .. {end} | real (user-specified; FX data covers "
      f"{fx_bounds[0]} .. {fx_bounds[1]}) |")
    w(f"| FX paths | gbm, calibrated on real EUR/USD history up to {start} "
      f"({a.paths} paths) | synthetic (Monte Carlo) |")
    w(f"| interest rates | ESTR / SOFR from shipped data | real (historical) |")
    w(f"| bid outcomes | {a.outcomes} "
      f"({'actual award outcomes' if a.outcomes == 'real' else 'drawn from model p per path'}) | "
      f"{'real' if a.outcomes == 'real' else 'synthetic'} |")
    w(f"| win-probability model | {wp_label if wp_path is None else wp_path.name} | "
      f"{'real (frozen JSON)' if wp_path is not None else 'real (walk-forward shrinkage on company history)'} |")
    w(f"| option pricing vol | realised vol + {cfg.vol_premium:g} vol-pt premium "
      f"(proxy, iv_source={cfg.iv_source}) | real historical + fixed add-on |")
    w(f"| policies | {', '.join(policies)} | n/a |")
    w("")
    w("## Results (FX effect on PnL, EUR, per policy across paths)")
    w("")
    w("CVaR95 = mean of the worst 5% of per-path FX effects; CI = percentile "
      "bootstrap 95% interval (1000 resamples).")
    w("")
    w("| policy | CVaR95 [95% CI] | mean cost | mean trade days | mean FX effect |")
    w("|---|---|---|---|---|")
    for s in summ:
        p = s["policy"]
        lo, hi = cvar_ci[p]
        w(f"| {p} | {s['fx_cvar95']:,.0f} [{lo:,.0f}, {hi:,.0f}] "
          f"| {s['cost_mean']:,.0f} | {s['trade_days_mean']:.1f} "
          f"| {s['fx_mean']:,.0f} |")
    w("")
    w("## Notes")
    w("")
    w("- FX effect = final PnL minus planned margin (margin booked at bid-date "
      "FX rates on won contracts); the hedge effect is FX effect(policy) minus "
      "FX effect(no_hedge) on the same paths.")
    w("- costs are hedge trading costs (forward + option premiums paid), "
      "averaged across paths.")
    w(f"- {mc.LAST_ERRORS[0][1] if mc.LAST_ERRORS else 'no paths were skipped.'}")
    w("")
    result_path = outdir / "results.md"
    result_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"\n{'policy':17s} {'CVaR95 [95% CI]':>24s} {'cost':>10s} {'trade days':>11s}")
    for s in summ:
        p = s["policy"]
        lo, hi = cvar_ci[p]
        print(f"{p:17s} {s['fx_cvar95']:>9,.0f} [{lo:>7,.0f}, {hi:>7,.0f}] "
              f"{s['cost_mean']:>10,.0f} {s['trade_days_mean']:>11.1f}")
    if mc.LAST_ERRORS:
        print(f"\n{len(mc.LAST_ERRORS)} path(s) failed and were skipped, e.g. "
              f"path {mc.LAST_ERRORS[0][0]}: {mc.LAST_ERRORS[0][1]}")
    print(f"\nWritten to {outdir}: results.md, summary.csv, paths.csv"
          + (" , pnl_hist.png" if (outdir / "pnl_hist.png").exists() else ""))


if __name__ == "__main__":
    main()
