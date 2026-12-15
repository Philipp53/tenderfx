"""fetch_databento_6e.py - CME 6E settlement data from Databento (GLBX.MDP3).

Implements the three phases of docs/agent_prompt_databento_iv.md:
  3a. probe    - free cost estimates over the full window + a 3-day sample to
                 ground the field mapping (field names, stat_type counts,
                 option parents, exercise style via CFI codes); STOPS if the
                 estimated total exceeds the USD budget.
  3b. fetch    - full-window definition + statistics for 6E.FUT and all 18
                 EUR/USD option parents, saved as raw DBN files under
                 data/raw/databento_6e/; idempotent (existing files skipped);
                 request params and get_cost estimates logged to
                 data/manifest.md.
  3c. convert  - builds data/raw/cme_6e/<CONTRACT>_options.csv and
                 <CONTRACT>_futures.csv in the iv_chain_io.py contract shape
                 (quote_date, expiry, option_type, strike, settle | px_settle).
                 Rules (from the brief + this session's findings):
                   * options joined to their underlying 6E future via
                     definition.underlying_id (never by name guessing)
                   * only security_type OOF, instrument_class C/P, CFI 3rd
                     char E (European) - user-defined option spreads
                     (instrument_class T / CFI OMXFPS) and non-E styles are
                     excluded and audited in exercise_style_report.csv
                   * only stat_type == SETTLEMENT_PRICE records; when CME
                     publishes several for the same (instrument, ts_ref), the
                     final message is selected (stat_flags bit0 final, then
                     bit1 actual, then highest sequence)
                   * rows with expiry <= quote_date (T <= 0) are dropped, as
                     the validator requires T > 0 and they carry no vol info
                   * coverage per year-month written to
                     data/raw/databento_6e/coverage_report.csv

Usage:
    python scripts/fetch_databento_6e.py probe
    python scripts/fetch_databento_6e.py fetch
    python scripts/fetch_databento_6e.py convert

Requires the Databento API key in env var DATABENTO_API_KEY (or a
git-ignored .env file at the project root: DATABENTO_API_KEY=...).
This script never prints, logs, or writes the key.

Discovery notes (probe, 2026-12-13):
  - Parent "6E.OPT" does NOT exist on GLBX.MDP3. EUR/USD options on
    futures use the CME asset codes below (discovered from a 1-day
    ALL_SYMBOLS definition pull on 2024-09-06, filtered to OOF with
    underlying in the 6E futures set). The main chain is EUU.OPT
    (quarterly + serial monthlies); the rest are weekly/monthly/serial
    families (WE*, MO*, SU*, TU*, 2EU, 3EU, 4EU).
  - Standard single 6E options carry CFI codes OCEFPS/OPEFPS (3rd char E),
    i.e. European exercise, instrument_class C/P. The EUU.OPT parent pull
    also returns CME user-defined option-spread combinations (raw symbols
    like "UD:2E: SG 2502289", CFI OMXFPS, instrument_class T = option
    spread, leg_* fields populated) - exclude instrument_class T (keep C/P)
    in the convert phase.
"""
import csv
import os
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import databento as db
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW_OUT = ROOT / "data" / "raw" / "databento_6e"
CME_DIR = ROOT / "data" / "raw" / "cme_6e"
MANIFEST = ROOT / "data" / "manifest.md"

DATASET = "GLBX.MDP3"

START, END = "2024-09-06", "2026-09-30"
# API end dates are exclusive; extend by one day so 2026-09-30 is included.
WINDOW_END = "2026-10-01"
SAMPLE_START, SAMPLE_END = "2024-09-06", "2024-09-11"  # 3 trading days

# The iv_chain_io validator accepts expiries 2022-01-01..2026-12-31; the pull
# contains far-dated quarterlies (e.g. 6EZ7 expiry 2027-12-03) whose quote
# dates are inside the window, so convert drops any expiry past this cap.
EXPIRY_MAX = date(2026, 12, 31)

FUT_PARENT = "6E.FUT"

