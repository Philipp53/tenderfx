# -*- coding: utf-8 -*-
"""
company_bid_extractor.py -- Company bid extractor for the 4000H optimizer input.

Spec (confirmed 2026-11-11, Session 12):
  * first_date   : earliest bid (TxDOT letting date) that flows into the model.
  * last_date    : contracts signed/awarded AFTER this date are excluded.
  * min_contracts: companies whose ALL-TIME distinct contract (CCSJ) count is
                   below this are excluded; a surviving company must also have
                   >= min_contracts DECIDED contracts inside the window.
  * Selection    : seeded-random pick from survivors; retry until window
                   sufficiency holds (or attempts exhausted).
  * Award        : TRUE Commission award dates from the Tableau crosstab
                   (docs/tableau_award_export.md), i.e. --award-file required.
  * Output       : all bid tenders of the chosen company (let date >= first),
                   annotated with award status / date, plus run metadata JSON.

Award status per tender (mutually exclusive):
  WON      - Tableau awardee == bidder (or low bidder & awardee unknown).
  LOST     - Tableau awardee != bidder -> award definitively went elsewhere.
  REJECTED - letting rejected (no award to anyone); a loss observation.
  CENSORED - no award record for the CCSJ -> still in processing / undecided
             (right-censored; can NOT be distinguished from a loss).

Only WON / LOST / REJECTED count as DECIDED for the window-sufficiency check;
CENSORED tenders are delivered in the output but never counted as losses.

Stdlib only (project convention). Run:
  python scripts/company_bid_extractor.py --first 2025-01-01 --last 2026-09-30 \
      --min-contracts 50 --award-file <path/awardedorrejectedprojects.csv> [--seed 1]
  python scripts/company_bid_extractor.py --list-companies --min-contracts 50
"""

import argparse
import csv
import datetime as dt
import json
import os
import random
import re
import sys
import time

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
DEFAULT_BID_CSV = os.path.join("data", "Bid_Tabulations_20261110 (1).csv")
DEFAULT_CACHE = os.path.join("output", "extractor_cache", "tender_summary.csv")
EE_VENDOR_TOKENS = {"txdot engineer's estimate", "engineer's estimate"}
LOWBID = "true"

TENDER_COLUMNS = [
    "vendor", "ccsj", "letting_date", "county", "district", "project_name",
    "project_type", "project_classification", "bid_total", "bid_rank",
    "low_bidder_flag", "engineer_estimate", "n_variants",
]

AWARD_FIELD_KEYS = {
    "ccsj": ["ccsj", "controllingproject", "projectid", "projectnumber"],
    "award_date": ["awarddate", "dateawarded", "awardeddate", "commission", "executiondate"],
    "status": ["status", "awardedorrejected", "rejected", "awardstatus", "result"],
    "awardee": ["contractor", "company", "vendor", "prime", "awardee", "awardedto", "successful"],
    "letting_date": ["letdate", "lettingdate"],
}

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def norm_name(s):
    """Normalize a company/vendor name for matching."""
    if s is None:
        return ""
    s = s.strip().upper()
    s = re.sub(r"\s+", " ", s)
    s = s.strip(" \t.,;:&'\"#")
    return s


def parse_let_date(s):
    """Bid-tabulations format: '2026 Oct 07 12:00:00 AM'."""
    try:
        return dt.datetime.strptime(s.strip(), "%Y %b %d %I:%M:%S %p").date()
    except Exception:
        return None


def parse_any_date(s):
    """Parse dates found in award files (ISO, US, dotted, Excel-ish)."""
    if s is None:
        return None
    s = str(s).strip().strip('"')
    if not s:
        return None
    if re.fullmatch(r"\d{5}", s):  # Excel serial date
        try:
            return dt.date(1899, 12, 30) + dt.timedelta(days=int(s))
        except Exception:
            return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y",
                "%m-%d-%Y", "%d-%m-%Y", "%m.%d.%Y", "%b %d, %Y",
                "%d %b %Y", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return dt.datetime.strptime(s[:19], fmt).date()
        except Exception:
            continue
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    if m:
        try:
            return dt.date.fromisoformat(m.group(1))
        except Exception:
            pass
    return None


