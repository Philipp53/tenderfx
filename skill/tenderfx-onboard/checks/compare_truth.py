# -*- coding: utf-8 -*-
"""compare_truth.py - score an agent's conversion against the answer key.

    python checks/compare_truth.py <out>/timeline.csv <answer_key>/messy_truth.csv

Prints PASS/FAIL per field (row count, contracts + dates, USD amounts, outcomes,
award dates, bidder counts). Exit 0 iff all match.
"""

import sys

import pandas as pd


def main(tl, tr):
    t = pd.read_csv(tl, dtype={"ccsj": str, "award_date": str})
    truth = pd.read_csv(tr, dtype={"ccsj": str, "award_date": str})
    m = truth.merge(t, on=["ccsj", "letting_date"], how="left", suffixes=("_true", ""))
    rel = (m.bid_total - m.bid_total_true).abs() / m.bid_total_true
    res = [
        ("row count", len(t) == len(truth), f"{len(t)} vs {len(truth)}"),
        ("every bid found (contract + letting date)", m.bid_total.notna().all(),
         f"{int(m.bid_total.isna().sum())} missing"),
        ("USD amounts (EUR rows within 0.001%)", (rel < 1e-5).all(), f"max rel err {rel.max():.1e}"),
        ("outcomes", (m.award_status == m.award_status_true).all(),
         f"{int((m.award_status != m.award_status_true).sum())} differ"),
        ("award dates", (m.award_date.fillna("") == m.award_date_true.fillna("")).all(),
         f"{int((m.award_date.fillna('') != m.award_date_true.fillna('')).sum())} differ"),
        ("bidder counts", (pd.to_numeric(m.n_bidders) == m.n_bidders_true).all(), ""),
    ]
    for name, ok, d in res:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}  {d}")
    ok = all(r[1] for r in res)
    print(f"\n{sum(r[1] for r in res)}/{len(res)} match - {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
