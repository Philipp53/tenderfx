"""iv_compare.py - compare pricing-vol sources for a decision horizon, 4000H.

Given decision-date -> award-date pairs, report for each registered source
(scripts/iv_sources.py) the annualised vol and the vol scaled to the horizon
(sqrt(K/252) with K = TARGET business days bid<d<=award, the convention used by
scripts/volatility.py), plus the gap to the realised-vol source in vol POINTS.

CLI:
    python scripts/iv_compare.py                    # demo pairs (see below)
    python scripts/iv_compare.py --pairs FILE       # csv: bid,award[,note]
    python scripts/iv_compare.py --window S E       # all TARGET days S..E,
                                                    # tenors 30/60/90 calendar d
    python scripts/iv_compare.py --csv OUT          # also write the rows
Demo pairs are the demo backtest bids (backtest.py demo_setup): demo-1 won,
demo-2 lost, demo-3 won. The award date is the decision the vol has to cover.
"""

import csv
import math
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "output"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import iv_sources as ivs            # noqa: E402  (registry + sources)
import market_calendar as mc        # noqa: E402  (TARGET business days)

SOURCES = ivs.SOURCES

# --- Constants ---------------------------------------------------------------
TENORS = (30, 60, 90)        # calendar days, for --window mode
DEMO_PAIRS = [
    ("demo-1", date(2026, 1, 5), date(2026, 4, 7)),
    ("demo-2", date(2026, 1, 20), date(2026, 4, 21)),
    ("demo-3", date(2026, 2, 2), date(2026, 5, 4)),
]
# -----------------------------------------------------------------------------


def horizon_scaling(bid, award):
    """(tau_days, K, scale): calendar days, TARGET business days bid<d<=award,
    and sqrt(K/252) - the volatility.py convention for horizon vol."""
    tau_days = (award - bid).days
    k = mc.count_business_days(mc.TARGET, bid, award)
    return tau_days, k, math.sqrt(k / 252.0)


def lookup(source, bid, award):
    """(ann, scaled) for one source; each is None when no data as of bid."""
    tau_days = (award - bid).days
    ann = source.get_ann_iv(bid, tau_days)
    if ann is None:
        return None, None
    _, _, scale = horizon_scaling(bid, award)
    return ann, ann * scale


def fmt(v):
    return "n/a" if v is None else "{0:.4f}".format(v)


def compare_pairs(pairs, out_path=None):
    """Row per (pair, source): ann vol, scaled vol, gap vs realised (vol pts)."""
    rows = []
    print("iv_compare (annualised decimal; gap in vol POINTS vs realised)")
    for note, bid, award in pairs:
        tau, k, scale = horizon_scaling(bid, award)
        header = "  {0} bid {1} award {2} tau {3}d K {4}".format(note, bid, award, tau, k)
        print(header)
        real_ann, _ = lookup(SOURCES["realised"], bid, award)
        for name, src in SOURCES.items():
            if name == "realised":
                continue
            ann, scaled = lookup(src, bid, award)
            if ann is None:
                print("    {0:<14} ann n/a".format(name))
                rows.append({"pair": note, "bid": bid.isoformat(),
                             "award": award.isoformat(), "tau_days": tau,
                             "K_bizdays": k, "source": name,
                             "ann_vol": "", "scaled_vol": "",
                             "gap_vs_realised_volpts": ""})
                continue
            gap = (ann - real_ann) * 100.0 if real_ann is not None else None
            print("    {0:<14} ann {1} scaled {2} gap {3}".format(
                name, fmt(ann), fmt(scaled),
                "n/a" if gap is None else "{0:+.2f}".format(gap)))
            rows.append({"pair": note, "bid": bid.isoformat(),
                         "award": award.isoformat(), "tau_days": tau,
                         "K_bizdays": k, "source": name,
                         "ann_vol": "" if ann is None else "{0:.6f}".format(ann),
                         "scaled_vol": "" if scaled is None else "{0:.6f}".format(scaled),
                         "gap_vs_realised_volpts": "" if gap is None
                         else "{0:.2f}".format(gap)})
    if out_path is not None:
        with open(out_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            for r in rows:
                w.writerow(r)
        print("wrote {0}".format(out_path))


def compare_window(start, end, out_path=None):
    """All TARGET days in [start, end]: ATM 1M/2M/3M (cme_black76) and the
    realised + EVZ 1M at the same decision dates."""
    rows = []
    print("iv_compare window {0} .. {1}".format(start, end))
    for d in mc.TARGET.dates:
        if d < start or d > end:
            continue
        cells = []
        for tau in TENORS:
            v = SOURCES["cme_black76"].get_ann_iv(d, tau)
            cells.append("{0:.4f}".format(v) if v is not None else "n/a")
        real = SOURCES["realised"].get_ann_iv(d, 30)
        evz = SOURCES["evz"].get_ann_iv(d, 30)
        print("  {0}  ATM {1}/{2}/{3}d {4}  realised {5}  evz {6}".format(
            d, cells[0], cells[1], cells[2],
            fmt(real), fmt(evz)))
        rows.append({"date": d.isoformat(),
                     "atm_30d": cells[0], "atm_60d": cells[1],
                     "atm_90d": cells[2],
                     "realised_30d": fmt(real), "evz_30d": fmt(evz)})
    if out_path is not None:
        with open(out_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            for r in rows:
                w.writerow(r)
        print("wrote {0}".format(out_path))


def parse_date(text):
    try:
        return date.fromisoformat(str(text))
    except ValueError:
        sys.exit("error: '{0}' is not a valid date (use YYYY-MM-DD)".format(text))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    pairs_path = None
    window = None
    csv_out = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--pairs":
            pairs_path = argv[i + 1]
            i += 2
        elif a == "--window":
            window = (parse_date(argv[i + 1]), parse_date(argv[i + 2]))
            i += 3
        elif a == "--csv":
            csv_out = OUT_DIR / argv[i + 1]
            i += 2
        else:
            sys.exit("error: unknown option '{0}' "
                     "(use --pairs FILE | --window S E [--csv OUT])".format(a))
    if pairs_path is not None:
        pairs = []
        with open(pairs_path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                pairs.append((r.get("note", "pair"), parse_date(r["bid"]),
                              parse_date(r["award"])))
        compare_pairs(pairs, csv_out)
    elif window is not None:
        compare_window(window[0], window[1], csv_out)
    else:
        compare_pairs(DEMO_PAIRS, csv_out)


if __name__ == "__main__":
    main()
