"""winprob_model.py - "thirds" split: train / tune / test the win-probability model.

Idea (Philipp, 2026-12-14): treat the data like a company that deploys the tool.
  T1 (first third of letting dates)  : training   - fit the win-probability model
  T2 (second third)                  : tuning     - calibration check, pick model/params
  T3 (last third)                    : test       - frozen model, touched once

Leakage rules
  * Features only use information available on the letting date L:
    own bid, engineer's estimate, number of bidders, project type, and the
    company's own record of outcomes whose known label date (award_date, else letting + p50 delay) < L.
    bid_rank / low_bidder_flag are NEVER used (Philipp's proof-of-concept
    framing: tender outcome treated as unknown until award).
  * Embargo: a model fitted for period k only uses outcomes with
    eff_award < start of period k (labels of late T1 bids arrive in T2).
  * T3 is scored once with the frozen model (refit on T1+T2 labels known
    before the T3 start). Nothing is tuned on T3.

Models compared on T2
  M0  p = 1 / n_bidders
  M1  current walk-forward shrinkage  p = (w + k p0)/(n + k), k in grid
  M2  pooled logistic regression (numpy IRLS, L2 ridge), features below

Outputs (output/thirds/):
  split.json, winprob_model.json (frozen M2 coefficients used in T3),
  calibration_T2.csv, calibration_T3.csv, scores.csv, reliability.png,
  per_company_T3.csv (predicted vs actual won volume), README.md

Run:  python scripts/winprob_model.py
Use the frozen model in company_data.build_events / montecarlo:
      set TENDERFX_WINPROB=output/thirds/winprob_model.json   (Windows: set ...)
Numpy/pandas/matplotlib only (no scipy/sklearn needed).
"""

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
TIMELINE = ROOT / "data" / "tender_timeline.csv"
OUT = ROOT / "output" / "thirds"
WIN_START, WIN_END = "2024-09-06", "2026-09-30"   # locked project window
FEATURES = ["log_nb", "log_ratio", "maint", "log_amt", "hist_logit", "log_hist_n"]
HIST_K = 5.0          # shrinkage for the history feature only (not tuned)


# ---------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------

def load(path=TIMELINE):
    t = pd.read_csv(path, parse_dates=["letting_date", "award_date"])
    t = t[t.bid_total.fillna(0) > 0].copy()
    nb = t.groupby("ccsj").size()                 # bidders per contract (public at L)
    t["nb"] = t.ccsj.map(nb).astype(float)
    t = t[(t.letting_date >= WIN_START) & (t.letting_date <= WIN_END)].copy()
    # About half of WON/LOST rows have no award_date (mostly late lettings).
    # Same rule as company_data.build_events: expected award = letting + p50
    # delay in business days. `eff_award` is when the label becomes known.
    t["resolved"] = t.award_status.isin(["WON", "LOST"])
    t["won"] = (t.award_status == "WON").astype(float)
    t["eff_award"] = t.award_date.fillna(t.letting_date + pd.offsets.BDay(_delay()))
    return t.reset_index(drop=True)


def _delay():
    try:
        d = pd.read_csv(ROOT / "data" / "timing_distribution.csv")
        return int(float(d.loc[d.let_month.astype(str) == "ALL", "p50"].iloc[0]))
    except Exception:                                   # noqa: BLE001
        return 35


