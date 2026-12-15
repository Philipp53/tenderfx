# -*- coding: utf-8 -*-
"""run_thirds.py - T1 train / T2 tune / T3 test on an onboarded company history.

Re-uses the unchanged thirds pipeline (tenderfx-hedge/scripts/winprob_model.py):
same features, same embargo, same model grid, same outputs. Only the data loader
is swapped so it reads the converted timeline instead of the shipped TxDOT file,
and the number of bidders comes from the company's `n_bidders` column (the
company only knows its own bid rows, not every competitor's).

Usage
    python scripts/run_thirds.py output/onboard/acme/timeline.csv --out output/onboard/acme/thirds
    # few own bids? pool them with the shipped public TxDOT timeline:
    python scripts/run_thirds.py output/onboard/acme/timeline.csv --pool-public --out ...

Writes everything winprob_model.main() writes (split.json, winprob_model.json,
scores.csv, calibration_T2/T3.csv, per_company_T3.csv, reliability.png) plus
company_T3.md: the frozen model scored once on the company's own T3 bids.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SKILL_ROOT = Path(__file__).resolve().parent.parent
HEDGE = SKILL_ROOT.parent / "tenderfx-hedge"
for cand in (HEDGE / "scripts", SKILL_ROOT.parent.parent / "scripts"):
    if (cand / "winprob_model.py").exists():
        sys.path.insert(0, str(cand))
        break
import winprob_model as wm  # noqa: E402


def make_loader(path, pool_public, nb_default):
    def load(_path=None):
        t = pd.read_csv(path, parse_dates=["letting_date", "award_date"])
        company = set(t.vendor.unique())
        t["is_company"] = True
        if pool_public:
            pub = pd.read_csv(HEDGE / "data" / "tender_timeline.csv",
                              parse_dates=["letting_date", "award_date"])
            pub = pub[~pub.vendor.isin(company)]          # avoid double rows if names clash
            pub["is_company"] = False
            pub["n_bidders"] = np.nan
            t = pd.concat([t, pub], ignore_index=True)
        t = t[t.bid_total.fillna(0) > 0].copy()
        rows_per = t.groupby("ccsj").ccsj.transform("size").astype(float)
        nb = pd.to_numeric(t.get("n_bidders"), errors="coerce")
        # company rows: stated n_bidders, else default; public rows: count of bid rows
        t["nb"] = np.where(t.is_company, nb.fillna(nb_default), rows_per)
        t["nb"] = t.nb.clip(lower=1)
        t = t[(t.letting_date >= wm.WIN_START) & (t.letting_date <= wm.WIN_END)].copy()
        t["resolved"] = t.award_status.isin(["WON", "LOST"])
        t["won"] = (t.award_status == "WON").astype(float)
        t["eff_award"] = t.award_date.fillna(t.letting_date + pd.offsets.BDay(wm._delay()))
        return t.reset_index(drop=True)
    return load


def company_t3(load, out):
    """Frozen model scored once on the company's own T3 bids (nothing tuned here)."""
    m = json.loads((out / "winprob_model.json").read_text())
    sp = m["split"]
    t = load()
    b1, b2 = pd.Timestamp(sp["T2"][0]), pd.Timestamp(sp["T3"][0])
    t["third"] = wm.third_of(t.letting_date.values, b1, b2)
    t = wm.add_history(t, m["base_rate"])
    te = t[(t.third == 3) & t.resolved & t.is_company]
    lines = ["# Company T3 test (frozen model, scored once)", "",
             f"Split: T1 {sp['T1'][0]}..{sp['T1'][1]}, T2 {sp['T2'][0]}..{sp['T2'][1]}, "
             f"T3 {sp['T3'][0]}..{sp['T3'][1]}", ""]
    if te.empty:
        lines.append("No resolved company bids in T3 - nothing to score.")
    else:
        y, a = te.won.values, te.bid_total.values
        p_m = wm.predict_logit(m, te[m["features"]].values)
        rows = [("M0 1/n_bidders", wm.scores(y, 1 / te.nb.values, a)),
                ("M2 frozen logistic", wm.scores(y, p_m, a))]
        lines += [f"Resolved company bids in T3: {len(te)}, wins: {int(y.sum())}", "",
                  "| model | Brier | log-loss | predicted win rate | actual win rate | "
                  "predicted won volume share | actual won volume share |",
                  "|---|---|---|---|---|---|---|"]
        for name, s in rows:
            lines.append(f"| {name} | {s['brier']:.4f} | {s['logloss']:.4f} | "
                         f"{s['pred_win_rate']:.3f} | {s['act_win_rate']:.3f} | "
                         f"{s['pred_won_volume_share']:.3f} | {s['act_won_volume_share']:.3f} |")
        lines += ["", "Lower Brier / log-loss is better. If the logistic model does not beat "
                  "1/n_bidders here, do not use it for hedging this company (see SKILL.md)."]
    (out / "company_T3.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


def main(argv=None):
    ap = argparse.ArgumentParser(description="T1/T2/T3 split on an onboarded timeline")
    ap.add_argument("timeline", help="timeline.csv written by onboard.py")
    ap.add_argument("--out", default=None, help="default: <timeline dir>/thirds")
    ap.add_argument("--pool-public", action="store_true",
                    help="add the shipped public TxDOT bids (other vendors) to T1/T2/T3")
    ap.add_argument("--nb-default", type=float, default=4.0,
                    help="bidders per tender where the company did not record it (default 4)")
    a = ap.parse_args(argv)

    path = Path(a.timeline)
    own = pd.read_csv(path, parse_dates=["letting_date"])
    out = Path(a.out) if a.out else path.parent / "thirds"
    # window = the company's own history (public rows are cut to it)
    wm.WIN_START = str(own.letting_date.min().date())
    wm.WIN_END = str(own.letting_date.max().date())
    wm.OUT = out
    wm.load = make_loader(path, a.pool_public, a.nb_default)
    print(f"window {wm.WIN_START}..{wm.WIN_END}, pool_public={a.pool_public}, out={out}")
    try:
        wm.main()
    except Exception as e:                     # noqa: BLE001
        # typical cause: too few resolved bids / wins per third for the logistic fit or plots
        print(f"\nFAIL thirds pipeline: {type(e).__name__}: {e}\n"
              "Check V9 in validation.md; try --pool-public.")
        return 1
    company_t3(wm.load, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
