"""e_analysis.py - brief E results: MARTIN full window (main 300 paths, real-IV 100 paths, backtest).

Writes output/final_eval/results.md, results_summary.csv, final_eval_cvar.png.
"""
from pathlib import Path

import numpy as np
import pandas as pd

from deploy_analysis import POL, cvar, boot, _k, _ci

ROOT = Path(__file__).resolve().parent.parent
FE = ROOT / "output" / "final_eval"


def table(df):
    piv = df.pivot(index="path", columns="policy", values="fx_effect")
    # trading_cost already includes put premium (backtest.py ledger put_buy);
    # adding premium again double-counted it (audit 2026-12-14, A1).
    cost = df.pivot(index="path", columns="policy", values="trading_cost")
    td = df.pivot(index="path", columns="policy", values="trade_days")
    nh, fe = piv["no_hedge"].values, piv["forward_expected"].values
    rows = []
    for p in POL:
        x = piv[p].values
        r = {"policy": p, "paths": len(x), "fx_mean": x.mean(), "fx_std": x.std(ddof=1),
             "cvar95": cvar(x), "cost_mean": cost[p].mean(), "trade_days": td[p].mean()}
        r["cvar95_lo"], r["cvar95_hi"] = boot(cvar, x)
        if p != "no_hedge":
            r["cvar_gain_vs_nh"] = cvar(x) - cvar(nh)
            r["cvar_gain_lo"], r["cvar_gain_hi"] = boot(lambda a, b: cvar(a) - cvar(b), x, nh)
            r["std_red_pct"] = (1 - x.std(ddof=1) / nh.std(ddof=1)) * 100
        if p != "forward_expected":
            r["cvar_gain_vs_fe"] = cvar(x) - cvar(fe)
            r["cvar_gain_fe_lo"], r["cvar_gain_fe_hi"] = boot(lambda a, b: cvar(a) - cvar(b), x, fe)
        rows.append(r)
    return pd.DataFrame(rows), piv


def md_table(res):
    L = ["| policy | mean | std | CVaR95 [CI] | CVaR gain vs no hedge [CI] | CVaR gain vs fwd_expected [CI] | std red. | cost | trade days |",
         "|---|---|---|---|---|---|---|---|---|"]
    for _, r in res.iterrows():
        g = "-" if r.policy == "no_hedge" else f"{_k(r.cvar_gain_vs_nh)} {_ci(r.cvar_gain_lo, r.cvar_gain_hi)}"
        f = "-" if r.policy == "forward_expected" else f"{_k(r.cvar_gain_vs_fe)} {_ci(r.cvar_gain_fe_lo, r.cvar_gain_fe_hi)}"
        sr = "-" if r.policy == "no_hedge" else f"{r.std_red_pct:.0f}%"
        L.append(f"| {r.policy} | {_k(r.fx_mean)} | {_k(r.fx_std)} | {_k(r.cvar95)} {_ci(r.cvar95_lo, r.cvar95_hi)} "
                 f"| {g} | {f} | {sr} | {_k(r.cost_mean)} | {r.trade_days:.1f} |")
    return L


def main():
    main_res, main_piv = table(pd.read_csv(FE / "main" / "paths.csv"))
    iv_res, iv_piv = table(pd.read_csv(FE / "realiv" / "paths.csv"))
    pd.concat([main_res.assign(variant="main_proxyvol_300"),
               iv_res.assign(variant="realiv_100")]).to_csv(FE / "results_summary.csv", index=False)
    common = iv_piv.index.intersection(main_piv.index)
    a, b = iv_piv.loc[common, "optimiser"].values, main_piv.loc[common, "optimiser"].values
    same_paths = np.allclose(iv_piv.loc[common, "no_hedge"].values, main_piv.loc[common, "no_hedge"].values)
    bt = pd.read_csv(FE / "backtest_summary.csv")

    L = ["# Brief E results: MARTIN MARIETTA, full locked window 2024-09-06..2026-09-30", "",
         "Simulated FX paths (GBM, zero drift), simulated bid outcomes from the model's own p (proof of concept),",
         "n_fx = 200 (not fully converged, see convergence.md), seed 20261116, proxy vol unless noted.",
         "95% percentile bootstrap CIs (2000 resamples), differences paired by path. Cuts: protocol Changes 1-3.", "",
         "## Main run: 300 paths, proxy vol", ""] + md_table(main_res) + [
         "", "## Real-IV sensitivity: 100 paths, iv_source = cme_black76 (QC-filtered)", "",
         f"Pricing-vol tally: all 4,221 put prices used real IV (mean sigma 7.2%).", ""] + md_table(iv_res) + [
         "", f"Optimiser fx_effect real-IV minus proxy on the same {len(common)} paths "
         f"(paths identical: {same_paths}): mean {_k((a - b).mean())} {_ci(*boot(np.mean, a - b))}, "
         f"CVaR95 {_k(cvar(a) - cvar(b))} {_ci(*boot(lambda x, y: cvar(x) - cvar(y), a, b))}.", "",
         "## Real-history walk-forward backtest (one realised path, real outcomes, no CI)", "",
         "| policy | FX effect | cost | trade days |", "|---|---|---|---|"]
    for _, r in bt.iterrows():
        L.append(f"| {r.policy} | {_k(r.pnl_fx_effect)} | {_k(r.trading_cost)} | {r.trade_days:.0f} |")
    L += ["", "Note: one historical path; the USD moved so that forward_full gained. Not evidence either way.",
          "", "Structural limitation (C's finding d): the optimiser minimises CVaR of the open book on each",
          "decision date (myopic), while this evaluation scores realised FX P&L over the whole window."]
    (FE / "results.md").write_text("\n".join(L) + "\n")
    _plot(main_res)
    print((FE / "results.md").read_text())


def _plot(res):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    s = res.set_index("policy").loc[POL]
    fig, (a, b) = plt.subplots(1, 2, figsize=(12, 4.4))
    y = s.cvar95.values / 1000
    err = np.abs(np.vstack([y - s.cvar95_lo.values / 1000, s.cvar95_hi.values / 1000 - y]))
    col = ["#9aa0a6"] * 5 + ["#1f6feb"]
    a.bar(range(6), y, color=col)
    a.errorbar(range(6), y, yerr=err, fmt="none", ecolor="k", capsize=3, lw=1)
    a.set_title("Tail risk: CVaR95 of FX effect (kEUR, higher = better)")
    b.scatter(s.cost_mean / 1000, s.cvar95 / 1000, c=col, s=60)
    for p, r in s.iterrows():
        b.annotate(p, (r.cost_mean / 1000, r.cvar95 / 1000), fontsize=8, xytext=(4, 4), textcoords="offset points")
    b.set_xscale("symlog", linthresh=10)
    b.set(xlabel="mean hedge cost (kEUR, symlog)", ylabel="CVaR95 (kEUR)", title="Risk vs cost")
    for ax in (a,):
        ax.set_xticks(range(6))
        ax.set_xticklabels([p.replace("_", "\n") for p in POL], fontsize=8)
        ax.axhline(0, color="k", lw=.6)
    a.grid(axis="y", alpha=.3); b.grid(alpha=.3)
    fig.suptitle("MARTIN MARIETTA, full window, 300 simulated paths (n_fx 200, proxy vol), 95% bootstrap CI")
    fig.tight_layout()
    fig.savefig(FE / "final_eval_cvar.png", dpi=140)


if __name__ == "__main__":
    main()
