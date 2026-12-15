"""iv_chain_io.py - CME 6E option-chain export contract: template, validator, summary.

Why this module exists
----------------------
The implied-vol source is built from CME 6E (EUR/USD futures) listed option
settlements exported from the user's Bloomberg terminal following
docs/bloomberg_iv_export.md PART B. That network cannot reach CME (HTTP 403) and
FRED EVZ stops 2025-03-11, so the raw files arrive from the terminal and this
module is the gate they must pass before any modelling happens.

What it does
------------
  --template   write data/raw/cme_6e/TEMPLATE_options.csv,
               TEMPLATE_futures.csv (headers + exactly two rows tagged EXAMPLE)
               and README_export.md (column meanings, units, procedure
               reference, the t-1 rule).
  --check      validate and exit non-zero listing EVERY problem found:
               missing/extra column, non-numeric price, expiry <= quote_date,
               strike <= 0, duplicate (quote_date, expiry, option_type,
               strike), an options quote date with no matching futures settle,
               a contract that does not match the file name, dates outside
               2022-01-01 .. 2026-12-31.
  --summary    rows, date range, contracts, expiries per contract, strikes per
               expiry, count of blank settles, count of ivol_mid blanks.

File layout (per-contract files, or one merged long CSV for the options)
-----------------------------------------------------------------------
    data/raw/cme_6e/<CONTRACT>_options.csv
        quote_date,expiry,option_type,strike,settle[,ivol_mid_bloomberg]
    data/raw/cme_6e/<CONTRACT>_futures.csv
        quote_date,px_settle
    data/raw/bloomberg_otc_vols.csv        (PART A; optional now, needed for G4)

Units (project rule: explicit everywhere): price and strike are USD per EUR,
vol is an annualised DECIMAL (0.063 = 6.3%). A Bloomberg IVOL_MID column is
therefore divided by 100 by the loader, never used as-is.

Blanks: an illiquid/de-listed strike prints a blank settle. Blanks are LEGAL
and are counted by --summary; the loader skips them. Never fill them by hand.

Point-in-time rule: CME settlements are published after the US close, so a
decision on date t may use only settlements dated <= t-1. Everything downstream
enforces that; this module only records the vintage.

Usage
-----
    python scripts/iv_chain_io.py --template
    python scripts/iv_chain_io.py --check                       # scan data/raw/cme_6e
    python scripts/iv_chain_io.py --check data/raw/cme_6e/ECZ4_options.csv \
                                      data/raw/cme_6e/ECZ4_futures.csv
    python scripts/iv_chain_io.py --summary
"""

import csv
import os
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "cme_6e"

# --- Contract of the export --------------------------------------------------
OPT_REQUIRED = ("quote_date", "expiry", "option_type", "strike", "settle")
OPT_OPTIONAL = ("ivol_mid_bloomberg", "contract", "row_tag")
FUT_REQUIRED = ("quote_date", "px_settle")
FUT_OPTIONAL = ("contract", "row_tag")
OPTION_TYPES = ("C", "P")
DATE_MIN = date(2022, 1, 1)
DATE_MAX = date(2026, 12, 31)
# CME 6E contract codes: root EC (Bloomberg) or 6E (CME), month code, 1-2 digit
# year. e.g. ECZ4, ECH5, 6EM6.
CONTRACT_RE = re.compile(r"^(EC|6E)([FGHJKMNQUVXZ])(\d{1,2})$")
MAX_LISTED = 20              # examples shown per problem group, then a count
TEMPLATE_TAG = "EXAMPLE"     # row_tag value of the two template rows
# -----------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _die(msg, hint=None):
    sys.exit(f"error: {msg}" + (f"\nhint: {hint}" if hint else ""))


def parse_date(text):
    """ISO date or None."""
    if text is None:
        return None
    text = str(text).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def parse_float(text):
    """float or None (blank -> None). Raises ValueError for non-numeric text."""
    if text is None:
        return None
    text = str(text).strip()
    if not text:
        return None
    return float(text)      # ValueError is caught by the caller


def norm_option_type(text):
    """'C'/'P' from C/P/call/put/c/p, else None."""
    if text is None:
        return None
    t = str(text).strip().upper()
    if t in ("C", "CALL"):
        return "C"
    if t in ("P", "PUT"):
        return "P"
    return None


def contract_part(stem):
    """Contract code embedded in a file stem: ECZ4_options -> ECZ4."""
    s = stem.upper()
    for suffix in ("_OPTIONS", "_FUTURES", "_MERGED"):
        if s.endswith(suffix):
            return s[: -len(suffix)], suffix.lstrip("_").lower()
    return s, None


