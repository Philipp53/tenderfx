"""fetch_bbg_data.py - pull OVDV tenors + CME 6E chains from a live Bloomberg
terminal via the local API (xbbg). NO Excel, NO bdp involved - everything uses
historical (bdh) requests, so the bdp 'Workflow review' gate does not apply.

MUST be run on the machine where the Bloomberg terminal is logged in
(the API talks to the local terminal process; it will not work from a
different machine).

Requirements:
    pip install xbbg pandas     # xbbg 1.8.x does NOT pull pandas/blpapi

Usage:
    python fetch_bbg_data.py --test        # quick entitlement/ticker check
    python fetch_bbg_data.py --bdh-test    # staged historical-request test
    python fetch_bbg_data.py               # full pull -> data/raw/*
    (before the full pull: paste the option tickers copied from OMON into
     OPTIONS below, and one line per contract into FUT_AND_EXPIRY below)

Outputs (relative to the working directory you run it in):
    data/raw/bloomberg_otc_vols.csv          # 6 OVDV ATM tenors
    data/raw/cme_6e/options_all.csv          # long-format chain (settles)
    data/raw/cme_6e/<CONTRACT>_futures.csv   # one file per futures contract

Known xbbg 1.8.1 gotchas (verified against installed source):
- Dates are POSITIONAL args: bdh(tickers, flds, start_date, end_date).
  Do NOT pass start=/end= as keywords.
- Overrides use full element names + valid values: periodicitySelection=
  'DAILY' (Per maps to it and accepts only D/W/M/Q/S/Y - 'cd' is invalid and
  caused the old rc=393229 error), nonTradingDayFillOption, etc.
"""
import re
import sys
from pathlib import Path

import pandas as pd
from xbbg import blp

START, END = "2024-09-06", "2026-09-30"

# --- Part A: OVDV ATM tenors -----------------------------------------------
# Vol ticker shape EURUSD<tenor>V Curncy. Cannot be verified via bdp (gated);
# the --bdh-test case E pulls all six and prints per-tenor row counts - a
# tenor with 0 rows means its ticker string is wrong. Fix from the OVDV
# screen (Copy Security key) if so.
TENORS = ["1M", "2M", "3M", "6M", "9M", "1Y"]
OTCSEC = {t: f"EURUSD{t}V Curncy" for t in TENORS}

# --- Part B: CME 6E option tickers -----------------------------------------
# Paste here the option ticker strings you copied from the OMON screen
# (OMON -> chain for each contract -> copy the ticker column). One string per
# line, e.g.:
#     OPTIONS = ["EUZ4C1.08 Comdty", "EUZ4P1.08 Comdty"]
# Expected shape: <ROOT><month><year><C|P><strike> Comdty (e.g. EUZ4C1.08).
# If your strings do not match, paste exactly what OMON shows - the script
# will complain and stop instead of guessing.
OPTIONS = []

# Paste here, from the same OMON screens, one line per CONTRACT MONTH:
# the underlying FUTURES TICKER and the OPTION EXPIRY DATE shown on OMON
# (same expiry for every strike of that month). e.g.:
#     FUT_AND_EXPIRY = [
#         ("ECZ4 Comdty", "2024-12-20"),
#         ("ECH5 Comdty", "2025-03-21"),
#     ]
FUT_AND_EXPIRY = []

# Futures month codes: F=Jan G=Feb H=Mar J=Apr K=May M=Jun N=Jul Q=Aug
# U=Sep V=Oct X=Nov Z=Dec (single letter + single year digit, e.g. Z4).
_FUT_RE = re.compile(r"^(?P<root>[A-Z]+)(?P<month>[FGHJKMNQUVXZ])(?P<year>\d) "
                     r"Comdty$", re.I)
_OPT_RE = re.compile(r"^(?P<root>[A-Z]+)(?P<month>[FGHJKMNQUVXZ])(?P<year>\d)"
                     r"(?P<type>[CP])(?P<strike>\d+(?:\.\d+)?) Comdty$", re.I)