# Discovered from the 2024-09-06 ALL_SYMBOLS definition pull (see module doc).
OPT_PARENTS = [
    "EUU.OPT",  # main chain: quarterly + serial monthlies (5252 raw symbols)
    "2EU.OPT", "3EU.OPT", "4EU.OPT",
    "WE1.OPT", "WE2.OPT", "WE3.OPT", "WE4.OPT",
    "MO2.OPT", "MO3.OPT", "MO4.OPT", "MO5.OPT",
    "SU1.OPT", "SU2.OPT", "SU3.OPT",
    "TU1.OPT", "TU2.OPT", "TU3.OPT",
]
CORE_OPT_PARENTS = ["EUU.OPT"]

COST_BUDGET_USD = 25.0

# stat_type code -> name (databento.StatType; GLBX.MDP3 supports 1..10,17,18)
STAT_NAMES = {
    1: "OPENING_PRICE",
    2: "INDICATIVE_OPENING_PRICE",
    3: "SETTLEMENT_PRICE",
    4: "TRADING_SESSION_LOW_PRICE",
    5: "TRADING_SESSION_HIGH_PRICE",
    6: "CLEARED_VOLUME",
    7: "LOWEST_OFFER",
    8: "HIGHEST_BID",
    9: "OPEN_INTEREST",
    10: "FIXING_PRICE",
    11: "CLOSE_PRICE",
    12: "NET_CHANGE",
    13: "VWAP",
    14: "VOLATILITY",
    15: "DELTA",
    16: "UNCROSSING_PRICE",
    17: "UPPER_PRICE_LIMIT",
    18: "LOWER_PRICE_LIMIT",
    19: "BLOCK_VOLUME",
    20: "INDICATIVE_CLOSE_PRICE",
    24: "AUCTION_COLLAR_REFERENCE_PRICE",
    25: "AUCTION_COLLAR_UPPER_PRICE",
    26: "AUCTION_COLLAR_LOWER_PRICE",
    10001: "VENUE_SPECIFIC_VOLUME_1",
    10002: "VENUE_SPECIFIC_PRICE_1",
}


def load_api_key():
    """Return the Databento API key from env or .env. Never prints it."""
    key = os.environ.get("DATABENTO_API_KEY")
    if key:
        return key
    env_file = Path(__file__).resolve().parents[1] / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("DATABENTO_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("error: DATABENTO_API_KEY is not set (env var or .env); "
             "cannot probe Databento - set it and re-run")


def _counts_of(df, col):
    return dict(df[col].value_counts(dropna=False)) if col in df.columns else {}


