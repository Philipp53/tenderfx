"""deploy_analysis.py - brief F results: T3 hedging test, real outcomes, current vs logistic p.

Reads the six montecarlo run folders (paths.csv), writes output/thirds/deploy/
results.md, results_summary.csv, deploy_cvar.png. numpy/pandas/matplotlib only.
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
MC = ROOT / "output" / "montecarlo"
OUT = ROOT / "output" / "thirds" / "deploy"
RUNS = {  # (company, variant): folder   (mapping checked against _run_logs)
    ("MARTIN MARIETTA", "current"): "MARTIN_MARIETTA_MATERIALS_INC_real_20261214_142733",
    ("MARTIN MARIETTA", "logistic"): "MARTIN_MARIETTA_MATERIALS_INC_real_20261214_144307",
    ("CROSS PLUS", "current"): "CROSS_PLUS_CONSTRUCTION_LLC_real_20261214_145945",
    ("CROSS PLUS", "logistic"): "CROSS_PLUS_CONSTRUCTION_LLC_real_20261214_152234",
    ("RHINO EQUITY", "current"): "RHINO_EQUITY_LLC_real_20261214_154529",
    ("RHINO EQUITY", "logistic"): "RHINO_EQUITY_LLC_real_20261214_161801",
}
POL = ["no_hedge", "forward_full", "forward_expected", "option_full", "rule_50", "optimiser"]
NB, SEED = 2000, 20261214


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


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows, wide = [], {}
    for (co, var), folder in RUNS.items():
        df = pd.read_csv(MC / folder / "paths.csv")
        piv = df.pivot(index="path", columns="policy", values="fx_effect")
        # trading_cost already includes put premium; adding premium double-counted it (audit A1)
        cost = df.pivot(index="path", columns="policy", values="trading_cost")
        td = df.pivot(index="path", columns="policy", values="trade_days")
        wide[(co, var)] = piv
        nh = piv["no_hedge"].values
        for p in POL:
            x = piv[p].values
            r = {"company": co, "winprob": var, "policy": p, "paths": len(x),
                 "fx_mean": x.mean(), "fx_std": x.std(ddof=1), "cvar95": cvar(x),
                 "cost_mean": cost[p].mean(), "trade_days": td[p].mean()}
            r["cvar95_lo"], r["cvar95_hi"] = boot(cvar, x)
            if p != "no_hedge":
                d = x - nh
                r["hedge_eff_mean"] = d.mean()
                r["hedge_eff_lo"], r["hedge_eff_hi"] = boot(np.mean, d)
                r["cvar_gain_vs_nh"] = cvar(x) - cvar(nh)
                r["cvar_gain_lo"], r["cvar_gain_hi"] = boot(lambda a, b: cvar(a) - cvar(b), x, nh)
                r["std_red_pct"] = (1 - x.std(ddof=1) / nh.std(ddof=1)) * 100
            if p != "forward_expected":
                fe = piv["forward_expected"].values
                r["cvar_gain_vs_fe"] = cvar(x) - cvar(fe)
                r["cvar_gain_fe_lo"], r["cvar_gain_fe_hi"] = boot(lambda a, b: cvar(a) - cvar(b), x, fe)
            rows.append(r)
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "results_summary.csv", index=False)

    # paired logistic - current for the optimiser (same seed -> same FX paths)
    pair = []
    for co in ["MARTIN MARIETTA", "CROSS PLUS", "RHINO EQUITY"]:
        a = wide[(co, "logistic")]["optimiser"]
        b = wide[(co, "current")]["optimiser"]
        common = a.index.intersection(b.index)
        a, b = a.loc[common].values, b.loc[common].values
        pair.append({"company": co, "paths": len(common),
                     "mean_diff": (a - b).mean(), "mean_lo_hi": boot(np.mean, a - b),
                     "cvar_diff": cvar(a) - cvar(b),
                     "cvar_lo_hi": boot(lambda x, y: cvar(x) - cvar(y), a, b)})
    _write_md(res, pair)
    _plot(res)
    print((OUT / "results.md").read_text())


def _k(v):
    return f"{v / 1000:,.0f}k"


def _ci(lo, hi):
    return f"[{_k(lo)}, {_k(hi)}]"


def _write_md(res, pair):
    L = ["# Brief F: deployment test on the test third (T3), real award outcomes", "",
         "Window 2026-03-04..2026-09-30, real outcomes, 300 simulated FX paths per run, seed 20261214",
         "(same FX paths for both win-probability variants and all policies), proxy vol, n_fx = CLI default 50.",
         "Values: FX effect on P&L in EUR (final P&L minus planned margin). CVaR95 = mean of worst 5% (15 paths).",
         "95% CIs: percentile bootstrap, 2000 resamples; differences are paired by path.", ""]
    for co in ["MARTIN MARIETTA", "CROSS PLUS", "RHINO EQUITY"]:
        for var in ["current", "logistic"]:
            s = res[(res.company == co) & (res.winprob == var)]
            L += [f"## {co} - win probability: {var}", "",
                  "| policy | mean | std | CVaR95 [CI] | CVaR gain vs no hedge [CI] | CVaR gain vs fwd_expected [CI] | std red. | cost | trade days |",
                  "|---|---|---|---|---|---|---|---|---|"]
            for _, r in s.iterrows():
                g = "-" if r.policy == "no_hedge" else f"{_k(r.cvar_gain_vs_nh)} {_ci(r.cvar_gain_lo, r.cvar_gain_hi)}"
                f = "-" if r.policy == "forward_expected" else f"{_k(r.cvar_gain_vs_fe)} {_ci(r.cvar_gain_fe_lo, r.cvar_gain_fe_hi)}"
                sr = "-" if r.policy == "no_hedge" else f"{r.std_red_pct:.0f}%"
                L.append(f"| {r.policy} | {_k(r.fx_mean)} | {_k(r.fx_std)} | {_k(r.cvar95)} {_ci(r.cvar95_lo, r.cvar95_hi)} "
                         f"| {g} | {f} | {sr} | {_k(r.cost_mean)} | {r.trade_days:.1f} |")
            L.append("")
    L += ["## Optimiser: logistic minus current win probability (paired, same paths)", "",
          "| company | mean diff [CI] | CVaR95 diff [CI] |", "|---|---|---|"]
    for p in pair:
        L.append(f"| {p['company']} | {_k(p['mean_diff'])} {_ci(*p['mean_lo_hi'])} | "
                 f"{_k(p['cvar_diff'])} {_ci(*p['cvar_lo_hi'])} |")
    L += ["", "Positive = better (less loss). A CI that contains 0 means no significant difference."]
    (OUT / "results.md").write_text("\n".join(L) + "\n")


def _plot(res):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cos = ["MARTIN MARIETTA", "CROSS PLUS", "RHINO EQUITY"]
    fig, axs = plt.subplots(1, 3, figsize=(15, 4.8), sharey=False)
    w = 0.38
    for ax, co in zip(axs, cos):
        for j, (var, c) in enumerate([("current", "#9aa0a6"), ("logistic", "#1f6feb")]):
            s = res[(res.company == co) & (res.winprob == var)].set_index("policy").loc[POL]
            x = np.arange(len(POL)) + (j - 0.5) * w
            y = s.cvar95.values / 1000
            err = np.vstack([y - s.cvar95_lo.values / 1000, s.cvar95_hi.values / 1000 - y])
            ax.bar(x, y, w, color=c, label=f"win prob: {var}")
            ax.errorbar(x, y, yerr=np.abs(err), fmt="none", ecolor="k", lw=1, capsize=2)
        ax.set_xticks(range(len(POL)))
        ax.set_xticklabels([p.replace("_", "\n") for p in POL], fontsize=8)
        ax.axhline(0, color="k", lw=.6)
        ax.set_title(co)
        ax.set_ylabel("CVaR95 of FX effect (kEUR, higher = better)")
        ax.grid(axis="y", alpha=.3)
    axs[0].legend(fontsize=8, loc="lower left")
    fig.suptitle("Test third (Mar-Sep 2026), real award outcomes, 300 paths: tail risk by policy (95% bootstrap CI)")
    fig.tight_layout()
    fig.savefig(OUT / "deploy_cvar.png", dpi=140)


if __name__ == "__main__":
    main()
