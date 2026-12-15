"""make_figures.py - Monte Carlo evaluation bar chart: CVaR95 / std / cost by policy.

Reads per-path CSV files produced by the final evaluation Monte Carlo run and
draws one grouped bar chart with a group per policy and three bars per group:

    * CVaR95  - mean of the worst 5% of per-path costs (upper-tail mean,
                k = ceil(0.05 * n_paths) largest costs)
    * std     - standard deviation of per-path cost
    * cost    - mean per-path cost

Error bars are 95% percentile bootstrap confidence intervals computed with
PAIRED resampling: the same path indices are resampled for every policy in a
given bootstrap draw, so the CIs reflect paired differences between policies.

Input: CSV files with columns at least [path, policy, <cost column>] and one
row per (path, policy). The pilot file output/final_eval/pilot/paths.csv has
columns: path, policy, pnl, planned, fx_effect, premium, trading_cost,
trade_days, bids_won, fx_move_pct, calib_vol. The per-path cost column used by
the evaluation summary (cost_mean) is 'trading_cost', which is the default.

Run from the project root, e.g.:

    python report/figures/make_figures.py output/final_eval/pilot/paths.csv
    python report/figures/make_figures.py "output/final_eval/mc_*_nfx200.csv"
    python report/figures/make_figures.py "output/final_eval/*.csv" --out report/figures/metrics_by_policy.png

Default glob (no positional arg): output/final_eval/mc_*_nfx200.csv; falls
back to the pilot file output/final_eval/pilot/paths.csv if nothing matches.
When any matched input path contains 'pilot', the figure title is labeled
PILOT (override with --title). Only numpy/pandas/matplotlib are required;
no simulation is run. Output PNG defaults to report/figures/pilot_metrics.png
for pilot inputs and report/figures/metrics_by_policy.png otherwise.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_GLOB = "output/final_eval/mc_*_nfx200.csv"
PILOT_FALLBACK = "output/final_eval/pilot/paths.csv"
DEFAULT_COST_COL = "trading_cost"
N_BOOT = 1500
SEED = 42
ALPHA = 0.05
CI_P = 0.95


def resolve_inputs(patterns):
    """Expand glob pattern(s) relative to the project root; fall back to pilot."""
    files = []
    for pat in patterns:
        files.extend(sorted((ROOT / pat).glob("*") if any(c in pat for c in "*?[") else [ROOT / pat]))
    if not files:
        print(f"[make_figures] no files matched by {patterns}; falling back to {PILOT_FALLBACK}")
        files = [ROOT / PILOT_FALLBACK]
    files = [f for f in files if f.is_file()]
    if not files:
        sys.exit(f"[make_figures] no input files found (patterns={patterns})")
    return files


def load_costs(files, cost_col):
    """Return (policy_order, keys, cost_matrix) with keys = (file_id, path)."""
    frames = []
    for fid, f in enumerate(files):
        df = pd.read_csv(f)
        required = {"path", "policy", cost_col}
        missing = required - set(df.columns)
        if missing:
            sys.exit(f"[make_figures] {f.name}: missing columns {sorted(missing)}")
        df = df[["path", "policy", cost_col]].copy()
        df["_fid"] = fid
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["key"] = list(zip(df["_fid"], df["path"]))
    df = df.drop_duplicates(subset=["key", "policy"], keep="first")

    policy_order = sorted(df["policy"].unique())
    keys = sorted(df["key"].unique())
    mat = np.full((len(policy_order), len(keys)), np.nan)
    key_to_col = {k: i for i, k in enumerate(keys)}
    for _, row in df.iterrows():
        mat[policy_order.index(row["policy"]), key_to_col[row["key"]]] = row[cost_col]
    # complete-case: drop keys with any missing cost across policies
    keep = ~np.isnan(mat).any(axis=0)
    mat = mat[:, keep]
    n_paths = mat.shape[1]
    if n_paths == 0:
        sys.exit("[make_figures] no complete (path, policy) pairs found")
    return policy_order, mat, n_paths


def point_metrics(costs):
    """costs: 1-D array. Returns (cvar95, std, mean)."""
    n = len(costs)
    k = max(1, int(np.ceil(ALPHA * n)))
    tail = np.sort(costs)[-k:]  # worst 5% of COSTS = largest costs
    return float(tail.mean()), float(costs.std(ddof=1)), float(costs.mean())


def bootstrap_cis(mat, n_boot=N_BOOT, seed=SEED):
    """Paired bootstrap. mat: (n_policies, n_paths). Returns (lo, hi, point)
    arrays shaped (n_policies, 3) for metrics [cvar95, std, mean]."""
    n_pol, n_paths = mat.shape
    rng = np.random.default_rng(seed)
    k = max(1, int(np.ceil(ALPHA * n_paths)))
    boot = np.empty((n_boot, n_pol, 3))
    for b in range(n_boot):
        idx = rng.integers(0, n_paths, size=n_paths)
        s = mat[:, idx]  # same path indices for ALL policies -> paired
        tail = np.sort(s, axis=1)[:, -k:]
        boot[b, :, 0] = tail.mean(axis=1)
        boot[b, :, 1] = s.std(axis=1, ddof=1)
        boot[b, :, 2] = s.mean(axis=1)
    q_lo = (1 - CI_P) / 2 * 100
    q_hi = (1 + CI_P) / 2 * 100
    lo = np.percentile(boot, q_lo, axis=0)
    hi = np.percentile(boot, q_hi, axis=0)
    point = np.array([point_metrics(mat[i]) for i in range(n_pol)])
    return lo, hi, point


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("patterns", nargs="*", help="glob pattern(s) relative to project root "
                                                "(default: %s)" % DEFAULT_GLOB)
    ap.add_argument("--cost-col", default=DEFAULT_COST_COL,
                    help="per-path cost column (default: %s)" % DEFAULT_COST_COL)
    ap.add_argument("--out", default=None, help="output PNG path (default: report/figures/...)")
    ap.add_argument("--title", default=None, help="override figure title")
    ap.add_argument("--n-boot", type=int, default=N_BOOT, help="bootstrap resamples (default %d)" % N_BOOT)
    ap.add_argument("--seed", type=int, default=SEED, help="RNG seed (default %d)" % SEED)
    args = ap.parse_args()

    files = resolve_inputs(args.patterns or [DEFAULT_GLOB])
    policy_order, mat, n_paths = load_costs(files, args.cost_col)
    lo, hi, point = bootstrap_cis(mat, n_boot=args.n_boot, seed=args.seed)

    metrics = ["CVaR95", "std", "cost"]
    print(f"[make_figures] inputs: {[f.name for f in files]}")
    print(f"[make_figures] policies={len(policy_order)}  complete paths per policy={n_paths}  "
          f"cost column='{args.cost_col}'  bootstrap={args.n_boot} (seed={args.seed}, paired, {int(CI_P*100)}%)")
    print(f"{'policy':<18} " + " ".join(f"{m:>14} (lo..hi)" for m in metrics))
    for i, pol in enumerate(policy_order):
        cells = " ".join(f"{point[i, j]:14.2f} ({lo[i, j]:.2f}..{hi[i, j]:.2f})"
                         for j in range(3))
        print(f"{pol:<18} {cells}")

    is_pilot = any("pilot" in str(f).lower() for f in files)
    out = Path(args.out) if args.out else (ROOT / "report" / "figures" / ("pilot_metrics.png" if is_pilot
                                                                          else "metrics_by_policy.png"))
    out.parent.mkdir(parents=True, exist_ok=True)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    x = np.arange(len(policy_order))
    width = 0.26
    colors = ["#c0504d", "#4f81bd", "#9bbb59"]
    fig, ax = plt.subplots(figsize=(9.5, 5.6))
    for j, m in enumerate(metrics):
        err_lo = point[:, j] - lo[:, j]
        err_hi = hi[:, j] - point[:, j]
        ax.bar(x + (j - 1) * width, point[:, j], width, yerr=[err_lo, err_hi],
               color=colors[j], label=m, capsize=3, alpha=0.9)
    ax.set_xticks(x)
    ax.set_xticklabels(policy_order, rotation=15)
    ax.set_ylabel("EUR (per-path cost)")
    ax.set_xlabel("Policy")
    title = args.title or (f"PILOT: Monte Carlo metrics by policy (n_paths={n_paths}, "
                           f"{args.n_boot} paired bootstrap, {int(CI_P*100)}% CI)")
    ax.set_title(title)
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    print(f"[make_figures] wrote {out.resolve()}")


if __name__ == "__main__":
    main()