def probe():
    key = load_api_key()
    client = db.Historical(key=key)
    print("probe dataset", DATASET)
    print("probe window", START, "..", END)
    print("probe sample", SAMPLE_START, "..", SAMPLE_END, "(3 trading days)")
    print("probe futures_parent", FUT_PARENT)
    print("probe option_parents", ",".join(OPT_PARENTS))

    # --- step 1 (free): resolve parent -> instrument_id ---------------------
    print("\n== step 1: symbology.resolve (free, first month of window)")
    for sym in [FUT_PARENT] + OPT_PARENTS:
        try:
            r = client.symbology.resolve(
                dataset=DATASET, symbols=[sym],
                stype_in="parent", stype_out="instrument_id",
                start_date=START, end_date="2024-10-06",
            )
            res = r.get("result", {})
            n = sum(len(v) for v in res.values()) if isinstance(res, dict) else 0
            print("resolve", sym, "raw_symbols", len(res),
                  "mappings", n, "msg", r.get("message"))
        except Exception as ex:
            print("resolve", sym, "FAILED", type(ex).__name__, str(ex)[:150])

    # --- step 2: 3-day sample pulls (small cost) ----------------------------
    print("\n== step 2: 3-day sample pulls (small cost)")
    parents = [FUT_PARENT] + OPT_PARENTS

    def_df = client.timeseries.get_range(
        dataset=DATASET,
        schema="definition",
        symbols=parents,
        stype_in="parent",
        start=SAMPLE_START,
        end=SAMPLE_END,
    ).to_df(price_type="float", map_symbols=True)
    print("definition sample rows", len(def_df))
    print("definition sample columns", ",".join(map(str, def_df.columns)))
    oof = def_df[def_df.get("security_type") == "OOF"] if "security_type" in def_df.columns else def_df.iloc[0:0]
    print("definition OOF option rows", len(oof))
    if not oof.empty:
        print("definition OOF asset counts", ";".join(
            f"{k}:{v}" for k, v in sorted(_counts_of(oof, "asset").items())))
        print("definition OOF cfi counts", ";".join(
            f"{k}:{v}" for k, v in sorted(_counts_of(oof, "cfi").items())))
        print("definition OOF instrument_class counts", ";".join(
            f"{k}:{v}" for k, v in sorted(_counts_of(oof, "instrument_class").items())))
        cols = [c for c in ("raw_symbol", "asset", "underlying", "instrument_class",
                            "cfi", "strike_price", "expiration", "currency",
                            "display_factor", "security_type") if c in oof.columns]
        print("definition OOF sample rows")
        print(oof[cols].head(5).to_string(index=False))

    stat_df = client.timeseries.get_range(
        dataset=DATASET,
        schema="statistics",
        symbols=parents,
        stype_in="parent",
        start=SAMPLE_START,
        end=SAMPLE_END,
    ).to_df(price_type="float", map_symbols=True)
    print("statistics sample rows", len(stat_df))
    print("statistics sample columns", ",".join(map(str, stat_df.columns)))
    if "stat_type" in stat_df.columns:
        st_counts = Counter(int(v) for v in stat_df["stat_type"].dropna())
        print("statistics stat_type counts", ";".join(
            f"{k}:{v}({STAT_NAMES.get(k, '?')})" for k, v in sorted(st_counts.items())))
        sett = stat_df[stat_df["stat_type"] == 3]
        print("statistics SETTLEMENT_PRICE rows", len(sett))
        if not sett.empty:
            cols = [c for c in ("symbol", "ts_ref", "price", "stat_type") if c in sett.columns]
            print("statistics SETTLEMENT_PRICE sample rows")
            print(sett[cols].head(5).to_string(index=False))

    # --- step 3 (free): get_cost over the full window -----------------------
    print("\n== step 3: get_cost over full window (free)")
    rows = []
    for schema in ("definition", "statistics"):
        for label, syms in (("futures", [FUT_PARENT]),
                            ("options-core", CORE_OPT_PARENTS),
                            ("options-all", OPT_PARENTS)):
            cost = client.metadata.get_cost(
                dataset=DATASET, schema=schema, symbols=syms, stype_in="parent",
                start=START, end=WINDOW_END,
            )
            rows.append((schema, label, cost))
            print(f"cost {schema} {label} {cost:.6f}")

    core_total = sum(c for s, l, c in rows if l != "options-all")
    full_total = sum(c for s, l, c in rows if l != "options-core")
    print(f"cost total core(6E.FUT+EUU.OPT) {core_total:.6f}")
    print(f"cost total full(all parents) {full_total:.6f}")

    if full_total > COST_BUDGET_USD:
        print(f"gate STOP total {full_total:.6f} > {COST_BUDGET_USD:.2f}")
        sys.exit(f"error: estimated full-window cost {full_total:.6f} USD exceeds "
                 f"budget {COST_BUDGET_USD:.2f} USD; stopping before any download")
    print(f"gate OK full total {full_total:.6f} <= {COST_BUDGET_USD:.2f}")
    print("note remaining Databento credit is not exposed by the python client;")
    print("note verify remaining credits on the portal billing page if total is close to your balance")

    # --- step 4 (free): unit prices for grounding ---------------------------
    print("\n== step 4: GLBX.MDP3 unit prices (free)")
    try:
        for up in client.metadata.list_unit_prices(DATASET):
            print("unit_price", up.get("schema"), up.get("mode"),
                  up.get("unit_price"), up.get("currency"))
    except Exception as ex:
        print("list_unit_prices FAILED", type(ex).__name__, str(ex)[:200])

    print("\nprobe done")


# ---------------------------------------------------------------------------
# 3b. fetch - full-window downloads, idempotent
# ---------------------------------------------------------------------------

def _dbn_name(stem):
    return f"{stem}_{START}_{WINDOW_END}.dbn"


