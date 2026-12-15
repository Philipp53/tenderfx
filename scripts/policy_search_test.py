"""policy_search_test.py - G3 test analysis (protocol section 9).

Reads the frozen-policy T3 test runs under output/policy_search/test/<company>/
(paths.csv), reusing the CVaR and paired-bootstrap code from deploy_analysis.py
(2000 resamples, seed 20261214). Writes results.md, results_summary.csv and
cost_vs_cvar.png under output/policy_search/test/.

Per company: fx_mean, fx_std, CVaR95 [95% CI], gross cost (trading_cost,
which ALREADY includes put premium - never added again), premium, trade days,
and paired CVaR95 differences param(a*,b*) minus forward_expected and
param(a*,b*) minus optimiser with 95% CIs.

Cost-allowance caveat: the training cost cap (1% of probability-weighted bid
volume per year) is NOT the optimiser's budget; the optimiser may spend 1% of
the volume open at the time per rolling 365 days and the book turns over
~8-10x a year, so its allowance is roughly 0.1% of annual bid volume (~8-10x
tighter than the 1% cap). Each policy's gross cost and premium are reported
as a share of (a) probability-weighted bid volume (PWV) per year and
(b) the optimiser's actual rolling budget; we state whether param(a*,b*)
fits inside that budget.
"""
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import company_data as cd                                   # noqa: E402
import market_calendar as mc                                # noqa: E402
import optimizer as o                                       # noqa: E402
from policy_search import _resolve_vendor, VENDOR_NAMES     # noqa: E402

TEST = ROOT / "output" / "policy_search" / "test"
FROZEN_WINPROB = ROOT / "output" / "thirds" / "winprob_model.json"
WINDOW = ("2026-03-04", "2026-09-30")                       # T3 (protocol sec 9)
YEARS = 210.0 / 365.0                                       # T3 window length in years
PARAM = "param_a0.5_b0"                                     # frozen (a*, b*) = (0.5, 0)
POLICIES = ["no_hedge", "forward_expected", "optimiser", PARAM]
NB, SEED = 2000, 20261214
OPT_BUDGET_SHARE = 0.001   # optimiser's rolling budget ~= 0.1% of annual bid volume


def cvar(a, alpha=0.95):
    a = np.sort(np.asarray(a))
    k = max(1, int(np.ceil((1 - alpha) * len(a))))
    return a[:k].mean()


def boot(fn, *arrs):
    rng = np.random.default_rng(SEED)
    n = len(arrs[0])
    out = np.empty(NB)
    for i in range(NB):
        idx = rng.integers(0, n, n)
        out[i] = fn(*[a[idx] for a in arrs])
    return np.percentile(out, [2.5, 97.5])


def pwv_volumes(vendor):
    """(V_c, PWV_c) over the T3 window, real market data (deterministic),
    identical formula to policy_search._company_volumes but for T3.
    V_c   = sum_b amount_fc(b) * F_b
    PWV_c = sum_b p_base(b) * amount_fc(b) * F_b
    p_base comes from the frozen winprob model (TENDERFX_WINPROB set below),
    matching the p_base the test runs used."""
    mkt = o.Market()
    cfg = o.Config(trade_mode="event_trigger", n_fx=50)
    _, bids = cd.build_events(vendor, mkt,
                              date.fromisoformat(WINDOW[0]),
                              date.fromisoformat(WINDOW[1]), cfg)
    V = 0.0
    PWV = 0.0
    for b in bids:
        letting = b.submit_date
        bucket = b.bucket_date
        sd = mc.TARGET.prev(letting) or letting
        tau = (bucket - letting).days / 365.0
        if tau <= 0:
            F = mkt.spot(sd)
        else:
            rh = mkt.rate(sd, "EUR", tau)
            rf = mkt.rate(sd, "USD", tau)
            F = mkt.spot(sd) * (1.0 + rh * tau) / (1.0 + rf * tau)
        V += b.amount_fc * F
        PWV += b.p_base * b.amount_fc * F
    return V, PWV


