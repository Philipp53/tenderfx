# -*- coding: utf-8 -*-
"""make_messy_sample.py - turn one TxDOT vendor's clean rows into a realistic messy
company export (the kind of file a treasury or bid team actually keeps), so the
onboarding skill can be tested against a known answer.

Messiness planted on purpose:
  * German column names and labels, column order shuffled, extra irrelevant columns
  * dates as dd.mm.yyyy, '7 Oct 2026' text and Excel serial numbers
  * ~30% of amounts stored in EUR with decimal comma ('1.034.567,12'), the rest 'USD 1,118,074.05'
  * outcomes as Zuschlag / Absage / won / LOST / offen / aufgehoben
  * one blank row, one exact duplicate, one 'Summe' total row
  * three broken rows: unparseable date, negative amount, unknown outcome 'vielleicht'

Usage: python checks/make_messy_sample.py [--vendor NAME] [--out examples/] [--blind]
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

SKILL_ROOT = Path(__file__).resolve().parent.parent
HEDGE_DATA = SKILL_ROOT.parent / "tenderfx-hedge" / "data"
VENDOR = "CROSS PLUS CONSTRUCTION, LLC"
WIN_START, WIN_END = "2024-09-06", "2026-09-30"

LAB = {"WON": ["Zuschlag", "won", "Zuschlag erhalten"], "LOST": ["Absage", "LOST", "verloren"],
       "REJECTED": ["aufgehoben"], "CENSORED": ["offen"], "UNMATCHED": ["offen"]}
EXPECT = {"WON": "WON", "LOST": "LOST", "REJECTED": "REJECTED",
          "CENSORED": "CENSORED", "UNMATCHED": "CENSORED"}


def _de(x):
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def build(vendor=VENDOR, seed=7):
    rng = np.random.default_rng(seed)
    t = pd.read_csv(HEDGE_DATA / "tender_timeline.csv", dtype={"ccsj": str})
    t = t[t.bid_total.fillna(0) > 0]
    nb = t.groupby("ccsj").size()
    c = t[(t.vendor == vendor) & (t.letting_date >= WIN_START) & (t.letting_date <= WIN_END)].copy()
    c = c.sort_values(["letting_date", "ccsj"]).reset_index(drop=True)
    c["nb"] = c.ccsj.map(nb)
    fx = pd.read_csv(HEDGE_DATA / "eurofxref-hist.csv", usecols=["Date", "USD"])
    fx["Date"] = pd.to_datetime(fx.Date)
    fx = fx.sort_values("Date").set_index("Date").USD

    rows, truth = [], []
    for _, r in c.iterrows():
        L = pd.Timestamp(r.letting_date)
        k = rng.integers(3)
        let_s = [L.strftime("%d.%m.%Y"), f"{L.day} {L.strftime('%b %Y')}",
                 str((L - pd.Timestamp("1899-12-30")).days)][k]
        eur = rng.random() < 0.3
        usd_per_eur = fx.loc[:L].iloc[-1]
        if eur:
            amt_s, ccy = _de(r.bid_total / usd_per_eur), "EUR"
            est_s = "" if pd.isna(r.engineer_estimate) else _de(r.engineer_estimate / usd_per_eur)
        else:
            amt_s, ccy = f"USD {r.bid_total:,.2f}", "USD"
            est_s = "" if pd.isna(r.engineer_estimate) else f"{r.engineer_estimate:,.2f}"
        ad = "" if pd.isna(r.award_date) else pd.Timestamp(r.award_date).strftime("%d.%m.%Y")
        rows.append({"Projekt": r.project_name, "Datum Angebot": let_s,
                     "Ausschreibung Nr.": r.ccsj, "Währung": ccy, "Angebotssumme": amt_s,
                     "Kostenschätzung AG": est_s, "Ergebnis": rng.choice(LAB[r.award_status]),
                     "Entscheidungsdatum": ad, "Anzahl Bieter": f"{int(r.nb)} Bieter",
                     "Region": r.county, "Kategorie": r.project_type,
                     "Bearbeiter": rng.choice(["MK", "JS", "PR"]), "Bemerkung": ""})
        truth.append({"ccsj": r.ccsj, "letting_date": L.date().isoformat(),
                      "bid_total": r.bid_total, "eur": eur,
                      "award_status": EXPECT[r.award_status],
                      "award_date": "" if pd.isna(r.award_date) else str(r.award_date)[:10],
                      "n_bidders": int(r.nb)})
    df = pd.DataFrame(rows)
    blank = {k: "" for k in df.columns}
    bad = [dict(rows[0], **{"Ausschreibung Nr.": "BAD-DATE", "Datum Angebot": "31.02.2025"}),
           dict(rows[1], **{"Ausschreibung Nr.": "BAD-AMT", "Angebotssumme": "-12.500,00"}),
           dict(rows[2], **{"Ausschreibung Nr.": "BAD-OUTCOME", "Ergebnis": "vielleicht"})]
    total = dict(blank, **{"Ausschreibung Nr.": "Summe", "Angebotssumme": "see sheet"})
    mid = len(df) // 2
    df = pd.concat([df.iloc[:mid], pd.DataFrame([blank, rows[5]]), df.iloc[mid:],
                    pd.DataFrame(bad + [total])], ignore_index=True)
    return df, pd.DataFrame(truth)


MAPPING = {
    "company": VENDOR,
    "columns": {"contract_id": "Ausschreibung Nr.", "letting_date": "Datum Angebot",
                "bid_amount": "Angebotssumme", "currency": "Währung", "outcome": "Ergebnis",
                "award_date": "Entscheidungsdatum", "n_bidders": "Anzahl Bieter",
                "estimate": "Kostenschätzung AG", "project_name": "Projekt",
                "project_type": "Kategorie", "county": "Region"},
    "dayfirst": True, "decimal_comma": True, "default_currency": "USD", "amount_unit": 1,
    "outcome_map": {"Zuschlag erhalten": "WON"},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vendor", default=VENDOR)
    ap.add_argument("--out", default=str(SKILL_ROOT / "examples"))
    ap.add_argument("--blind", action="store_true",
                    help="put truth + mapping in <out>/_answer_key/ (for a fresh agent test)")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    df, truth = build(a.vendor)
    df.to_csv(out / "messy_bid_history.csv", index=False, sep=";", encoding="utf-8")
    try:
        df.to_excel(out / "messy_bid_history.xlsx", index=False)
    except Exception as e:  # noqa: BLE001
        print("xlsx skipped:", e)
    key = out / "_answer_key" if a.blind else out
    key.mkdir(parents=True, exist_ok=True)
    truth.to_csv(key / "messy_truth.csv", index=False)
    (key / "messy_mapping.json").write_text(json.dumps(dict(MAPPING, company=a.vendor),
                                                       indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(df)} rows -> {out}")


if __name__ == "__main__":
    main()