def stem_kind(path):
    """'options' | 'futures' | None from the file name suffix."""
    code, kind = contract_part(path.stem)
    return kind


def list_exports(paths=None):
    """Per-contract export files in RAW_DIR (sorted), or the paths given."""
    if paths:
        return [Path(p) for p in paths]
    if not RAW_DIR.is_dir():
        _die(f"no export directory {RAW_DIR}",
             "python scripts/iv_chain_io.py --template   (then follow the "
             "README, or docs/bloomberg_iv_export.md PART B)")
    out = []
    for p in sorted(RAW_DIR.iterdir()):
        if p.suffix.lower() == ".csv" and not p.name.startswith("."):
            out.append(p)
    if not out:
        _die(f"no CSV files in {RAW_DIR}",
             "python scripts/iv_chain_io.py --template to write the templates")
    return out


def load_table(path):
    """(header, rows) with rows as dicts; blanks preserved as ''."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        try:
            header = next(reader)
        except StopIteration:
            return [], []
        header = [h.strip() for h in header]
        rows = []
        for raw in reader:
            if not any((c or "").strip() for c in raw):
                continue                      # blank line
            rows.append({h: (raw[i] if i < len(raw) else "")
                         for i, h in enumerate(header)})
    return header, rows


def classify(path, header):
    """'options' | 'futures' | None."""
    kind = stem_kind(path)
    if kind in ("options", "futures"):
        return kind
    lower = {h.lower() for h in header}
    if "px_settle" in lower and "settle" not in lower:
        return "futures"
    if {"settle", "strike", "option_type"} <= lower:
        return "options"
    return None


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

class Report:
    """Collected problems (every one is printed; exit code is 1 if any)."""

    def __init__(self):
        self.problems = []
        self.checked = []          # (path, kind, n_rows)

    def add(self, path, msg):
        self.problems.append((str(path), msg))

    def print(self):
        if not self.checked:
            print("no files checked")
            return
        print(f"checked {len(self.checked)} file(s)")
        for path, kind, n in self.checked:
            print(f"  [{kind or 'unknown':8s}] {Path(path).name:40s} {n:7d} rows")
        if not self.problems:
            print("RESULT: PASS - no problems found")
            return
        by_file = {}
        for path, msg in self.problems:
            by_file.setdefault(path, []).append(msg)
        for path in sorted(by_file):
            msgs = by_file[path]
            print(f"\nFAIL  {Path(path).name}: {len(msgs)} problem(s)")
            for m in msgs[:MAX_LISTED]:
                print(f"        {m}")
            if len(msgs) > MAX_LISTED:
                print(f"        ... and {len(msgs) - MAX_LISTED} more")
        print(f"\nRESULT: FAIL - {len(self.problems)} problem(s) in "
              f"{len(by_file)} file(s)")


def _check_header(path, header, kind, rep):
    """Column presence checks. Returns True when the file is usable."""
    required = OPT_REQUIRED if kind == "options" else FUT_REQUIRED
    optional = OPT_OPTIONAL if kind == "options" else FUT_OPTIONAL
    lower = {}
    for h in header:
        if h.lower() in lower:
            rep.add(path, f"duplicate column name '{h}'")
        lower[h.lower()] = h
    missing = [c for c in required if c not in lower]
    if missing:
        rep.add(path, f"missing required column(s): {', '.join(missing)} "
                      f"(expected {', '.join(required)})")
    allowed = set(required) | set(optional)
    extra = [h for h in header if h.lower() not in allowed]
    if extra:
        rep.add(path, f"unexpected column(s): {', '.join(extra)} "
                      f"(allowed: {', '.join(sorted(allowed))})")
    return not missing


def _check_row(path, row, kind, stem, rep, seen, extra_types):
    """Row-level checks for one record."""
    qd = parse_date(row.get("quote_date"))
    if qd is None:
        rep.add(path, f"bad quote_date {row.get('quote_date')!r} (need YYYY-MM-DD)")
    elif not (DATE_MIN <= qd <= DATE_MAX):
        rep.add(path, f"quote_date {qd} outside {DATE_MIN} .. {DATE_MAX}")
    if kind == "futures":
        try:
            px = parse_float(row.get("px_settle"))
        except ValueError:
            rep.add(path, f"non-numeric px_settle {row.get('px_settle')!r} "
                          f"on {row.get('quote_date')}")
            px = None
        if px is not None and px <= 0:
            rep.add(path, f"px_settle {px} <= 0 on {row.get('quote_date')}")
        return

    # ---- option rows ----
    ex = parse_date(row.get("expiry"))
    if ex is None:
        rep.add(path, f"bad expiry {row.get('expiry')!r} (need YYYY-MM-DD)")
    elif not (DATE_MIN <= ex <= DATE_MAX):
        rep.add(path, f"expiry {ex} outside {DATE_MIN} .. {DATE_MAX}")
    elif qd is not None and ex <= qd:
        rep.add(path, f"expiry {ex} <= quote_date {qd} (T would be <= 0)")
    ot = norm_option_type(row.get("option_type"))
    if ot is None:
        extra_types.add(str(row.get("option_type")).strip())
        rep.add(path, f"bad option_type {row.get('option_type')!r} "
                      f"(expected C or P)")
    try:
        strike = parse_float(row.get("strike"))
    except ValueError:
        rep.add(path, f"non-numeric strike {row.get('strike')!r} "
                      f"(quote_date {row.get('quote_date')})")
        strike = None
    if strike is not None and strike <= 0:
        rep.add(path, f"strike {strike} <= 0 (quote_date {row.get('quote_date')})")
    try:
        settle = parse_float(row.get("settle"))
    except ValueError:
        rep.add(path, f"non-numeric settle {row.get('settle')!r} "
                      f"(quote_date {row.get('quote_date')}, "
                      f"strike {row.get('strike')})")
        settle = None
    if settle is not None and settle < 0:
        rep.add(path, f"negative settle {settle} (quote_date "
                      f"{row.get('quote_date')}, strike {row.get('strike')})")
    if "ivol_mid_bloomberg" in row and str(row.get("ivol_mid_bloomberg") or "").strip():
        try:
            parse_float(row.get("ivol_mid_bloomberg"))
        except ValueError:
            rep.add(path, f"non-numeric ivol_mid_bloomberg "
                          f"{row.get('ivol_mid_bloomberg')!r} "
                          f"(quote_date {row.get('quote_date')})")
    if qd and ex and ot and strike is not None:
        key = (qd, ex, ot, round(strike, 6))
        if key in seen:
            rep.add(path, f"duplicate (quote_date, expiry, option_type, strike) "
                          f"= {key}")
        else:
            seen.add(key)


def _check_contract_name(path, header, rows, rep):
    """The contract must match the file name (skipped for TEMPLATE files)."""
    stem, kind = contract_part(path.stem)
    if stem.startswith("TEMPLATE"):
        return
    if not CONTRACT_RE.match(stem):
        rep.add(path, f"file name {path.name!r} does not carry a CME 6E contract "
                      f"code (expected e.g. ECZ4_options.csv / 6EZ4_futures.csv)")
        return
    if "contract" in {h.lower() for h in header}:
        col = next(h for h in header if h.lower() == "contract")
        bad = {str(r.get(col) or "").strip().upper() for r in rows}
        bad.discard(stem)
        if bad:
            rep.add(path, f"contract column value(s) {sorted(bad)} do not match "
                          f"the file name contract {stem}")


def validate(paths=None):
    """Validate the export set. Returns a Report (caller decides on exit code)."""
    rep = Report()
    tables = {}
    for path in list_exports(paths):
        header, rows = load_table(path)
        kind = classify(path, header)
        if kind is None:
            rep.add(path, "cannot tell whether this is an options or a futures "
                          "file (columns do not match either contract)")
            continue
        stem, _ = contract_part(path.stem)
        rep.checked.append((str(path), kind, len(rows)))
        if not _check_header(path, header, kind, rep):
            continue
        _check_contract_name(path, header, rows, rep)
        seen, extra_types = set(), set()
        for row in rows:
            _check_row(path, row, kind, stem, rep, seen, extra_types)
        if extra_types:
            rep.add(path, f"unrecognised option_type value(s): "
                          f"{sorted(extra_types)[:5]}")
        tables[str(path)] = (kind, header, rows, stem)

    # Cross-file: every options quote date needs a futures settle.
    fut = {}          # (contract_code, quote_date) -> settle (float or None)
    for path, (kind, header, rows, stem) in tables.items():
        if kind != "futures":
            continue
        for r in rows:
            qd = parse_date(r.get("quote_date"))
            code = (str(r.get("contract") or "").strip().upper() or stem)
            try:
                px = parse_float(r.get("px_settle"))
            except ValueError:
                px = None
            if qd is not None and qd not in fut:
                fut[(code, qd)] = px
    missing = {}
    for path, (kind, header, rows, stem) in tables.items():
        if kind != "options":
            continue
        for r in rows:
            qd = parse_date(r.get("quote_date"))
            code = (str(r.get("contract") or "").strip().upper() or stem)
            if qd is None:
                continue
            if fut.get((code, qd)) is None:
                missing.setdefault((path, code), set()).add(qd)
    for (path, code), dates in sorted(missing.items()):
        listed = sorted(dates)
        txt = ", ".join(str(d) for d in listed[:5])
        more = f" (+{len(listed) - 5} more)" if len(listed) > 5 else ""
        rep.add(path, f"{code}: {len(listed)} options quote date(s) with no "
                      f"matching futures settle in {code}_futures.csv: {txt}{more}")
    return rep


# ---------------------------------------------------------------------------
# --template
# ---------------------------------------------------------------------------

TEMPLATE_OPTIONS = """quote_date,expiry,option_type,strike,settle,ivol_mid_bloomberg,row_tag
2024-09-06,2024-10-11,C,1.1000,0.01230,,EXAMPLE
2024-09-06,2024-10-11,P,1.0800,0.00650,,EXAMPLE
"""

TEMPLATE_FUTURES = """quote_date,px_settle,row_tag
2024-09-06,1.10950,EXAMPLE
2024-09-09,1.10900,EXAMPLE
"""

README_EXPORT = """# data/raw/cme_6e - export contract (CME 6E option chains)

