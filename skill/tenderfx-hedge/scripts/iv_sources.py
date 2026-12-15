"""iv_sources.py - registered implied-vol sources with point-in-time as-of
semantics, 4000H project.

Each source answers get_ann_iv(asof, tau_days) -> float | None: the annualised
DECIMAL vol that was knowable at decision date `asof` for a horizon of
`tau_days` calendar days. None means no usable data as of that date (never
fabricate, never look ahead).

Sources
-------
- cme_black76 : listed CME 6E ATM IV built by scripts/iv_termstructure.py
                (Black-76 on final settlement, European-only singles). Value
                dated d usable only from d+1 (decisions.md 9a).
- realised    : realised vol of EUR/USD ECB reference rates, same estimator as
                scripts/volatility.py, annualised decimal. FX reference for day
                d published ~16:00 CET -> usable same day (lag 0).
- evz         : CBOE EVZ 30-day ATM index (EUR/USD, FXE-based). US-close
                (16:15 ET) value dated d usable from d+1. CROSS-CHECK ONLY
                (single tenor, different contract); frozen at 2025-03-11.
- bloomberg_otc : reserved slot; no vendor vol reference available (G3/G4
                BLOCKED). Registering it here keeps the seam honest.

CLI:
    python scripts/iv_sources.py   # print registry + sample lookups
"""

import csv
import math
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT_DIR = ROOT / "output"
VAULT_DIR = ROOT / "data" / "vault"

# --- Constants ---------------------------------------------------------------
AS_OF_LAG_DAYS = 1         # settlement / EOD value dated d usable only from d+1
VOL_WINDOW_DAYS = 60       # realised-vol window (calendar rows)
VOL_MIN_RETURNS = 30       # minimum log-returns for a meaningful estimate
TRADING_DAYS_PER_YEAR = 252.0
# -----------------------------------------------------------------------------

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Data-quality filter for the ATM term structure (2026-12-14). About 7% of rows
# came from expiries with only 2-5 usable strikes and gave IVs from 0.02% to
# 240%. Rule (data quality, not tuned on results): keep rows with
# >= QC_MIN_STRIKES strikes, >= QC_MIN_DAYS days to expiry (sub-week options are
# event-driven and irrelevant for 1-6 month hedges), and IV inside QC_IV_BOUNDS.
QC_MIN_STRIKES = 10
QC_MIN_DAYS = 7
QC_IV_BOUNDS = (0.01, 0.30)


def qc_filter(rows):
    return [r for r in rows
            if r["n_strikes_used"] >= QC_MIN_STRIKES
            and r["days_to_expiry"] >= QC_MIN_DAYS
            and QC_IV_BOUNDS[0] <= r["iv_atm"] <= QC_IV_BOUNDS[1]]


def _newest_ts_path():
    """Newest frozen vault copy, else newest working copy in output/."""
    vault = sorted(VAULT_DIR.glob("iv_termstructure_*.csv"))
    if vault:
        return vault[-1]
    out = sorted(OUT_DIR.glob("iv_termstructure_*.csv"))
    return out[-1] if out else None


class CmeBlack76Source:
    """Listed CME 6E ATM implied vol (Black-76, European, final settlement)."""

    name = "cme_black76"
    source_kind = "listed"
    granularity = "daily (per expiry)"
    tenor_grid = "strikes + expiries (bracketed/interpolated)"
    as_of_lag_days = AS_OF_LAG_DAYS
    annualization = "ACT/365F (per expiry)"

    def __init__(self, grid=None):
        self._grid = grid
        self.last_data_date = None   # last term-structure date actually used
        self.last_tau_days = None

    def _ensure(self):
        if self._grid is not None:
            return True
        try:
            import iv_termstructure as ivts  # support module, not shipped in the skill
        except ImportError:
            return False
        p = _newest_ts_path()
        if p is None:
            return False
        self._grid = ivts.TermGrid(qc_filter(ivts.load_rows_from_csv(p)))
        return True

    def get_ann_iv(self, asof, tau_days):
        if not self._ensure():
            return None
        cutoff = asof - timedelta(days=self.as_of_lag_days)
        usable = [d for d in self._grid.dates if d <= cutoff]
        if not usable:
            return None
        d = usable[-1]
        self.last_data_date = d
        self.last_tau_days = tau_days
        return self._grid.atm_iv(d, tau_days)

    @property
    def meta(self):
        first, last = (self._grid.first_last()
                       if self._ensure() and self._grid is not None else (None, None))
        return {"name": self.name, "source_kind": self.source_kind,
                "granularity": self.granularity, "tenor_grid": self.tenor_grid,
                "first": first, "last": last,
                "as_of_lag_days": self.as_of_lag_days,
                "annualization": self.annualization,
                "note": "European-only singles (G8 gate), final settlement "
                        "message per contract/day, underlying joined by id"}


