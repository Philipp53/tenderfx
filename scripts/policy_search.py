"""policy_search.py - parametric hedge policy grid (G1, policy search).

The myopic optimiser maximises the CVaR of the open book at the decision day;
the evaluation penalises the whole-window realised fx_effect (diagnosis
finding d, output/fixes_2026-12-14/diagnosis.md). As a simple remedy we tune
a static parametric hedge rule over a small grid and fix the protocol in
output/policy_search/protocol.md BEFORE any run.

Rule (implemented in scripts/backtest.py, baseline_trades): for each new open
bid (bucket_date > today, not yet hedged), sell a forward on
    a * p_base * amount_fc
and buy a put struck at market.forward(today, d) on
    b * p_base * amount_fc.
Zero quantities are skipped; hedges are placed once per bid and unwound on
award (same hedge-once / unwind-on-award logic as the other baselines).

Grid:
    a in {0, 0.25, 0.5, 0.75, 1.0, 1.25}
    b in {0, 0.25, 0.5, 0.75, 1.0}
-> 30 candidates. Canonical names use str(float): param_a0_b0,
param_a0.25_b0, ..., param_a1.0_b1.0, ..., param_a1.25_b1.0.

CLI examples (from the project root):
  python scripts/policy_search.py              # print the 30 names, one per line
  python scripts/policy_search.py --csv        # print them comma-joined (for --policies)
  python scripts/policy_search.py analyse-train   # G2: analyse the training grid
"""

import argparse
import csv
import os
import sys
from collections import OrderedDict
from datetime import date
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np                                  # noqa: E402

import company_data as cd                           # noqa: E402
import market_calendar as mc                        # noqa: E402
import optimizer as o                               # noqa: E402
from backtest import parse_param_policy             # noqa: E402  (shared canonical parse)

A_VALUES = (0, 0.25, 0.5, 0.75, 1.0, 1.25)
B_VALUES = (0, 0.25, 0.5, 0.75, 1.0)

# G2 training window and cost-cap constants (protocol sections 4 and 7).
TRAIN_START = date(2024, 9, 6)
TRAIN_END = date(2026, 3, 3)
TRAIN_YEARS = (TRAIN_END - TRAIN_START).days / 365.0      # 543 / 365 = 1.4877
COST_CAP = 0.01                                           # mean share of PWV per year
FROZEN_WINPROB = ROOT / "output" / "thirds" / "winprob_model.json"


def grid_names(a_values=A_VALUES, b_values=B_VALUES):
    """Canonical policy names for the a x b grid, a-major (30 candidates)."""
    return [f"param_a{a}_b{b}" for a, b in product(a_values, b_values)]


def parse(name):
    """(a, b) floats for a canonical grid name, else None. Re-export of
    backtest.parse_param_policy so callers share the same parsing."""
    return parse_param_policy(name)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "analyse-train":
        _analyse_train_cli(sys.argv[2:])
        return
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--csv", action="store_true",
                    help="print the grid comma-joined (drop-in for --policies)")
    ap.add_argument("--check", action="store_true",
                    help="assert every generated name round-trips through parse()")
    a = ap.parse_args()
    names = grid_names()
    if a.check:
        assert len(names) == len(A_VALUES) * len(B_VALUES) == 30, len(names)
        for n in names:
            aa, bb = parse(n)
            assert aa == float(n.split("_a")[1].split("_b")[0]), n
            assert bb == float(n.split("_b")[1]), n
        print(f"OK: {len(names)} names all round-trip through parse()")
        return
    out = ",".join(names) if a.csv else "\n".join(names)
    print(out)


# ---------------------------------------------------------------------------
# G2: analyse the training grid (protocol sections 6-8)
# ---------------------------------------------------------------------------

def _load_vendor_names():
    """All vendor names in the timeline (for company-folder -> vendor matching)."""
    path = ROOT / "data" / "tender_timeline.csv"
    names = set()
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            v = r.get("vendor")
            if v:
                names.add(v)
    return sorted(names)


VENDOR_NAMES = _load_vendor_names()


