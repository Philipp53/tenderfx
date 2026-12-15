"""iv_termstructure.py - daily ATM implied-vol term structure from CME 6E
settlements (Black-76), 4000H project.

Input: converted exports in data/raw/cme_6e/ (iv_chain_io.py contract shape):
    <CONTRACT>_options.csv   quote_date, expiry, option_type, strike, settle
    <CONTRACT>_futures.csv   quote_date, px_settle
The options in <CONTRACT>_options.csv are written on the futures contract named
by the file (joined via definition.underlying_id), so F for a quote date is the
futures settle of that contract on that date.

Method (per quote_date x expiry x contract):
1. Invert every settlement with Black-76 (scripts/black76.py): F = futures
   settle, T = ACT/365F, r = point-in-time SOFR (flat over the tenor); strikes
   with uninformative prices (black76_implied_vol returns None) are dropped.
2. ATM vol:
   - exact strike: if a strike equals F within half a strike step, use it;
     prefer the OTM side (put when K < F, call when K > F); if both sides are
     valid and differ by <= 1 vol pt, average them (flag "exact-avg").
   - bracket: otherwise take the put below F and the call above F and
     interpolate LINEAR IN VARIANCE ALONG LOG-STRIKE:
         w    = (ln F - ln K1) / (ln K2 - ln K1)
         var  = (1-w)*var1 + w*var2,  iv = sqrt(var)
   - method is "exact", "exact-avg", "exact-both" or "bracket"; skipped rows
     are counted and reported, never silently dropped.
3. Output long format (date, expiry, days_to_expiry, contract, F, iv_atm,
   n_strikes_used, method, flags) to output/iv_termstructure_<YYYYMMDD>.csv;
   with --vault also data/vault/iv_termstructure_<YYYYMMDD>.csv (frozen).

Registry API: TermGrid(rows).atm_iv(date, tau_days) -> float | None brackets
the two expiries around tau_days and interpolates in TOTAL VARIANCE
(sigma^2 * tau_years, tau_years = tau_days/365); flat-extrapolates outside the
grid with a one-time logged warning; None when the date has no data at all.
scripts/iv_sources.py enforces the t-1 as-of lag on top of this.

CLI:
    python scripts/iv_termstructure.py --start 2024-09-06 --end 2026-09-30
    python scripts/iv_termstructure.py --vault   # also write the frozen copy
prints a coverage table (days with data, expiries per day, ATM 1M/3M/6M snap).
"""

import csv
import math
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CME_DIR = ROOT / "data" / "raw" / "cme_6e"
OUT_DIR = ROOT / "output"
VAULT_DIR = ROOT / "data" / "vault"

# --- Constants ---------------------------------------------------------------
ATM_DIFF_TOL = 0.01        # 1 vol pt: average both OTM sides when they differ less
LOGNORM_EPS = 1e-12        # guard for log ratios
WARNED_EXTRAP = set()      # one-time logged warnings for flat extrapolation
# -----------------------------------------------------------------------------

sys.path.insert(0, str(Path(__file__).resolve().parent))
import black76 as b76          # noqa: E402  (price/inversion + sofr_rate)


def parse_date(text):
    try:
        return date.fromisoformat(str(text))
    except ValueError:
        sys.exit("error: '{}' is not a valid date (use YYYY-MM-DD)".format(text))


def _load_futures():
    """{(contract, quote_date): px_settle} from data/raw/cme_6e/<C>_futures.csv."""
    out = {}
    for p in sorted(CME_DIR.glob("*_futures.csv")):
        contract = p.name[: -len("_futures.csv")]
        if contract.upper().startswith("TEMPLATE"):
            continue   # example rows, not data (iv_chain_io shape)
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out[(contract, date.fromisoformat(r["quote_date"]))] = float(r["px_settle"])
    return out


def _load_options():
    """[(contract, quote_date, expiry, is_call, strike, settle)] from *_options.csv."""
    out = []
    for p in sorted(CME_DIR.glob("*_options.csv")):
        contract = p.name[: -len("_options.csv")]
        if contract.upper().startswith("TEMPLATE"):
            continue   # example rows, not data (iv_chain_io shape)
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out.append((contract, date.fromisoformat(r["quote_date"]),
                            date.fromisoformat(r["expiry"]),
                            r["option_type"].strip().upper() == "C",
                            float(r["strike"]), float(r["settle"])))
    return out


def strike_step(strikes):
    """Smallest positive strike increment of the chain (6E lists ~0.005 near
    the money; larger far out). None when fewer than 2 strikes."""
    s = sorted(set(strikes))
    if len(s) < 2:
        return None
    return min(b - a for a, b in zip(s, s[1:]))