def find_companies():
    """Company folders under output/policy_search/test/ that hold runs.

    Layout (as produced by g3-runs): test/<company>/<run_folder>/paths.csv,
    one run folder per policy (each paths.csv holds 300 paths of one policy),
    or a flat test/<company>/paths.csv holding all policies.  Both are handled:
    a company is any directory under TEST that contains at least one paths.csv
    somewhere below it (rglob)."""
    found = []
    if not TEST.is_dir():
        raise SystemExit(f"test dir not found: {TEST} (is g3-runs complete?)")
    for p in sorted(TEST.iterdir()):
        if p.is_dir() and list(p.rglob("paths.csv")):
            found.append(p)
    if not found:
        raise SystemExit(f"no company folders with paths.csv under {TEST}")
    return found


def load_paths(company_dir):
    """Read every paths.csv under the company dir and pivot to per-policy
    columns. Run folders each carry one policy; concatenate and pivot by
    path (paths are the same 300 simulated FX paths across runs)."""
    frames = [pd.read_csv(pc) for pc in sorted(company_dir.rglob("paths.csv"))]
    df = pd.concat(frames, ignore_index=True)
    piv = df.pivot(index="path", columns="policy", values="fx_effect")
    cost = df.pivot(index="path", columns="policy", values="trading_cost")
    prem = df.pivot(index="path", columns="policy", values="premium")
    td = df.pivot(index="path", columns="policy", values="trade_days")
    return piv, cost, prem, td


def _vendor_from_dir(dir_name):
    """Map a company folder name to the exact timeline vendor name.

    g3-runs company folders keep the protocol display name (e.g.
    'MARTIN MARIETTA MATERIALS, INC' without the trailing period), while the
    timeline vendor is 'MARTIN MARIETTA MATERIALS, INC.'.  Try policy_search's
    exact/slug resolution first, then a punctuation- and case-insensitive
    normalised match (commas, periods, spacing removed)."""
    try:
        return _resolve_vendor(dir_name)
    except ValueError:
        pass

    def _norm(s):
        return "".join(ch for ch in s.upper() if ch.isalnum())

    target = _norm(dir_name)
    hits = [v for v in VENDOR_NAMES if _norm(v) == target]
    if len(hits) == 1:
        return hits[0]
    raise ValueError(
        f"company folder '{dir_name}' matches no timeline vendor "
        f"(normalised candidates: {hits})")


def analyze_company(company_dir):
    co = company_dir.name
    piv, cost, prem, td = load_paths(company_dir)
    missing = [p for p in POLICIES if p not in piv.columns]
    if missing:
        raise SystemExit(f"{co}: missing policies {missing} in {company_dir}/paths.csv")

    rows = []
    for p in POLICIES:
        x = piv[p].values
        r = {"company": co, "policy": p, "paths": len(x),
             "fx_mean": x.mean(), "fx_std": x.std(ddof=1),
             "cvar95": cvar(x),
             "cost_mean": cost[p].mean(), "premium_mean": prem[p].mean(),
             "trade_days": td[p].mean()}
        r["cvar95_lo"], r["cvar95_hi"] = boot(cvar, x)
        rows.append(r)

    pa = piv[PARAM].values
    for ref in ("forward_expected", "optimiser"):
        rf = piv[ref].values
        d_cvar = cvar(pa) - cvar(rf)
        lo, hi = boot(lambda a, b: cvar(a) - cvar(b), pa, rf)
        rows.append({"company": co, "policy": f"param_minus_{ref}", "paths": len(pa),
                     "cvar_diff": d_cvar, "cvar_diff_lo": lo, "cvar_diff_hi": hi,
                     "includes_0": bool(lo <= 0 <= hi)})
    return rows, piv, cost, prem, td


def _k(v):
    return f"{v / 1000:,.0f}k"


def _ci(lo, hi):
    return f"[{_k(lo)}, {_k(hi)}]"