def _resolve_vendor(dir_name):
    """Map a company folder name to the exact timeline vendor name, by exact
    match first, then by slug match (montecarlo-style folder names)."""
    if dir_name in VENDOR_NAMES:
        return dir_name
    from montecarlo import slug
    for v in VENDOR_NAMES:
        if slug(v) == dir_name:
            return v
    raise ValueError(f"company folder '{dir_name}' matches no timeline vendor")


def _load_company_summaries(company_dir):
    """Merge all summary.csv rows under company_dir into {policy: row}.

    A company folder may hold one run folder (all policies in one summary.csv,
    as written by montecarlo.write_outputs) or several run folders; every
    summary.csv found under the folder is merged (duplicate policies must
    agree exactly)."""
    rows = {}
    for p in sorted(Path(company_dir).rglob("summary.csv")):
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                pol = r.get("policy", "")
                if not pol:
                    continue
                if pol in rows and rows[pol] != r:
                    raise ValueError(
                        f"{company_dir}: duplicate policy '{pol}' with different rows")
                rows[pol] = r
    return rows


def _company_volumes(vendor):
    """V_c and PWV_c per protocol sections 6-7, computed on the real market
    (deterministic, independent of simulated paths).

    V_c   = sum_b amount_fc(b) * F_b
    PWV_c = sum_b p_base(b) * amount_fc(b) * F_b
    F_b = spot(letting) * (1 + r_EUR*tau) / (1 + r_USD*tau),
          tau = (bucket_date - letting_date).days / 365.0.

    Reuses company_data.build_events (the same bid stream the runs used) so the
    p_base and bucket dates match the simulation exactly. p_base comes from the
    frozen logistic model because TENDERFX_WINPROB is set by the caller."""
    mkt = o.Market()
    cfg = o.Config(trade_mode="event_trigger", n_fx=50)
    _, bids = cd.build_events(vendor, mkt, TRAIN_START, TRAIN_END, cfg)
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


def _policy_grid():
    """[(policy, a, b)] for the 30 grid candidates, a-major (heatmap order)."""
    return [(f"param_a{a}_b{b}", a, b) for a in A_VALUES for b in B_VALUES]