def norm_header(h):
    return re.sub(r"[^a-z0-9]", "", h.strip().lower())


# ---------------------------------------------------------------------------
# Award file loading (Tableau crosstab)
# ---------------------------------------------------------------------------
class AwardRecord:
    __slots__ = ("ccsj", "award_date", "status", "awardee", "raw")

    def __init__(self, ccsj, award_date, status, awardee, raw):
        self.ccsj = ccsj
        self.award_date = award_date
        self.status = status
        self.awardee = awardee
        self.raw = raw


def _pick_col(header_norm, candidates):
    for c in candidates:
        for i, h in enumerate(header_norm):
            if c in h:
                return i
    return None


def load_award_file(path, aliases=None):
    """Load Tableau crosstab; returns dict ccsj -> AwardRecord."""
    if not path or not os.path.exists(path):
        raise FileNotFoundError(
            "Award file not found: %r. Export it from the TxDOT Tableau "
            "dashboard per docs/tableau_award_export.md and pass --award-file."
            % (path,)
        )
    with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        raise ValueError("Award file is empty: %r" % (path,))
    header_norm = [norm_header(h) for h in rows[0]]
    idx = {}
    for field, cands in AWARD_FIELD_KEYS.items():
        i = _pick_col(header_norm, cands)
        idx[field] = i

    missing = [f for f in ("ccsj", "status", "award_date") if idx.get(f) is None]
    if missing:
        raise ValueError(
            "Award file %r: cannot find columns for %s. Header seen: %s"
            % (path, ", ".join(missing), rows[0])
        )

    alias_map = {}
    if aliases:
        with open(aliases, "r", encoding="utf-8-sig", errors="replace", newline="") as f:
            for r in csv.DictReader(f):
                frm = norm_name(r.get("from", ""))
                to = norm_name(r.get("to", ""))
                if frm and to:
                    alias_map[frm] = to

    records = {}
    n_date_fail = 0
    n_multi = 0
    for r in rows[1:]:
        if len(r) <= max(idx["ccsj"], idx["status"], idx["award_date"]):
            continue
        ccsj = (r[idx["ccsj"]] or "").strip()
        if not ccsj:
            continue
        if ccsj in records:
            n_multi += 1
            continue
        status_raw = (r[idx["status"]] or "").strip().upper()
        if "REJECT" in status_raw:
            status = "REJECTED"
        elif "AWARD" in status_raw or status_raw in ("ACTV", "ACTIVE", "Y", "YES"):
            status = "AWARDED"
        else:
            status = "UNKNOWN"
        ad = None
        if idx["award_date"] is not None:
            ad = parse_any_date(r[idx["award_date"]])
            if ad is None and r[idx["award_date"]].strip():
                n_date_fail += 1
        awardee = None
        if idx["awardee"] is not None:
            awardee = norm_name(r[idx["awardee"]])
            if awardee and awardee in alias_map:
                awardee = alias_map[awardee]
        records[ccsj] = AwardRecord(ccsj, ad, status, awardee, r)

    if n_multi:
        print("[warn] award file: %d duplicate CCSJ rows ignored (first kept)" % n_multi)
    if n_date_fail:
        print("[warn] award file: %d rows had unparseable award dates (treated as unknown)" % n_date_fail)
    print("award file: %s -> %d CCSJ records" % (path, len(records)))
    return records