class RealisedSource:
    """Realised vol of EUR/USD ECB reference rates (scripts/volatility.py
    estimator), annualised decimal; FX for day d usable same day."""

    name = "realised"
    source_kind = "realised"
    granularity = "daily"
    tenor_grid = "none (single annualised estimate)"
    as_of_lag_days = 0
    annualization = "sqrt(252), sample stddev of log returns"

    def __init__(self, fx_rows=None):
        self._fx = fx_rows

    def _load(self):
        if self._fx is None:
            self._fx = []
            p = DATA / "eurofxref-hist.csv"
            with open(p, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    s = (r.get("USD") or "").strip()
                    if s and s != "N/A":
                        self._fx.append((date.fromisoformat(r["Date"]), float(s)))
            self._fx.sort(key=lambda x: x[0])
        return self._fx

    def get_ann_iv(self, asof, tau_days):
        rows = [(d, v) for d, v in self._load() if d <= asof]
        if len(rows) < VOL_MIN_RETURNS + 1:
            return None
        rets = [math.log(v2 / v1) for (_, v1), (_, v2) in zip(rows, rows[1:])]
        window = rets[-VOL_WINDOW_DAYS:] if len(rets) > VOL_WINDOW_DAYS else rets
        if len(window) < VOL_MIN_RETURNS:
            return None
        mean = sum(window) / len(window)
        var = sum((r - mean) ** 2 for r in window) / (len(window) - 1)
        return math.sqrt(var) * math.sqrt(TRADING_DAYS_PER_YEAR)

    @property
    def meta(self):
        rows = self._load()
        return {"name": self.name, "source_kind": self.source_kind,
                "granularity": self.granularity, "tenor_grid": self.tenor_grid,
                "first": rows[0][0] if rows else None,
                "last": rows[-1][0] if rows else None,
                "as_of_lag_days": self.as_of_lag_days,
                "annualization": self.annualization,
                "note": "EUR/USD ECB reference; daily changes annualised"}


class EvzSource:
    """CBOE EVZ 30-day ATM index (EUR/USD, FXE-based), cross-check only."""

    name = "evz"
    source_kind = "index"
    granularity = "daily"
    tenor_grid = "30d ATM constant-maturity"
    as_of_lag_days = AS_OF_LAG_DAYS
    annualization = "quoted annualised (index)"

    def __init__(self, rows=None):
        self._rows = rows

    def _load(self):
        if self._rows is None:
            self._rows = []
            p = DATA / "EVZCLS.csv"
            with open(p, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    v = (r.get("EVZCLS") or "").strip()
                    if v:
                        self._rows.append(
                            (date.fromisoformat(r["observation_date"]),
                             float(v) / 100.0))
            self._rows.sort(key=lambda x: x[0])
        return self._rows

    def get_ann_iv(self, asof, tau_days):
        """Last EVZCLS row dated <= asof-lag. After the 2025-03-11 freeze no
        newer row exists, so lookups for later as-of dates return None: a
        frozen index value is never presented as a current IV (G3-alt only
        compares on the live overlap)."""
        rows = self._load()
        cutoff = asof - timedelta(days=self.as_of_lag_days)
        if not rows or cutoff > rows[-1][0]:
            return None
        best = None
        for d, v in rows:
            if d <= cutoff:
                best = v
            else:
                break
        return best

    @property
    def meta(self):
        rows = self._load()
        return {"name": self.name, "source_kind": self.source_kind,
                "granularity": self.granularity, "tenor_grid": self.tenor_grid,
                "first": rows[0][0] if rows else None,
                "last": rows[-1][0] if rows else None,
                "as_of_lag_days": self.as_of_lag_days,
                "annualization": self.annualization,
                "note": "CBOE FXE-based index, not the same contract; sanity "
                        "check only. Frozen at 2025-03-11 - post-freeze lookups "
                        "return None (never a stale frozen value)"}


# --- Registry ----------------------------------------------------------------
SOURCES = {
    "cme_black76": CmeBlack76Source(),
    "realised": RealisedSource(),
    "evz": EvzSource(),
    # "bloomberg_otc": <reserved>,  # needs vendor exports; G3/G4 stay BLOCKED
}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        sys.exit("error: unknown option '{0}' (no options; print registry)".format(argv[0]))
    print("iv_sources registry")
    for name, src in SOURCES.items():
        m = src.meta
        print("  {0:<14} kind={1:<8} first={2} last={3} lag={4}".format(
            name, m["source_kind"], m["first"], m["last"], m["as_of_lag_days"]))
    print("sample lookups (annualised decimal, point-in-time)")
    for d in (date(2024, 9, 9), date(2025, 3, 10), date(2025, 6, 2),
              date(2026, 1, 5), date(2026, 7, 1)):
        line = []
        for name in ("cme_black76", "realised", "evz"):
            v = SOURCES[name].get_ann_iv(d, 30)
            line.append("{0}={1}".format(name, "n/a" if v is None else "{0:.4f}".format(v)))
        print("  {0}: {1}".format(d, "  ".join(line)))


if __name__ == "__main__":
    main()
