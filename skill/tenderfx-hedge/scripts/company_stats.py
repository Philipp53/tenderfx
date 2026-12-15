# -*- coding: utf-8 -*-
"""
company_stats.py -- TxDOT bid-tabulation statistics -> xlsx with native charts.

Scope  : FULL archive in data/Bid_Tabulations_20261110 (1).csv (2024-09-06..2026-11-05).
Unit   : one "bid/tender" = a distinct (CCSJ, vendor) record (the primary variant,
         per company_bid_extractor.scan_bids). Engineer's-estimate pseudo-vendor rows
         are excluded from company/contract stats but used for estimate comparisons.
Award  : low (winning) bid per contract = min BID TOTAL AMOUNT among its tenders
         (the bid file carries no award date; status lives elsewhere).
Output : output/txdot_company_bid_stats.xlsx (summary, per-company, per-contract,
         year/district/county breakdowns, methodology + chart sheets).

Stdlib + openpyxl. Run from the project root:
    python scripts/company_stats.py
"""

import datetime as dt
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# company_bid_extractor is a repo support module whose data (the 512 MB
# Bid_Tabulations archive) is NOT shipped in the skill package, so the import
# is made optional: the module still imports cleanly, and main() fails with a
# clear message if it is run without the support module present.
try:
    from company_bid_extractor import DEFAULT_BID_CSV, DEFAULT_CACHE, scan_bids, norm_name
except ImportError:
    DEFAULT_BID_CSV = DEFAULT_CACHE = None
    scan_bids = norm_name = None

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, ScatterChart, Reference
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

OUT_XLSX = os.path.join("output", "txdot_company_bid_stats.xlsx")

MONEY = "#,##0"
MONEY2 = "#,##0.00"
PCT2 = "0.00%"

BOLD = Font(bold=True)
HDR_FILL = PatternFill("solid", fgColor="DDEBF7")
TOT_FILL = PatternFill("solid", fgColor="FFF2CC")
THIN = Side(style="thin", color="BBBBBB")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

PERCENTILES = [1, 5, 10, 25, 50, 75, 90, 95, 99]

BID_BUCKETS = [
    (0, 50_000, "< $50k"), (50_000, 100_000, "$50k-100k"),
    (100_000, 250_000, "$100k-250k"), (250_000, 500_000, "$250k-500k"),
    (500_000, 1_000_000, "$500k-1M"), (1_000_000, 2_500_000, "$1M-2.5M"),
    (2_500_000, 5_000_000, "$2.5M-5M"), (5_000_000, 10_000_000, "$5M-10M"),
    (10_000_000, 25_000_000, "$10M-25M"), (25_000_000, 50_000_000, "$25M-50M"),
    (50_000_000, None, "$50M+"),
]
RATIO_BUCKETS = [
    (0, 0.70, "< 0.70"), (0.70, 0.80, "0.70-0.80"), (0.80, 0.90, "0.80-0.90"),
    (0.90, 0.95, "0.90-0.95"), (0.95, 1.00, "0.95-1.00"), (1.00, 1.05, "1.00-1.05"),
    (1.05, 1.10, "1.05-1.10"), (1.10, 1.20, "1.10-1.20"), (1.20, 1.50, "1.20-1.50"),
    (1.50, None, ">= 1.50"),
]


def pct(vals, p):
    """Linear-interpolated percentile (p in 0..100)."""
    if not vals:
        return None
    s = sorted(vals)
    n = len(s)
    if n == 1:
        return s[0]
    r = (p / 100.0) * (n - 1)
    lo = int(math.floor(r))
    hi = int(math.ceil(r))
    if lo == hi:
        return s[lo]
    frac = r - lo
    return s[lo] + frac * (s[hi] - s[lo])


def bucket_count(vals, buckets):
    counts = [0] * len(buckets)
    for v in vals:
        for i, (a, b, _) in enumerate(buckets):
            if v >= a and (b is None or v < b):
                counts[i] += 1
                break
    return counts


def style_header(ws, row, ncols):
    for c in range(1, ncols + 1):
        cell = ws.cell(row=row, column=c)
        cell.font = BOLD
        cell.fill = HDR_FILL
        cell.border = BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center")


def add_bar_chart(ws, anchor, cats, data, title, ytitle=None, xtitle=None,
                  height=9.0, width=16.0, legend=None):
    ch = BarChart()
    ch.type = "col"
    ch.title = title
    ch.y_axis.title = ytitle
    ch.x_axis.title = xtitle
    ch.height = height
    ch.width = width
    data_ref = Reference(ws, min_col=data[0], min_row=data[1],
                         max_row=data[2], max_col=data[3])
    ch.add_data(data_ref, titles_from_data=True)
    if cats:
        ch.set_categories(Reference(ws, min_col=cats[0], min_row=cats[1],
                                    max_row=cats[2]))
    if legend is not None:
        ch.legend = legend
    else:
        ch.legend = None
    ws.add_chart(ch, anchor)
    return ch


def add_line_chart(ws, anchor, cats, data, title, ytitle=None, height=9.0, width=16.0):
    ch = LineChart()
    ch.title = title
    ch.y_axis.title = ytitle
    ch.height = height
    ch.width = width
    data_ref = Reference(ws, min_col=data[0], min_row=data[1],
                         max_row=data[2], max_col=data[3])
    ch.add_data(data_ref, titles_from_data=True)
    if cats:
        ch.set_categories(Reference(ws, min_col=cats[0], min_row=cats[1],
                                    max_row=cats[2]))
    ch.legend = None
    ws.add_chart(ch, anchor)
    return ch


def add_scatter_chart(ws, anchor, xcol, ycol, nrows, title, ytitle=None, xtitle=None,
                      height=12.0, width=16.0):
    ch = ScatterChart()
    ch.style = 13
    ch.title = title
    ch.y_axis.title = ytitle
    ch.x_axis.title = xtitle
    ch.height = height
    ch.width = width
    yvalues = Reference(ws, min_col=ycol, min_row=1, max_row=nrows + 1, max_col=ycol)
    xvalues = Reference(ws, min_col=xcol, min_row=2, max_row=nrows + 1, max_col=xcol)
    ch.add_data(yvalues, titles_from_data=True)
    ch.series[0].xvalues = xvalues
    ch.series[0].smooth = True
    ch.legend = None
    ws.add_chart(ch, anchor)
    return ch


