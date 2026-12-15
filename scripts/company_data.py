"""company_data.py - load real extracted tenders and build a company event stream.

Consumes the extractor workstream's output (read-only):
  data/tender_timeline.csv          - one row per (ccsj, vendor) bid, letting date,
                                      bid total (USD), award status/date hints.
  data/timing_distribution.csv      - ALL-row p50 award delay (days).
  data/Bid_Tabulations_*.csv        - raw source (not read here).

This module lets the GUI offer "random company (meets criteria)":
  * count how many bids each company submitted inside a window,
  * keep companies with at least `min_bids` bids,
  * pick one at random,
  * turn its rows into the same event stream the backtest loop consumes.

Award resolution policy (documented in the app Help tab):
  * award_status WON  -> award_announced won (at award_date, else expected date)
  * award_status LOST -> award_announced lost (at award_date, else expected date)
  * award_status REJECTED -> treated as lost at letting date (tender rejected)
  * CENSORED / UNMATCHED -> no award event: the bid stays open, its hedges cash-
    settle at the bucket date, and the bid is rolled (conservative; flagged in Help).
"""

import csv
import os
import random
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMELINE = ROOT / "data" / "tender_timeline.csv"
TIMING = ROOT / "data" / "timing_distribution.csv"

PRIOR_STRENGTH = 5   # pseudo-bids weight of the 1/n_bidders prior (win prob.)
_DELAY = 35          # p50 award delay, overridden from timing_distribution ALL row
_cache = {"rows": None}
_WP = {"path": None, "tab": None}


def _model_p(vendor, ccsj, letting):
    """Opt-in frozen win-probability model ("thirds" split, winprob_model.py).
    Active only when env var TENDERFX_WINPROB points at a model JSON;
    otherwise returns None and the walk-forward shrinkage below is used."""
    path = os.environ.get("TENDERFX_WINPROB")
    if not path:
        return None
    if _WP["path"] != path:
        from winprob_model import predict_table
        _WP["tab"], _WP["path"] = predict_table(path), path
    return _WP["tab"].get((vendor, ccsj, letting.isoformat()))


def _parse(d):
    if not d:
        return None
    try:
        return date.fromisoformat(str(d).strip())
    except ValueError:
        return None


def _snap_bday(t):
    """Latest TARGET business day <= t (letting dates can be holidays)."""
    from market_calendar import TARGET
    best = None
    for x in TARGET.dates:
        if x > t:
            break
        best = x
    return best if best is not None else t