def month_code(ticker):
    m = _FUT_RE.match(str(ticker).strip())
    if not m:
        raise SystemExit(f"error: cannot parse futures ticker {ticker!r}; "
                         "expected e.g. 'ECZ4 Comdty'")
    return (m.group("root") + m.group("month") + m.group("year")).upper()

# --- helpers ---------------------------------------------------------------
def bdh_wide(securities, field):
    """Return a tidy DataFrame (rows = quote_date, cols = securities)."""
    if not securities:
        raise SystemExit("error: empty security list")
    # NOTE: dates are positional args (start_date/end_date). 'Per="cd"' was an
    # INVALID periodicity value and caused the rc=393229 request-build error;
    # use the full element name + valid value instead.
    df = blp.bdh(securities, [field], START, END,
                 periodicitySelection="DAILY")
    if isinstance(df.columns, pd.MultiIndex):
        for lvl in range(df.columns.nlevels):
            vals = [str(x) for x in df.columns.get_level_values(lvl)]
            if any(v in securities for v in vals):
                df.columns = df.columns.get_level_values(lvl)
                break
    # Single security: xbbg collapses columns to the field name; restore the
    # security label so df[securities] works.
    if len(securities) == 1 and not (set(df.columns) & set(securities)):
        df.columns = securities
    if df.empty:
        raise SystemExit(f"error: bdh returned no data for {securities} - "
                         "invalid ticker? (check the security on the terminal)")
    df = df[securities]
    df.index.name = "quote_date"
    if len(df) and hasattr(df.index, "strftime"):
        df.index = df.index.strftime("%Y-%m-%d")
    return df

def bdh_wide_batched(securities, field, chunk=50):
    """Pull many securities in chunks (Bloomberg caps per-request size)."""
    frames = [bdh_wide(securities[i:i + chunk], field)
              for i in range(0, len(securities), chunk)]
    df = pd.concat(frames, axis=1)
    df.index.name = "quote_date"
    return df

def gate_names(securities):
    names = blp.bdp(list(securities), ["NAME"])
    bad = [s for s in securities if not str(names.loc[s, "name"]).strip()]
    return bad, names

# --- commands --------------------------------------------------------------
def do_test():
    print("== entitlement/ticker check ==")
    try:
        bad, names = gate_names(list(OTCSEC.values()))
        print(names)
        if bad:
            print("BAD OVDV tickers (fix before pulling):", bad, file=sys.stderr)
            return 1
        print("OVDV tickers OK.")
    except Exception as exc:  # noqa: BLE001 - e.g. BlpLimitError workflow review
        print("REFERENCE request (bdp) failed:", type(exc).__name__, exc,
              file=sys.stderr)
        print("-> if it says WORKFLOW_REVIEW_NEEDED: watch the TERMINAL screen "
              "for an approval dialog, check the message/envelope icon, and/or "
              "run:  python fetch_bbg_data.py --bdh-test", file=sys.stderr)
        return 1
    if OPTIONS:
        try:
            stat = blp.bdp(OPTIONS, ["OPT_STRIKE_PX", "OPT_PUT_CALL",
                                     "OPT_EXP_DT", "FUT_CUR_GEN_TICKER"])
            print(stat.head())
            print("option static fields OK.")
        except Exception as exc:  # noqa: BLE001
            print("option static fields blocked:", type(exc).__name__, exc,
                  file=sys.stderr)
            return 1
    else:
        print("no OPTIONS pasted yet - full pull will skip Part B.")
    return 0