Read this before producing the files. The procedure that produces them is
**docs/bloomberg_iv_export.md PART B** (sections B.0-B.8); this file only
restates the resulting file shape and the rules the validator enforces.

## Files

    <CONTRACT>_options.csv     one per option expiry chain, e.g. ECZ4_options.csv
    <CONTRACT>_futures.csv     the underlying 6E futures settle series, e.g. ECZ4_futures.csv
    (alternative) one merged long CSV for the option rows, with a `contract`
    column; the futures files stay per contract.

CONTRACT is the contract code from the terminal (verify it via DES, never
guess). Accepted roots: EC (Bloomberg futures root) or 6E (CME root), then the
CME month code F,G,H,J,K,M,N,Q,U,V,X,Z and a 1-2 digit year: ECZ4, ECH5, 6EM6.

## Columns

options:
    quote_date            YYYY-MM-DD  the settlement date (the day the price is for)
    expiry                YYYY-MM-DD  the OPTION expiry from OMON - not the
                                       futures expiry, and not a rule of thumb
    option_type           C or P
    strike                USD per EUR, the option strike
    settle                USD per EUR, the official settlement price (PX_SETTLE,
                                       not PX_LAST); BLANK is legal for an
                                       illiquid or delisted strike - keep it blank
    ivol_mid_bloomberg    OPTIONAL vendor IV in VOL POINTS (6.3 = 6.3%); used
                          only to validate our inversion, never as an input
    contract              OPTIONAL; when present every row must equal the
                          contract code in the file name (required for a merged file)
    row_tag               OPTIONAL; EXAMPLE marks template rows only