# ---------------------------------------------------------------------------
# Bid tabulations scan / cache
# ---------------------------------------------------------------------------
def scan_bids(bid_csv, cache_path, rebuild=False):
    """Return (tenders: dict[(ccsj,vendor)] -> dict, per_vendor_ccsj: dict)."""
    if not rebuild and cache_path and os.path.exists(cache_path):
        if os.path.getmtime(cache_path) >= os.path.getmtime(bid_csv):
            return _read_cache(cache_path)

    t0 = time.time()
    tenders = {}
    per_vendor_ccsj = {}
    n_rows = 0
    n_ee = 0

    with open(bid_csv, "r", encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)

        def gi(name):
            return header.index(name)

        i_v = gi("VENDOR NAME")
        i_c = gi("CONTROLLING PROJECT ID (CCSJ)")
        i_d = gi("PROJECT ACTUAL LET DATE")
        i_rank = gi("BID RANK SEQUENCE NUMBER")
        i_low = gi("LOW BIDDER FLAG")
        i_total = gi("BID TOTAL AMOUNT")
        i_county = gi("COUNTY")
        i_dist = gi("DISTRICT/ DIVISION")
        i_pname = gi("PROJECT NAME")
        i_ptype = gi("PROJECT TYPE")
        i_pclass = gi("PROJECT CLASSIFICATION")
        i_ee = gi("SEALED ENGINEER'S ESTIMATE CONTRACT")

        for row in reader:
            n_rows += 1
            vendor = (row[i_v] or "").strip()
            vn = norm_name(vendor)
            if not vn or vn in EE_VENDOR_TOKENS or (row[i_rank] or "").strip().upper() == "EE":
                n_ee += 1
                continue
            ccsj = (row[i_c] or "").strip()
            if not ccsj:
                continue
            d = parse_let_date(row[i_d])
            key = (ccsj, vendor)
            cur = tenders.get(key)
            low = (row[i_low] or "").strip().lower() == LOWBID
            try:
                total = float((row[i_total] or "").replace(",", "").replace("$", "")) or None
            except Exception:
                total = None
            try:
                rank = int(row[i_rank])
            except Exception:
                rank = None
            try:
                ee = float((row[i_ee] or "").replace(",", "").replace("$", "")) or None
            except Exception:
                ee = None
            if cur is None:
                tenders[key] = {
                    "vendor": vendor, "ccsj": ccsj, "letting_date": d,
                    "county": (row[i_county] or "").strip(),
                    "district": (row[i_dist] or "").strip(),
                    "project_name": (row[i_pname] or "").strip(),
                    "project_type": (row[i_ptype] or "").strip(),
                    "project_classification": (row[i_pclass] or "").strip(),
                    "bid_total": total, "bid_rank": rank, "low_bidder_flag": low,
                    "engineer_estimate": ee, "n_variants": 1,
                }
            else:
                # Keep the primary variant: prefer low-bidder flag, then best
                # rank, then lowest total. Deterministic regardless of row order.
                cur["n_variants"] += 1
                prefer = False
                if low and not cur["low_bidder_flag"]:
                    prefer = True
                elif low == cur["low_bidder_flag"]:
                    if rank is not None and cur["bid_rank"] is not None:
                        prefer = rank < cur["bid_rank"]
                    elif rank is not None and cur["bid_rank"] is None:
                        prefer = True
                    elif rank is None and cur["bid_rank"] is None:
                        if total is not None and cur["bid_total"] is not None:
                            prefer = total < cur["bid_total"]
                if prefer:
                    cur.update({
                        "bid_total": total, "bid_rank": rank, "low_bidder_flag": low,
                        "engineer_estimate": ee,
                    })
            per_vendor_ccsj.setdefault(vendor, set()).add(ccsj)

    if cache_path:
        _write_cache(cache_path, tenders)
    print("bid scan: %d rows read, %d engineer-estimate rows skipped, %d bidder tenders, %.1fs"
          % (n_rows, n_ee, len(tenders), time.time() - t0))
    return tenders, per_vendor_ccsj


