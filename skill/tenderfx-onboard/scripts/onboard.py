# -*- coding: utf-8 -*-
"""onboard.py - convert a company's own bid history into the TenderFX timeline format.

The agent's job (see SKILL.md) is the judgement part: look at the company's file,
decide which column means what, and write a small mapping JSON. This script is
the deterministic part: it applies the mapping, normalises dates, amounts,
currencies and win/loss outcomes, runs validation checks, and writes

    <out>/timeline.csv     rows in the data/tender_timeline.csv schema (+ n_bidders, provenance)
    <out>/rejects.csv      rows that failed a hard check, with the reason
    <out>/validation.md    PASS / WARN / FAIL table the agent must read before going on
    <out>/validation.json  the same, machine-readable

Usage
    python scripts/onboard.py INPUT --suggest              # show columns + suggested mapping
    python scripts/onboard.py INPUT --mapping map.json --out output/onboard/acme

INPUT may be .csv, .tsv, .txt (delimiter sniffed) or .xlsx/.xls (needs openpyxl).
Exit code: 0 = no FAIL, 1 = at least one FAIL (do not continue to run_thirds.py).
Needs pandas + numpy only (openpyxl for Excel).
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

SKILL_ROOT = Path(__file__).resolve().parent.parent
HEDGE_DATA = SKILL_ROOT.parent / "tenderfx-hedge" / "data"
TODAY = date.today()

# Target schema = data/tender_timeline.csv (22 columns) + 4 onboarding columns.
SCHEMA = ["ccsj", "vendor", "letting_date", "bid_rank", "low_bidder_flag", "bid_total",
          "engineer_estimate", "n_variants", "county", "district", "project_name",
          "project_type", "project_classification", "award_date", "award_source",
          "award_status", "contract_status", "contractor", "contract_number",
          "original_contract_bid_price", "status_hint", "winner_hint"]
EXTRA = ["n_bidders", "bid_currency", "bid_amount_original", "source_row"]

# Canonical fields the mapping can name. required = needed for any use.
FIELDS = {
    "contract_id":  (True,  ["ccsj", "contract", "tender", "tender id", "tender no", "project id",
                             "rfp", "reference", "ref", "ausschreibung", "vergabenummer", "los"]),
    "letting_date": (True,  ["letting date", "letting", "bid date", "submission date", "submitted",
                             "date", "due date", "angebotsdatum", "datum", "abgabe", "submission"]),
    "bid_amount":   (True,  ["bid total", "bid amount", "bid", "price", "our price", "offer",
                             "amount", "value", "angebotssumme", "angebot", "preis", "betrag"]),
    "outcome":      (True,  ["award status", "outcome", "result", "status", "won", "win",
                             "ergebnis", "zuschlag", "entscheidung"]),
    "currency":     (False, ["currency", "curr", "ccy", "waehrung", "währung"]),
    "award_date":   (False, ["award date", "decision date", "notified", "award", "decision",
                             "zuschlagsdatum", "entscheidungsdatum"]),
    "n_bidders":    (False, ["n bidders", "bidders", "number of bidders", "competitors",
                             "no of bidders", "bieter", "anzahl bieter"]),
    "estimate":     (False, ["engineer estimate", "estimate", "client estimate", "budget",
                             "kostenschaetzung", "kostenschätzung", "schaetzung", "schätzung"]),
    "project_name": (False, ["project name", "project", "title", "description", "bezeichnung",
                             "projekt"]),
    "project_type": (False, ["project type", "type", "category", "kategorie", "art"]),
    "county":       (False, ["county", "region", "location", "ort", "standort"]),
    "vendor":       (False, ["vendor", "bidder name", "company", "firma"]),
}

OUTCOMES = {
    "WON": ["won", "win", "w", "awarded", "award", "yes", "y", "1", "true", "success",
            "successful", "zuschlag", "gewonnen", "erhalten", "ja"],
    "LOST": ["lost", "loss", "l", "lose", "no", "n", "0", "false", "not awarded",
             "unsuccessful", "absage", "verloren", "nein", "abgelehnt", "declined"],
    "CENSORED": ["pending", "open", "unknown", "tbd", "awaiting", "", "nan", "none",
                 "offen", "ausstehend", "?"],
    "REJECTED": ["rejected", "cancelled", "canceled", "withdrawn", "annulled", "void",
                 "aufgehoben", "storniert", "zurueckgezogen", "zurückgezogen"],
}


# ---------------------------------------------------------------------------
# reading
# ---------------------------------------------------------------------------

def read_any(path, sheet=None):
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        df = pd.read_excel(p, sheet_name=sheet or 0, dtype=str)
    else:
        raw = p.read_text(encoding="utf-8-sig", errors="replace")
        first = raw.splitlines()[0] if raw else ""
        sep = max([",", ";", "\t", "|"], key=first.count)
        df = pd.read_csv(p, sep=sep, dtype=str, keep_default_na=False, engine="python")
    df.columns = [str(c).strip() for c in df.columns]
    df = df.fillna("")
    df["__row"] = np.arange(2, len(df) + 2)        # 1-based + header = spreadsheet row
    return df


def _norm(s):
    return re.sub(r"[^a-z0-9äöüß ]+", " ", str(s).lower()).strip()


def suggest(df):
    """Name-based first guess. The agent must review it; it is a hint, not a decision."""
    cols = [c for c in df.columns if c != "__row"]
    used, out = set(), {}
    for field, (_, syn) in FIELDS.items():
        best, score = None, 0
        for c in cols:
            if c in used:
                continue
            n = _norm(c)
            for s in syn:
                sc = 3 if n == s else (2 if n.startswith(s) or n.endswith(s) else (1 if s in n.split() else 0))
                if sc > score:
                    best, score = c, sc
        if best:
            out[field] = best
            used.add(best)
    return {"company": "<COMPANY NAME AS IT SHOULD APPEAR>", "columns": out,
            "dayfirst": None, "decimal_comma": None, "default_currency": "USD",
            "amount_unit": 1, "outcome_map": {}}


# ---------------------------------------------------------------------------
# parsing helpers
# ---------------------------------------------------------------------------

_MULT = {"k": 1e3, "m": 1e6, "mm": 1e6, "mio": 1e6, "bn": 1e9, "b": 1e9}


def parse_amount(x, decimal_comma=None):
    """'USD 1,118,074.05' / '€ 1.034.567,12' / '1.2m' / '(500)' -> float or nan."""
    s = str(x).strip().lower()
    if not s:
        return np.nan
    neg = s.startswith("(") and s.endswith(")") or s.startswith("-")
    m = re.search(r"(mio|mm|bn|k|m|b)\.?\s*$", s)
    mult = _MULT[m.group(1)] if m else 1.0
    s = re.sub(r"[^0-9.,]", "", s)
    if not s or not re.search(r"\d", s):
        return np.nan
    if "," in s and "." in s:
        dc = s.rfind(",") > s.rfind(".")
    elif "," in s:
        dc = decimal_comma if decimal_comma is not None else bool(re.search(r",\d{1,2}$", s))
    else:                                    # only dots (or nothing)
        # "1.234.567" or (decimal_comma file) "1.234" -> dots are thousands separators
        dc = s.count(".") > 1 or bool(decimal_comma and re.fullmatch(r"\d{1,3}(\.\d{3})+", s))
    s = s.replace(".", "").replace(",", ".") if dc else s.replace(",", "")
    try:
        v = float(s) * mult
    except ValueError:
        return np.nan
    return -v if neg else v


def parse_date(x, dayfirst):
    s = str(x).strip()
    if not s or s.lower() in ("nan", "none", "-", "n/a"):
        return pd.NaT
    if re.fullmatch(r"\d{5}(\.0)?", s):                       # Excel serial number
        return pd.Timestamp("1899-12-30") + pd.Timedelta(days=int(float(s)))
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}([ T].*)?", s):          # ISO: never dayfirst
        return pd.to_datetime(s[:10], errors="coerce")
    return pd.to_datetime(s, dayfirst=bool(dayfirst), errors="coerce")


def guess_dayfirst(values):
    """True if some date has first number > 12 (dd.mm), False if second > 12."""
    first = second = 0
    for v in values:
        m = re.match(r"\s*(\d{1,2})[./-](\d{1,2})[./-]\d{2,4}", str(v))
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            first += a > 12
            second += b > 12
    if first and not second:
        return True
    if second and not first:
        return False
    return None


def map_outcome(x, extra):
    s = _norm(x)
    for k, v in (extra or {}).items():
        if _norm(k) == s:
            return v.upper()
    for lab, words in OUTCOMES.items():
        if s in words:
            return lab
    return None


def load_fx():
    f = HEDGE_DATA / "eurofxref-hist.csv"
    fx = pd.read_csv(f, na_values=["N/A"]).dropna(axis=1, how="all")
    fx["Date"] = pd.to_datetime(fx["Date"])
    return fx.sort_values("Date").set_index("Date")


def to_usd(amount, ccy, when, fx):
    """ECB reference rates are 'units per 1 EUR'. Use the last fixing on/before `when`."""
    if ccy == "USD" or pd.isna(amount):
        return amount
    if pd.isna(when):
        return np.nan
    row = fx.loc[:when].tail(1)
    if row.empty:
        return np.nan
    usd = row["USD"].iloc[0]
    per_eur = 1.0 if ccy == "EUR" else row[ccy].iloc[0] if ccy in row else np.nan
    return amount / per_eur * usd


# ---------------------------------------------------------------------------
# convert + validate
# ---------------------------------------------------------------------------

def convert(df, mp):
    cols = mp.get("columns", {})
    checks, rejects = [], []

    def chk(cid, name, status, detail):
        checks.append({"id": cid, "check": name, "status": status, "detail": detail})

    missing = [f for f, (req, _) in FIELDS.items() if req and not cols.get(f)]
    bad_cols = [c for c in cols.values() if c and c not in df.columns]
    if missing or bad_cols:
        chk("V1", "required fields mapped to existing columns", "FAIL",
            f"unmapped: {missing}; not in file: {bad_cols}")
        return None, pd.DataFrame(), checks
    chk("V1", "required fields mapped to existing columns", "PASS",
        ", ".join(f"{k}<-'{v}'" for k, v in cols.items() if v))

    g = lambda f: df[cols[f]] if cols.get(f) else pd.Series([""] * len(df), index=df.index)
    company = (mp.get("company") or "").strip()
    vendor = g("vendor").where(g("vendor").str.strip() != "", company) if cols.get("vendor") else pd.Series(company, index=df.index)

    # drop fully empty rows and summary rows silently but count them
    blank = df.drop(columns="__row").apply(lambda r: "".join(r).strip() == "", axis=1)
    total = g("contract_id").str.strip().str.lower().isin(["total", "sum", "summe", "gesamt"])
    for i in df.index[total]:
        rejects.append((i, "summary/total row"))
    keep = ~blank & ~total

    dayfirst = mp.get("dayfirst")
    if dayfirst is None:
        dayfirst = guess_dayfirst(list(g("letting_date")) + list(g("award_date")))
        chk("V2a", "date order (day-first?)", "WARN" if dayfirst is None else "PASS",
            "ambiguous - set 'dayfirst' in mapping" if dayfirst is None else f"auto-detected dayfirst={dayfirst}")
        dayfirst = bool(dayfirst)
    let = g("letting_date").map(lambda x: parse_date(x, dayfirst))
    awd = g("award_date").map(lambda x: parse_date(x, dayfirst))

    unit = float(mp.get("amount_unit", 1) or 1)
    amt = g("bid_amount").map(lambda x: parse_amount(x, mp.get("decimal_comma"))) * unit
    est = g("estimate").map(lambda x: parse_amount(x, mp.get("decimal_comma"))) * unit
    dflt = (mp.get("default_currency") or "USD").upper()
    ccy_raw = g("currency").str.strip().str.upper()
    sym = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY", "CHF": "CHF"}
    ccy = ccy_raw.map(lambda c: sym.get(c, c) if c else "")
    # currency hint inside the amount text if no currency column
    inline = g("bid_amount").str.extract(r"(USD|EUR|GBP|CHF|JPY|€|\$|£)", expand=False).fillna("")
    ccy = ccy.where(ccy != "", inline.map(lambda c: sym.get(c, c)))
    ccy = ccy.where(ccy != "", dflt)

    out = map_outcome
    oc = g("outcome").map(lambda x: out(x, mp.get("outcome_map")))
    nb = pd.to_numeric(g("n_bidders").str.extract(r"(\d+)", expand=False), errors="coerce")

    fx = load_fx()
    known_ccy = set(fx.columns) | {"EUR", "USD"}

    for i in df.index[keep]:
        r = []
        if pd.isna(let[i]):
            r.append(f"letting_date unparseable: '{g('letting_date')[i]}'")
        elif let[i].date() > TODAY:
            r.append(f"letting_date in the future: {let[i].date()}")
        if not str(g("contract_id")[i]).strip():
            r.append("empty contract_id")
        if pd.isna(amt[i]) or amt[i] <= 0:
            r.append(f"bid amount not a positive number: '{g('bid_amount')[i]}'")
        if ccy[i] not in known_ccy:
            r.append(f"unknown currency '{ccy[i]}'")
        if pd.isna(oc[i]):
            r.append(f"outcome not recognised: '{g('outcome')[i]}' (add to outcome_map)")
        if not str(vendor[i]).strip():
            r.append("no company name (set 'company' in mapping)")
        if r:
            rejects.append((i, "; ".join(r)))
    rej_idx = {i for i, _ in rejects}
    ok = [i for i in df.index[keep] if i not in rej_idx]

    rows = []
    n_fx_fail = 0
    for i in ok:
        usd = to_usd(amt[i], ccy[i], let[i], fx)
        e_usd = to_usd(est[i], ccy[i], let[i], fx) if not pd.isna(est[i]) else np.nan
        if pd.isna(usd):
            rejects.append((i, f"no ECB rate for {ccy[i]} on {let[i].date()}"))
            n_fx_fail += 1
            continue
        ad = awd[i]
        status = oc[i]
        rows.append({
            "ccsj": str(g("contract_id")[i]).strip(), "vendor": str(vendor[i]).strip().upper(),
            "letting_date": let[i].date().isoformat(), "bid_rank": "", "low_bidder_flag": "",
            "bid_total": round(float(usd), 2),
            "engineer_estimate": "" if pd.isna(e_usd) else round(float(e_usd), 2),
            "n_variants": "", "county": str(g("county")[i]).strip(), "district": "",
            "project_name": str(g("project_name")[i]).strip(),
            "project_type": str(g("project_type")[i]).strip(), "project_classification": "",
            "award_date": "" if pd.isna(ad) else ad.date().isoformat(),
            "award_source": "company-history", "award_status": status,
            "contract_status": "", "contractor": str(vendor[i]).strip().upper() if status == "WON" else "",
            "contract_number": "", "original_contract_bid_price": "",
            "status_hint": "REJECTED" if status == "REJECTED" else ("AWARDED" if status in ("WON", "LOST") else ""),
            "winner_hint": "",
            "n_bidders": "" if pd.isna(nb[i]) else int(nb[i]),
            "bid_currency": ccy[i], "bid_amount_original": amt[i],
            "source_row": int(df.loc[i, "__row"]),
        })
    t = pd.DataFrame(rows, columns=SCHEMA + EXTRA)
    rj = pd.DataFrame([{"source_row": int(df.loc[i, "__row"]), "reason": why,
                        **{c: df.loc[i, c] for c in df.columns if c != "__row"}} for i, why in rejects])

    # ---- row-level summary checks -----------------------------------------
    n_in = int(keep.sum() + total.sum())
    share = len(rj) / max(n_in, 1)
    chk("V2", "rows converted", "FAIL" if share > 0.10 or t.empty else ("WARN" if len(rj) else "PASS"),
        f"{len(t)} of {n_in} data rows converted, {len(rj)} rejected (see rejects.csv), "
        f"{int(blank.sum())} blank rows skipped")

    if not t.empty:
        # V3 duplicates
        dup = t.duplicated(["ccsj", "vendor", "letting_date"], keep="first")
        chk("V3", "duplicate bids", "WARN" if dup.any() else "PASS",
            f"{int(dup.sum())} duplicate (contract, company, letting date) rows dropped, kept first"
            if dup.any() else "none")
        t = t[~dup].reset_index(drop=True)
        # V4 award after letting
        ad = pd.to_datetime(t.award_date, errors="coerce")
        ld = pd.to_datetime(t.letting_date)
        bad = ad.notna() & (ad < ld)
        chk("V4", "award_date on/after letting_date", "WARN" if bad.any() else "PASS",
            f"{int(bad.sum())} award dates before letting were blanked" if bad.any()
            else f"{int(ad.notna().sum())} award dates, all consistent")
        t.loc[bad, "award_date"] = ""
        # V5 currency
        cc = t.bid_currency.value_counts().to_dict()
        chk("V5", "currencies converted to USD with ECB fixing on letting date",
            "PASS" if n_fx_fail == 0 else "WARN", f"{cc}; {n_fx_fail} rows without a rate")
        # V6 outcome mix
        st = t.award_status.value_counts().to_dict()
        res = t.award_status.isin(["WON", "LOST"])
        wr = (t.award_status == "WON").sum() / max(res.sum(), 1)
        chk("V6", "outcome labels plausible", "WARN" if (wr > 0.8 or wr < 0.01) else "PASS",
            f"{st}; win rate {wr:.1%}" + (" - check the outcome mapping is not inverted" if wr > 0.8 else ""))
        # V7 amount scale
        med = t.bid_total.median()
        out_hi = (t.bid_total > 100 * med).sum()
        out_lo = (t.bid_total < med / 100).sum()
        chk("V7", "amount scale (thousands/millions mix-up)", "WARN" if out_hi or out_lo else "PASS",
            f"median {med:,.0f} USD; {int(out_hi)} rows >100x median, {int(out_lo)} rows <1/100 median")
        # V8 competition info
        nbm = pd.to_numeric(t.n_bidders, errors="coerce")
        chk("V8", "number of bidders per tender", "PASS" if nbm.notna().all() else "WARN",
            f"present for {int(nbm.notna().sum())}/{len(t)} rows" +
            ("" if nbm.notna().all() else " - run_thirds.py will use --nb-default for the rest"))
        # V9 enough for thirds
        dates = ld.sort_values().unique()
        n_res = int(res.sum()); n_win = int((t.award_status == "WON").sum())
        enough = n_res >= 60 and n_win >= 10 and len(dates) >= 9
        chk("V9", "enough history for T1/T2/T3", "PASS" if enough else "WARN",
            f"{n_res} resolved bids, {n_win} wins, {len(dates)} letting days, "
            f"{ld.min().date()}..{ld.max().date()}"
            + ("" if enough else " - consider run_thirds.py --pool-public"))
        # V10 dates inside the market-data window
        fx_end = fx.index.max().date()
        late = (ld.dt.date > fx_end).sum()
        chk("V10", "letting dates covered by shipped market data", "WARN" if late else "PASS",
            f"ECB data ends {fx_end}; {int(late)} lettings after that")
    return t, rj, checks


def write_report(out, checks, src, mp):
    out.mkdir(parents=True, exist_ok=True)
    (out / "validation.json").write_text(json.dumps({"source": str(src), "mapping": mp,
                                                     "checks": checks}, indent=2, default=str))
    lines = [f"# Onboarding validation - {Path(src).name}", "",
             f"Company: **{mp.get('company', '')}**", "",
             "| id | check | status | detail |", "|---|---|---|---|"]
    lines += [f"| {c['id']} | {c['check']} | **{c['status']}** | {c['detail']} |" for c in checks]
    n = {s: sum(c["status"] == s for c in checks) for s in ("PASS", "WARN", "FAIL")}
    lines += ["", f"Summary: {n['PASS']} PASS, {n['WARN']} WARN, {n['FAIL']} FAIL"]
    (out / "validation.md").write_text("\n".join(lines), encoding="utf-8")
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("input")
    ap.add_argument("--mapping", help="mapping JSON (see SKILL.md)")
    ap.add_argument("--out", default="output/onboard/company")
    ap.add_argument("--sheet", default=None)
    ap.add_argument("--suggest", action="store_true", help="print columns, samples and a suggested mapping")
    a = ap.parse_args(argv)

    df = read_any(a.input, a.sheet)
    if a.suggest:
        print(f"{len(df)} rows, columns and first non-empty values:")
        for c in df.columns:
            if c == "__row":
                continue
            vals = [v for v in df[c].tolist() if str(v).strip()][:4]
            print(f"  - {c!r}: {vals}")
        print("\nSuggested mapping (REVIEW before use):")
        print(json.dumps(suggest(df), indent=2, ensure_ascii=False))
        return 0

    if not a.mapping:
        ap.error("--mapping is required unless --suggest")
    mp = json.loads(Path(a.mapping).read_text(encoding="utf-8"))
    out = Path(a.out)
    t, rj, checks = convert(df, mp)
    out.mkdir(parents=True, exist_ok=True)
    if t is not None:
        t.to_csv(out / "timeline.csv", index=False)
    rj.to_csv(out / "rejects.csv", index=False)
    n = write_report(out, checks, a.input, mp)
    for c in checks:
        print(f"[{c['status']:4}] {c['id']:4} {c['check']}: {c['detail']}")
    print(f"\n{n['PASS']} PASS, {n['WARN']} WARN, {n['FAIL']} FAIL -> {out}")
    return 1 if n["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