futures:
    quote_date            YYYY-MM-DD
    px_settle             USD per EUR, the futures settlement for that date
    contract              OPTIONAL, same rule as above
    row_tag               OPTIONAL

Units: prices and strikes are USD per EUR. Vols in the export are vol POINTS
(the vendor convention); everything inside the project is an annualised decimal.

## Rules the validator enforces

    python scripts/iv_chain_io.py --check      (all problems listed, exit 1 if any)

- no missing and no unexpected column
- prices and strikes numeric, strike > 0, settle >= 0
- expiry > quote_date for every row (else T <= 0 and the row is useless)
- no duplicate (quote_date, expiry, option_type, strike)
- every options quote_date has a matching px_settle in the same contract's
  futures file (F is required to invert the price)
- the contract inside the file matches the contract in the file name
- all dates inside 2022-01-01 .. 2026-12-31

## Point-in-time rule (hard)

CME settlements are published AFTER the US close. A decision on date t may use
only settlements dated <= t-1. The source registry enforces the 1-day lag
(`as_of_lag_days = 1`) and records the vintage; do not relax it. Documented in
docs/decisions.md.

## Coverage

Locked backtest window: 2024-09-06 .. 2026-09-30. Export the whole window even
if parts are thin: missing dates are reported, never interpolated as if present.

## Licence