def build_rows(start, end, futures=None, options=None):
    """Compute one ATM row per (quote_date, expiry, contract) in [start, end].

    Returns (rows, counters): rows are dicts; counters report skips."""
    futures = futures if futures is not None else _load_futures()
    options = options if options is not None else _load_options()
    counters = {"no_futures_settle": 0, "no_sofr": 0, "f_le_0": 0,
                "no_informative_strikes": 0, "no_bracket": 0, "t_le_0": 0}
    groups = {}
    for contract, qd, ex, is_call, strike, settle in options:
        if not (start <= qd <= end):
            continue
        key = (qd, ex, contract)
        g = groups.setdefault(key, {"F": None, "ivs": []})
        F = futures.get((contract, qd))
        if F is None:
            counters["no_futures_settle"] += 1
            continue
        g["F"] = F
        T = b76.year_fraction(qd, ex)
        if T <= 0:
            counters["t_le_0"] += 1
            continue
        if F <= 0:
            counters["f_le_0"] += 1
            continue
        r = b76.sofr_rate(qd)
        if r is None:
            r = 0.0
            counters["no_sofr"] += 1
        iv = b76.black76_implied_vol(settle, F, strike, T, r, is_call)
        if iv is None:
            continue
        g["ivs"].append((strike, iv, is_call, T, r))

    rows = []
    for (qd, ex, contract), g in sorted(groups.items()):
        if not g["ivs"]:
            counters["no_informative_strikes"] += 1
            continue
        F = g["F"]
        step = strike_step([k for k, _, _, _, _ in g["ivs"]])
        by_k = {k: (iv, is_call) for k, iv, is_call, _, _ in g["ivs"]}
        ks = sorted(by_k)

        # exact strike within half a step of F
        exact = [k for k in ks if step is not None and abs(k - F) <= step / 2.0]
        if exact:
            below = [k for k in exact if k < F]
            above = [k for k in exact if k > F]
            if below and above:
                iv_b = by_k[below[-1]][0]
                iv_a = by_k[above[0]][0]
                if abs(iv_b - iv_a) > ATM_DIFF_TOL:
                    chosen, flag = below[-1], "exact-both"
                    iv_atm = by_k[chosen][0]
                else:
                    chosen, flag = below[-1], "exact-avg"
                    iv_atm = 0.5 * (iv_b + iv_a)
            else:
                same = [k for k in exact if k == F]
                if same:
                    chosen, flag = same[0], "exact-hit"
                    iv_atm = by_k[chosen][0]
                else:
                    chosen = (below or above)[0]
                    flag = "exact"
                    iv_atm = by_k[chosen][0]
            method = flag
        else:
            k1 = [k for k in ks if k < F]
            k2 = [k for k in ks if k > F]
            if not k1 or not k2:
                counters["no_bracket"] += 1
                continue
            k1, k2 = k1[-1], k2[0]
            iv1 = by_k[k1][0]
            iv2 = by_k[k2][0]
            if k2 <= k1 or F <= 0:
                counters["no_bracket"] += 1
                continue
            w = (math.log(F) - math.log(k1)) / (math.log(k2) - math.log(k1) + LOGNORM_EPS)
            var = (1.0 - w) * iv1 * iv1 + w * iv2 * iv2
            if var <= 0:
                counters["no_bracket"] += 1
                continue
            iv_atm = math.sqrt(var)
            method = "bracket"
        rows.append({"date": qd, "expiry": ex,
                     "days_to_expiry": (ex - qd).days, "contract": contract,
                     "F": F, "iv_atm": iv_atm, "n_strikes_used": len(g["ivs"]),
                     "method": method, "flags": ""})
    return rows, counters


# ---------------------------------------------------------------------------
# Tenor interpolation API (registry uses this)
# ---------------------------------------------------------------------------

class TermGrid:
    """ATM term structure per quote date, keyed for atm_iv(date, tau_days).

    Rows may come from the CSV or from build_rows(). Multiple contracts with
    the same expiry on a date are deduped (keep the row with the most strikes)."""

    def __init__(self, rows):
        per_date = {}
        for r in rows:
            d = r["date"]
            ex = r["expiry"]
            cur = per_date.setdefault(d, {})
            old = cur.get(ex)
            if old is None or r["n_strikes_used"] > old["n_strikes_used"]:
                cur[ex] = r
        self._grid = {d: sorted(v.values(), key=lambda r: r["days_to_expiry"])
                      for d, v in sorted(per_date.items())}
        self._dates = sorted(self._grid)

    @property
    def dates(self):
        return self._dates

    def first_last(self):
        if not self._dates:
            return None, None
        return self._dates[0], self._dates[-1]

    def atm_iv(self, quote_date, tau_days):
        """Annualised decimal ATM IV for tenor tau_days (calendar days) on a
        quote date; None when the date has no data at all.

        Interpolation is linear in TOTAL VARIANCE sigma^2 * tau_years between
        the two expiries bracketing tau_days; flat-extrapolate outside the grid
        with a one-time logged warning."""
        rows = self._grid.get(quote_date)
        if not rows:
            return None
        if tau_days <= 0:
            return None
        tau_years = tau_days / 365.0
        grid = [(r["days_to_expiry"], r["iv_atm"]) for r in rows]
        if tau_days < grid[0][0]:
            _warn_extrap(quote_date, tau_days, grid[0][0], below=True)
            return grid[0][1]
        if tau_days > grid[-1][0]:
            _warn_extrap(quote_date, tau_days, grid[-1][0], below=False)
            return grid[-1][1]
        for (t1, iv1), (t2, iv2) in zip(grid, grid[1:]):
            if t1 <= tau_days <= t2:
                if t2 == t1:
                    return iv1
                w = (tau_days - t1) / (t2 - t1)
                var = ((1.0 - w) * iv1 * iv1 * (t1 / 365.0)
                       + w * iv2 * iv2 * (t2 / 365.0))
                var_t = var / tau_years
                return math.sqrt(var_t) if var_t > 0 else None
        return grid[-1][1]