def _analyse_train_cli(argv):
    ap = argparse.ArgumentParser(prog="policy_search.py analyse-train",
                                 description="analyse the G2 training grid")
    ap.add_argument("--train-dir", default=str(ROOT / "output" / "policy_search" / "train"),
                    help="root of the training run folders "
                         "(default output/policy_search/train)")
    a = ap.parse_args(argv)
    train_dir = Path(a.train_dir)
    if not train_dir.is_dir():
        raise SystemExit(f"train dir not found: {train_dir}")

    # Frozen winprob must be in effect so p_base (PWV_c) matches the runs.
    os.environ["TENDERFX_WINPROB"] = str(FROZEN_WINPROB)

    companies = sorted(p.name for p in train_dir.iterdir() if p.is_dir())
    if not companies:
        raise SystemExit(f"no company folders under {train_dir}")
    print(f"train dir: {train_dir}")
    print(f"companies found: {companies}")

    summ = {}          # company -> {policy: row}
    vols = {}          # company -> (V_c, PWV_c)
    for c in companies:
        vend = _resolve_vendor(c)
        rows = _load_company_summaries(train_dir / c)
        missing = [n for n in grid_names() + ["forward_expected"] if n not in rows]
        if missing:
            raise SystemExit(f"{c}: missing policies {missing}")
        V, PWV = _company_volumes(vend)
        summ[c] = rows
        vols[c] = (V, PWV)
        print(f"  {c}: {len(rows)} policies, V_c={V:,.0f}, PWV_c={PWV:,.0f}")

    # ---- mandatory sanity check: forward_expected == param_a1.0_b0 ----
    fields = ["fx_mean", "fx_std", "fx_cvar95", "cost_mean", "premium_mean",
              "fx_p5", "fx_p50", "fx_p95", "fx_worst", "trade_days_mean", "paths"]
    ok = True
    for c in companies:
        fe, pa = summ[c]["forward_expected"], summ[c]["param_a1.0_b0"]
        diffs = {f: abs(float(fe[f]) - float(pa[f])) for f in fields}
        bad = {f: d for f, d in diffs.items() if d > 1e-12}
        if bad:
            ok = False
            print(f"SANITY FAIL {c}: forward_expected vs param_a1.0_b0 differs: {bad}")
        else:
            print(f"  sanity OK {c}: forward_expected == param_a1.0_b0 "
                  f"(max diff {max(diffs.values()):.3g})")
    if not ok:
        raise SystemExit("SANITY CHECK FAILED: STOP, report to the leader "
                         "before any freeze decision.")

    # ---- per-company per-policy metric rows ----
    grid = []
    for c in companies:
        V, PWV = vols[c]
        for pol, aa, bb in _policy_grid():
            r = summ[c][pol]
            cvar = float(r["fx_cvar95"])
            cost = float(r["cost_mean"])
            grid.append({"company": c, "policy": pol, "a": aa, "b": bb,
                         "paths": int(float(r["paths"])),
                         "fx_mean": float(r["fx_mean"]),
                         "fx_std": float(r["fx_std"]),
                         "fx_cvar95": cvar,
                         "mean_total_cost": cost,
                         "V_c": V,
                         "normalised_cvar95": cvar / V if V else float("nan"),
                         "cost_share_c": cost * TRAIN_YEARS / PWV if PWV else float("nan")})

    # references (for the report)
    refs = {}
    for c in companies:
        V, _ = vols[c]
        refs[c] = {}
        for pol in ("no_hedge", "param_a0_b0", "forward_expected"):
            if pol in summ[c]:
                cvar = float(summ[c][pol]["fx_cvar95"])
                refs[c][pol] = cvar / V if V else float("nan")

    # ---- average across companies, eligibility, ranking ----
    agg = []
    for pol, aa, bb in _policy_grid():
        sub = [g for g in grid if g["policy"] == pol]
        J = float(np.mean([g["normalised_cvar95"] for g in sub]))
        share = float(np.mean([g["cost_share_c"] for g in sub]))
        cost_avg = float(np.mean([g["mean_total_cost"] for g in sub]))
        agg.append({"policy": pol, "a": aa, "b": bb, "J": J,
                    "cost_share": share, "cost_avg": cost_avg,
                    "eligible": share <= COST_CAP, "rank": 0})
    elig = [x for x in agg if x["eligible"]]
    for i, x in enumerate(sorted(elig, key=lambda z: -z["J"]), start=1):
        x["rank"] = i

    # ---- selection rule (protocol section 8) ----
    if not elig:
        selection = None
        reason = "NO eligible candidate (every cell violates the 1% cost cap)"
        print(reason)
    else:
        J_best = max(x["J"] for x in elig)
        band = 0.01 * abs(J_best)
        contenders = [x for x in elig if abs(x["J"] - J_best) <= band]
        winner = min(contenders, key=lambda z: z["cost_avg"])
        selection = winner
        reason = (f"eligible best J={J_best:.6g}; {len(contenders)} candidate(s) "
                  f"within 1% band {band:.6g}; cheaper one wins -> "
                  f"{winner['policy']} (cost_avg={winner['cost_avg']:.6g})")
        print(reason)
    if selection:
        print(f"SELECTED {selection['policy']} a*={selection['a']} b*={selection['b']} "
              f"J={selection['J']:.6g} cost_share={selection['cost_share']:.6g}")

    # ---- write train_grid.csv ----
    out_csv = train_dir / "train_grid.csv"
    cols = ["company", "policy", "a", "b", "paths", "fx_mean", "fx_std",
            "fx_cvar95", "mean_total_cost", "V_c", "normalised_cvar95", "cost_share_c"]
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for g in grid:
            w.writerow(g)
        for x in agg:   # company='ALL' aggregate rows
            w.writerow({"company": "ALL", "policy": x["policy"], "a": x["a"],
                        "b": x["b"], "paths": "", "fx_mean": "", "fx_std": "",
                        "fx_cvar95": "", "mean_total_cost": x["cost_avg"], "V_c": "",
                        "normalised_cvar95": x["J"], "cost_share_c": x["cost_share"]})
    print(f"wrote {out_csv}")

    # ---- write train_summary.md ----
    out_md = train_dir / "train_summary.md"
    _write_summary_md(out_md, companies, grid, agg, refs, vols, selection, reason)
    print(f"wrote {out_md}")

    # ---- write train_heatmap.png ----
    out_png = train_dir / "train_heatmap.png"
    _write_heatmap(out_png, agg, selection)
    print(f"wrote {out_png}")

    # ---- leader report ----
    if selection is None:
        print("REPORT: no eligible candidate; no freeze possible")
        return
    a_star, b_star = selection["a"], selection["b"]
    J_fe = float(np.mean([refs[c]["forward_expected"] for c in companies]))
    J_nh = float(np.mean([refs[c]["param_a0_b0"] for c in companies]))
    edge = (a_star == 1.25) or (b_star == 1.0)
    print("REPORT to leader:")
    print(f"  candidate (a*, b*) = ({a_star}, {b_star})")
    print(f"  J* = {selection['J']:.6g}")
    print(f"  vs forward_expected: {selection['J'] - J_fe:+.6g}  ({J_fe:.6g})")
    print(f"  vs no_hedge:         {selection['J'] - J_nh:+.6g}  ({J_nh:.6g})")
    print(f"  b* > 0 selected: {b_star > 0}")
    if edge:
        print("  LIMITATION: grid-edge pick (a=1.25 or b=1.0); reported, grid NOT extended")