def split_dates(t):
    """Cut the letting days into three equal-count thirds."""
    d = np.sort(t.letting_date.unique())
    b1, b2 = pd.Timestamp(d[len(d) // 3]), pd.Timestamp(d[2 * len(d) // 3])
    return b1, b2


def third_of(dates, b1, b2):
    return np.where(dates < b1, 1, np.where(dates < b2, 2, 3))


def _hist(t, col, only_dated):
    """wins / resolved bids of the same company whose label is known before L."""
    hw, hn = np.zeros(len(t)), np.zeros(len(t))
    for v, g in t.groupby("vendor"):
        r = g[g.resolved & (g.award_date.notna() if only_dated else True)]
        r = r.sort_values(col)
        ad = r[col].values
        cw = np.concatenate([[0.0], np.cumsum(r.won.values)])
        for i, L in zip(g.index, g.letting_date.values):
            k = np.searchsorted(ad, L, side="left")      # strictly before L
            hw[i], hn[i] = cw[k], k
    return hw, hn


def add_history(t, base_rate):
    """Company's own record known on L.
    hist_*     : all WON/LOST bids, label known at eff_award (used by M2)
    cur_hist_* : exactly what company_data.build_events uses today - only rows
                 WITH an award_date (drops ~half the outcomes)."""
    hist_w, hist_n = _hist(t, "eff_award", False)
    t["hist_w"], t["hist_n"] = hist_w, hist_n
    t["cur_hist_w"], t["cur_hist_n"] = _hist(t, "award_date", True)
    p = (hist_w + HIST_K * base_rate) / (hist_n + HIST_K)
    t["hist_logit"] = np.log(p / (1 - p))
    t["log_hist_n"] = np.log1p(hist_n)
    ratio = (t.bid_total / t.engineer_estimate).clip(0.3, 3.0).fillna(1.0)
    t["log_ratio"] = np.log(ratio)
    t["log_nb"] = np.log(t.nb)
    t["maint"] = (t.project_type == "Maintenance").astype(float)
    t["log_amt"] = np.log(t.bid_total)
    return t


# ---------------------------------------------------------------------------
# models
# ---------------------------------------------------------------------------

def fit_logit(X, y, lam=1.0, iters=50):
    """L2-penalised logistic regression via IRLS (intercept not penalised)."""
    mu, sd = X.mean(0), X.std(0) + 1e-12
    Z = np.column_stack([np.ones(len(X)), (X - mu) / sd])
    w = np.zeros(Z.shape[1])
    P = lam * np.eye(Z.shape[1]); P[0, 0] = 0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-Z @ w))
        W = p * (1 - p) + 1e-9
        g = Z.T @ (p - y) + P @ w
        H = (Z * W[:, None]).T @ Z + P
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return {"features": FEATURES, "mu": mu.tolist(), "sd": sd.tolist(),
            "coef": w.tolist(), "lam": lam}


def predict_logit(m, X):
    Z = np.column_stack([np.ones(len(X)), (X - np.array(m["mu"])) / np.array(m["sd"])])
    return 1 / (1 + np.exp(-Z @ np.array(m["coef"])))


def p_shrink(t, k, current=True):
    """M1. current=True reproduces company_data.build_events exactly."""
    p0 = 1.0 / t.nb
    w, n = (t.cur_hist_w, t.cur_hist_n) if current else (t.hist_w, t.hist_n)
    return (w + k * p0) / (n + k)


def clip(p):
    return np.clip(p, 0.01, 0.99)


# ---------------------------------------------------------------------------
# scoring
# ---------------------------------------------------------------------------

def scores(y, p, amt):
    p = clip(np.asarray(p))
    w = amt / amt.sum()
    return {"brier": float(np.mean((p - y) ** 2)),
            "logloss": float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))),
            "pred_win_rate": float(p.mean()), "act_win_rate": float(y.mean()),
            "pred_won_volume_share": float((w * p).sum()),
            "act_won_volume_share": float((w * y).sum())}


def calib_table(y, p, amt, bins=10):
    q = pd.qcut(p, bins, duplicates="drop")
    df = pd.DataFrame({"y": y, "p": p, "amt": amt, "bin": q})
    g = df.groupby("bin", observed=True)
    return pd.DataFrame({
        "n": g.size(),
        "p_mean": g.p.mean(), "win_rate": g.y.mean(),
        "p_vol": g.apply(lambda d: (d.p * d.amt).sum() / d.amt.sum(), include_groups=False),
        "win_vol": g.apply(lambda d: (d.y * d.amt).sum() / d.amt.sum(), include_groups=False),
    }).reset_index()