def main():
    os.environ["TENDERFX_WINPROB"] = str(FROZEN_WINPROB)
    TEST.mkdir(parents=True, exist_ok=True)

    companies = find_companies()
    print(f"companies found: {[c.name for c in companies]}")

    rows = []
    vols = {}
    for cdir in companies:
        r, piv, cost, prem, td = analyze_company(cdir)
        vendor = _vendor_from_dir(cdir.name)
        V, PWV = pwv_volumes(vendor)
        vols[cdir.name] = (V, PWV)
        for r0 in r:
            if r0["policy"] not in POLICIES:
                continue
            r0["V_c"] = V
            r0["PWV_c"] = PWV
            r0["cost_share_pwv_yr"] = r0["cost_mean"] * YEARS / PWV if PWV else float("nan")
            r0["premium_share_pwv_yr"] = r0["premium_mean"] * YEARS / PWV if PWV else float("nan")
            r0["cost_share_opt_budget"] = r0["cost_share_pwv_yr"] / OPT_BUDGET_SHARE
            r0["premium_share_opt_budget"] = r0["premium_share_pwv_yr"] / OPT_BUDGET_SHARE
        rows.extend(r)
        print(f"  {cdir.name}: V={V:,.0f} PWV={PWV:,.0f}")

    res = pd.DataFrame(rows)
    res.to_csv(TEST / "results_summary.csv", index=False)

    _write_md(res, vols)
    _plot(res, vols)
    print((TEST / "results.md").read_text())


def _write_md(res, vols):
    L = ["# G3: frozen parametric policy on the test third (T3), real outcomes",
         "",
         "Window 2026-03-04..2026-09-30, real award outcomes, 300 simulated FX "
         "paths per run, seed 20261214, frozen winprob model (same for every "
         "policy), proxy vol, n_fx = CLI default 50.",
         "Values: FX effect on P&L in EUR (final P&L minus planned margin). "
         "CVaR95 = mean of worst 5% of paths. 95% CIs: percentile bootstrap, "
         "2000 resamples, seed 20261214; differences are paired by path.",
         f"Frozen policy (a*, b*) = (0.5, 0) -> `{PARAM}` (protocol section 13).",
         "Gross cost = trading_cost (ALREADY includes put premium; premium is "
         "never added again).", ""]

    for co in sorted(res.company.unique()):
        V, PWV = vols[co]
        L += [f"## {co}",
              "",
              f"T3 window PWV (probability-weighted bid volume) = {PWV:,.0f} EUR; "
              f"per year = {PWV / YEARS:,.0f} EUR (window = {YEARS:.4f} years).",
              "",
              "| policy | mean | std | CVaR95 [CI] | gross cost | premium | trade days |",
              "|---|---|---|---|---|---|---|"]
        for _, r in res[(res.company == co) & res.policy.isin(POLICIES)].iterrows():
            L.append(f"| {r.policy} | {_k(r.fx_mean)} | {_k(r.fx_std)} | "
                     f"{_k(r.cvar95)} {_ci(r.cvar95_lo, r.cvar95_hi)} | "
                     f"{_k(r.cost_mean)} | {_k(r.premium_mean)} | {r.trade_days:.1f} |")
        L.append("")

        L += [f"### {co} - paired CVaR95 differences (2000 resamples, seed 20261214)",
              "",
              "| difference | CVaR95 diff [CI] | includes 0? |",
              "|---|---|---|"]
        for _, r in res[(res.company == co) & res.policy.isin(
                ["param_minus_forward_expected", "param_minus_optimiser"])].iterrows():
            inc = "YES - not significant" if r.includes_0 else "NO - significant"
            L.append(f"| {r.policy} | {_k(r.cvar_diff)} {_ci(r.cvar_diff_lo, r.cvar_diff_hi)} | {inc} |")
        L.append("")

        L += [f"### {co} - cost allowance",
              "",
              "The training cost cap (1% of probability-weighted bid volume per "
              "year) is NOT the optimiser's budget. The optimiser may spend 1% of "
              "the volume open at the time per rolling 365 days and the book turns "
              "over ~8-10x a year, so its allowance is roughly 0.1% of annual bid "
              "volume (~8-10x tighter than the 1% cap).",
              "",
              "| policy | gross cost | cost share of PWV/yr | cost share of optimiser budget | premium | premium share of PWV/yr | premium share of optimiser budget |",
              "|---|---|---|---|---|---|---|"]
        for _, r in res[(res.company == co) & res.policy.isin(POLICIES)].iterrows():
            L.append(f"| {r.policy} | {_k(r.cost_mean)} | "
                     f"{r.cost_share_pwv_yr * 100:.4f}% | "
                     f"{r.cost_share_opt_budget * 100:.2f}% | "
                     f"{_k(r.premium_mean)} | "
                     f"{r.premium_share_pwv_yr * 100:.4f}% | "
                     f"{r.premium_share_opt_budget * 100:.2f}% |")
        pa = res[(res.company == co) & (res.policy == PARAM)].iloc[0]
        fits = bool(pa.cost_share_opt_budget <= 1.0)
        L.append("")
        L.append(f"**param(a*,b*) fits inside the optimiser's rolling budget: "
                 f"{'YES' if fits else 'NO'}** "
                 f"(gross cost {_k(pa.cost_mean)} vs allowance "
                 f"{OPT_BUDGET_SHARE * 100:.1f}% of annual PWV = "
                 f"{OPT_BUDGET_SHARE * PWV / YEARS:,.0f} EUR/yr).")
        if not fits:
            L.append("The parametric rule had a larger option allowance than the "
                     "optimiser, so the comparison is not like for like on cost.")
        L.append("")

    L += ["## Reproduction check (g3-runs)",
          "",
          _reproduction_summary()]
    (TEST / "results.md").write_text("\n".join(L) + "\n")