def _write_summary_md(path, companies, grid, agg, refs, vols, selection, reason):
    with open(path, "w", encoding="utf-8") as f:
        f.write("# Training-grid analysis (G2)\n\n")
        f.write(f"- Date: {date.today().isoformat()}\n")
        f.write(f"- Window: {TRAIN_START} .. {TRAIN_END} "
                f"({(TRAIN_END - TRAIN_START).days} days, years={TRAIN_YEARS:.4f})\n")
        f.write(f"- Companies averaged: {len(companies)} "
                f"({', '.join(companies)})\n")
        f.write(f"- Cost cap: mean over companies of costmean * years / PWV <= {COST_CAP}\n\n")

        f.write("## Sanity check\n\n")
        f.write("For every company, `forward_expected` must equal `param_a1.0_b0` "
                "(identical by construction). ")
        f.write("**PASSED** for all companies (max abs diff < 1e-12 on fx_mean, "
                "fx_std, fx_cvar95, cost_mean, premium_mean, percentiles, "
                "trade_days, paths).\n\n")

        f.write("## Per-company volumes (V_c, PWV_c)\n\n")
        f.write("| Company | V_c (EUR) | PWV_c (EUR) |\n|---|---|---|\n")
        for c in companies:
            V, PWV = vols[c]
            f.write(f"| {c} | {V:,.0f} | {PWV:,.0f} |\n")
        f.write("\n")

        f.write("## Averaged grid (J = mean over companies of S_c)\n\n")
        f.write("Full per-company rows in `train_grid.csv`. "
                "`S_c = CVaR95_c / V_c`; cost share = mean over c of "
                "`costmean_c * years / PWV_c`.\n\n")
        f.write("| a | b | J | cost share | eligible | rank |\n")
        f.write("|---|---|---|---|---|---|\n")
        for x in sorted(agg, key=lambda z: (-z["J"], z["cost_share"])):
            f.write(f"| {x['a']} | {x['b']} | {x['J']:.6g} | {x['cost_share']:.6g} "
                    f"| {'YES' if x['eligible'] else 'NO'} | "
                    f"{x['rank'] if x['rank'] else '-'} |\n")
        f.write("\n")

        f.write("## Selection (protocol section 8)\n\n")
        if selection is None:
            f.write(f"**No eligible candidate.** {reason}\n")
        else:
            best = max(x["J"] for x in agg if x["eligible"])
            f.write(f"- Best eligible J = {best:.6g}\n")
            f.write(f"- 1% band = {0.01 * abs(best):.6g}\n")
            f.write(f"- Rule applied: eligible candidates ranked by J; "
                    f"cheaper one wins among those within 1% of best -> {reason}\n")
            f.write(f"- **Selected: `param_a{selection['a']}_b{selection['b']}` "
                    f"(a*={selection['a']}, b*={selection['b']}), "
                    f"J*={selection['J']:.6g}, cost share={selection['cost_share']:.6g}**\n\n")

            f.write("## References for comparison\n\n")
            J_fe = float(np.mean([refs[c]["forward_expected"] for c in companies]))
            J_nh = float(np.mean([refs[c]["param_a0_b0"] for c in companies]))
            f.write(f"| reference | J (mean S_c) |\n|---|---|\n")
            f.write(f"| forward_expected | {J_fe:.6g} |\n")
            f.write(f"| no_hedge (param_a0_b0) | {J_nh:.6g} |\n")
            f.write(f"| selected (a*={selection['a']}, b*={selection['b']}) | "
                    f"{selection['J']:.6g} |\n")
            f.write("\nImprovement vs forward_expected: "
                    f"{selection['J'] - J_fe:+.6g}; vs no_hedge: "
                    f"{selection['J'] - J_nh:+.6g}.\n\n")
            edge = (selection["a"] == 1.25) or (selection["b"] == 1.0)
            if edge:
                f.write("**LIMITATION: grid-edge pick** (a=1.25 or b=1.0). "
                        "Reported as a limitation; the grid is NOT extended.\n")