def fill_cell(cell, value, fmt=None):
    if value is None:
        cell.value = None
    else:
        cell.value = value
        if fmt:
            cell.number_format = fmt


def main():
    if scan_bids is None:  # support module not shipped with the skill
        sys.exit("error: company_bid_extractor not available - company_stats needs "
                 "the full Bid_Tabulations archive (not part of the skill package)")
    tenders, per_vendor_ccsj = scan_bids(DEFAULT_BID_CSV, DEFAULT_CACHE, rebuild=False)

    # ---- Per-contract aggregates ----
    by_ccsj = {}
    for (ccsj, _vendor), t in tenders.items():
        d = by_ccsj.setdefault(ccsj, {
            "ccsj": ccsj, "let_date": t["letting_date"], "county": t["county"],
            "district": t["district"], "project_name": t["project_name"],
            "project_type": t["project_type"],
            "project_classification": t["project_classification"],
            "tenders": [], "ee": None,
        })
        d["tenders"].append(t)
        if t["engineer_estimate"] is not None:
            d["ee"] = t["engineer_estimate"]
        if d["let_date"] is None:
            d["let_date"] = t["letting_date"]
        if not d["county"] and t["county"]:
            d["county"] = t["county"]
        if not d["district"] and t["district"]:
            d["district"] = t["district"]

    contracts = []
    for ccsj, d in by_ccsj.items():
        ts = d["tenders"]
        totals = [t["bid_total"] for t in ts if t["bid_total"] is not None]
        low = min(totals) if totals else None
        low_tenders = [t for t in ts if t["bid_total"] == low]
        winners = sorted({t["vendor"] for t in low_tenders})
        flagged = sorted({t["vendor"] for t in ts if t["low_bidder_flag"]})
        n_bidders = len({t["vendor"] for t in ts})
        contracts.append({
            "ccsj": ccsj, "let_date": d["let_date"], "county": d["county"],
            "district": d["district"], "project_name": d["project_name"],
            "project_type": d["project_type"],
            "project_classification": d["project_classification"],
            "n_bidders": n_bidders, "n_tenders": len(ts),
            "low_bid": low, "ee": d["ee"],
            "ratio": (low / d["ee"]) if (low is not None and d["ee"]) else None,
            "winner": "; ".join(winners), "flagged": "; ".join(flagged),
            "has_flag": bool(flagged),
        })
    contracts.sort(key=lambda c: (str(c["let_date"]), c["ccsj"]))

    n_contracts = len(contracts)
    n_flagged = sum(1 for c in contracts if c["has_flag"])
    n_tenders_total = sum(c["n_tenders"] for c in contracts)
    n_bidders_total = sum(c["n_bidders"] for c in contracts)

    # ---- Per-company aggregates ----
    companies = []
    for vendor in sorted(per_vendor_ccsj.keys(), key=lambda v: -len(per_vendor_ccsj[v])):
        co_ts = [t for t in tenders.values() if t["vendor"] == vendor]
        totals = [t["bid_total"] for t in co_ts if t["bid_total"] is not None]
        won_ccsj = {t["ccsj"] for t in co_ts if t["low_bidder_flag"]}
        n_contracts_v = len(per_vendor_ccsj[vendor])
        companies.append({
            "company": vendor,
            "n_contracts": n_contracts_v,
            "n_tenders": len(co_ts),
            "total_bid": sum(totals) if totals else 0.0,
            "avg_bid": statistics.mean(totals) if totals else None,
            "median_bid": statistics.median(totals) if totals else None,
            "min_bid": min(totals) if totals else None,
            "max_bid": max(totals) if totals else None,
            "n_won_ccsj": len(won_ccsj),
            "win_rate": (len(won_ccsj) / n_contracts_v) if n_contracts_v else None,
        })
    companies.sort(key=lambda c: -c["total_bid"])

    total_bid_all = sum(c["total_bid"] for c in companies)
    cum = 0.0
    for i, c in enumerate(companies, start=1):
        cum += c["total_bid"]
        c["rank"] = i
        c["pct_total"] = c["total_bid"] / total_bid_all if total_bid_all else 0.0
        c["cum_pct_total"] = cum / total_bid_all if total_bid_all else 0.0
        c["cum_pct_companies"] = i / len(companies) if companies else 0.0

    norm_names = {norm_name(c["company"]) for c in companies}

    # ---- Distributions ----
    bid_totals = [c["low_bid"] for c in contracts if c["low_bid"] is not None]
    all_tender_totals = [t["bid_total"] for t in tenders.values()
                         if t["bid_total"] is not None]
    bidders_per_contract = [c["n_bidders"] for c in contracts]
    ratios = [c["ratio"] for c in contracts if c["ratio"] is not None]

    bid_pcts = [(p, pct(all_tender_totals, p)) for p in PERCENTILES]
    award_pcts = [(p, pct(bid_totals, p)) for p in PERCENTILES]
    bidders_pcts = [(p, pct(bidders_per_contract, p)) for p in PERCENTILES]
    ratio_pcts = [(p, pct(ratios, p)) for p in PERCENTILES]

    bidder_buckets = [(i, i + 1, str(i)) for i in range(1, 15)] + [(15, None, "15+")]
    bidder_hist = bucket_count(bidders_per_contract, bidder_buckets)
    bid_hist = bucket_count(all_tender_totals, BID_BUCKETS)
    ratio_hist = bucket_count(ratios, RATIO_BUCKETS)

    # ---- Breakdowns ----
    def breakdown(keyfn):
        m = {}
        for c in contracts:
            k = keyfn(c)
            if not k:
                k = "(blank)"
            d = m.setdefault(k, {"contracts": 0, "tenders": 0, "bidders": 0,
                                 "volume": 0.0, "companies": set()})
            d["contracts"] += 1
            d["tenders"] += c["n_tenders"]
            d["bidders"] += c["n_bidders"]
            if c["low_bid"] is not None:
                d["volume"] += c["low_bid"]
            for v in (c["flagged"] or c["winner"]).split("; "):
                if v:
                    d["companies"].add(v)
        return m

    def to_rows(m):
        rows = []
        for k, d in m.items():
            rows.append({
                "key": k, "contracts": d["contracts"], "tenders": d["tenders"],
                "avg_bidders": d["bidders"] / d["contracts"] if d["contracts"] else None,
                "volume": d["volume"], "companies": len(d["companies"]),
            })
        rows.sort(key=lambda r: (-r["contracts"], r["key"]))
        return rows

    year_rows = to_rows(breakdown(lambda c: c["let_date"].year if c["let_date"] else None))
    dist_rows = to_rows(breakdown(lambda c: c["district"]))
    county_rows = to_rows(breakdown(lambda c: c["county"]))

    monthly = {}
    for c in contracts:
        if not c["let_date"]:
            continue
        ym = c["let_date"].strftime("%Y-%m")
        d = monthly.setdefault(ym, {"contracts": 0, "volume": 0.0})
        d["contracts"] += 1
        if c["low_bid"] is not None:
            d["volume"] += c["low_bid"]
    month_rows = sorted(monthly.items())

    # ---- Simulation-profile parameters (for synthetic company profiles) ----
    def lnfit(vals, label):
        xs = [math.log(v) for v in vals if v and v > 0]
        if len(xs) < 2:
            return None
        mu = statistics.mean(xs)
        sd = statistics.stdev(xs)
        return {"label": label, "n": len(xs), "min": min(vals), "max": max(vals),
                "ln_mu": mu, "ln_sd": sd, "median": math.exp(mu), "gsd": math.exp(sd)}

    bid_fit = lnfit(all_tender_totals, "Bid amount (per tender)")
    low_fit = lnfit(bid_totals, "Low bid (winning, per contract)")
    ee_fit = lnfit([c["ee"] for c in contracts if c["ee"]], "Engineer's estimate (per contract)")

    pairs = [(math.log(c["low_bid"]), math.log(c["ee"]))
             for c in contracts if c["low_bid"] and c["ee"]]
    corr_ln = None
    if len(pairs) > 2:
        mx = statistics.mean(p[0] for p in pairs)
        my = statistics.mean(p[1] for p in pairs)
        num = sum((p[0] - mx) * (p[1] - my) for p in pairs)
        den = math.sqrt(sum((p[0] - mx) ** 2 for p in pairs) *
                        sum((p[1] - my) ** 2 for p in pairs))
        corr_ln = num / den if den else None

    def gini(vals):
        v = sorted([x for x in vals if x > 0])
        n = len(v)
        if n == 0 or sum(v) <= 0:
            return None
        cum = sum((i + 1) * x for i, x in enumerate(v))
        return (2 * cum) / (n * sum(v)) - (n + 1) / n

    gini_company = gini([c["total_bid"] for c in companies])

    def top_share_at(p_share):
        idx = max(1, int(math.ceil(p_share * len(companies))))
        idx = min(idx, len(companies))
        return companies[idx - 1]["cum_pct_total"]

    top_shares = {p: top_share_at(p) for p in (0.01, 0.05, 0.10, 0.20, 0.50)}

    bidder_pmf = []
    for label, cnt in zip([b[2] for b in bidder_buckets], bidder_hist):
        bidder_pmf.append((label, cnt, cnt / n_contracts))

    win_by_k = {}
    for c in contracts:
        k = min(c["n_bidders"], 15)
        d = win_by_k.setdefault(k, [0, 0])
        n_flag = len([x for x in (c["flagged"] or "").split("; ") if x])
        d[0] += n_flag
        d[1] += c["n_tenders"]
    win_prob_rows = []
    for k in sorted(win_by_k):
        flag, tn = win_by_k[k]
        lab = str(k) if k < 15 else "15+"
        win_prob_rows.append((lab, flag, tn, flag / tn if tn else None))

    year_of = {}
    for t in tenders.values():
        if t["letting_date"]:
            year_of.setdefault(t["vendor"], set()).add(t["letting_date"].year)
    annual_rates = []
    for c in companies:
        yrs = year_of.get(c["company"], {1})
        annual_rates.append(c["n_contracts"] / max(1, len(yrs)))
    annual_stats = {
        "n_companies": len(annual_rates),
        "mean": statistics.mean(annual_rates),
        "median": statistics.median(annual_rates),
        "p90": pct(annual_rates, 90),
        "max": max(annual_rates),
    }

    mon_counts_2025 = [0] * 12
    for c in contracts:
        if c["let_date"] and c["let_date"].year == 2025:
            mon_counts_2025[c["let_date"].month - 1] += 1
    tot_2025 = sum(mon_counts_2025)
    seasonality = []
    for m in range(12):
        cnt = mon_counts_2025[m]
        seasonality.append((dt.date(2000, m + 1, 1).strftime("%b"), cnt,
                            (cnt / tot_2025) * 12 if tot_2025 else None))

    n_variants_sum = sum(t["n_variants"] for t in tenders.values())
    extra_variants = n_variants_sum - n_tenders_total
    tenders_with_variant = sum(1 for t in tenders.values() if t["n_variants"] > 1)
    ccsj_with_variant = len({t["ccsj"] for t in tenders.values() if t["n_variants"] > 1})

    type_mix = {}
    class_mix = {}
    for c in contracts:
        t = c["project_type"] or "(blank)"
        k = c["project_classification"] or "(blank)"
        type_mix[t] = type_mix.get(t, 0) + 1
        class_mix[k] = class_mix.get(k, 0) + 1
    type_rows = sorted(((k, v) for k, v in type_mix.items()), key=lambda kv: -kv[1])
    class_rows = sorted(((k, v) for k, v in class_mix.items()), key=lambda kv: -kv[1])

    year_stability = []
    for y in sorted({c["let_date"].year for c in contracts if c["let_date"]}):
        cc = [c for c in contracts if c["let_date"] and c["let_date"].year == y]
        lows = [c["low_bid"] for c in cc if c["low_bid"] is not None]
        rs = [c["ratio"] for c in cc if c["ratio"] is not None]
        year_stability.append({
            "year": y, "contracts": len(cc),
            "avg_bidders": sum(c["n_bidders"] for c in cc) / len(cc),
            "mean_low": statistics.mean(lows) if lows else None,
            "median_low": statistics.median(lows) if lows else None,
            "mean_ratio": statistics.mean(rs) if rs else None,
        })

    write_workbook(locals())