def predict_table(model_path):
    """{(vendor, ccsj, letting_iso): p} for every bid in the window, using a
    frozen model JSON. Used by company_data.build_events when the env var
    TENDERFX_WINPROB points at the model (opt-in; default code path unchanged)."""
    m = json.loads(Path(model_path).read_text())
    t = add_history(load(), m["base_rate"])
    p = clip(predict_logit(m, t[m["features"]].values))
    return {(v, c, L.date().isoformat()): float(x)
            for v, c, L, x in zip(t.vendor, t.ccsj, t.letting_date, p)}


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    t = load()
    b1, b2 = split_dates(t)
    t["third"] = third_of(t.letting_date.values, b1, b2)
    # pooled base rate from T1 labels only (used for the history prior)
    tr0 = t[(t.third == 1) & t.resolved & (t.eff_award < b1)]
    base = float(tr0.won.mean())
    t = add_history(t, base)
    split = {"T1": [WIN_START, str((b1 - pd.Timedelta(days=1)).date())],
             "T2": [str(b1.date()), str((b2 - pd.Timedelta(days=1)).date())],
             "T3": [str(b2.date()), WIN_END],
             "embargo": "fit for period k uses outcomes with eff_award < start(k)",
             "base_rate_T1": base}
    (OUT / "split.json").write_text(json.dumps(split, indent=2))

    # ---- T1 train / T2 tune --------------------------------------------
    tr = t[(t.third == 1) & t.resolved & (t.eff_award < b1)]
    va = t[(t.third == 2) & t.resolved]
    Xtr, ytr = tr[FEATURES].values, tr.won.values
    Xva, yva, ava = va[FEATURES].values, va.won.values, va.bid_total.values

    rows = []
    rows.append({"model": "M0 1/n", "period": "T2", **scores(yva, 1 / va.nb, ava)})
    best_k, best_b = None, 9
    for k in (1, 2, 5, 10, 20, 50):
        s = scores(yva, p_shrink(va, k), ava)
        rows.append({"model": f"M1 shrink k={k}", "period": "T2", **s})
        if s["brier"] < best_b:
            best_k, best_b = k, s["brier"]
    best_lam, best_lb, fits = None, 9, {}
    for lam in (0.1, 1.0, 10.0, 100.0):
        m = fit_logit(Xtr, ytr, lam)
        fits[lam] = m
        s = scores(yva, predict_logit(m, Xva), ava)
        rows.append({"model": f"M2 logit lam={lam}", "period": "T2", **s})
        if s["brier"] < best_lb:
            best_lam, best_lb = lam, s["brier"]

    # ---- freeze: refit chosen settings on T1+T2 labels known before T3 ----
    tr2 = t[(t.third <= 2) & t.resolved & (t.eff_award < b2)]
    m_final = fit_logit(tr2[FEATURES].values, tr2.won.values, best_lam)
    m_final.update({"hist_k": HIST_K, "base_rate": base, "split": split,
                    "chosen_on_T2": {"logit_lam": best_lam, "shrink_k": best_k},
                    "ratio_clip": [0.3, 3.0], "p_clip": [0.01, 0.99]})
    (OUT / "winprob_model.json").write_text(json.dumps(m_final, indent=2))

    # ---- T3 test, scored once ------------------------------------------
    te = t[(t.third == 3) & t.resolved]
    Xte, yte, ate = te[FEATURES].values, te.won.values, te.bid_total.values
    p_te = {"M0 1/n": 1 / te.nb,
            f"M1 shrink k=5 (current)": p_shrink(te, 5),
            f"M1 shrink k={best_k} (tuned)": p_shrink(te, best_k),
            f"M2 logit lam={best_lam} (frozen)": predict_logit(m_final, Xte)}
    for name, p in p_te.items():
        rows.append({"model": name, "period": "T3", **scores(yte, np.asarray(p), ate)})
    sc = pd.DataFrame(rows)
    sc.to_csv(OUT / "scores.csv", index=False)

    p_va_cur, p_va_new = p_shrink(va, 5).values, predict_logit(fits[best_lam], Xva)
    p_te_cur, p_te_new = p_shrink(te, 5).values, predict_logit(m_final, Xte)
    pd.concat([calib_table(yva, p_va_cur, ava).assign(model="M1 k=5"),
               calib_table(yva, p_va_new, ava).assign(model="M2")]).to_csv(
        OUT / "calibration_T2.csv", index=False)
    pd.concat([calib_table(yte, p_te_cur, ate).assign(model="M1 k=5"),
               calib_table(yte, p_te_new, ate).assign(model="M2")]).to_csv(
        OUT / "calibration_T3.csv", index=False)

    # per-company volume calibration in T3 (the AUSTIN BRIDGE problem)
    te = te.assign(p_cur=p_te_cur, p_new=p_te_new)
    pc = te.groupby("vendor").apply(lambda d: pd.Series({
        "bids": len(d), "act_win_rate": d.won.mean(),
        "act_vol_share": (d.won * d.bid_total).sum() / d.bid_total.sum(),
        "cur_vol_share": (d.p_cur * d.bid_total).sum() / d.bid_total.sum(),
        "new_vol_share": (d.p_new * d.bid_total).sum() / d.bid_total.sum()}),
        include_groups=False)
    pc = pc[pc.bids >= 20].sort_values("bids", ascending=False)
    pc["cur_abs_err"] = (pc.cur_vol_share - pc.act_vol_share).abs()
    pc["new_abs_err"] = (pc.new_vol_share - pc.act_vol_share).abs()
    pc.to_csv(OUT / "per_company_T3.csv")

    _plot(yva, p_va_cur, p_va_new, ava, yte, p_te_cur, p_te_new, ate, pc)
    print(sc.to_string(index=False))
    print("\nsplit", json.dumps(split, indent=1))
    print("chosen on T2: lam", best_lam, "k", best_k)
    print("\nper-company T3 volume calibration (>=20 bids): median abs err",
          "current %.3f  new %.3f" % (pc.cur_abs_err.median(), pc.new_abs_err.median()))
    print("coef", dict(zip(["const"] + FEATURES, np.round(m_final["coef"], 3))))


