"""market_calendar.py - joint TARGET/US business-day calendar + as-of asserts (4000H project).

Single source of truth for the backtest's time conventions. Stdlib only.

Calendars
---------
TARGET = ECB business days (FX reference rates + Euro short-term rate).
         Data-driven: union of dates in data/eurofxref-hist.csv and the ECB
         euro short-term rate (ESTR) file. Rule-based ECB/T2 holidays extend
         beyond the data end (forward value dates) and validate the data.
US     = Fed business days (SOFR is published on Fed business days).
         Data-driven inside SOFR coverage (data/SOFR.csv); blank rows are Fed
         holidays. Rule-based Fed calendar outside coverage, validated against
         those blanks.
JOINT  = days when BOTH TARGET and US are open. Settlement calendar for
         EUR/USD spot (T+2) and day-count calendar for covered-interest-parity
         forwards (ACT/360).

As-of conventions (point-in-time; the only thing a decision at date t may see)
------------------------------------------------------------------------------
- EUR/USD ECB reference rate for day d is published ~16:00 CET on day d:
      fx_asof(t)    = last TARGET day <= t          (same-day-after-16:00 rule)
      strict option = last TARGET day < t.
- ESTR value dated d is published the NEXT TARGET morning (~08:00 CET), so at
  the moment of a decision on TARGET day t the newest ESTR available is the one
  dated the previous TARGET day:
      estr_asof(t)  = 2nd-latest TARGET day <= t.
- SOFR value dated d is published the NEXT US morning (~08:00 ET):
      sofr_asof(t)  = 2nd-latest US day <= t.
All three as-of dates are <= t by construction; snapshot() enforces it.

Public API
----------
Calendar objects:  TARGET, US, JOINT
    is_business_day(d), prev(d, strict=False), next(d), .dates, .label
Day-count helpers:
    count_business_days(cal, a, b)   # count of cal days d with a < d <= b
    value_date(spot, n=2, cal=JOINT) # n joint business days after spot
    act360(a, b)                     # (b - a).days / 360
As-of + asserts:
    fx_asof(t, strict=False), estr_asof(t), sofr_asof(t)
    assert_decision_date(t)          # t must be a TARGET FX data day
    assert_data_date(d, cal, label)  # d must be a business day of cal
    assert_no_future_data(dates, t, label)
    snapshot(t)                      # exact vintage available at t
"""

import csv
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
FX_PATH = DATA / "eurofxref-hist.csv"
ESTR_PATH = DATA / "ECB Data Portal_20261110122907.csv"
SOFR_PATH = DATA / "SOFR_full_2026-11-11.csv"   # FRED full history 2018-04-03+

# ---------------------------------------------------------------------------
# Data loaders (same conventions as the rest of the project)
# ---------------------------------------------------------------------------


def _load_fx_rates(path=FX_PATH):
    """sorted [(date, usd_per_eur), ...]; EUR/USD quote = 1 EUR = X USD."""
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            s = (r.get("USD") or "").strip()
            if s and s != "N/A":
                rows.append((date.fromisoformat(r["Date"]), float(s)))
    rows.sort(key=lambda x: x[0])
    return rows


def _load_estr(path=ESTR_PATH):
    """sorted [(value_date, rate_pct), ...]."""
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            d = date.fromisoformat(r["DATE"].strip('"'))
            v = (r.get("Euro short-term rate (EST.B.EU000A2X2A25.WT)") or "").strip()
            if v:
                rows.append((d, float(v)))
    rows.sort(key=lambda x: x[0])
    return rows


def _load_sofr(path=SOFR_PATH):
    """sorted [(value_date, rate_pct), ...]; returns (rows, holiday_value_dates)
    where the holiday list is the blank weekday rows in the FRED export, i.e.
    the Fed holidays within SOFR coverage."""
    rows, blanks = [], []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            d = date.fromisoformat(r["observation_date"])
            v = (r.get("SOFR") or "").strip()
            if v:
                rows.append((d, float(v)))
            else:
                blanks.append(d)
    rows.sort(key=lambda x: x[0])
    return rows, sorted(blanks)


