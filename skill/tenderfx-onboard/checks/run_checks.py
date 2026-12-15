# -*- coding: utf-8 -*-
"""run_checks.py - acceptance checks for the tenderfx-onboard skill.

    python checks/run_checks.py            # all checks incl. a T1/T2/T3 run (~1 min)
    python checks/run_checks.py --fast     # skip the thirds run

(a) parser unit tests: amounts, dates, outcomes (known answers)
(b) round trip: messy German export built from real TxDOT rows of one vendor ->
    onboard.py -> every valid row matches the original (contract, date, USD amount,
    outcome, award date, bidders); the 3 planted broken rows + total row are rejected;
    the duplicate is dropped; CSV and XLSX give the same result
(c) negative test: a mapping with an inverted outcome / missing column must WARN / FAIL
(d) thirds: run_thirds.py on the converted file writes the frozen model + company_T3.md
Exit code 0 iff every check passes.
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "checks"))
import onboard as ob                 # noqa: E402
import make_messy_sample as ms       # noqa: E402

RES = []


def check(name, ok, detail=""):
    RES.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))


def unit_tests():
    amts = [("USD 1,118,074.05", None, 1118074.05), ("1.034.567,12", True, 1034567.12),
            ("€ 2.500,5", None, 2500.5), ("1.2m", None, 1.2e6), ("850k", None, 850000.0),
            ("(500)", None, -500.0), ("1,234", True, 1.234), ("12.345", True, 12345.0),
            ("", None, np.nan), ("n/a", None, np.nan)]
    for s, dc, exp in amts:
        got = ob.parse_amount(s, dc)
        ok = (np.isnan(exp) and np.isnan(got)) or abs(got - exp) < 1e-6
        check(f"amount '{s}' (decimal_comma={dc}) -> {exp}", ok, f"got {got}")
    dates = [("07.10.2026", True, "2026-10-07"), ("10/07/2026", False, "2026-10-07"),
             ("2026-10-07", True, "2026-10-07"), ("7 Oct 2026", True, "2026-10-07"),
             ("46302", True, "2026-10-07"), ("31.02.2025", True, "NaT")]
    for s, df_, exp in dates:
        got = ob.parse_date(s, df_)
        check(f"date '{s}' -> {exp}", str(got.date() if not pd.isna(got) else "NaT") == exp, f"got {got}")
    for s, exp in [("Zuschlag", "WON"), ("LOST", "LOST"), ("offen", "CENSORED"),
                   ("aufgehoben", "REJECTED"), ("vielleicht", None), ("1", "WON")]:
        check(f"outcome '{s}' -> {exp}", ob.map_outcome(s, {}) == exp)


def round_trip(tmp):
    df, truth = ms.build()
    src = tmp / "messy.csv"
    df.to_csv(src, index=False, sep=";", encoding="utf-8")
    t, rj, checks = ob.convert(ob.read_any(src), ms.MAPPING)
    st = {c["id"]: c["status"] for c in checks}
    check("no FAIL in validation", "FAIL" not in st.values(), str(st))
    rej = set(rj["Ausschreibung Nr."]) if len(rj) else set()
    check("planted broken rows rejected", rej == {"BAD-DATE", "BAD-AMT", "BAD-OUTCOME", "Summe"}, str(rej))
    check("duplicate detected and dropped (V3 WARN)", st.get("V3") == "WARN")
    check("row count = original rows", len(t) == len(truth), f"{len(t)} vs {len(truth)}")
    m = truth.merge(t, on=["ccsj", "letting_date"], how="left", suffixes=("_true", ""))
    check("every original bid found (contract + letting date)", m.bid_total.notna().all(),
          f"missing {int(m.bid_total.isna().sum())}")
    err = (m.bid_total - m.bid_total_true).abs() / m.bid_total_true
    check("USD rows exact to the cent", (err[~m.eur] < 1e-9).all() and
          ((m.bid_total - m.bid_total_true).abs()[~m.eur] <= 0.011).all())
    check("EUR rows back to USD within 0.001% (ECB fixing, cent rounding)", (err[m.eur] < 1e-5).all(),
          f"max rel err {err[m.eur].max():.2e}")
    check("outcomes identical", (m.award_status == m.award_status_true).all(),
          str(m[m.award_status != m.award_status_true][["ccsj", "award_status", "award_status_true"]].head()))
    ad_t = m.award_date_true.fillna("").astype(str)
    ad = m.award_date.fillna("").astype(str)
    check("award dates identical", (ad == ad_t).all(), f"{int((ad != ad_t).sum())} differ")
    check("n_bidders identical", (pd.to_numeric(m.n_bidders) == m.n_bidders_true).all())
    # xlsx path gives the same rows
    try:
        x = tmp / "messy.xlsx"
        df.to_excel(x, index=False)
        t2, _, _ = ob.convert(ob.read_any(x), ms.MAPPING)
        check("XLSX input gives the same timeline as CSV",
              t2[["ccsj", "letting_date", "bid_total", "award_status"]].equals(
                  t[["ccsj", "letting_date", "bid_total", "award_status"]]))
    except ImportError:
        print("[SKIP] XLSX (openpyxl not installed)")
    return src


def negative(src):
    df = ob.read_any(src)
    inv = dict(ms.MAPPING, outcome_map={"Absage": "WON", "verloren": "WON", "LOST": "WON"})
    _, _, c = ob.convert(df, inv)
    check("inverted outcome mapping is flagged (V6 WARN)",
          {x["id"]: x["status"] for x in c}.get("V6") == "WARN")
    broken = json.loads(json.dumps(ms.MAPPING))
    del broken["columns"]["outcome"]
    t, _, c = ob.convert(df, broken)
    check("missing required column -> FAIL, no output", t is None and c[0]["status"] == "FAIL")


def free_text():
    """The agent's transcription of examples/free_text_bids.txt must convert cleanly."""
    ex = ROOT / "examples"
    mp = json.loads((ex / "free_text_mapping.json").read_text(encoding="utf-8"))
    t, rj, c = ob.convert(ob.read_any(ex / "free_text_expected.csv"), mp)
    check("free-text example: 5 bids, none rejected", t is not None and len(t) == 5 and len(rj) == 0)
    if t is not None and len(t) == 5:
        check("free-text example: outcomes", list(t.award_status) ==
              ["WON", "LOST", "CENSORED", "REJECTED", "LOST"], str(list(t.award_status)))
        check("free-text example: amounts 4.2m / 760k / 395,000 parsed",
              list(t.bid_total.iloc[[0, 3, 4]]) == [4200000.0, 760000.0, 395000.0])
        check("free-text example: EUR 2.350.000,00 converted at ECB fixing",
              t.bid_currency.iloc[2] == "EUR" and 2.4e6 < t.bid_total.iloc[2] < 2.8e6,
              f"{t.bid_total.iloc[2]:,.2f} USD")