def _reproduction_summary():
    """Verdict from g3-runs, if the file exists; otherwise a pointer."""
    cands = [
        TEST / "reproduction_check.md",
        TEST / "_reproduction_check.md",
        ROOT / "output" / "policy_search" / "reproduction_check_test.md",
    ]
    for p in cands:
        if p.is_file():
            txt = p.read_text(encoding="utf-8", errors="replace").strip()
            return "From " + str(p) + ":\n\n" + txt[:4000]
    return ("(no reproduction-check file found under output/policy_search/test/; "
            "see the g3-runs task verdict for the baseline comparison)")


def _plot(res, vols):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    markers = {"no_hedge": "o", "forward_expected": "s", "optimiser": "^", PARAM: "D"}
    colors = {"no_hedge": "#9aa0a6", "forward_expected": "#d29922",
              "optimiser": "#1f6feb", PARAM: "#c3275c"}
    cos = sorted(res.company.unique())
    fig, axs = plt.subplots(1, len(cos), figsize=(6.2 * len(cos), 5))
    for ax, co in zip(axs, cos):
        for p in POLICIES:
            r = res[(res.company == co) & (res.policy == p)].iloc[0]
            x = r.cost_mean / 1000
            y = r.cvar95 / 1000
            lo, hi = r.cvar95_lo / 1000, r.cvar95_hi / 1000
            ax.errorbar(x, y, yerr=[[y - lo], [hi - y]], fmt=markers[p],
                        color=colors[p], ecolor="k", capsize=3, ms=6,
                        label=p.replace("_", "\n"))
        ax.set_xlabel("mean gross cost (kEUR)")
        ax.set_ylabel("CVaR95 (kEUR, higher = better)")
        ax.set_title(co)
        ax.grid(alpha=.3)
        ax.legend(fontsize=8)
    fig.suptitle("Test third (Mar-Sep 2026), real outcomes, 300 paths: "
                 "CVaR95 vs cost by policy (95% bootstrap CI)")
    fig.tight_layout()
    fig.savefig(TEST / "cost_vs_cvar.png", dpi=140)


if __name__ == "__main__":
    main()
