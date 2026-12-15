"""volatility.py — simple historical-volatility check (4000H project).

Usage:
    python scripts/volatility.py BID_DATE AWARD_DATE

INPUTS:
    BID_DATE    date of bidding / decision date, YYYY-MM-DD
    AWARD_DATE  future date of contract award, YYYY-MM-DD

What it does:
    1. Reads ECB EUR/USD daily reference rates from data/eurofxref-hist.csv.
    2. Takes the last WINDOW_DAYS daily log returns ending on BID_DATE
       (point-in-time: only data available as of the bid date is used).
    3. Computes the sample standard deviation -> annualized volatility.
    4. Scales it to the BID_DATE -> AWARD_DATE horizon (business days on the
       shared TARGET calendar from scripts/market_calendar.py, so the later
       realized-outcome check uses the same day count as the forward module).

AWARD_DATE must also be a real data date (a business day within the file's
range): the realized outcome at the award date is needed later to check
whether the calculated path was actually good.

Deliberately simple: no extra features. Wrong inputs (dates with no data,
out-of-range dates, bad formats) are rejected with a clear message.
"""

import csv
import math
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import market_calendar as mc   # single time-calendar source (TARGET, day count, asserts)

# --- Easy-to-change settings -------------------------------------------------
DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "eurofxref-hist.csv"
WINDOW_DAYS = 60            # number of past daily returns used for the estimate
MIN_RETURNS = 2             # smallest usable return sample (otherwise: no data)
TRADING_DAYS_PER_YEAR = 252 # annualization convention
# -----------------------------------------------------------------------------


def load_eurusd(path):
    """Return sorted list [(date, price), ...] of EUR/USD reference rates."""
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            s = row.get("USD", "").strip()
            if s and s != "N/A":
                rows.append((date.fromisoformat(row["Date"]), float(s)))
    rows.sort(key=lambda x: x[0])
    return rows


def log_returns(rows):
    """Daily log returns r_t = ln(S_t / S_{t-1}), aligned to the later date."""
    out = []
    for i in range(1, len(rows)):
        cur_d, cur_s = rows[i]
        prev_d, prev_s = rows[i - 1]
        out.append((cur_d, math.log(cur_s / prev_s)))
    return out


def parse_date(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        sys.exit(f"error: '{text}' is not a valid date (use YYYY-MM-DD)")


def main():
    if len(sys.argv) != 3:
        print("usage: python volatility.py BID_DATE AWARD_DATE   (YYYY-MM-DD)")
        sys.exit(1)

    bid = parse_date(sys.argv[1])
    award = parse_date(sys.argv[2])

    if award <= bid:
        sys.exit("error: award date must be after the bid date")

    rows = load_eurusd(DATA_PATH)
    if not rows:
        sys.exit("error: no EUR/USD data found")

    # Bid and award dates must be real TARGET business days in the FX data
    # (shared validation via market_calendar; the realized-outcome check at the
    # award date needs actual data).
    try:
        mc.assert_decision_date(bid, label="bid date")
        mc.assert_decision_date(award, label="award date")
    except ValueError as e:
        sys.exit(f"error: {e}")

    dates = [d for d, _ in rows]
    first_date, last_date = dates[0], dates[-1]
    if bid < first_date or bid > last_date or award < first_date or award > last_date:
        sys.exit(f"error: dates outside FX data range {first_date} .. {last_date}")

    # Point-in-time series: everything up to and including the bid date.
    asof = [(d, s) for d, s in rows if d <= bid]
    rets = log_returns(asof)
    window = rets[-WINDOW_DAYS:] if len(rets) > WINDOW_DAYS else rets

    if len(window) < MIN_RETURNS:
        earliest = rows[MIN_RETURNS][0] if len(rows) > MIN_RETURNS else "?"
        sys.exit(
            f"error: only {len(window)} return(s) available as of {bid}; "
            f"need at least {MIN_RETURNS} (earliest computable date: {earliest})"
        )

    mean = sum(r for _, r in window) / len(window)
    var = sum((r - mean) ** 2 for _, r in window) / (len(window) - 1)
    sigma_daily = math.sqrt(var)
    sigma_ann = sigma_daily * math.sqrt(TRADING_DAYS_PER_YEAR)

    # Business days in the horizon, counted on the shared TARGET calendar, so
    # the forecast and the later realized-outcome check use the same day count.
    k = mc.count_business_days(mc.TARGET, bid, award)
    sigma_horizon = sigma_ann * math.sqrt(k / TRADING_DAYS_PER_YEAR)

    spot = asof[-1][1]
    win_start = window[0][0]

    print(f"bid date:                {bid}  (EUR/USD as-of rate: {spot})")
    print(f"award date:              {award}")
    print(f"vol window:              {len(window)} daily returns, {win_start} .. {bid}")
    print(f"horizon:                 {k} business days in data (after bid .. award)")
    print(f"daily volatility:        {sigma_daily * 100:.4f}%")
    print(f"annualized volatility:   {sigma_ann * 100:.2f}%")
    print(f"scaled horizon vol ({k}d): {sigma_horizon * 100:.2f}%   (= annualized x sqrt({k}/{TRADING_DAYS_PER_YEAR}))")


if __name__ == "__main__":
    main()