def do_bdh_test():
    """Staged historical-data (bdh) test. ROOT CAUSE found: dates must be
    positional (start_date/end_date), and 'Per=\"cd\"' is an INVALID
    periodicity value - xbbg maps Per->periodicitySelection and only accepts
    D/W/M/Q/S/Y (or the full DAILY/WEEKLY/... names). 'cd' made the engine
    fail while building the request (rc=393229) - that was NOT the workflow
    gate. This test checks bdh works at all and whether the vol ticker
    string is valid."""
    print("== historical-data (bdh) request test, staged ==")
    cases = [
        ("A bare spot ticker, no overrides",
         ["EURUSD Curncy"], {}),
        ("B spot ticker + periodicitySelection='DAILY'",
         ["EURUSD Curncy"], {"periodicitySelection": "DAILY"}),
        ("C spot ticker + Per='D' (valid alias)",
         ["EURUSD Curncy"], {"Per": "D"}),
        ("D spot ticker + Days='A' Fill='P' (holiday fill)",
         ["EURUSD Curncy"],
         {"nonTradingDayFillOption": "ALL_CALENDAR_DAYS",
          "nonTradingDayFillMethod": "PREVIOUS_VALUE"}),
        ("E all six OVDV tenors (empirical ticker gate)",
         list(OTCSEC.values()), {"periodicitySelection": "DAILY"}),
    ]
    ok = 0
    for label, secs, ov in cases:
        try:
            df = blp.bdh(secs, ["PX_LAST"], "2024-09-06", "2024-10-04", **ov)
            if len(secs) > 1:
                # multi-security: report per-ticker row counts (the gate)
                print(f"[{label}] OK - rows per security:")
                print(df.notna().sum().to_string())
                ok += 1
                continue
            print(f"[{label}] OK rows={len(df)}")
            if len(df):
                print(df.head(2))
                ok += 1
        except Exception as exc:  # noqa: BLE001 - surface the real error
            print(f"[{label}] FAILED {type(exc).__name__}: {exc}", file=sys.stderr)
    if ok == len(cases):
        print("BDH OK (all variants). Historical requests work - the bdp-free "
              "full pull is ready: paste OPTIONS/FUT_AND_EXPIRY from OMON and "
              "run:  python fetch_bbg_data.py")
        return 0
    if ok:
        print(f"BDH partially works ({ok}/{len(cases)}). Report OK/FAIL "
              "letters.", file=sys.stderr)
        return 1
    print("ALL bdh variants failed client-side. Next step: official 'blpapi' "
          "package with a minimal HistoricalDataRequest.", file=sys.stderr)
    return 1