def _warn_extrap(d, tau, edge, below):
    key = (d, below)
    if key in WARNED_EXTRAP:
        return
    WARNED_EXTRAP.add(key)
    print("WARN flat-extrapolation on {0}: tenor {1}d {2} the grid edge".format(
        d, tau, "below" if below else "above"))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def load_rows_from_csv(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append({"date": date.fromisoformat(r["date"]),
                         "expiry": date.fromisoformat(r["expiry"]),
                         "days_to_expiry": int(r["days_to_expiry"]),
                         "contract": r["contract"], "F": float(r["F"]),
                         "iv_atm": float(r["iv_atm"]),
                         "n_strikes_used": int(r["n_strikes_used"]),
                         "method": r["method"], "flags": r["flags"]})
    return rows


def write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "expiry", "days_to_expiry", "contract", "F",
                    "iv_atm", "n_strikes_used", "method", "flags"])
        for r in rows:
            w.writerow([r["date"].isoformat(), r["expiry"].isoformat(),
                        r["days_to_expiry"], r["contract"],
                        "{0:.6f}".format(r["F"]),
                        "{0:.8f}".format(r["iv_atm"]), r["n_strikes_used"],
                        r["method"], r["flags"]])


def coverage_table(grid):
    print("coverage table (ATM term structure)")
    print("  dates with data: {0}".format(len(grid.dates)))
    per_day = {d: len(grid._grid[d]) for d in grid.dates}
    med = sorted(per_day.values())[len(per_day) // 2]
    print("  expiries per day: min {0}  median {1}  max {2}".format(
        min(per_day.values()), med, max(per_day.values())))
    snap_dates = [grid.dates[0]]
    for y in range(grid.dates[0].year, grid.dates[-1].year + 1):
        for m in (1, 6):
            snap_dates.append(date(y, m, 2))
    snap_dates.append(grid.dates[-1])
    seen = set()
    print("  ATM snapshot (30/90/180-day tenors, annualised decimal):")
    for d in snap_dates:
        rows_for = grid._grid.get(d)
        if rows_for is None:
            continue
        qd = rows_for[0]["date"]
        if qd in seen:
            continue
        seen.add(qd)
        ivs = []
        for tau in (30, 90, 180):
            iv = grid.atm_iv(qd, tau)
            ivs.append("{0:5.2f}%".format(iv * 100) if iv is not None else "   n/a")
        print("  {0}  ATM 1M {1}  3M {2}  6M {3}".format(qd, ivs[0], ivs[1], ivs[2]))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    start = end = None
    vault = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--start":
            start = parse_date(argv[i + 1])
            i += 2
        elif a == "--end":
            end = parse_date(argv[i + 1])
            i += 2
        elif a == "--vault":
            vault = True
            i += 1
        else:
            sys.exit("error: unknown option '{0}' (use --start --end [--vault])".format(a))
    if start is None or end is None:
        sys.exit("error: --start and --end are required (e.g. 2024-09-06 2026-09-30)")
    if start > end:
        sys.exit("error: --start must be <= --end")

    rows, counters = build_rows(start, end)
    print("built {0} ATM rows; skips: {1}".format(len(rows), counters))
    if not rows:
        sys.exit("error: no rows in [{0}, {1}] - check data/raw/cme_6e/".format(start, end))

    stamp = date.today().isoformat().replace("-", "")
    out_path = OUT_DIR / ("iv_termstructure_" + stamp + ".csv")
    write_rows(out_path, rows)
    print("wrote {0}".format(out_path))
    if vault:
        vault_path = VAULT_DIR / ("iv_termstructure_" + stamp + ".csv")
        write_rows(vault_path, rows)
        print("wrote {0}".format(vault_path))
    grid = TermGrid(rows)
    coverage_table(grid)


if __name__ == "__main__":
    main()