def thirds(src, tmp):
    import subprocess
    out = tmp / "acme"
    mp = tmp / "map.json"
    mp.write_text(json.dumps(ms.MAPPING, ensure_ascii=False), encoding="utf-8")
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "onboard.py"), str(src),
                        "--mapping", str(mp), "--out", str(out)], capture_output=True, text=True)
    check("onboard.py CLI exit 0", r.returncode == 0, r.stdout[-300:] + r.stderr[-300:])
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_thirds.py"),
                        str(out / "timeline.csv")], capture_output=True, text=True)
    check("run_thirds.py exit 0", r.returncode == 0, (r.stdout + r.stderr)[-600:])
    files = ["split.json", "winprob_model.json", "scores.csv", "company_T3.md"]
    have = [f for f in files if (out / "thirds" / f).exists()]
    check("thirds outputs written", have == files, str(have))
    if (out / "thirds" / "split.json").exists():
        sp = json.loads((out / "thirds" / "split.json").read_text())
        check("T1 < T2 < T3, no overlap", sp["T1"][1] < sp["T2"][0] <= sp["T2"][1] < sp["T3"][0],
              f"{sp['T1']} {sp['T2']} {sp['T3']}")


def main():
    fast = "--fast" in sys.argv
    tmp = Path(tempfile.mkdtemp(prefix="onboard_checks_"))
    try:
        unit_tests()
        src = round_trip(tmp)
        negative(src)
        free_text()
        if not fast:
            thirds(src, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    n_ok = sum(RES)
    print(f"\n{n_ok}/{len(RES)} checks passed - {'PASS' if n_ok == len(RES) else 'FAIL'}")
    sys.exit(0 if n_ok == len(RES) else 1)


if __name__ == "__main__":
    main()