Bloomberg data stays local. Do not commit prices, do not paste tables into the
report; cite "Bloomberg Finance L.P." as the source.
"""


def cmd_template():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    opt = RAW_DIR / "TEMPLATE_options.csv"
    fut = RAW_DIR / "TEMPLATE_futures.csv"
    readme = RAW_DIR / "README_export.md"
    opt.write_text(TEMPLATE_OPTIONS, encoding="utf-8", newline="")
    fut.write_text(TEMPLATE_FUTURES, encoding="utf-8", newline="")
    readme.write_text(README_EXPORT, encoding="utf-8", newline="")
    print(f"wrote {opt}  (header + 2 rows tagged {TEMPLATE_TAG})")
    print(f"wrote {fut}  (header + 2 rows tagged {TEMPLATE_TAG})")
    print(f"wrote {readme}  (column meanings, units, t-1 rule)")
    print("next: produce the real exports per docs/bloomberg_iv_export.md PART B,")
    print("      then run: python scripts/iv_chain_io.py --check")
    return 0


# ---------------------------------------------------------------------------
# --summary
# ---------------------------------------------------------------------------

def cmd_summary(paths=None):
    files = list_exports(paths)
    opt_rows, fut_rows = [], []
    per_contract = {}
    blank_settle = blank_ivol = 0
    for path in files:
        header, rows = load_table(path)
        kind = classify(path, header)
        stem, _ = contract_part(path.stem)
        if kind == "options":
            opt_rows.extend(rows)
            for r in rows:
                code = (str(r.get("contract") or "").strip().upper() or stem)
                d = per_contract.setdefault(code, {"rows": 0, "dates": [],
                                                   "expiries": {}})
                d["rows"] += 1
                qd = parse_date(r.get("quote_date"))
                if qd:
                    d["dates"].append(qd)
                ex = parse_date(r.get("expiry"))
                if ex:
                    e = d["expiries"].setdefault(ex, {"strikes": set(), "rows": 0,
                                                      "blank": 0, "volblank": 0})
                    e["rows"] += 1
                    try:
                        k = parse_float(r.get("strike"))
                        if k is not None:
                            e["strikes"].add(round(k, 6))
                    except ValueError:
                        pass
                    if not str(r.get("settle") or "").strip():
                        e["blank"] += 1
                        blank_settle += 1
                    if "ivol_mid_bloomberg" in r and not str(
                            r.get("ivol_mid_bloomberg") or "").strip():
                        e["volblank"] += 1
                        blank_ivol += 1
        elif kind == "futures":
            fut_rows.extend(rows)

    print(f"files: {len(files)}   option rows: {len(opt_rows)}   "
          f"futures rows: {len(fut_rows)}")
    if not opt_rows:
        print("no option rows found")
        return 0
    dates = sorted({parse_date(r.get("quote_date")) for r in opt_rows
                    if parse_date(r.get("quote_date"))})
    print(f"quote_date range: {dates[0]} .. {dates[-1]}  "
          f"({len(dates)} distinct settlement dates)")
    print(f"contracts: {len(per_contract)} -> {', '.join(sorted(per_contract))}")
    print("")
    for code in sorted(per_contract):
        d = per_contract[code]
        ds = sorted(set(d["dates"]))
        print(f"{code}: {d['rows']} rows, {len(ds)} quote dates "
              f"({ds[0]} .. {ds[-1]}), {len(d['expiries'])} expiries")
        for ex in sorted(d["expiries"]):
            e = d["expiries"][ex]
            strikes = sorted(e["strikes"])
            rng = f"{strikes[0]:.4f} .. {strikes[-1]:.4f}" if strikes else "n/a"
            print(f"    expiry {ex}: {len(strikes)} strikes ({rng}), "
                  f"{e['rows']} rows, blank settle {e['blank']}, "
                  f"ivol blank {e['volblank']}")
    print("")
    print(f"blank settles: {blank_settle} of {len(opt_rows)} option rows "
          f"(legal: illiquid/delisted strikes)")
    print(f"blank ivol_mid: {blank_ivol} (vendor IV is validation-only)")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

USAGE = """usage: python scripts/iv_chain_io.py MODE [FILES ...]

  --template          write TEMPLATE_options.csv, TEMPLATE_futures.csv and
                      README_export.md into data/raw/cme_6e/
  --check [FILES]     validate the export set (default: data/raw/cme_6e/*.csv);
                      exits non-zero and lists EVERY problem found
  --summary [FILES]   rows, date range, contracts, expiries, strikes, blanks

Data contract and units: data/raw/cme_6e/README_export.md
Export procedure: docs/bloomberg_iv_export.md PART B"""


def main(argv):
    args = argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(USAGE)
        return 0 if args else 2
    mode, rest = args[0], args[1:]
    if mode == "--template":
        return cmd_template()
    if mode == "--check":
        rep = validate(rest or None)
        rep.print()
        return 0 if not rep.problems else 1
    if mode == "--summary":
        return cmd_summary(rest or None)
    print(USAGE)
    sys.exit(f"error: unknown mode {mode!r}")


if __name__ == "__main__":
    sys.exit(main(sys.argv))