def write_workbook(V):
    wb = Workbook()
    wb.remove(wb.active)

    # ================================================================ Summary
    ws = wb.create_sheet("Summary")
    ws["A1"] = "TxDOT Bid Tabulations - Company & Bidding Statistics"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = ("Source: data/Bid_Tabulations_20261110 (1).csv (full archive "
                "2024-09-06..2026-11-05). Generated by scripts/company_stats.py")
    ws["A2"].font = Font(italic=True, size=9)

    r = 4
    ws.cell(row=r, column=1, value="KEY FIGURES").font = BOLD
    r += 1
    kv = [
        ("Let-date coverage", "%s .. %s" % (
            min((c["let_date"] for c in V["contracts"] if c["let_date"]),
                default="n/a"),
            max((c["let_date"] for c in V["contracts"] if c["let_date"]),
                default="n/a"))),
        ("Bid-tabulation item rows in source file", "1,045,326"),
        ("Engineer-estimate (non-bidder) rows excluded", "235,203"),
        ("Distinct companies that ever bid (vendor strings)", len(V["companies"])),
        ("Distinct companies after name normalization", len(V["norm_names"])),
        ("Distinct contracts (CCSJ)", V["n_contracts"]),
        ("Total bids (distinct bidder-contract tenders)", V["n_tenders_total"]),
        ("Average bids per contract", round(V["n_tenders_total"] / V["n_contracts"], 3)),
        ("Average bidders per contract", round(V["n_bidders_total"] / V["n_contracts"], 3)),
        ("Median bidders per contract", statistics.median(V["bidders_per_contract"])),
        ("Contracts with >=3 bidders (share)",
         round(sum(1 for b in V["bidders_per_contract"] if b >= 3) / V["n_contracts"], 4)),
        ("Total bid value (all tenders, $)", round(sum(V["all_tender_totals"]))),
        ("Average bid size (per tender, $)", round(statistics.mean(V["all_tender_totals"]))),
        ("Median bid size (per tender, $)", round(statistics.median(V["all_tender_totals"]))),
        ("Average low (winning) bid per contract, $", round(statistics.mean(V["bid_totals"]))),
        ("Median low (winning) bid per contract, $", round(statistics.median(V["bid_totals"]))),
        ("Total award volume (sum of low bids, $)", round(sum(V["bid_totals"]))),
        ("Bid-to-estimate ratio (mean)", round(statistics.mean(V["ratios"]), 4)),
        ("Bid-to-estimate ratio (median)", round(statistics.median(V["ratios"]), 4)),
        ("Contracts with low bid <= estimate (share)",
         round(sum(1 for x in V["ratios"] if x <= 1.0) / len(V["ratios"]), 4)),
        ("Contracts with official LOW BIDDER FLAG", V["n_flagged"]),
    ]
    for k, v in kv:
        ws.cell(row=r, column=1, value=k)
        ws.cell(row=r, column=2, value=v)
        r += 1

    r += 1
    ws.cell(row=r, column=1, value="BID SIZE PERCENTILES (per tender)").font = BOLD
    r += 1
    ws.cell(row=r, column=1, value="Percentile").font = BOLD
    ws.cell(row=r, column=2, value="Bid amount ($)").font = BOLD
    style_header(ws, r, 2)
    r += 1
    for p, v in V["bid_pcts"]:
        ws.cell(row=r, column=1, value=p)
        ws.cell(row=r, column=2, value=round(v)).number_format = MONEY
        r += 1

    r += 1
    ws.cell(row=r, column=1, value="AWARD (LOW BID) PERCENTILES (per contract)").font = BOLD
    r += 1
    ws.cell(row=r, column=1, value="Percentile").font = BOLD
    ws.cell(row=r, column=2, value="Low bid ($)").font = BOLD
    style_header(ws, r, 2)
    r += 1
    for p, v in V["award_pcts"]:
        ws.cell(row=r, column=1, value=p)
        ws.cell(row=r, column=2, value=round(v)).number_format = MONEY
        r += 1

    r += 1
    ws.cell(row=r, column=1, value="BIDDERS PER CONTRACT - TOP OF DISTRIBUTION").font = BOLD
    r += 1
    ws.cell(row=r, column=1, value="Bidders").font = BOLD
    ws.cell(row=r, column=2, value="Contracts").font = BOLD
    style_header(ws, r, 2)
    r += 1
    for label, cnt in zip([b[2] for b in V["bidder_buckets"]], V["bidder_hist"]):
        ws.cell(row=r, column=1, value=label)
        ws.cell(row=r, column=2, value=cnt)
        r += 1

    ws.column_dimensions["A"].width = 52
    ws.column_dimensions["B"].width = 24

    # =============================================================== Companies
    ws = wb.create_sheet("Companies")
    header = ["Rank", "Company", "Contracts bid", "Tenders (incl. alt.)",
              "Total bid value ($)", "Avg bid ($)", "Median bid ($)", "Min bid ($)",
              "Max bid ($)", "Contracts won (low bid)", "Win rate",
              "Share of total bid value", "Cumulative share of value"]
    ws.append(header)
    style_header(ws, 1, len(header))
    for c in V["companies"]:
        ws.append([
            c["rank"], c["company"], c["n_contracts"], c["n_tenders"],
            round(c["total_bid"]), c["avg_bid"], c["median_bid"], c["min_bid"],
            c["max_bid"], c["n_won_ccsj"], c["win_rate"],
            c["pct_total"], c["cum_pct_total"],
        ])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=5, max_col=9):
        for cell in row:
            if cell.value is not None:
                cell.number_format = MONEY
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=11, max_col=13):
        for cell in row:
            if cell.value is not None:
                cell.number_format = PCT2
    for col, w in zip("ABCDEFGHIJKLM", [6, 34, 13, 13, 16, 13, 13, 13, 13, 15, 11, 12, 12]):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"

    # =============================================================== Contracts
    ws = wb.create_sheet("Contracts")
    header = ["CCSJ", "Let date", "County", "District", "Project name",
              "Project type", "Classification", "Bidders", "Tenders (incl. alt.)",
              "Low bid ($)", "Engineer estimate ($)", "Bid/Estimate",
              "Low bidder(s)", "Official flag"]
    ws.append(header)
    style_header(ws, 1, len(header))
    for c in V["contracts"]:
        ws.append([
            c["ccsj"], c["let_date"], c["county"], c["district"], c["project_name"],
            c["project_type"], c["project_classification"], c["n_bidders"],
            c["n_tenders"], c["low_bid"], c["ee"], c["ratio"],
            c["winner"], c["flagged"],
        ])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=10, max_col=11):
        for cell in row:
            if cell.value is not None:
                cell.number_format = MONEY
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=12, max_col=12):
        for cell in row:
            if cell.value is not None:
                cell.number_format = PCT2
    for col, w in zip("ABCDEFGHIJKLMN", [13, 11, 16, 14, 40, 22, 18, 9, 12, 14, 16, 11, 30, 22]):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"

    # ============================================================ By Year
    ws = wb.create_sheet("By Year")
    header = ["Let year", "Contracts", "Tenders", "Avg bidders",
              "Award volume ($M)", "Distinct companies"]
    ws.append(header)
    style_header(ws, 1, len(header))
    for row in V["year_rows"]:
        ws.append([row["key"], row["contracts"], row["tenders"],
                   round(row["avg_bidders"], 2) if row["avg_bidders"] is not None else None,
                   round(row["volume"] / 1e6, 3), row["companies"]])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=5, max_col=5):
        for cell in row:
            if cell.value is not None:
                cell.number_format = MONEY2
    ws.column_dimensions["A"].width = 10
    for col in "BCDEF":
        ws.column_dimensions[col].width = 16
    add_bar_chart(ws, "A8",
                  cats=(1, 2, ws.max_row), data=(2, 1, ws.max_row, 2),
                  title="Contracts by letting year", ytitle="Contracts", xtitle="Year",
                  height=8.5, width=15)

    # ========================================================== By District
    ws = wb.create_sheet("By District")
    header = ["District", "Contracts", "Tenders", "Avg bidders",
              "Award volume ($M)", "Distinct companies"]
    ws.append(header)
    style_header(ws, 1, len(header))
    for row in V["dist_rows"]:
        ws.append([row["key"], row["contracts"], row["tenders"],
                   round(row["avg_bidders"], 2) if row["avg_bidders"] is not None else None,
                   round(row["volume"] / 1e6, 3), row["companies"]])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=5, max_col=5):
        for cell in row:
            if cell.value is not None:
                cell.number_format = MONEY2
    ws.column_dimensions["A"].width = 18
    for col in "BCDEF":
        ws.column_dimensions[col].width = 16
    top = min(15, ws.max_row - 1)
    add_bar_chart(ws, "A8",
                  cats=(1, 2, top + 1), data=(2, 1, top + 1, 2),
                  title="Top 15 districts by contract count", ytitle="Contracts",
                  xtitle="District", height=9.5, width=18)

    # ============================================================ By County
    ws = wb.create_sheet("By County")
    header = ["County", "Contracts", "Tenders", "Avg bidders",
              "Award volume ($M)", "Distinct companies"]
    ws.append(header)
    style_header(ws, 1, len(header))
    for row in V["county_rows"]:
        ws.append([row["key"], row["contracts"], row["tenders"],
                   round(row["avg_bidders"], 2) if row["avg_bidders"] is not None else None,
                   round(row["volume"] / 1e6, 3), row["companies"]])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=5, max_col=5):
        for cell in row:
            if cell.value is not None:
                cell.number_format = MONEY2
    ws.column_dimensions["A"].width = 24
    for col in "BCDEF":
        ws.column_dimensions[col].width = 16
    top = min(15, ws.max_row - 1)
    add_bar_chart(ws, "A8",
                  cats=(1, 2, top + 1), data=(2, 1, top + 1, 2),
                  title="Top 15 counties by contract count", ytitle="Contracts",
                  xtitle="County", height=9.5, width=18)

    # ============================================= Simulation Profiles
    ws = wb.create_sheet("Simulation Profiles")
    ws["A1"] = ("Parameters to build synthetic 'imaginary' company profiles for time "
                "frames OUTSIDE the observed bid-data window")
    ws["A1"].font = Font(bold=True, size=12)
    ws["A2"] = ("Observed window: 2024-09-06 .. 2026-11-05. Everything below is derived "
                "from observed data only (no look-ahead).")
    ws["A2"].font = Font(italic=True, size=9)

    bid_fit = V.get("bid_fit")
    low_fit = V.get("low_fit")
    ee_fit = V.get("ee_fit")
    corr_ln = V.get("corr_ln")
    gini_company = V.get("gini_company")
    top_shares = V.get("top_shares")
    bidder_pmf = V.get("bidder_pmf")
    win_prob_rows = V.get("win_prob_rows")
    annual_stats = V.get("annual_stats")
    seasonality = V.get("seasonality")
    extra_variants = V.get("extra_variants")
    tenders_with_variant = V.get("tenders_with_variant")
    ccsj_with_variant = V.get("ccsj_with_variant")
    type_rows = V.get("type_rows")
    class_rows = V.get("class_rows")
    year_stability = V.get("year_stability")
    n_tenders_total = V.get("n_tenders_total")
    n_contracts = V.get("n_contracts")

    r = 4
    ws.cell(row=r, column=1, value="1) DISTRIBUTION FITS (log-normal on $ values)").font = BOLD
    r += 1
    hdr = ["Series", "N", "Min ($)", "Max ($)", "ln-mean", "ln-std", "Median ($)", "Geom std"]
    for j, h in enumerate(hdr, start=1):
        ws.cell(row=r, column=j, value=h)
    style_header(ws, r, len(hdr))
    r += 1
    for fit in (bid_fit, low_fit, ee_fit):
        if fit is None:
            continue
        ws.cell(row=r, column=1, value=fit["label"])
        ws.cell(row=r, column=2, value=fit["n"])
        ws.cell(row=r, column=3, value=round(fit["min"])).number_format = MONEY
        ws.cell(row=r, column=4, value=round(fit["max"])).number_format = MONEY
        ws.cell(row=r, column=5, value=round(fit["ln_mu"], 4))
        ws.cell(row=r, column=6, value=round(fit["ln_sd"], 4))
        ws.cell(row=r, column=7, value=round(fit["median"])).number_format = MONEY
        ws.cell(row=r, column=8, value=round(fit["gsd"], 4))
        r += 1
    ws.cell(row=r, column=1, value="ln(low bid) vs ln(engineer estimate) Pearson r")
    ws.cell(row=r, column=2, value=round(corr_ln, 4) if corr_ln is not None else "n/a")
    r += 2

    ws.cell(row=r, column=1, value="2) MARKET CONCENTRATION (company total bid values)").font = BOLD
    r += 1
    ws.cell(row=r, column=1, value="Gini coefficient")
    ws.cell(row=r, column=2, value=round(gini_company, 4) if gini_company is not None else "n/a")
    r += 1
    for p in (0.01, 0.05, 0.10, 0.20, 0.50):
        ws.cell(row=r, column=1, value="Top %d%% of companies share of bid value" % int(p * 100))
        ws.cell(row=r, column=2, value=top_shares[p]).number_format = PCT2
        r += 1
    r += 1

    ws.cell(row=r, column=1, value="3) COMPETITION: bidders per contract + empirical win share").font = BOLD
    r += 1
    comp_hdr = r
    ws.cell(row=r, column=1, value="Bidders").font = BOLD
    ws.cell(row=r, column=2, value="Contracts").font = BOLD
    ws.cell(row=r, column=3, value="Share of contracts").font = BOLD
    ws.cell(row=r, column=4, value="Bids").font = BOLD
    ws.cell(row=r, column=5, value="Win share (low-bid flags / bids)").font = BOLD
    style_header(ws, r, 5)
    r += 1
    pmf_start = r
    wp_map = {lab: (flag, tn, sh) for lab, flag, tn, sh in win_prob_rows}
    for label, cnt, share in bidder_pmf:
        ws.cell(row=r, column=1, value=label)
        ws.cell(row=r, column=2, value=cnt)
        ws.cell(row=r, column=3, value=share).number_format = PCT2
        if label in wp_map:
            ws.cell(row=r, column=4, value=wp_map[label][1])
            ws.cell(row=r, column=5, value=wp_map[label][2]).number_format = PCT2
        r += 1
    pmf_end = r - 1
    r += 1

    ws.cell(row=r, column=1, value="4) COMPANY ACTIVITY RATES (contracts per active year)").font = BOLD
    r += 1
    for k in ("n_companies", "mean", "median", "p90", "max"):
        ws.cell(row=r, column=1, value=k)
        v = annual_stats[k]
        ws.cell(row=r, column=2, value=round(v, 3) if isinstance(v, float) else v)
        r += 1
    y2025 = next((row for row in V["year_rows"] if str(row["key"]) == "2025"), None)
    if y2025:
        ws.cell(row=r, column=1, value="contracts in full year 2025")
        ws.cell(row=r, column=2, value=y2025["contracts"])
        r += 1
    r += 1

    ws.cell(row=r, column=1, value="5) SEASONALITY (monthly factor, 2025 full year; mean=1)").font = BOLD
    r += 1
    seas_hdr = r
    ws.cell(row=r, column=1, value="Month").font = BOLD
    ws.cell(row=r, column=2, value="Contracts (2025)").font = BOLD
    ws.cell(row=r, column=3, value="Seasonal factor").font = BOLD
    style_header(ws, r, 3)
    r += 1
    seas_start = r
    for m, cnt, fac in seasonality:
        ws.cell(row=r, column=1, value=m)
        ws.cell(row=r, column=2, value=cnt)
        ws.cell(row=r, column=3, value=round(fac, 3) if fac is not None else None)
        r += 1
    seas_end = r - 1
    r += 1

    ws.cell(row=r, column=1, value="6) ALTERNATIVE BIDS (a company, several bids per letting)").font = BOLD
    r += 1
    ws.cell(row=r, column=1, value="Extra variants beyond primary tenders")
    ws.cell(row=r, column=2, value=extra_variants)
    r += 1
    ws.cell(row=r, column=1, value="Tenders with >1 variant")
    ws.cell(row=r, column=2, value=tenders_with_variant)
    ws.cell(row=r, column=3, value=tenders_with_variant / n_tenders_total if n_tenders_total else None).number_format = PCT2
    r += 1
    ws.cell(row=r, column=1, value="Contracts with >=1 variant bidder")
    ws.cell(row=r, column=2, value=ccsj_with_variant)
    r += 1
    r += 1

    ws.cell(row=r, column=1, value="7) PROJECT MIX (share of contracts)").font = BOLD
    r += 1
    ws.cell(row=r, column=1, value="Project type").font = BOLD
    ws.cell(row=r, column=2, value="Contracts").font = BOLD
    ws.cell(row=r, column=3, value="Share").font = BOLD
    style_header(ws, r, 3)
    r += 1
    for k, v in type_rows:
        ws.cell(row=r, column=1, value=k)
        ws.cell(row=r, column=2, value=v)
        ws.cell(row=r, column=3, value=v / n_contracts).number_format = PCT2
        r += 1
    ws.cell(row=r, column=1, value="Project classification").font = BOLD
    ws.cell(row=r, column=2, value="Contracts").font = BOLD
    ws.cell(row=r, column=3, value="Share").font = BOLD
    style_header(ws, r, 3)
    r += 1
    for k, v in class_rows:
        ws.cell(row=r, column=1, value=k)
        ws.cell(row=r, column=2, value=v)
        ws.cell(row=r, column=3, value=v / n_contracts).number_format = PCT2
        r += 1
    r += 1

    ws.cell(row=r, column=1, value="8) YEARLY STABILITY (does the window look stationary?)").font = BOLD
    r += 1
    hdr = ["Let year", "Contracts", "Avg bidders", "Mean low bid ($)", "Median low bid ($)", "Mean bid/est"]
    for j, h in enumerate(hdr, start=1):
        ws.cell(row=r, column=j, value=h)
    style_header(ws, r, len(hdr))
    r += 1
    for ys in year_stability:
        ws.cell(row=r, column=1, value=ys["year"])
        ws.cell(row=r, column=2, value=ys["contracts"])
        ws.cell(row=r, column=3, value=round(ys["avg_bidders"], 3))
        if ys["mean_low"] is not None:
            ws.cell(row=r, column=4, value=round(ys["mean_low"])).number_format = MONEY
        if ys["median_low"] is not None:
            ws.cell(row=r, column=5, value=round(ys["median_low"])).number_format = MONEY
        if ys["mean_ratio"] is not None:
            ws.cell(row=r, column=6, value=round(ys["mean_ratio"], 4))
        r += 1
    r += 1

    ws.cell(row=r, column=1, value=("Purpose: sample from these distributions to synthesize a "
                                    "company's bid stream for dates OUTSIDE the observed window. "
                                    "Caveats in 'Methodology & Notes' and the critique note in "
                                    "PROJECT_JOURNAL.md."))
    ws.cell(row=r, column=1).font = Font(italic=True, size=9)

    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 16
    ws.column_dimensions["D"].width = 12
    ws.column_dimensions["E"].width = 12
    ws.column_dimensions["F"].width = 12
    ws.column_dimensions["G"].width = 16
    ws.column_dimensions["H"].width = 12

    add_bar_chart(ws, "I2",
                  cats=(1, pmf_start, pmf_start + len(win_prob_rows) - 1),
                  data=(5, comp_hdr, pmf_start + len(win_prob_rows) - 1, 5),
                  title="Empirical win share by # bidders", ytitle="Win share",
                  xtitle="Bidders", height=9.0, width=14.0)
    add_bar_chart(ws, "I20",
                  cats=(1, seas_start, seas_end),
                  data=(3, seas_hdr, seas_end, 3),
                  title="Monthly seasonality (factor, 2025)", ytitle="Factor",
                  xtitle="Month", height=9.0, width=14.0)

    # Machine-readable profile parameters (for the simulator scripts)
    import csv as _csv
    profile_csv = os.path.join("output", "company_profile_parameters.csv")
    with open(profile_csv, "w", encoding="utf-8", newline="") as f:
        w = _csv.writer(f)
        w.writerow(["section", "metric", "value", "note"])
        for fit in (bid_fit, low_fit, ee_fit):
            if fit is None:
                continue
            for k in ("n", "min", "max", "ln_mu", "ln_sd", "median", "gsd"):
                w.writerow(["distribution_fit", "%s_%s" % (fit["label"].split(" (")[0].replace(" ", "_").replace("'", ""), k),
                            fit[k], "log-normal fit on %s" % fit["label"]])
        if corr_ln is not None:
            w.writerow(["distribution_fit", "corr_ln_lowbid_estimate", round(corr_ln, 6), "Pearson r on logs"])
        if gini_company is not None:
            w.writerow(["concentration", "gini_company_bid_value", round(gini_company, 6), "company total bid values"])
        for p, v in top_shares.items():
            w.writerow(["concentration", "top_share_%02d" % int(p * 100), round(v, 6), "cumulative share of bid value"])
        for lab, flag, tn, sh in win_prob_rows:
            if sh is not None:
                w.writerow(["competition", "win_share_bidders_%s" % lab, round(sh, 6), "low-bid flags / bids"])
        for k in ("mean", "median", "p90", "max"):
            w.writerow(["company_activity", "annual_rate_%s" % k, round(annual_stats[k], 6), "contracts per active year"])
        if y2025:
            w.writerow(["company_activity", "contracts_full_year_2025", y2025["contracts"], ""])
        for m, cnt, fac in seasonality:
            if fac is not None:
                w.writerow(["seasonality", "factor_%s" % m.lower(), round(fac, 6), "2025 full year, mean=1"])
        w.writerow(["alternative_bids", "extra_variants", extra_variants, "sum(n_variants-1)"])
        w.writerow(["alternative_bids", "tenders_with_variant", tenders_with_variant, ""])
        w.writerow(["alternative_bids", "contracts_with_variant", ccsj_with_variant, ""])
        for k, v in type_rows:
            w.writerow(["project_mix", "type_%s" % k, v, "contracts"])
        for k, v in class_rows:
            w.writerow(["project_mix", "class_%s" % k, v, "contracts"])
        for ys in year_stability:
            w.writerow(["yearly_stability", "contracts_%d" % ys["year"], ys["contracts"], ""])
            w.writerow(["yearly_stability", "mean_low_bid_%d" % ys["year"],
                        round(ys["mean_low"], 2) if ys["mean_low"] is not None else "", ""])
            w.writerow(["yearly_stability", "avg_bidders_%d" % ys["year"],
                        round(ys["avg_bidders"], 4), ""])
    print("wrote %s" % profile_csv)

    # ================================================ Charts - Concentration
    ws = wb.create_sheet("Charts - Concentration")
    ws.append(["Rank", "Company", "Total bid value ($)",
               "Cum. share of companies", "Cum. share of bid value"])
    style_header(ws, 1, 5)
    for c in V["companies"]:
        ws.append([c["rank"], c["company"], round(c["total_bid"]),
                   c["cum_pct_companies"], c["cum_pct_total"]])
    n = V["companies"][-1]["rank"] if V["companies"] else 0
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=3, max_col=3):
        for cell in row:
            if cell.value is not None:
                cell.number_format = MONEY
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=4, max_col=5):
        for cell in row:
            if cell.value is not None:
                cell.number_format = PCT2
    for col, w in zip("ABCDE", [6, 34, 16, 13, 13]):
        ws.column_dimensions[col].width = w

    add_scatter_chart(ws, "G2", 4, 5, n,
                      "Concentration: companies sorted by total bid value",
                      ytitle="Cumulative share of bid value",
                      xtitle="Cumulative share of companies", height=12.0, width=18.0)

    top = min(20, n)
    add_bar_chart(ws, "G26",
                  cats=(2, 2, top + 1), data=(3, 2, top + 1, 3),
                  title="Top 20 companies by total bid value", ytitle="$",
                  xtitle="Company", height=11.0, width=18.0)

    # ============================================ Charts - Award Percentiles
    ws = wb.create_sheet("Charts - Award Percentiles")
    ws.append(["Percentile", "Low bid per contract ($)"])
    style_header(ws, 1, 2)
    for p, v in V["award_pcts"]:
        ws.append([p, round(v)])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=2, max_col=2):
        for cell in row:
            if cell.value is not None:
                cell.number_format = MONEY
    ws.column_dimensions["A"].width = 12
    ws.column_dimensions["B"].width = 22
    add_bar_chart(ws, "D2",
                  cats=(1, 2, ws.max_row), data=(2, 1, ws.max_row, 2),
                  title="Award size (low bid per contract) by percentile",
                  ytitle="$", xtitle="Percentile", height=11.0, width=16.0)

    # ==================================================== Charts - Bid Sizes
    ws = wb.create_sheet("Charts - Bid Sizes")
    ws.append(["Bidders per contract", "Contracts"])
    style_header(ws, 1, 2)
    for label, cnt in zip([b[2] for b in V["bidder_buckets"]], V["bidder_hist"]):
        ws.append([label, cnt])
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 12
    add_bar_chart(ws, "D2",
                  cats=(1, 2, ws.max_row), data=(2, 1, ws.max_row, 2),
                  title="Number of bidders per contract", ytitle="Contracts",
                  xtitle="Bidders", height=10.0, width=16.0)

    r0 = ws.max_row + 3
    ws.cell(row=r0 - 1, column=1, value="Bid amount buckets (all tenders)").font = BOLD
    ws.cell(row=r0, column=1, value="Bucket").font = BOLD
    ws.cell(row=r0, column=2, value="Tenders").font = BOLD
    style_header(ws, r0, 2)
    for label, cnt in zip([b[2] for b in BID_BUCKETS], V["bid_hist"]):
        ws.cell(row=r0 + 1, column=1, value=label)
        ws.cell(row=r0 + 1, column=2, value=cnt)
        r0 += 1
    add_bar_chart(ws, "D20",
                  cats=(1, r0 - len(BID_BUCKETS), r0 - 1),
                  data=(2, r0 - len(BID_BUCKETS), r0 - 1, 2),
                  title="Bid amount distribution (log-scaled buckets)",
                  ytitle="Tenders", xtitle="Bid amount bucket", height=10.0, width=17.0)

    # ================================================= Charts - Bid to Estimate
    ws = wb.create_sheet("Charts - Bid to Estimate")
    ws.append(["Bid / Engineer's estimate bucket", "Contracts"])
    style_header(ws, 1, 2)
    for label, cnt in zip([b[2] for b in RATIO_BUCKETS], V["ratio_hist"]):
        ws.append([label, cnt])
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 12
    add_bar_chart(ws, "D2",
                  cats=(1, 2, ws.max_row), data=(2, 1, ws.max_row, 2),
                  title="Low bid relative to engineer's estimate",
                  ytitle="Contracts", xtitle="Bid / Estimate", height=10.0, width=17.0)

    # ================================================= Charts - Monthly Activity
    ws = wb.create_sheet("Charts - Monthly Activity")
    ws.append(["Month", "Contracts", "Award volume ($M)"])
    style_header(ws, 1, 3)
    for ym, d in V["month_rows"]:
        ws.append([ym, d["contracts"], round(d["volume"] / 1e6, 3)])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=3, max_col=3):
        for cell in row:
            if cell.value is not None:
                cell.number_format = MONEY2
    ws.column_dimensions["A"].width = 10
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 16
    add_bar_chart(ws, "E2",
                  cats=(1, 2, ws.max_row), data=(2, 1, ws.max_row, 2),
                  title="Contracts by letting month", ytitle="Contracts",
                  xtitle="Month", height=10.0, width=22.0)
    add_line_chart(ws, "E20",
                   cats=(1, 2, ws.max_row), data=(3, 1, ws.max_row, 3),
                   title="Award volume ($M) by letting month", ytitle="$M",
                   height=10.0, width=22.0)

    # ==================================================== Methodology & Notes
    ws = wb.create_sheet("Methodology & Notes")
    notes = [
        ("Definitions", ""),
        ("Bid / tender", "A distinct (CCSJ, vendor) record from the bid tabulations; "
         "a vendor submitting several alternative bids on one letting counts once "
         "(primary variant kept; alternatives counted in 'Tenders incl. alt.')."),
        ("Company", "As reported by TxDOT in VENDOR NAME (raw string). "
         "656 distinct strings; after light normalization the distinct count is shown "
         "on Summary (see caveat below)."),
        ("Engineer's estimate", "Rows for the pseudo-vendor 'Txdot Engineer's Estimate' "
         "(rank EE) are excluded from company/contract stats; the estimate amount is "
         "kept per contract for bid-to-estimate comparisons."),
        ("Award / low bid", "The bid file has NO award date or status. 'Award size' is "
         "proxied by the LOW (winning) bid = min BID TOTAL AMOUNT per CCSJ. Award "
         "status/winner for lets 2024-11-06+ lives in data/hyperfile_data.csv "
         "(Tableau export); not joined here."),
        ("Win rate", "Contracts where the company carries TxDOT's LOW BIDDER FLAG "
         "divided by contracts bid. 38 CCSJs carry two flagged vendors (alternative "
         "bids); a company is counted once per CCSJ."),
        ("Percentiles", "Linear interpolation between sorted values (p-index = "
         "p/100 * (n-1))."),
        ("Buckets", "Bid amounts are grouped in log-scaled buckets; bid/estimate "
         "ratio in the buckets shown on the chart sheet."),
        ("Caveats", ""),
        ("Name variants", "Same firm can appear under slightly different vendor "
         "strings (e.g. 'WEBBER, LLC' vs 'WEBBER INFRASTRUCTURE MANAGEMENT, INC.'); "
         "per-company sheets use raw strings, so totals for such groups are split."),
        ("Coverage", "Bid depth exists only for lets 2024-09-06..2026-11-05 (TxDOT "
         "archive depth); pre-2024 only winner-level data exists. Recent lets "
         "(~mid-Sep-2026 onward) were not yet awarded at data end 2026-11-11."),
        ("Alternative bids", "A company may submit multiple alternatives per letting; "
         "these are counted in tender totals but the contract is bid once."),
        ("Missing values", "Contracts without a bid total or estimate are excluded "
         "from the corresponding money statistics."),
        ("Reproducibility", "Re-run: python scripts/company_stats.py. Tender summary "
         "cache: output/extractor_cache/tender_summary.csv."),
    ]
    r = 1
    for k, v in notes:
        ws.cell(row=r, column=1, value=k).font = BOLD
        ws.cell(row=r, column=2, value=v)
        r += 1
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 110

    os.makedirs(os.path.dirname(OUT_XLSX), exist_ok=True)
    wb.save(OUT_XLSX)
    print("saved %s" % OUT_XLSX)
    print("companies=%d (norm=%d) contracts=%d tenders=%d avg_bidders=%.3f"
          % (len(V["companies"]), len(V["norm_names"]), V["n_contracts"],
             V["n_tenders_total"], V["n_tenders_total"] / V["n_contracts"]))
    print("total_bid_value=$%.0f award_volume=$%.0f mean_low_bid=$%.0f median_low_bid=$%.0f"
          % (sum(V["all_tender_totals"]), sum(V["bid_totals"]),
             statistics.mean(V["bid_totals"]), statistics.median(V["bid_totals"])))
    print("mean_ratio=%.4f median_ratio=%.4f under_estimate_share=%.4f"
          % (statistics.mean(V["ratios"]), statistics.median(V["ratios"]),
             sum(1 for x in V["ratios"] if x <= 1.0) / len(V["ratios"])))


if __name__ == "__main__":
    main()