def _plot(yva, pva0, pva1, ava, yte, pte0, pte1, ate, pc):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.6))
    for a, (y, p0, p1, amt, ttl) in zip(ax[:2], [(yva, pva0, pva1, ava, "T2 tuning"),
                                                (yte, pte0, pte1, ate, "T3 test (frozen)")]):
        for p, lab, c in [(p0, "current shrinkage k=5", "#9aa0a6"), (p1, "logistic model", "#1f6feb")]:
            ct = calib_table(y, p, amt)
            a.plot(ct.p_mean, ct.win_rate, "o-", color=c, label=f"{lab} (by count)")
            a.plot(ct.p_vol, ct.win_vol, "s--", color=c, alpha=.6, label=f"{lab} (by volume)")
        a.plot([0, 1], [0, 1], ":", color="k", lw=1)
        a.set(xlim=(0, 0.8), ylim=(0, 0.8), xlabel="predicted win probability",
              ylabel="realised win rate", title=f"Reliability, {ttl}")
        a.legend(fontsize=7, loc="upper left")
    a = ax[2]
    a.scatter(pc.act_vol_share, pc.cur_vol_share, color="#9aa0a6", label="current k=5", s=18)
    a.scatter(pc.act_vol_share, pc.new_vol_share, color="#1f6feb", label="logistic", s=18)
    m = max(pc[["act_vol_share", "cur_vol_share", "new_vol_share"]].max().max(), .1)
    a.plot([0, m], [0, m], ":", color="k", lw=1)
    a.set(xlabel="actual won share of bid volume", ylabel="predicted won share of bid volume",
          title="Per company, T3 (>= 20 bids)")
    a.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "reliability.png", dpi=140)


if __name__ == "__main__":
    main()