def _load_rows():
    if _cache["rows"] is None:
        with open(TIMELINE, newline="", encoding="utf-8") as f:
            _cache["rows"] = list(csv.DictReader(f))
        if TIMING.exists():
            with open(TIMING, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    if r.get("let_month") == "ALL" and r.get("p50"):
                        _cache["delay"] = int(float(r["p50"]))
    return _cache["rows"]


def award_delay():
    _load_rows()
    return _cache.get("delay", _DELAY)


def bid_counts(start, end):
    """vendor -> number of bids submitted in [start, end]."""
    rows = _load_rows()
    c = Counter()
    for r in rows:
        d = _parse(r.get("letting_date"))
        if d is None:
            continue
        if start <= d <= end:
            c[r["vendor"]] += 1
    return c


def qualifying_companies(min_bids, start, end):
    """List of (vendor, bid_count) with bid_count >= min_bids, most bids first."""
    counts = bid_counts(start, end)
    out = [(v, n) for v, n in counts.items() if n >= min_bids]
    out.sort(key=lambda t: -t[1])
    return out


def pick_random_company(min_bids, start, end, rng=None):
    """Random company among those with >= min_bids bids in the window.

    Returns (vendor, bid_count) or (None, 0) if none qualify."""
    qual = qualifying_companies(min_bids, start, end)
    if not qual:
        return None, 0
    rng = rng or random
    return rng.choice(qual)


def build_events(vendor, market, start, end, cfg, stats=None, delay=None):
    """Build (events, bids) for one company from the timeline.

    events: {date: [event dicts]} exactly like the demo/backtest expects.
    bids:   list of optimizer.Bid objects, one per row inside the window.
    """
    from optimizer import Bid, SimpleStats, clip_prob  # local import avoids cycles

    rows = _load_rows()
    delay = delay if delay is not None else award_delay()
    stats = stats or SimpleStats(ROOT)

    company_rows = [r for r in rows if r["vendor"] == vendor]
    # Win probability per bid (2026-11-16, walk-forward). The old prior used
    # bids resolved before the window, but the timeline starts AT the window
    # start, so every company got the 0.5 fallback (e.g. AUSTIN BRIDGE: real
    # in-window win rate 9/70 = 13%, model 50% -> ~4x over-hedged).
    # Now, for a bid let on date L:
    #   p0 = 1 / n_bidders on that contract (public at bid opening on L)
    #   w, n = the company's wins / resolved bids with award_date < L
    #   p  = (w + k * p0) / (n + k)      (shrinkage, k = PRIOR_STRENGTH)
    n_bidders = Counter(r["ccsj"] for r in rows if float(r.get("bid_total") or 0) > 0)
    history = sorted((_parse(r.get("award_date")), r["award_status"] == "WON")
                     for r in company_rows
                     if r.get("award_status") in ("WON", "LOST")
                     and _parse(r.get("award_date")))

    def win_prob(letting, ccsj):
        p = _model_p(vendor, ccsj, letting)
        if p is None:
            p0 = 1.0 / max(1, n_bidders.get(ccsj, 2))
            past = [won for d, won in history if d < letting]
            p = (sum(past) + PRIOR_STRENGTH * p0) / (len(past) + PRIOR_STRENGTH)
        pb = clip_prob(p)
        return clip_prob(pb * 0.7), pb, clip_prob(min(0.98, pb * 1.3))

    events = {}
    bids = []
    # Simplified margin assumption (2026-11-16): the company books a constant
    # profit share on a won contract, computed with the FX rate at bid date:
    # cost_home = amount_fc * S(bid date) * (1 - margin). The real margin then
    # changes with spot between bid and award, which is exactly what the
    # results page now shows. cfg.default_margin wins when set (GUI exposes it).
    margin = getattr(cfg, "default_margin", None)
    if margin is None:
        margin = stats.default_margin
    for idx, r in enumerate(company_rows):
        letting = _parse(r.get("letting_date"))
        if letting is None or not (start <= letting <= end):
            continue
        amount_fc = float(r.get("bid_total") or 0.0)
        if amount_fc <= 0:
            continue
        award_date = _parse(r.get("award_date"))
        status = r.get("award_status", "")
        # expected award date: award_date if present else letting + p50 delay
        if award_date is None:
            award_date = letting
            try:
                from optimizer import add_trading_days
                from market_calendar import TARGET
                award_date = add_trading_days(TARGET, letting, delay)
            except Exception:
                pass  # fall back to letting date
        bid_id = f"{vendor}|{idx}|{letting.isoformat()}"
        spot_date = _snap_bday(letting)
        # The backtest loop only visits TARGET business days, so every event
        # date must be a business day; letting/award dates from TxDOT can be
        # TARGET holidays (e.g. 2025-05-01 = Labour Day).
        submit_evt = _snap_bday(letting)
        p_low, p_base, p_high = win_prob(letting, r["ccsj"])
        bid = Bid(bid_id=bid_id, amount_fc=amount_fc,
                  cost_home=amount_fc * market.spot(spot_date) * (1.0 - margin),
                  submit_date=letting, expected_award_date=award_date,
                  bucket_date=award_date, p_low=p_low, p_base=p_base,
                  p_high=p_high)
        bid.spot_submit = market.spot(spot_date)
        bids.append(bid)
        events.setdefault(submit_evt, []).append(
            {"type": "bid_submitted", "bid": bid, "date": submit_evt})
        if status == "WON":
            award_evt = _snap_bday(award_date)
            events.setdefault(award_evt, []).append(
                {"type": "award_announced", "bid_id": bid_id, "won": True})
        elif status == "LOST":
            award_evt = _snap_bday(award_date)
            events.setdefault(award_evt, []).append(
                {"type": "award_announced", "bid_id": bid_id, "won": False})
        elif status == "REJECTED":
            events.setdefault(submit_evt, []).append(
                {"type": "award_announced", "bid_id": bid_id, "won": False})
        # CENSORED / UNMATCHED: no award event (bid stays open)
    return events, bids