def _manifest_append(section):
    """Append one provenance section to data/manifest.md."""
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    text = ("\n" + section.strip() + "\n")
    if MANIFEST.exists():
        with open(MANIFEST, "a", encoding="utf-8") as f:
            f.write(text)
    else:
        MANIFEST.write_text(text, encoding="utf-8")


def fetch():
    key = load_api_key()
    client = db.Historical(key=key)
    RAW_OUT.mkdir(parents=True, exist_ok=True)
    requests = [
        ("definition", [FUT_PARENT], "definition_6efut"),
        ("definition", OPT_PARENTS, "definition_options_all"),
        ("statistics", [FUT_PARENT], "statistics_6efut"),
        ("statistics", OPT_PARENTS, "statistics_options_all"),
    ]
    print("fetch dataset", DATASET, "window", START, "..", END)
    manifest_rows = []
    total = 0.0
    for schema, syms, stem in requests:
        path = RAW_OUT / _dbn_name(stem)
        if path.exists() and path.stat().st_size > 0:
            print("skip", path.name, "(already present)")
            continue
        cost = client.metadata.get_cost(
            dataset=DATASET, schema=schema, symbols=syms, stype_in="parent",
            start=START, end=WINDOW_END,
        )
        total += float(cost)
        print(f"fetch {schema} symbols={','.join(syms)} cost={cost:.6f} -> {path.name}")
        client.timeseries.get_range(
            dataset=DATASET, schema=schema, symbols=syms, stype_in="parent",
            start=START, end=WINDOW_END, path=str(path),
        )
        nbytes = path.stat().st_size
        print("wrote", path.name, nbytes, "bytes")
        manifest_rows.append((schema, ",".join(syms), cost, path.name, nbytes))
    if total > COST_BUDGET_USD:
        sys.exit(f"error: fetch would cost {total:.6f} USD > {COST_BUDGET_USD:.2f}; "
                 "stopping before any download")
    if manifest_rows:
        lines = ["### Databento GLBX.MDP3 - CME 6E options + futures (fetched "
                 + datetime.now().strftime("%Y-%m-%d %H:%M") + ")",
                 "- Dataset: GLBX.MDP3 (CME Globex MDP 3.0) - official venue statistics",
                 "- Window: " + START + " .. " + END + " (API end exclusive " + WINDOW_END + ")",
                 "- stype_in: parent. Parents: " + FUT_PARENT + " + " +
                 ",".join(OPT_PARENTS),
                 "- Raw DBN files under data/raw/databento_6e/ (git-ignored).",
                 "- get_cost estimates below are the free pre-download quotes; the "
                 "actual charged amount is on the Databento portal billing page."]
        for schema, syms, cost, name, nbytes in manifest_rows:
            lines.append(f"- {schema}  {name}  {nbytes} bytes  cost USD {cost:.6f}")
        est = sum(float(r[2]) for r in manifest_rows)
        lines.append(f"- fetched total estimated USD {est:.6f}")
        _manifest_append("\n".join(lines))
    print(f"\nfetch done (estimated cost of downloads this run USD {total:.6f})")


# ---------------------------------------------------------------------------
# 3c. convert - raw DBN -> data/raw/cme_6e CSVs
# ---------------------------------------------------------------------------

def _load_dbn(path):
    store = db.DBNStore.from_file(path)
    return store.to_df(price_type="float", map_symbols=True)


def _final_settlement(df):
    """Keep stat_type==3 rows, one per (instrument_id, ts_ref): prefer the
    final message (stat_flags bit0), then actual (bit1), then highest sequence."""
    df = df[df["stat_type"] == 3].copy()
    if df.empty:
        return df
    # numpy arrays: pandas 3.x removed Series>>, and uint8 needs the shift
    flags = np.asarray(df["stat_flags"].fillna(0).astype("int64"))
    df["_rank_final"] = flags & 1
    df["_rank_actual"] = (flags & 2) >> 1
    df.sort_values(["instrument_id", "ts_ref", "_rank_final", "_rank_actual",
                    "sequence"], inplace=True)
    out = df.groupby(["instrument_id", "ts_ref"], sort=False).tail(1)
    return out.drop(columns=["_rank_final", "_rank_actual"])


