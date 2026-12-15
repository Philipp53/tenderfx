"""iv_compare_chart.py - report figure: CME 6E 30d ATM implied vol vs 60d realised vs EVZ.

Inputs (read-only): newest output/iv_termstructure_*.csv, data/eurofxref-hist.csv,
data/EVZCLS.csv (frozen at 2025-03-11; shown only on the live overlap).
Outputs: output/iv_compare/iv_vs_realised_evz.csv and .png, plus summary.txt.
30d IV = linear interpolation in days_to_expiry of the ATM IVs on each date.
Realised = 60-business-day stdev of daily log returns x sqrt(252), like scripts/volatility.py.
Run: python scripts/iv_compare_chart.py   (numpy/pandas/matplotlib only)
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output" / "iv_compare"
START, END = "2024-09-06", "2026-09-30"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ts_path = sorted((ROOT / "output").glob("iv_termstructure_*.csv"))[-1]
    ts = pd.read_csv(ts_path, parse_dates=["date"])
    n_raw = len(ts)
    # same data-quality filter as iv_sources.qc_filter (feeds option pricing)
    ts = ts[(ts.n_strikes_used >= 10) & (ts.days_to_expiry >= 7)
            & ts.iv_atm.between(0.01, 0.30)]
    iv30 = {}
    for d, g in ts.groupby("date"):
        g = g.sort_values("days_to_expiry")
        iv30[d] = float(np.interp(30, g.days_to_expiry, g.iv_atm))
    iv = pd.Series(iv30, name="iv30_cme").sort_index()

    fx = pd.read_csv(ROOT / "data" / "eurofxref-hist.csv", usecols=["Date", "USD"],
                     parse_dates=["Date"]).dropna().set_index("Date").USD.sort_index()
    rv = (np.log(fx).diff().rolling(60).std() * np.sqrt(252)).rename("realised60")

    e = pd.read_csv(ROOT / "data" / "EVZCLS.csv")
    e.columns = ["date", "evz"]
    e["date"] = pd.to_datetime(e.date)
    e["evz"] = pd.to_numeric(e.evz, errors="coerce") / 100
    evz = e.dropna().set_index("date").evz

    df = pd.concat([iv, rv.reindex(iv.index, method="ffill"),
                    evz.reindex(iv.index)], axis=1)
    df.columns = ["iv30_cme", "realised60", "evz"]
    df = df.loc[START:END]
    df["iv_minus_realised_pts"] = (df.iv30_cme - df.realised60) * 100
    df.index.name = "date"
    df.round(6).to_csv(OUT / "iv_vs_realised_evz.csv")

    gap = df.iv_minus_realised_pts.dropna()
    ov = df.dropna(subset=["evz"])
    lines = [
        f"source: {ts_path.name}; dates {len(df)} ({df.index.min().date()}..{df.index.max().date()}); "
        f"QC filter kept {len(ts)}/{n_raw} term-structure rows (>=10 strikes, >=7d, IV 1-30%)",
        f"IV30 mean {df.iv30_cme.mean()*100:.2f}%, range {df.iv30_cme.min()*100:.2f}-{df.iv30_cme.max()*100:.2f}%",
        f"IV - realised60: mean {gap.mean():+.2f} pts, median {gap.median():+.2f} pts",
        f"EVZ overlap n={len(ov)}: median IV-EVZ {((ov.iv30_cme-ov.evz)*100).median():+.2f} pts, "
        f"level corr {ov.iv30_cme.corr(ov.evz):.2f}, daily-change corr {ov.iv30_cme.diff().corr(ov.evz.diff()):.2f}",
        f"days with |dIV30| > 1.5 pts: {(df.iv30_cme.diff().abs() > 0.015).sum()}",
        "note: the earlier iv_compare EVZ gap of +5.4..+6.1 pts came from a stale EVZ "
        "value (frozen 2025-03-11, 10.68%) used for 2026 dates; fixed in iv_sources.py "
        "(EVZ returns None after its last observation).",
    ]
    (OUT / "summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (a, b) = plt.subplots(2, 1, figsize=(10, 6.2), sharex=True,
                               gridspec_kw={"height_ratios": [3, 1.3]})
    a.plot(df.index, df.iv30_cme * 100, color="#1f6fd6", lw=1.6, label="CME 6E 30d ATM implied vol (Black-76)")
    a.plot(df.index, df.realised60 * 100, color="#e07b00", lw=2, label="realised vol, 60 days")
    a.plot(df.index, df.evz * 100, color="#1f9d55", lw=1.6, ls="--", label="CBOE EVZ (ends 2025-03-11)")
    a.set_ylabel("annualised vol (%)")
    a.set_title("EUR/USD implied vs realised volatility, project window")
    a.legend(fontsize=8, loc="upper right")
    a.grid(alpha=.3)
    b.bar(gap.index, gap.values, width=1.0,
          color=np.where(gap.values >= 0, "#1f6fd6", "#e07b00"), alpha=.6)
    b.axhline(0, color="k", lw=.8)
    b.axhline(gap.mean(), color="#0b3d91", lw=1, ls=":", label=f"mean {gap.mean():+.2f} pts")
    b.set_ylabel("IV - realised (pts)")
    b.legend(fontsize=8, loc="upper right")
    b.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(OUT / "iv_vs_realised_evz.png", dpi=150)


if __name__ == "__main__":
    main()