def do_control():
    """Tiny request on a plain futures ticker - isolates whether the
    'Workflow review needed' error is blanket or specific to the vol tickers."""
    print("== control request: EC1 Comdty NAME ==")
    try:
        names = blp.bdp(["EC1 Comdty"], ["NAME"])
        print(names)
        if str(names.loc["EC1 Comdty", "name"]).strip():
            print("CONTROL OK - API works; the failure is specific to the "
                  "requested securities/fields.")
            return 0
        print("CONTROL returned empty NAME.", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - surface any Bloomberg error
        print("CONTROL FAILED:", type(exc).__name__, exc, file=sys.stderr)
        print("-> this looks like a blanket API/entitlement review on the "
              "terminal; see the workflow approval steps.", file=sys.stderr)
        return 1
    if OPTIONS:
        stat = blp.bdp(OPTIONS, ["OPT_STRIKE_PX", "OPT_PUT_CALL", "OPT_EXP_DT",
                                 "FUT_CUR_GEN_TICKER"])
        print(stat.head())
        print("option static fields OK.")
    else:
        print("no OPTIONS pasted yet - full pull will skip Part B.")
    return 0

def do_full():
    RAW = Path("data/raw")
    (RAW / "cme_6e").mkdir(parents=True, exist_ok=True)

    # --- Part A: OVDV ATM tenors (bdh only) --------------------------------
    print("Part A: pulling OVDV tenors", list(OTCSEC.values()))
    otc = bdh_wide(list(OTCSEC.values()), "PX_LAST")
    otc = otc.rename(columns={v: k for k, v in OTCSEC.items()})
    cov = otc.notna().sum()
    print("coverage per tenor (non-null rows):")
    print(cov.to_string())
    zero = [k for k in OTCSEC if cov[k] == 0]
    if zero:
        raise SystemExit("error: no data for tenors " + ", ".join(zero) +
                         " - fix those ticker strings (OVDV Copy Security)")
    otc.to_csv(RAW / "bloomberg_otc_vols.csv")
    print("wrote", RAW / "bloomberg_otc_vols.csv", otc.shape)

    # --- Part B: CME 6E chains (statics parsed from tickers, no bdp) -------
    if not OPTIONS:
        raise SystemExit("error: OPTIONS list is empty; paste option tickers "
                         "from OMON into the script and re-run")
    if not FUT_AND_EXPIRY:
        raise SystemExit("error: FUT_AND_EXPIRY is empty; paste one line per "
                         "contract (futures ticker, option expiry date) from "
                         "OMON and re-run")

    fut_by_mc = {}
    for fut_tk, expiry in FUT_AND_EXPIRY:
        fut_by_mc[month_code(fut_tk)] = (str(fut_tk).strip(), str(expiry).strip())

    rows = []
    for tk in OPTIONS:
        tk = str(tk).strip()
        m = _OPT_RE.match(tk)
        if not m:
            raise SystemExit(f"error: cannot parse option ticker {tk!r}; "
                             "expected e.g. 'EUZ4C1.08 Comdty' - paste the "
                             "exact OMON ticker strings")
        mc = (m.group("root") + m.group("month") + m.group("year")).upper()
        if mc not in fut_by_mc:
            raise SystemExit(f"error: no FUT_AND_EXPIRY entry for month code "
                             f"{mc} (option {tk!r}); add "
                             f'("EC{mc[1:]} Comdty", "<expiry>") '
                             f"to FUT_AND_EXPIRY")
        fut_tk, expiry = fut_by_mc[mc]
        rows.append({
            "ticker": tk,
            "contract": fut_tk,
            "expiry": expiry,
            "option_type": m.group("type").upper(),
            "strike": float(m.group("strike")),
        })

    print(f"Part B: pulling settles for {len(rows)} options, "
          f"{len(fut_by_mc)} futures contracts")
    settle = bdh_wide_batched([r["ticker"] for r in rows], "PX_SETTLE")
    print("option settle coverage (top 10):")
    print(settle.notna().sum().sort_values(ascending=False).head(10).to_string())

    parts = []
    for r in rows:
        s = settle[r["ticker"]].dropna()
        if s.empty:
            print("WARN: no settle rows for", r["ticker"], file=sys.stderr)
            continue
        tmp = s.reset_index()
        tmp["expiry"] = r["expiry"]
        tmp["option_type"] = r["option_type"]
        tmp["strike"] = r["strike"]
        tmp["contract"] = r["contract"]
        tmp["ticker"] = r["ticker"]
        parts.append(tmp)
    if not parts:
        raise SystemExit("error: no option settle data at all - check the "
                         "OPTIONS ticker strings")
    chain = pd.concat(parts, ignore_index=True)
    chain.to_csv(RAW / "cme_6e" / "options_all.csv", index=False)
    print("wrote", RAW / "cme_6e" / "options_all.csv", "rows:", len(chain))

    for mc, (fut_tk, _exp) in sorted(fut_by_mc.items()):
        f = bdh_wide([fut_tk], "PX_SETTLE")
        out = RAW / "cme_6e" / f"{fut_tk.split()[0]}_futures.csv"
        f.to_csv(out)
        print("wrote", out, f.shape)
    return 0

if __name__ == "__main__":
    print("[fetch_bbg_data v3 - has --control and --bdh-test]")
    if "--test" in sys.argv[1:]:
        raise SystemExit(do_test())
    if "--control" in sys.argv[1:]:
        raise SystemExit(do_control())
    if "--bdh-test" in sys.argv[1:]:
        raise SystemExit(do_bdh_test())
    raise SystemExit(do_full())