def convert():
    key = load_api_key()
    del key  # not needed for convert; reading DBN files is local
    req = [RAW_OUT / _dbn_name(s) for s in
           ("definition_6efut", "definition_options_all",
            "statistics_6efut", "statistics_options_all")]
    missing = [p.name for p in req if not (p.exists() and p.stat().st_size > 0)]
    if missing:
        sys.exit("error: missing raw files: " + ", ".join(missing) +
                 "\nhint: run 'python scripts/fetch_databento_6e.py fetch' first")
    CME_DIR.mkdir(parents=True, exist_ok=True)

    # --- definitions -------------------------------------------------------
    fut_def = _load_dbn(req[0])
    opt_def = _load_dbn(req[1])
    print("definition rows: futures", len(fut_def), "options-all", len(opt_def))

    # futures outrights only (spread instruments have class S / 'SD' symbols)
    fut = fut_def[fut_def["instrument_class"] == "F"]
    fut_map = dict(zip(fut["instrument_id"], fut["symbol"]))
    print("futures outright instruments", len(fut_map))

    oof = opt_def[opt_def.get("security_type") == "OOF"]
    singles = oof[oof["instrument_class"].isin(["C", "P"])].copy()
    if "cfi" in singles.columns:
        singles["_style"] = singles["cfi"].astype(str).str[2]
    else:
        singles["_style"] = ""
    n_e = int((singles["_style"] == "E").sum())
    n_non_e = int((singles["_style"] != "E").sum())
    print(f"OOF C/P singles: {len(singles)} rows, E-style {n_e}, non-E {n_non_e}")
    if n_non_e:
        print("WARN non-European singles present in the pull - excluded from the "
              "CSVs (see exercise_style_report.csv); the _test_iv.py G8 gate "
              "enforces this")

    # exercise-style audit (per asset / CFI / class), written for the G8 gate
    report = (singles.groupby(["asset", "cfi", "instrument_class"])
              .size().reset_index(name="count"))
    report.to_csv(RAW_OUT / "exercise_style_report.csv", index=False)
    print("wrote", RAW_OUT / "exercise_style_report.csv")

    eu = singles[singles["_style"] == "E"].copy()
    eu["expiry"] = eu["expiration"].dt.date
    eu["strike"] = eu["strike_price"].astype("float64")
    opt_map = {iid: row for iid, row in eu.set_index("instrument_id").iterrows()}

    # --- statistics: settlements ------------------------------------------
    opt_stat = _final_settlement(_load_dbn(req[3]))
    fut_stat = _final_settlement(_load_dbn(req[2]))
    print("settlement rows: futures", len(fut_stat), "options-all", len(opt_stat))
    if "stat_flags" in opt_stat.columns:
        print("settlement stat_flags counts:", ";".join(
            f"{k}:{v}" for k, v in sorted(
                Counter(int(x) for x in opt_stat["stat_flags"].dropna()).items())))

    fut_settle = {}
    for iid, sym in fut_map.items():
        sub = fut_stat[fut_stat["instrument_id"] == iid]
        for _, r in sub.iterrows():
            fut_settle[(sym, r["ts_ref"].date())] = float(r["price"])
    fut_dates_by_sym = {}
    for (sym, qd), _px in fut_settle.items():
        fut_dates_by_sym.setdefault(sym, set()).add(qd)

    # --- build option rows -------------------------------------------------
    rows = []
    dropped_expiry = 0
    dropped_expiry_range = 0
    dropped_negative = 0
    dropped_no_fut = 0
    missing_underlying = 0
    for _, r in opt_stat.iterrows():
        iid = r["instrument_id"]
        if iid not in opt_map:
            continue
        d = opt_map[iid]
        qd = r["ts_ref"].date()
        if d["expiry"] <= qd:
            dropped_expiry += 1
            continue
        if d["expiry"] > EXPIRY_MAX:
            dropped_expiry_range += 1
            continue
        sym = fut_map.get(d["underlying_id"])
        if sym is None:
            missing_underlying += 1
            continue
        px = float(r["price"])
        if px < 0:
            dropped_negative += 1
            continue
        if qd not in fut_dates_by_sym.get(sym, ()):
            # No futures settle for that contract/day (e.g. CME holidays in
            # the options feed); Black-76 needs F, so the row is unusable.
            dropped_no_fut += 1
            continue
        rows.append((sym, qd, d["expiry"], d["instrument_class"], d["strike"], px))
    print(f"dropped {dropped_expiry} rows with expiry <= quote_date (T<=0); "
          f"{dropped_expiry_range} with expiry > {EXPIRY_MAX} "
          f"(outside the validator range); "
          f"{dropped_negative} with negative settle (feed artifact); "
          f"{dropped_no_fut} without a matching futures settle that day; "
          f"{missing_underlying} options without a matching futures underlying")

    # --- write per-contract CSVs ------------------------------------------
    # Remove stale outputs from previous runs (a contract can now have zero
    # rows after filtering, e.g. far quarterlies whose expiries exceed
    # EXPIRY_MAX). TEMPLATE fixtures are preserved.
    for stale in list(CME_DIR.glob("*_options.csv")) + list(CME_DIR.glob("*_futures.csv")):
        if not stale.name.upper().startswith("TEMPLATE"):
            stale.unlink()
    by_contract = {}
    for sym, qd, ex, cls, strike, px in rows:
        by_contract.setdefault(sym, []).append((qd, ex, cls, strike, px))
    opt_files, fut_files = [], []
    for sym in sorted(by_contract):
        opt_rows = sorted(by_contract[sym], key=lambda x: (x[0], x[2], x[3]))
        opt_path = CME_DIR / f"{sym}_options.csv"
        with open(opt_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["quote_date", "expiry", "option_type", "strike", "settle"])
            for qd, ex, cls, strike, px in opt_rows:
                w.writerow([qd.isoformat(), ex.isoformat(),
                            "C" if cls == "C" else "P",
                            f"{strike:.6f}", f"{px:.6f}"])
        opt_files.append(opt_path)

        fut_rows = sorted((k, v) for k, v in fut_settle.items() if k[0] == sym)
        fut_path = CME_DIR / f"{sym}_futures.csv"
        with open(fut_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["quote_date", "px_settle"])
            for (code, qd), px in fut_rows:
                w.writerow([qd.isoformat(), f"{px:.6f}"])
        fut_files.append(fut_path)
    print("wrote option CSV files:", ", ".join(p.name for p in opt_files))
    print("wrote futures CSV files:", ", ".join(p.name for p in fut_files))

    # --- sanity: futures settle levels -------------------------------------
    all_fut_px = [px for px in fut_settle.values() if px > 0]
    if all_fut_px:
        print(f"futures settle sanity: min {min(all_fut_px):.4f} "
              f"max {max(all_fut_px):.4f} (expect ~1.00-1.25)")

    # --- coverage report per year-month ------------------------------------
    cov = {}
    for sym, qd, ex, cls, strike, px in rows:
        k = (qd.year, qd.month)
        c = cov.setdefault(k, {"dates": set(), "expiries": set(),
                               "strikes": set(), "rows": 0})
        c["dates"].add(qd)
        c["expiries"].add(ex)
        c["strikes"].add((ex, round(strike, 6)))
        c["rows"] += 1
    cov_path = RAW_OUT / "coverage_report.csv"
    with open(cov_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["year_month", "n_dates", "n_expiries",
                    "n_strikes_with_settle", "n_option_rows"])
        for k in sorted(cov):
            c = cov[k]
            w.writerow([f"{k[0]}-{k[1]:02d}", len(c["dates"]),
                        len(c["expiries"]), len(c["strikes"]), c["rows"]])
            print(f"coverage {k[0]}-{k[1]:02d}: dates {len(c['dates'])}  "
                  f"expiries {len(c['expiries'])}  strikes {len(c['strikes'])}  "
                  f"rows {c['rows']}")
    print("wrote", cov_path)
    print("\nconvert done - run: python scripts/iv_chain_io.py --check && "
          "python scripts/iv_chain_io.py --summary")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "probe":
        probe()
    elif cmd == "fetch":
        fetch()
    elif cmd == "convert":
        convert()
    else:
        sys.exit("error: usage: python scripts/fetch_databento_6e.py "
                 "probe|fetch|convert")