# ---------------------------------------------------------------------------
# Rule-based calendars (used to extend beyond the data, and to validate it)
# ---------------------------------------------------------------------------


def easter_sunday(year):
    """Anonymous Gregorian algorithm -> date of Easter Sunday."""
    a = year % 19
    b, c = year // 100, year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = ((h + l_ - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _observed(h):
    """Fed observation: Sunday -> Monday; Saturday -> normally open (Fed open
    the preceding Friday), EXCEPT Independence Day observed on the Friday
    before a Saturday (matches 2026-07-03 blank in SOFR data). Returns the
    closure date or None."""
    if h.month == 7 and h.day == 4 and h.weekday() == 5:
        return h - timedelta(days=1)
    if h.weekday() == 6:
        return h + timedelta(days=1)
    if h.weekday() == 5:
        return None
    return h


def _nth_weekday(year, month, weekday, n):
    """n-th occurrence (1-based) of weekday (Mon=0) in month."""
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (n - 1))


def _last_weekday(year, month, weekday):
    d = date(year, month + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


# Extra US Fed closure days not covered by the standard rule set.
# Data-verified: 2018-12-05 (Bush national day of mourning; FRED SOFR blank).
# Documented (pre-SOFR era, affects joint value dates only): 2001-09-11..14
# (9/11; Fedwire closed).
SPECIAL_US_CLOSED = {
    date(2018, 12, 5),
    date(2001, 9, 11), date(2001, 9, 12), date(2001, 9, 13), date(2001, 9, 14),
}


def us_holidays(year):
    """Set of US Fed closure dates for a year."""
    hol = {
        _observed(date(year, 1, 1)),
        _nth_weekday(year, 1, 0, 3),                  # MLK
        _nth_weekday(year, 2, 0, 3),                  # Presidents
        easter_sunday(year) - timedelta(days=2),      # Good Friday
        _last_weekday(year, 5, 0),                    # Memorial
        _observed(date(year, 7, 4)),                  # Independence
        _nth_weekday(year, 9, 0, 1),                  # Labor
        _nth_weekday(year, 10, 0, 2),                 # Columbus
        _observed(date(year, 11, 11)),                # Veterans
        _nth_weekday(year, 11, 3, 4),                 # Thanksgiving
        _observed(date(year, 12, 25)),                # Christmas
    }
    # Juneteenth is a Fed holiday only from 2021 (SOFR was published on
    # 2018/2019/2020-06-19; verified in the FRED full-history download).
    if year >= 2021:
        hol.add(_observed(date(year, 6, 19)))
    hol.discard(None)
    hol.add(date(2021, 12, 24))  # Christmas Eve 2021 (Sat Christmas; Fed closed Fri)
    hol |= {d for d in SPECIAL_US_CLOSED if d.year == year}
    return hol


def us_business_days(start, end):
    """Rule-based Fed business days in [start, end]."""
    out, d = [], start
    while d <= end:
        if d.weekday() < 5 and d not in us_holidays(d.year):
            out.append(d)
        d += timedelta(days=1)
    return out


# Days the ECB is closed although the TARGET rule says open (data-verified).
TARGET_CLOSED_EXCEPTIONS = {
    date(1999, 12, 31),   # ECB did not publish on 1999-12-31 / 2001-12-31
    date(2001, 12, 31),
}
# Days the ECB published although the TARGET rule says closed (data-verified).
TARGET_OPEN_EXCEPTIONS = {
    date(1999, 4, 2),     # ECB published on Good Friday / Easter Monday 1999
    date(1999, 4, 5),
}
# Rule calendars are generated a bit past the data end so value dates and
# as-of lookups near the tail can still be computed (decisions themselves must
# still be real data days; assert_decision_date enforces that).
EXTEND_DAYS = 60


def target_holidays(year):
    """ECB/TARGET closure dates. Fixed dates only; when a holiday falls on a
    weekend the ECB does NOT observe it on an adjacent weekday (data-verified:
    2012-01-02, 2005-05-02, 1999-12-27 etc. all have FX rates)."""
    hol = set()
    for m, dd in [(1, 1), (5, 1), (12, 25), (12, 26)]:
        h = date(year, m, dd)
        if h.weekday() < 5:      # Mon..Fri closed; Sat/Sun not observed
            hol.add(h)
    hol.add(easter_sunday(year) - timedelta(days=2))   # Good Friday
    hol.add(easter_sunday(year) + timedelta(days=1))   # Easter Monday
    return hol


def target_business_days(start, end):
    out, d = [], start
    while d <= end:
        if d.weekday() < 5 and d not in target_holidays(d.year):
            out.append(d)
        d += timedelta(days=1)
    return sorted((set(out) - TARGET_CLOSED_EXCEPTIONS) | TARGET_OPEN_EXCEPTIONS)


# ---------------------------------------------------------------------------
# Calendar object
# ---------------------------------------------------------------------------


class Calendar:
    """Sorted set of business days with the small helpers the backtest needs."""

    def __init__(self, dates, label):
        self.dates = sorted(set(dates))
        self.label = label
        self._set = set(self.dates)

    def is_business_day(self, d):
        return d in self._set

    def prev(self, d, strict=False):
        """Latest business day <= d (or < d if strict)."""
        cand = [x for x in self.dates if (x < d if strict else x <= d)]
        return cand[-1] if cand else None

    def next(self, d):
        cand = [x for x in self.dates if x > d]
        return cand[0] if cand else None

    def __len__(self):
        return len(self.dates)


def count_business_days(cal, a, b):
    """Count of cal business days d with a < d <= b (matches volatility.py)."""
    return sum(1 for d in cal.dates if a < d <= b)


def value_date(spot, n=2, cal=None):
    """n-th business day of `cal` after `spot` (default: JOINT, T+2 FX spot)."""
    cal = cal if cal is not None else JOINT
    cnt = 0
    for d in cal.dates:
        if d > spot:
            cnt += 1
            if cnt == n:
                return d
    return None


def act360(a, b):
    """Actual/360 day-count fraction between two dates."""
    return (b - a).days / 360.0


# ---------------------------------------------------------------------------
# Build the calendars from data + rules
# ---------------------------------------------------------------------------


def _build():
    fx = _load_fx_rates()
    estr = _load_estr()
    sofr, sofr_blanks = _load_sofr()

    fx_dates = [d for d, _ in fx]
    estr_dates = [d for d, _ in estr]
    sofr_dates = [d for d, _ in sofr]

    # TARGET = FX dates U ESTR dates (both are ECB business days).
    target_dates = sorted(set(fx_dates) | set(estr_dates))

    # US = data-driven within SOFR coverage; rule-based outside it. Rule
    # calendars extend EXTEND_DAYS past the data end (value dates / as-of
    # lookups near the tail; decisions must still be real data days).
    lo = min(target_dates[0], sofr_dates[0] if sofr_dates else target_dates[0])
    hi = max(target_dates[-1], sofr_dates[-1] if sofr_dates else target_dates[-1])
    hi_ext = hi + timedelta(days=EXTEND_DAYS)
    rule_us = us_business_days(lo, hi_ext)
    rule_t = target_business_days(lo, hi_ext)
    sofr_set = set(sofr_dates)
    us_dates = []
    for d in rule_us:
        if sofr_dates and sofr_dates[0] <= d <= sofr_dates[-1]:
            if d in sofr_set:      # data wins inside SOFR coverage
                us_dates.append(d)
        else:
            us_dates.append(d)     # rule wins outside coverage

    target_dates = sorted(set(target_dates) | set(rule_t))

    joint_dates = sorted(set(target_dates) & set(us_dates))

    _G = {
        "fx": fx, "estr": estr, "sofr": sofr,
        "sofr_blanks": sofr_blanks,
        "fx_dates": set(fx_dates),
        "estr_dates": set(estr_dates),
        "sofr_dates": sofr_set,
        "rule_us": rule_us,
    }
    return (
        Calendar(target_dates, "TARGET"),
        Calendar(us_dates, "US"),
        Calendar(joint_dates, "JOINT"),
        _G,
    )


TARGET, US, JOINT, _G = _build()

# ---------------------------------------------------------------------------
# As-of helpers + asserts
# ---------------------------------------------------------------------------


def fx_asof(t, strict=False):
    """Latest EUR/USD ECB reference rate date usable at decision date t.
    Default: same-day-after-16:00-CET convention; strict=True -> previous
    TARGET day (decisions before 16:00 CET)."""
    return TARGET.prev(t, strict=strict)


def _second_latest(days, t):
    """Second-most-recent business day <= t. Value dated v is published on the
    NEXT business day; as of decision time on t, the newest value is therefore
    v = second-latest business day <= t. Works whether or not t itself is a
    business day (e.g. US holiday that is a TARGET day)."""
    cand = [d for d in days if d <= t]
    return cand[-2] if len(cand) >= 2 else None


def estr_asof(t):
    """Latest ESTR value date usable at decision date t (value dated d is
    published on the next TARGET morning). None before ESTR coverage
    (2019-10-01)."""
    return _second_latest(TARGET.dates, t)


def sofr_asof(t):
    """Latest SOFR value date usable at decision date t (value dated d is
    published on the next US morning). None before SOFR coverage
    (2021-11-08)."""
    return _second_latest(US.dates, t)


def assert_decision_date(t, label="decision date"):
    """A bid/award/decision date must be a real TARGET data day (Session 6c:
    realized outcomes at award dates need actual data)."""
    if not isinstance(t, date):
        raise ValueError(f"{label} must be a date, got {t!r}")
    if t not in _G["fx_dates"]:
        prev = TARGET.prev(t, strict=True)
        hint = f"; closest previous data date is {prev}" if prev else ""
        raise ValueError(
            f"{label} {t} is not a TARGET business day in the FX data "
            f"(range {_G['fx'][0][0]} .. {_G['fx'][-1][0]}){hint}"
        )
    return t


def assert_data_date(d, cal, label="date"):
    if not cal.is_business_day(d):
        raise ValueError(f"{label} {d} is not a {cal.label} business day")
    return d


def assert_no_future_data(dates_used, t, label="series"):
    """Rule 2 of the backtest: a decision at t may only use data dated <= t."""
    bad = [d for d in dates_used if d > t]
    if bad:
        raise ValueError(
            f"{label}: {len(bad)} future date(s) used at decision date {t}: "
            f"{bad[:5]}..."
        )
    return True


def snapshot(t, require=("fx", "estr", "sofr")):
    """Exact vintage of market data available at decision date t. Returns dict
    {fx_date, fx, estr_date, estr, sofr_date, sofr} with all as-of dates <= t.
    Raises ValueError if a required series is not available as of t (e.g. SOFR
    before 2021-11-08) -- the forward/option modules must not silently proceed.
    """
    assert_decision_date(t)

    def _rate(series, d):
        for dd, v in series:
            if dd == d:
                return v
        return None

    fx_d = fx_asof(t)
    fx_v = _rate(_G["fx"], fx_d)
    out = {"fx_date": fx_d, "fx": fx_v, "estr_date": None, "estr": None,
           "sofr_date": None, "sofr": None}

    es_d = estr_asof(t)
    if es_d is not None:
        out["estr_date"] = es_d
        out["estr"] = _rate(_G["estr"], es_d)
    so_d = sofr_asof(t)
    if so_d is not None:
        out["sofr_date"] = so_d
        out["sofr"] = _rate(_G["sofr"], so_d)

    for key in require:
        if out[key] is None or out[key + "_date"] is None:
            raise ValueError(
                f"series '{key}' not available as of decision date {t} "
                f"(requested in snapshot require={require})"
            )

    for key in ("fx", "estr", "sofr"):
        dkey = key + "_date"
        if out[dkey] is not None:
            assert_no_future_data([out[dkey]], t, label=f"{key} as-of")
    return out