def _write_cache(path, tenders):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(TENDER_COLUMNS)
        for t in tenders.values():
            w.writerow([
                t["vendor"], t["ccsj"],
                t["letting_date"].isoformat() if t["letting_date"] else "",
                t["county"], t["district"], t["project_name"], t["project_type"],
                t["project_classification"],
                "" if t["bid_total"] is None else ("%.2f" % t["bid_total"]),
                "" if t["bid_rank"] is None else str(t["bid_rank"]),
                "true" if t["low_bidder_flag"] else "false",
                "" if t["engineer_estimate"] is None else ("%.2f" % t["engineer_estimate"]),
                str(t["n_variants"]),
            ])


def _read_cache(path):
    tenders = {}
    per_vendor_ccsj = {}
    with open(path, "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            d = parse_any_date(row.get("letting_date") or "")
            low = (row.get("low_bidder_flag") or "").strip().lower() == "true"
            t = {
                "vendor": row.get("vendor", ""), "ccsj": row.get("ccsj", ""),
                "letting_date": d,
                "county": row.get("county", ""), "district": row.get("district", ""),
                "project_name": row.get("project_name", ""),
                "project_type": row.get("project_type", ""),
                "project_classification": row.get("project_classification", ""),
                "bid_total": _f(row.get("bid_total")), "bid_rank": _i(row.get("bid_rank")),
                "low_bidder_flag": low, "engineer_estimate": _f(row.get("engineer_estimate")),
                "n_variants": _i(row.get("n_variants")) or 1,
            }
            tenders[(t["ccsj"], t["vendor"])] = t
            per_vendor_ccsj.setdefault(t["vendor"], set()).add(t["ccsj"])
    print("bid cache: loaded %d tenders from %s" % (len(tenders), path))
    return tenders, per_vendor_ccsj


def _f(s):
    if s is None or str(s).strip() == "":
        return None
    try:
        return float(str(s).replace(",", ""))
    except Exception:
        return None


def _i(s):
    if s is None or str(s).strip() == "":
        return None
    try:
        return int(float(str(s)))
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Tender classification + selection
# ---------------------------------------------------------------------------
def classify_tender(t, award_rec):
    """Return (status, award_date, award_source, days_bid_to_award)."""
    if award_rec is None:
        return "CENSORED", None, None, None
    if award_rec.status == "REJECTED":
        return "REJECTED", None, "commission", None
    if award_rec.status != "AWARDED":
        return "UNKNOWN", None, "commission", None
    ad = award_rec.award_date
    awardee = award_rec.awardee or ""
    bidder = norm_name(t["vendor"])
    if awardee and awardee != bidder:
        status = "LOST"
    elif awardee and awardee == bidder:
        status = "WON"
    elif t["low_bidder_flag"]:
        status = "WON"  # awardee unknown but this bidder is the low bidder
    else:
        status = "UNKNOWN"
    days = None
    if ad and t["letting_date"]:
        days = (ad - t["letting_date"]).days
    return status, ad, "commission", days


def company_decided_window_count(tenders_of_company, awards, first, last):
    """Count DECIDED tenders in window: let >= first AND (award <= last OR rejected)."""
    n = 0
    for t in tenders_of_company:
        ld = t["letting_date"]
        if not ld or ld < first:
            continue
        status, ad, _, _ = classify_tender(t, awards.get(t["ccsj"]))
        if status == "CENSORED" or status == "UNKNOWN":
            continue
        if status == "REJECTED":
            if ld <= last:
                n += 1
        elif ad is not None and ad <= last:
            n += 1
    return n


def build_output_rows(tenders_of_company, awards, first, last):
    """Annotate every tender with let >= first for the deliverable CSV."""
    rows = []
    for t in tenders_of_company:
        ld = t["letting_date"]
        if not ld or ld < first:
            continue
        status, ad, source, days = classify_tender(t, awards.get(t["ccsj"]))
        in_window = False
        if status == "CENSORED" or status == "UNKNOWN":
            in_window = False
        elif status == "REJECTED":
            in_window = ld <= last
        else:
            in_window = ad is not None and ad <= last
        rows.append({
            "letting_date": ld.isoformat(),
            "ccsj": t["ccsj"],
            "county": t["county"],
            "district": t["district"],
            "project_name": t["project_name"],
            "project_type": t["project_type"],
            "project_classification": t["project_classification"],
            "bid_total": t["bid_total"],
            "bid_rank": t["bid_rank"],
            "low_bidder_flag": t["low_bidder_flag"],
            "engineer_estimate": t["engineer_estimate"],
            "n_variants": t["n_variants"],
            "award_date": ad.isoformat() if ad else "",
            "award_status": status,
            "award_source": source or "",
            "days_bid_to_award": days if days is not None else "",
            "in_window": in_window,
        })
    rows.sort(key=lambda r: (r["letting_date"], r["ccsj"]))
    return rows


def slugify(vendor):
    s = re.sub(r"[^a-z0-9]+", "_", vendor.lower()).strip("_")
    return s[:60] or "company"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser():
    p = argparse.ArgumentParser(
        description="Extract a randomly-selected company's bid tenders as optimizer input.")
    p.add_argument("--first", default=None, help="first_date YYYY-MM-DD (earliest bid/let date)")
    p.add_argument("--last", default=None, help="last_date YYYY-MM-DD (award/signing cutoff)")
    p.add_argument("--min-contracts", type=int, required=True,
                   help="all-time distinct-contract threshold + window sufficiency")
    p.add_argument("--seed", type=int, default=None, help="random seed (reproducible pick)")
    p.add_argument("--bid-csv", default=DEFAULT_BID_CSV, help="bid tabulations CSV")
    p.add_argument("--award-file", default=None,
                   help="Tableau crosstab CSV (true Commission award dates; required)")
    p.add_argument("--aliases", default=None, help="optional CSV: from,to (name aliases)")
    p.add_argument("--cache", default=DEFAULT_CACHE, help="tender summary cache path")
    p.add_argument("--rebuild", action="store_true", help="force re-scan of bid CSV")
    p.add_argument("--out", default="output", help="output directory")
    p.add_argument("--list-companies", action="store_true",
                   help="write company_contract_counts.csv and exit (no award file needed)")
    p.add_argument("--max-attempts", type=int, default=0,
                   help="max companies to try (0 = all survivors)")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    first = last = None
    if args.first and args.last:
        first = dt.date.fromisoformat(args.first)
        last = dt.date.fromisoformat(args.last)
        if last < first:
            sys.exit("ERROR: --last < --first")
    elif not args.list_companies:
        sys.exit("ERROR: --first and --last are required for a pick run")
    if args.min_contracts < 1:
        sys.exit("ERROR: --min-contracts must be >= 1")

    tenders, per_vendor_ccsj = scan_bids(args.bid_csv, args.cache, args.rebuild)

    # All-time distinct contract counts per company (exclusion list)
    totals = {v: len(s) for v, s in per_vendor_ccsj.items()}
    os.makedirs(args.out, exist_ok=True)
    counts_path = os.path.join(args.out, "company_contract_counts.csv")
    with open(counts_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["vendor", "total_contracts"])
        for v, n in sorted(totals.items(), key=lambda kv: -kv[1]):
            w.writerow([v, n])
    print("wrote company contract counts -> %s (%d companies)" % (counts_path, len(totals)))

    if args.list_companies:
        qual = sorted([(v, n) for v, n in totals.items() if n >= args.min_contracts],
                      key=lambda kv: -kv[1])
        print("companies with total_contracts >= %d: %d" % (args.min_contracts, len(qual)))
        for v, n in qual[:20]:
            print("  %5d  %s" % (n, v))
        if len(qual) > 20:
            print("  ... %d more (full list in %s)" % (len(qual) - 20, counts_path))
        return 0

    if not args.award_file:
        sys.exit("ERROR: --award-file required for a pick run (--list-companies works without it).")
    awards = load_award_file(args.award_file, args.aliases)

    survivors = [v for v, n in totals.items() if n >= args.min_contracts]
    if not survivors:
        sys.exit("ERROR: no company has >= %d all-time contracts; lower --min-contracts." % args.min_contracts)

    rng = random.Random(args.seed)
    order = list(survivors)
    rng.shuffle(order)
    max_attempts = args.max_attempts or len(order)

    chosen = None
    tried = []
    for v in order[:max_attempts]:
        co_tenders = [t for t in tenders.values() if t["vendor"] == v]
        n_win = company_decided_window_count(co_tenders, awards, first, last)
        tried.append({"vendor": v, "total_contracts": totals[v],
                      "decided_in_window": n_win, "ok": n_win >= args.min_contracts})
        if n_win >= args.min_contracts:
            chosen = v
            break

    if chosen is None:
        print("No viable company after %d attempts. Tried:"
              % len(tried))
        for t in tried:
            print("  %-45s total=%4d decided_in_window=%4d" % (t["vendor"], t["total_contracts"], t["decided_in_window"]))
        sys.exit("ERROR: no survivor has >= %d decided contracts in [%s, %s]. "
                 "Adjust dates, thresholds, or --max-attempts." % (args.min_contracts, first, last))

    co_tenders = [t for t in tenders.values() if t["vendor"] == chosen]
    rows = build_output_rows(co_tenders, awards, first, last)
    decided = [r for r in rows if r["award_status"] in ("WON", "LOST", "REJECTED")]
    censored = [r for r in rows if r["award_status"] == "CENSORED"]
    slug = slugify(chosen)
    tenders_path = os.path.join(args.out, "%s_tenders.csv" % slug)
    with open(tenders_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else
                           ["letting_date", "ccsj", "county", "district", "project_name",
                            "project_type", "project_classification", "bid_total", "bid_rank",
                            "low_bidder_flag", "engineer_estimate", "n_variants",
                            "award_date", "award_status", "award_source", "days_bid_to_award",
                            "in_window"])
        w.writeheader()
        w.writerows(rows)

    run = {
        "params": {"first_date": str(first), "last_date": str(last),
                   "min_contracts": args.min_contracts, "seed": args.seed},
        "chosen_company": chosen,
        "total_contracts": totals[chosen],
        "decided_in_window": sum(1 for r in rows if r["in_window"]),
        "delivered_tenders": len(rows),
        "status_counts": {
            "WON": sum(1 for r in rows if r["award_status"] == "WON"),
            "LOST": sum(1 for r in rows if r["award_status"] == "LOST"),
            "REJECTED": sum(1 for r in rows if r["award_status"] == "REJECTED"),
            "CENSORED": sum(1 for r in rows if r["award_status"] == "CENSORED"),
            "UNKNOWN": sum(1 for r in rows if r["award_status"] == "UNKNOWN"),
        },
        "attempts": tried,
        "output_files": {"tenders_csv": tenders_path,
                         "company_counts_csv": counts_path},
        "note": "CENSORED tenders are undecided (award still in processing); "
                "not counted as losses. Only WON/LOST/REJECTED are decided.",
    }
    run_path = os.path.join(args.out, "%s_run.json" % slug)
    with open(run_path, "w", encoding="utf-8") as f:
        json.dump(run, f, indent=2, default=str)

    print("")
    print("chosen company: %s (all-time contracts %d)" % (chosen, totals[chosen]))
    print("delivered tenders (let >= %s): %d | decided in window: %d | censored: %d"
          % (first, len(rows), run["decided_in_window"], censored.__len__()))
    print("status: %s" % run["status_counts"])
    print("output: %s" % tenders_path)
    print("run metadata: %s" % run_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