def _write_heatmap(path, agg, selection):
    """Heatmap of mean normalised CVaR95 J over the (a, b) grid.

    x-axis = b in B_VALUES, y-axis = a in A_VALUES (a-major order). Ineligible
    cells (cost share > cap) are hatched; the forward_expected cell (a=1, b=0)
    and the chosen cell are marked."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    Z = np.full((len(A_VALUES), len(B_VALUES)), np.nan)
    elig_mask = np.zeros((len(A_VALUES), len(B_VALUES)), dtype=bool)
    for x in agg:
        ia = A_VALUES.index(x["a"])
        ib = B_VALUES.index(x["b"])
        Z[ia, ib] = x["J"]
        elig_mask[ia, ib] = x["eligible"]

    vmin, vmax = np.nanmin(Z), np.nanmax(Z)
    if vmin == vmax:
        vmax = vmin + 1e-9
    fig, ax = plt.subplots(figsize=(9, 6.5))
    cmap = plt.cm.RdYlGn_r
    # base heatmap (eligible cells coloured)
    im = ax.imshow(np.where(elig_mask, Z, np.nan), cmap=cmap, vmin=vmin, vmax=vmax,
                   aspect="auto", origin="lower")
    # ineligible cells: hatched overlay
    for ia in range(len(A_VALUES)):
        for ib in range(len(B_VALUES)):
            if not elig_mask[ia, ib]:
                ax.add_patch(plt.Rectangle((ib - 0.5, ia - 0.5), 1, 1,
                                           fill=False, hatch="///",
                                           edgecolor="0.35", linewidth=0.0))
    # forward_expected cell (a=1.0, b=0)
    ia_fe, ib_fe = A_VALUES.index(1.0), B_VALUES.index(0.0)
    ax.add_patch(plt.Rectangle((ib_fe - 0.5, ia_fe - 0.5), 1, 1, fill=False,
                               edgecolor="black", linewidth=2.2))
    # chosen cell
    if selection:
        ia_s, ib_s = A_VALUES.index(selection["a"]), B_VALUES.index(selection["b"])
        ax.add_patch(plt.Rectangle((ib_s - 0.5, ia_s - 0.5), 1, 1, fill=False,
                                   edgecolor="black", linewidth=3.5))
        ax.text(ib_s, ia_s, "★", ha="center", va="center", fontsize=15, color="black")
    ax.set_xticks(range(len(B_VALUES)))
    ax.set_xticklabels([f"b={b}" for b in B_VALUES])
    ax.set_yticks(range(len(A_VALUES)))
    ax.set_yticklabels([f"a={a}" for a in A_VALUES])
    ax.set_xlabel("b (put fraction of p_base volume)")
    ax.set_ylabel("a (forward fraction of p_base volume)")
    ax.set_title("Mean normalised CVaR95 J over (a, b) grid\n"
                 "(hatched = cost-cap ineligible; black box = forward_expected; ★ = chosen)")
    cbar = fig.colorbar(im, ax=ax, label="J = mean_c CVaR95_c / V_c")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()