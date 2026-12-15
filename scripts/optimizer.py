"""optimizer.py - tender FX hedge optimizer (4000H project, convex optimization).

Implements the lecture-based plan in docs/optimizer_plan.md:
    objective  maximize CVaR_alpha of home-currency profit, alpha=0.95 (L12 p15)
    scenarios  lognormal FX paths per bucket date (exact expected-award dates,
               user-confirmed 2026-11-15), bid win/lose enumeration n<=n_enum
    solve      Rockafellar-Uryasev LP via reference_kernels (scipy HiGHS);
               aggregated cuts for production scale
    verify     post-solve rounding, CVaR recompute, p_low/p_high recompute,
               option-price consistency warning
    trade rule event days / large move / gain threshold, else HOLD

Parameters are provisional (NOT FINAL) placeholders - see docs/optimizer_plan.md
sec.7. The uploaded tender_hedge_optimizer_spec.md is kept separate and is only
followed where it brings a real use case (sec.8.3 of the plan).

Quote convention: S = EUR per USD (home per foreign). The ECB file quotes
USD per EUR, so we invert on load. Profit is positive, loss negative, all in
home currency EUR. Bid amounts and hedge notionals are in USD.
"""

import csv
import itertools
import math
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from scipy.optimize import linprog
from scipy.stats import norm

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import market_calendar as mc          # noqa: E402  single time-calendar source
import reference_kernels as rk        # noqa: E402  CVaR LP kernels (tested)

TRADING_DAYS_PER_YEAR = 252


# ---------------------------------------------------------------------------
# Configuration (provisional - NOT FINAL, see plan sec.7)
# ---------------------------------------------------------------------------

@dataclass
class Config:
    alpha: float = 0.95                 # worst (1-alpha) tail
    n_fx: int = 500                     # number of FX paths per bucket
    n_enum: int = 8                     # enumerate bid outcomes up to 2^n_enum
    n_win: int = 256                    # sampled win vectors when n > n_enum
    seed: int = 20261111
    c_f: float = 0.0005                 # forward cost, share of notional
    kappa: float = 0.05                 # option markup each side of mid (was 0.10, lowered 2026-11-16)
    premium_budget_pct: float = 0.01    # net premium allowed per rolling window, as a
                                        #   share of open bid volume (home ccy)
    budget_basis: str = "expected"      # expected = p_base-weighted volume | gross
    budget_window_days: int = 365       # rolling window for premium spent (calendar days)
    vol_premium: float = 0.01           # implied-over-realised vol add-on used to PRICE
                                        #   options (abs. vol points; 0.01 = +1 vol pt).
                                        #   Scenario dynamics keep realised vol.
    iv_source: str = "none"             # pricing-vol seam (off by default): a
                                        #   registered source in
                                        #   scripts/iv_sources.py ("cme_black76",
                                        #   "realised", ...) or "none" for the
                                        #   realised+vol_premium proxy. With
                                        #   "none" the run is byte-identical to
                                        #   the prior behaviour (G6 golden).
    lot_size: float = 10000.0           # foreign-currency units
    min_trade: float = 50000.0          # drop trades below this
    trade_mode: str = "event_trigger"   # event_only | event_trigger | daily
    k_sigma: float = 1.0                # big-move trigger in monthly sigmas
    gain_min_pct: float = 0.003         # min gain, of open bid volume (home)
    roll_trading_days: int = 21         # roll overdue bids forward
    default_margin: float = 0.07        # assumed profit share if awarded; cost =
                                        #   amount_fc * S(bid date) * (1 - margin)
                                        # ~7% = heavy-highway net margin benchmark
                                        # (CFMA 2024). REPORTING ONLY: the optimiser's
                                        # risk measure is FX P&L vs the bid-date rate.
    stress_recompute: bool = True       # p_low/p_high CVaR diagnostics (off in Monte Carlo)
    vol_window_days: int = 60
    vol_min_returns: int = 2
    bucket: str = "exact"               # exact expected-award dates (confirmed)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def parse_date(text):
    try:
        return date.fromisoformat(str(text))
    except ValueError:
        raise ValueError(f"'{text}' is not a valid date (use YYYY-MM-DD)")


def add_trading_days(cal, d, n):
    """n-th business day of `cal` strictly after d."""
    cnt = 0
    for x in cal.dates:
        if x > d:
            cnt += 1
            if cnt == n:
                return x
    raise ValueError(f"no business day {n} trading days after {d}")


def clip_prob(p):
    return float(min(0.98, max(0.02, p)))


def fx_data_bounds(market):
    """First/last decision dates supported by the FX data (inclusive).

    market_calendar.snapshot asserts t is a TARGET day that exists in the FX
    data (eurofxref-hist.csv). The TARGET rule calendar extends past the data
    end for value dates, so the backtest window must be clamped to the FX data
    range (found in the 2026-11-15 date audit: FX ends 2026-11-09 while the
    TARGET calendar runs to 2027-01-08 - running past the data crashed in
    snapshot/assert_decision_date)."""
    if hasattr(market, "fx_dates"):
        return market.fx_dates[0], market.fx_dates[-1]
    return date.min, date.max


def validate_window(start, end, market, label="window"):
    """Raise a clear error when the backtest window lies outside the FX data.

    The daily loop only visits TARGET business days inside [start, end]; every
    visited day must be a real FX data day (snapshot() asserts it). Running a
    window whose end is past the last FX date used to crash deep inside the
    loop with a confusing 'not a TARGET business day' message (date audit
    2026-11-15)."""
    lo, hi = fx_data_bounds(market)
    if end < start:
        raise ValueError(f"{label} end {end} is before start {start}")
    if start < lo or end > hi:
        raise ValueError(
            f"{label} {start} .. {end} is outside the FX data range "
            f"{lo} .. {hi}; pick a window inside it (the FX dataset ends "
            f"at {hi}, the last day decisions can be made).")


def normalize_window(start, end, market, label="window"):
    """Validate then snap the window to TARGET business days inside the FX data.

    The backtest loop visits only TARGET days, and company events are placed on
    snapped TARGET days, so a window edge that falls on a TARGET holiday would
    silently drop a bid submitted on the previous business day (date audit
    2026-11-15). Snapping start/end to the latest TARGET day <= the raw value
    keeps every counted bid visitable. Returns (start', end')."""
    validate_window(start, end, market, label=label)
    lo, hi = fx_data_bounds(market)
    start2 = mc.TARGET.prev(start) or lo
    end2 = mc.TARGET.prev(end) or hi
    if start2 > end2:
        raise ValueError(f"{label} has no TARGET business day inside it")
    return start2, end2


def seed_for(seed, d):
    """Stable per-(seed, date) RNG seed for scenario normals."""
    return int((seed * 100000 + d.toordinal()) % (2 ** 31))


def seed_for_str(seed, s):
    """Stable per-(seed, id-string) RNG seed for bid draw uniforms."""
    h = 0
    for ch in str(s):
        h = (h * 31 + ord(ch)) % (2 ** 31)
    return int((seed * 100000 + h) % (2 ** 31))


# ---------------------------------------------------------------------------
# Market (point-in-time snapshot; only data dated <= t)
# ---------------------------------------------------------------------------

class Market:
    """Real market adapter: ECB EUR/USD reference rates + ESTR/SOFR rates.

    snapshot(t) returns the exact vintage available at decision date t
    (via market_calendar.snapshot): fx (USD per EUR), estr, sofr, all dated
    <= t. Forward and option pricing follow the plan / spec conventions.
    """

    def __init__(self, root=ROOT, fx_path=None, window_days=None):
        self.root = Path(root)
        self.fx_path = Path(fx_path) if fx_path else self.root / "data" / "eurofxref-hist.csv"
        self.vol_window_days = window_days or 60
        self.vol_min_returns = 2
        self._fx = self._load_fx(self.fx_path)      # [(date, usd_per_eur)]
        self.fx_dates = [d for d, _ in self._fx]    # sorted FX data days
        self._snap_cache = {}
        self._vol_cache = {}
        self.vol_premium = 0.0      # set per run from cfg.vol_premium (option pricing only)
        self.iv_source = "none"     # set per run from cfg.iv_source (pricing-vol seam)
        self.pricing_vol_src = "proxy"   # last pricing-vol origin: proxy | iv:<src>
        self.pricing_vol_tally = {}      # {origin: count} (only default-branch pricings)
        self._sigma_log = []             # every sigma used in the default branch

    @staticmethod
    def _load_fx(path):
        rows = []
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                s = (r.get("USD") or "").strip()
                if s and s != "N/A":
                    rows.append((date.fromisoformat(r["Date"]), float(s)))
        rows.sort(key=lambda x: x[0])
        return rows

    def _snapshot(self, t):
        if t not in self._snap_cache:
            snap = mc.snapshot(t)                   # raises if series missing
            self._snap_cache[t] = snap
        return self._snap_cache[t]

    def spot(self, t):
        """EUR per USD at decision date t (point-in-time)."""
        snap = self._snapshot(t)
        return 1.0 / snap["fx"]

    def rate(self, t, ccy, tau_years):
        """Simple annualised rate for the tenor, flat across tenors (only
        overnight ESTR/SOFR points exist; interpolation between tenors is
        trivial and flat outside, per spec conventions)."""
        snap = self._snapshot(t)
        rate = snap["estr"] if ccy == "EUR" else snap["sofr"]
        return float(rate) / 100.0                  # percent -> decimal

    def forward(self, t, bucket):
        """F(T) = S * (1 + r_home*tau) / (1 + r_fc*tau), tau in years."""
        if bucket <= t:
            raise ValueError(f"forward bucket {bucket} must be after decision date {t}")
        tau = (bucket - t).days / 365.0
        rh = self.rate(t, "EUR", tau)
        rf = self.rate(t, "USD", tau)
        return self.spot(t) * (1.0 + rh * tau) / (1.0 + rf * tau)

    def vol_ann(self, t):
        """Annualised historical volatility from the last vol_window_days log
        returns ending at t (same estimator as scripts/volatility.py).
        Memoised per date (was ~40% of backtest runtime)."""
        if t in self._vol_cache:
            return self._vol_cache[t]
        asof = [(d, s) for d, s in self._fx if d <= t]
        rets = [math.log(s2 / s1) for (d1, s1), (d2, s2) in zip(asof, asof[1:])]
        window = rets[-self.vol_window_days:] if len(rets) > self.vol_window_days else rets
        if len(window) < self.vol_min_returns:
            raise ValueError(f"only {len(window)} returns available as of {t}")
        mean = sum(window) / len(window)
        var = sum((r - mean) ** 2 for r in window) / (len(window) - 1)
        vol = math.sqrt(var) * math.sqrt(TRADING_DAYS_PER_YEAR)
        self._vol_cache[t] = vol
        return vol

    # -- option pricing (Garman-Kohlhagen, for execution / consistency) ------
    def put_formula_price(self, t, bucket, strike=None, sigma=None):
        """European put on the foreign currency, struck at forward by default.
        Returns the mid price per unit (home currency). Default pricing vol =
        realised vol + self.vol_premium (implied-vol proxy); pass sigma to
        override (e.g. sigma=vol_ann(t) for the premium-free value)."""
        if bucket <= t:
            raise ValueError(f"bucket {bucket} must be after decision date {t}")
        tau = (bucket - t).days / 365.0
        S = self.spot(t)
        F = self.forward(t, bucket)
        K = F if strike is None else strike
        if sigma is None:
            iv = self._pricing_iv(t, (bucket - t).days)
            if iv is not None:
                sigma = iv
            else:
                sigma = self.vol_ann(t) + getattr(self, "vol_premium", 0.0)
            src_now = self.pricing_vol_src
            self.pricing_vol_tally[src_now] = self.pricing_vol_tally.get(src_now, 0) + 1
            self._sigma_log.append(sigma)
        rh = self.rate(t, "EUR", tau)
        rf = self.rate(t, "USD", tau)
        if tau <= 0:
            return max(K - S, 0.0)
        rd = math.log1p(rh * tau) / tau if rh * tau > -1.0 else rh
        rf_c = math.log1p(rf * tau) / tau if rf * tau > -1.0 else rf
        if sigma <= 0:
            return max(K * math.exp(-rd * tau) - S * math.exp(-rf_c * tau), 0.0)
        d1 = (math.log(S / K) + (rd - rf_c + sigma * sigma / 2.0) * tau) / (sigma * math.sqrt(tau))
        d2 = d1 - sigma * math.sqrt(tau)
        return (K * math.exp(-rd * tau) * norm.cdf(-d2)
                - S * math.exp(-rf_c * tau) * norm.cdf(-d1))

    def _pricing_iv(self, t, tau_days):
        """IV from the configured source (scripts/iv_sources.py), or None when
        not configured / no data as of t (the caller falls back to the
        realised+premium proxy). Fails loudly on unknown sources or a broken
        iv_sources module - never silently falls back on a configuration bug."""
        src = getattr(self, "iv_source", "none")
        if not src or src == "none":
            self.pricing_vol_src = "proxy"
            return None
        try:
            from iv_sources import SOURCES
        except Exception as exc:
            raise RuntimeError(
                "error: iv_source '{0}' requires scripts/iv_sources.py: {1}".format(src, exc))
        src_obj = SOURCES.get(src)
        if src_obj is None:
            raise ValueError("error: unknown iv_source '{0}'".format(src))
        iv = src_obj.get_ann_iv(t, tau_days)
        if iv is None:
            self.pricing_vol_src = "proxy"
            return None
        self.pricing_vol_src = "iv:" + src
        return iv


class FakeMarket:
    """Deterministic market for unit tests: fixed spot/forward/vol/rates."""

    def __init__(self, spot=1.0, vol=0.08, r_home=0.0, r_fc=0.0):
        self._spot = spot
        self._vol = vol
        self._rh = r_home
        self._rf = r_fc
        self.vol_premium = 0.0
        self.iv_source = "none"
        self.pricing_vol_src = "proxy"
        self.pricing_vol_tally = {}
        self._sigma_log = []

    def spot(self, t):
        return self._spot

    def rate(self, t, ccy, tau_years):
        return self._rh if ccy == "EUR" else self._rf

    def forward(self, t, bucket):
        if bucket <= t:
            raise ValueError(f"forward bucket {bucket} must be after decision date {t}")
        tau = (bucket - t).days / 365.0
        return self._spot * (1 + self._rh * tau) / (1 + self._rf * tau)

    def vol_ann(self, t):
        return self._vol

    def put_formula_price(self, t, bucket, strike=None, sigma=None):
        tau = (bucket - t).days / 365.0
        S = self.spot(t)
        F = self.forward(t, bucket)
        K = F if strike is None else strike
        sig = (self._vol + self.vol_premium) if sigma is None else sigma
        v = sig ** 2 * tau
        if v <= 0:
            return max(K - S, 0.0)
        d1 = (math.log(S / K) + v / 2.0) / math.sqrt(v)
        d2 = d1 - math.sqrt(v)
        return K * norm.cdf(-d2) - S * norm.cdf(-d1)


# ---------------------------------------------------------------------------
# Statistics (win probability, award delay) - owned by extractor/stats module;
# optimizer stays pure. Simple default implementation for tests.
# ---------------------------------------------------------------------------

class SimpleStats:
    """Placeholder stats: win probability from features (p_base or 1/n_bidders),
    award delay from the ALL row of data/timing_distribution.csv (p50=35)."""

    def __init__(self, root=ROOT, delay_days=35):
        self.delay_days = delay_days
        p = root / "data" / "timing_distribution.csv"
        if p.exists():
            with open(p, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    if r["let_month"] == "ALL":
                        self.delay_days = int(float(r["p50"]))

    def win_probability(self, features):
        p = features.get("p_base")
        if p is None:
            nb = features.get("n_bidders")
            p = 1.0 / nb if nb and nb > 0 else 0.5
        lo, hi = features.get("p_low"), features.get("p_high")
        return (clip_prob(lo if lo is not None else p * 0.7),
                clip_prob(p),
                clip_prob(hi if hi is not None else min(0.98, p * 1.3)))

    def award_delay_days(self, features):
        return int(features.get("award_delay_days", self.delay_days))

    @property
    def default_margin(self):
        return 0.07   # heavy-highway net margin benchmark (2026-11-16)


# ---------------------------------------------------------------------------
# Book state
# ---------------------------------------------------------------------------

@dataclass
class Bid:
    bid_id: str
    amount_fc: float
    cost_home: float = None
    submit_date: date = None
    expected_award_date: date = None
    bucket_date: date = None
    spot_submit: float = None    # EUR per USD at submission date (margin calc)
    p_low: float = 0.5
    p_base: float = 0.5
    p_high: float = 0.5


@dataclass
class Forward:
    bucket_date: date
    notional_fc: float              # positive = sold foreign
    rate: float
    trade_date: date = None
    tag: str = None


@dataclass
class Put:
    bucket_date: date
    strike: float
    notional_fc: float
    price_paid_per_unit: float = 0.0
    trade_date: date = None
    tag: str = None


@dataclass
class Book:
    bids: list = field(default_factory=list)
    forwards: list = field(default_factory=list)
    puts: list = field(default_factory=list)
    cash_home: float = 0.0
    ledger: list = field(default_factory=list)   # (date, kind, amount, detail)
    last_trade_fwd: dict = field(default_factory=dict)   # bucket_date -> F

    def open_volume_fc(self):
        return sum(b.amount_fc for b in self.bids)

    def open_volume_home(self, market, today):
        total = 0.0
        for b in self.bids:
            try:
                F = market.forward(today, b.bucket_date)
            except ValueError:
                F = market.spot(today)
            total += b.amount_fc * F
        return total

    def net_forward_fc(self, bucket_date):
        return sum(f.notional_fc for f in self.forwards if f.bucket_date == bucket_date)

    def puts_fc(self, bucket_date):
        return sum(p.notional_fc for p in self.puts if p.bucket_date == bucket_date)

    def held_puts(self):
        return [(i, p) for i, p in enumerate(self.puts) if p.notional_fc > 0]

    def add_bid(self, bid):
        self.bids.append(bid)

    def resolve_bid(self, bid_id, won, market, today):
        """Remove a bid on award. Won: cash += amount*S - cost (home)."""
        for i, b in enumerate(self.bids):
            if b.bid_id == bid_id:
                if won:
                    if b.cost_home is None:
                        raise ValueError(f"bid {bid_id} has no cost; fill before resolve")
                    amount = b.amount_fc * market.spot(today) - b.cost_home
                    self.cash_home += amount
                    self.ledger.append((today, "award_win", amount,
                                        {"bid_id": bid_id, "amount_fc": b.amount_fc}))
                else:
                    self.ledger.append((today, "award_lost", 0.0, {"bid_id": bid_id}))
                self.bids.pop(i)
                return
        raise KeyError(f"bid {bid_id} not open")

    def settle_expiries(self, market, today):
        """Cash-settle hedges whose bucket_date <= today, then remove them."""
        for f in [f for f in self.forwards if f.bucket_date <= today]:
            amount = f.notional_fc * (f.rate - market.spot(today))
            self.cash_home += amount
            self.ledger.append((today, "forward_settle", amount,
                                {"bucket": f.bucket_date, "notional": f.notional_fc,
                                 "rate": f.rate, "spot": market.spot(today)}))
        self.forwards = [f for f in self.forwards if f.bucket_date > today]
        for p in [p for p in self.puts if p.bucket_date <= today]:
            amount = p.notional_fc * max(p.strike - market.spot(today), 0.0)
            self.cash_home += amount
            self.ledger.append((today, "put_settle", amount,
                                {"bucket": p.bucket_date, "notional": p.notional_fc,
                                 "strike": p.strike, "spot": market.spot(today)}))
        self.puts = [p for p in self.puts if p.bucket_date > today]

    def roll_overdue(self, market, today, cfg):
        """Roll open bids whose bucket_date <= today to today + roll days.
        Counts as an event; hedges at the old bucket already settled in
        settle_expiries (which runs before this in the loop)."""
        rolled = []
        for b in self.bids:
            if b.bucket_date is not None and b.bucket_date <= today:
                b.expected_award_date = add_trading_days(mc.TARGET, today, cfg.roll_trading_days)
                b.bucket_date = b.expected_award_date
                rolled.append(b.bid_id)
        return rolled

    def mark_to_market(self, market, today):
        """Value of open hedges at today's market (home currency)."""
        mtm = 0.0
        for f in self.forwards:
            F_now = market.forward(today, f.bucket_date)
            mtm += f.notional_fc * (f.rate - F_now)
        for p in self.puts:
            mid = market.put_formula_price(today, p.bucket_date, strike=p.strike)
            mtm += p.notional_fc * mid
        return mtm

    def pnl_total(self, market, today):
        return self.cash_home + self.mark_to_market(market, today)

    def execute(self, trades, market, today, cfg):
        """Apply trades at today's execution prices; record ledger lines.
        trades: list of dicts {instrument, bucket_date, strike_or_rate, side,
        notional_fc, price, cost_home}."""
        for t in trades:
            kind = t["instrument"]
            bucket = t["bucket_date"]
            notional = float(t["notional_fc"])
            if notional <= 0:
                continue
            if kind == "forward":
                # side 'sell' sells foreign (positive notional), 'buy' unwinds
                if t["side"] == "sell":
                    F = market.forward(today, bucket)
                    cost = cfg.c_f * F * notional
                    self.cash_home -= cost
                    self.ledger.append((today, "forward_buy", -cost,
                                        {"bucket": bucket, "notional": notional,
                                         "rate": F, "cost": cost}))
                    self.forwards.append(Forward(bucket, notional, F, today))
                else:
                    F = market.forward(today, bucket)
                    cost = cfg.c_f * F * notional
                    self.cash_home -= cost
                    self.ledger.append((today, "forward_unwind", -cost,
                                        {"bucket": bucket, "notional": -notional,
                                         "rate": F, "cost": cost}))
                    self.forwards.append(Forward(bucket, -notional, F, today))
            elif kind == "put":
                if t["side"] == "buy":
                    mid = market.put_formula_price(today, bucket, strike=t["strike_or_rate"])
                    price = mid * (1 + cfg.kappa)
                    cost = price * notional
                    self.cash_home -= cost
                    self.ledger.append((today, "put_buy", -cost,
                                        {"bucket": bucket, "notional": notional,
                                         "strike": t["strike_or_rate"], "mid": mid,
                                         "price": price, "cost": cost}))
                    self.puts.append(Put(bucket, t["strike_or_rate"], notional,
                                         price, today))
                else:  # sell back a held put
                    mid = market.put_formula_price(today, bucket, strike=t["strike_or_rate"])
                    price = mid * (1 - cfg.kappa)
                    proceeds = price * notional
                    self.cash_home += proceeds
                    self.ledger.append((today, "put_sell", proceeds,
                                        {"bucket": bucket, "notional": -notional,
                                         "strike": t["strike_or_rate"], "mid": mid,
                                         "price": price, "proceeds": proceeds}))
                    self._reduce_put(bucket, t["strike_or_rate"], notional)
            else:
                raise ValueError(f"unknown instrument {kind}")

    def _reduce_put(self, bucket, strike, notional):
        rem = notional
        for p in self.puts:
            if p.bucket_date == bucket and abs(p.strike - strike) < 1e-12 and rem > 0:
                take = min(rem, p.notional_fc)
                p.notional_fc -= take
                rem -= take
        if rem > 1e-9:
            raise ValueError(f"cannot sell back {rem} of put {strike}@{bucket}")

    def record_last_fwd(self, market, today):
        for f in self.forwards:
            try:
                self.last_trade_fwd[f.bucket_date] = market.forward(today, f.bucket_date)
            except ValueError:
                pass


# ---------------------------------------------------------------------------
# Scenario construction (plan Stage B)
# ---------------------------------------------------------------------------

def bucket_dates(book):
    """Sorted bucket dates holding an open bid or a hedge."""
    ds = set()
    for b in book.bids:
        if b.bucket_date is not None:
            ds.add(b.bucket_date)
    for f in book.forwards:
        ds.add(f.bucket_date)
    for p in book.puts:
        if p.notional_fc > 0:
            ds.add(p.bucket_date)
    return sorted(ds)


def scenario_fx(today, market, buckets, cfg, z_cache):
    """Lognormal FX paths per bucket date.

    v_k = vol(tau_k)^2 * tau_k (monotone, warn if corrected); ln S_k =
    ln F_k - v_k/2 + sum_{j<=k} sqrt(v_j - v_{j-1}) * z_j. z_j is a column
    of n_fx normals tied to the bucket date, antithetic, seeded per
    (seed, date), reused daily (z_cache). K=1 uses the deterministic grid
    z = N^-1((i-0.5)/n_fx). Each column is rescaled so its mean == F_k.
    Returns S (n_fx x K), F list, and per-bucket new-put scenario mids."""
    n_fx = cfg.n_fx
    K = len(buckets)
    v = []
    prev = 0.0
    for k, d in enumerate(buckets):
        tau = (d - today).days / 365.0
        vk = market.vol_ann(today) ** 2 * tau
        if k > 0 and vk < prev + 1e-10:
            vk = prev + 1e-10
            print(f"WARN scenario_fx: variance corrected at bucket {d} to {vk:.6g}")
        v.append(vk)
        prev = vk

    S = np.zeros((n_fx, K))
    F = []
    for k, d in enumerate(buckets):
        Fk = market.forward(today, d)
        F.append(Fk)
        if K == 1:
            z = norm.ppf((np.arange(n_fx) + 0.5) / n_fx)
        else:
            z = z_cache.get(d)
            if z is None:
                rng = np.random.default_rng(seed_for(cfg.seed, d))
                half = n_fx // 2
                zh = rng.standard_normal(half)
                z = np.concatenate([zh, -zh])
                if n_fx % 2 == 1:
                    z = np.concatenate([z, rng.standard_normal(1)])
                z_cache[d] = z
        col = np.zeros(n_fx)
        for j in range(k + 1):
            col = col + math.sqrt(v[j] - (v[j - 1] if j > 0 else 0.0)) * (
                z if j == k else z_cache[buckets[j]])
        lnS = math.log(Fk) - v[k] / 2.0 + col
        S[:, k] = np.exp(lnS)
        S[:, k] *= Fk / S[:, k].mean()          # rescale mean to forward

    m_new = [float(np.maximum(Fk - S[:, k], 0.0).mean()) for k, Fk in enumerate(F)]
    return S, F, m_new


def bid_outcomes(bids, cfg, u_cache, p_override=None):
    """Win/lose outcomes for open bids (independent with p_base).
    n<=n_enum: enumerate all 2^n combos with exact probabilities.
    n>n_enum: draw cfg.n_win fixed win vectors (stable per (bid, draw)).
    p_override, if given, replaces p_base per bid (p_low/p_high stress).
    Returns W (n_outcome x n_bids, 1=won) and outcome weights w_out."""
    n = len(bids)
    if n == 0:
        return np.zeros((1, 0)), np.ones(1)
    p = np.array([p_override[i] if p_override is not None else b.p_base
                  for i, b in enumerate(bids)])
    if n <= cfg.n_enum:
        combos = list(itertools.product([0, 1], repeat=n))
        W = np.array(combos, dtype=float)
        w_out = np.array([float(np.prod([p[i] if c[i] else 1 - p[i]
                                         for i in range(n)])) for c in combos])
        return W, w_out
    n_win = cfg.n_win
    W = np.zeros((n_win, n))
    for i, b in enumerate(bids):
        key = (cfg.seed, b.bid_id)
        u = u_cache.get(key)
        if u is None:
            u = np.random.default_rng(seed_for_str(cfg.seed, b.bid_id)).uniform(size=n_win)
            u_cache[key] = u
        W[:, i] = (u < p[i]).astype(float)
    return W, np.full(n_win, 1.0 / n_win)


def build_problem(today, book, market, cfg, z_cache, u_cache, p_override=None):
    """Build base, G, w, ub, A_ub, b_ub for the CVaR LP.

    Columns per bucket k: sf_k (sell forward), bf_k (buy back), bp_k (buy
    put), sp_j (sell back each held put j in k). G payoffs follow plan
    Stage C; 1e-7 is subtracted from every entry so the solver never buys
    and sells the same thing. p_override, if given, replaces each bid's
    p_base (used for the p_low / p_high stress recompute)."""
    buckets = bucket_dates(book)
    if not buckets:
        return None
    S, F, m_new = scenario_fx(today, market, buckets, cfg, z_cache)
    # Option prices: scenario mean payoff (realised-vol world) plus the
    # implied-vol add-on GK(sigma+premium) - GK(sigma). Zero when the market's
    # vol_premium is 0 (unit tests), so reference gates are unchanged.
    vp = getattr(market, "vol_premium", 0.0)

    def _vol_addon(d, K):
        if vp <= 0:
            return 0.0
        try:
            return max(0.0, market.put_formula_price(today, d, strike=K)
                       - market.put_formula_price(today, d, strike=K,
                                                  sigma=market.vol_ann(today)))
        except Exception:
            return 0.0
    m_new = [m_new[k] + _vol_addon(d, F[k]) for k, d in enumerate(buckets)]
    bids = book.bids
    W, w_out = bid_outcomes(bids, cfg, u_cache, p_override=p_override)
    n_out, n_fx = W.shape[0], cfg.n_fx
    w = np.tile(w_out[:, None] / n_fx, (1, n_fx)).ravel()
    if abs(w.sum() - 1.0) > 1e-9:
        raise AssertionError(f"scenario weights sum to {w.sum():.12f}, not 1")

    bid_bucket_idx = {b.bucket_date: i for i, b in enumerate(bids)}
    bucket_index = {d: k for k, d in enumerate(buckets)}

    # base: FX P&L of bids + existing hedges, tiled over FX rows.
    # Risk measure (2026-11-16): a won bid contributes amount * (S - S_ref),
    # its FX gain/loss against the bid-date rate S_ref; a lost bid contributes
    # 0. The deterministic contract margin is left out on purpose: with it,
    # 'bid lost, profit 0' was always the CVaR tail and no hedge could help.
    # Booked PnL (Book.resolve_bid) still uses cost_home, so the margin shows
    # up in the reported PnL. S_ref falls back to cost_home/amount (break-even
    # rate) when no bid-date spot is stored, which reproduces the old base.
    base = np.zeros(n_out * n_fx)
    s_ref = [b.spot_submit if b.spot_submit else b.cost_home / b.amount_fc
             for b in bids]
    for o in range(n_out):
        seg = base[o * n_fx:(o + 1) * n_fx]
        for i, b in enumerate(bids):
            if W[o, i]:
                seg += b.amount_fc * (S[:, bucket_index[b.bucket_date]] - s_ref[i])
        for f in book.forwards:
            seg += f.notional_fc * (f.rate - S[:, bucket_index[f.bucket_date]])
        for p in book.puts:
            if p.notional_fc > 0:
                seg += p.notional_fc * np.maximum(p.strike - S[:, bucket_index[p.bucket_date]], 0.0)

    # instrument columns
    cols = []          # list of dicts {kind, bucket, put_idx, payoff}
    for k, d in enumerate(buckets):
        Fk, Sk = F[k], S[:, k]
        E = sum(b.amount_fc for b in bids if b.bucket_date == d)
        cols.append({"kind": "sf", "bucket": d,
                     "payoff": Fk - Sk - cfg.c_f * Fk, "ub": E})
        cols.append({"kind": "bf", "bucket": d,
                     "payoff": Sk - Fk - cfg.c_f * Fk,
                     "ub": max(book.net_forward_fc(d), 0.0)})
        cols.append({"kind": "bp", "bucket": d,
                     "payoff": np.maximum(Fk - Sk, 0.0) - m_new[k] * (1 + cfg.kappa),
                     "ub": E})
        for j, p in book.held_puts():
            if p.bucket_date == d:
                mj = float(np.maximum(p.strike - Sk, 0.0).mean()) + _vol_addon(d, p.strike)
                cols.append({"kind": "sp", "bucket": d, "put": j,
                             "strike": p.strike,
                             "payoff": -np.maximum(p.strike - Sk, 0.0)
                                       + mj * (1 - cfg.kappa),
                             "ub": p.notional_fc})
    m = len(cols)
    G = np.zeros((n_out * n_fx, m))
    for j, c in enumerate(cols):
        pay = np.asarray(c["payoff"], float) - 1e-7
        for o in range(n_out):
            G[o * n_fx:(o + 1) * n_fx, j] = pay
    ub = np.array([c["ub"] for c in cols], float)

    # constraints: cap per bucket, premium budget
    A_ub, b_ub = [], []
    for k, d in enumerate(buckets):
        E = sum(b.amount_fc for b in bids if b.bucket_date == d)
        Q = book.net_forward_fc(d)
        H = book.puts_fc(d)
        row = np.zeros(m)
        for j, c in enumerate(cols):
            if c["bucket"] == d:
                if c["kind"] == "sf":
                    row[j] = 1.0
                elif c["kind"] == "bf":
                    row[j] = -1.0
                elif c["kind"] == "bp":
                    row[j] = 1.0
                elif c["kind"] == "sp":
                    row[j] = -1.0
        A_ub.append(row)
        b_ub.append(E - Q - H)
    prem = np.zeros(m)
    for j, c in enumerate(cols):
        if c["kind"] == "bp":
            k = bucket_index[c["bucket"]]
            prem[j] = m_new[k] * (1 + cfg.kappa)
    # Premium budget (2026-11-16): a real rolling budget. Allowed = pct x
    # open volume (p_base-weighted by default); used = net premium paid
    # (buys - sell-back proceeds) over the last budget_window_days, including
    # puts that already expired, so the budget no longer refills on expiry.
    wgt = (lambda b: b.p_base) if getattr(cfg, "budget_basis", "expected") == "expected" \
        else (lambda b: 1.0)
    open_home = sum(wgt(b) * b.amount_fc * market.forward(today, b.bucket_date)
                    for b in bids)
    since = today - timedelta(days=getattr(cfg, "budget_window_days", 365))
    spent = sum(-amt for (d, kind, amt, _) in book.ledger
                if kind == "put_buy" and d > since) \
        - sum(amt for (d, kind, amt, _) in book.ledger
              if kind == "put_sell" and d > since)
    budget_rem = max(0.0, cfg.premium_budget_pct * open_home - max(spent, 0.0))
    A_ub.append(prem)
    b_ub.append(budget_rem)

    return {"today": today, "buckets": buckets, "S": S, "F": F, "m_new": m_new,
            "W": W, "w": w, "base": base, "G": G, "ub": ub,
            "A_ub": np.array(A_ub), "b_ub": np.array(b_ub),
            "cols": cols, "budget_rem": budget_rem, "n_rows": n_out * n_fx}


# ---------------------------------------------------------------------------
# Solve + post-solve verification (plan Stage C-D)
# ---------------------------------------------------------------------------

def solve_problem(prob, cfg, solver="cuts"):
    """Maximize CVaR_alpha(base + G x). Returns (x, cvar_opt).

    solver='cuts' uses min_cvar_cuts_scaled below: same optimum as the
    reference kernel (reference_kernels.min_cvar_cuts) but with a scale-aware
    relative tolerance, because the reference's absolute tol=1e-9 is not
    reachable on large real problems (HiGHS plateaus at a ~1e-9-relative gap;
    observed RuntimeError 'cut loop did not converge' on 2025-05-26 for
    O. TREVINO CONSTRUCTION, LLC at n_fx=20/50). The returned x is identical
    and the CVaR error is ~1e-8 relative (verified vs weighted_cvar)."""
    if solver == "cuts":
        try:
            x, cvar, _it = min_cvar_cuts_scaled(prob["base"], prob["G"], prob["w"],
                                                prob["ub"], A_ub=prob["A_ub"],
                                                b_ub=prob["b_ub"], alpha=cfg.alpha)
            return x, cvar
        except (AssertionError, RuntimeError) as e:
            # Rare HiGHS failure in the cut master on badly scaled problems
            # (seen 2026-11-16 in Monte Carlo: 'HiGHS Status 15, model_status
            # Unknown'). Fall back to the full LP, same optimum by construction.
            print(f"WARN solve_problem: cut solver failed on {prob['today']} "
                  f"({e}); falling back to full LP")
            solver = "lp"
    if solver == "lp":
        x, cvar = rk.min_cvar_lp(prob["base"], prob["G"], prob["w"], prob["ub"],
                                 A_ub=prob["A_ub"], b_ub=prob["b_ub"], alpha=cfg.alpha)
        return x, cvar
    if solver == "cvxpy":
        return _solve_cvxpy(prob, cfg)
    raise ValueError(f"unknown solver {solver}")


def min_cvar_cuts_scaled(base, G, w, ub, A_ub=None, b_ub=None, alpha=0.95,
                         tol=1e-8, max_iter=2000):
    """Production cut solver: same LP optimum as min_cvar_cuts, but the
    convergence test is relative to the current scale (1 + |a| + excess)
    instead of the absolute 1e-9 the reference uses. On small problems the
    effective tolerance is ~tol, so the reference T1/T5 gates still pass;
    on large real problems it terminates at the HiGHS gap plateau instead of
    exhausting max_iter (bug found in the 2026-11-15 date audit).
    A repeated tail cut (same scenario set) terminates the loop: the
    supporting hyperplane of CVaR at x is already present in the master, so
    the returned x is optimal up to solver precision and its exact CVaR is
    recomputed with weighted_cvar (bug found on 2026-11-16 for
    DAN WILLIAMS COMPANY at n_fx=50, day 2025-06-11)."""
    base, w = np.asarray(base, float), np.asarray(w, float)
    m = G.shape[1]
    c = np.r_[np.zeros(m), 1.0, 1 / (1 - alpha)]
    big = np.abs(base).max() + np.abs(G).max() * float(np.sum(ub)) + 1.0
    bounds = [(0, u) for u in ub] + [(-big, big), (0, None)]
    rows = [] if A_ub is None else [np.r_[r, 0.0, 0.0] for r in np.atleast_2d(A_ub)]
    rhs = [] if b_ub is None else list(b_ub)
    cut_tails = set()
    for it in range(max_iter):
        r = linprog(c, A_ub=np.array(rows) if rows else None, b_ub=np.array(rhs) if rhs else None,
                    bounds=bounds, method="highs")
        assert r.status == 0, r.message
        x, a, theta = r.x[:m], r.x[m], r.x[m + 1]
        loss = -(base + G @ x)
        tail = loss > a
        excess = float((w[tail] * (loss[tail] - a)).sum())
        if excess - theta <= tol * (1.0 + abs(a) + excess):
            return x, -(a + excess / (1 - alpha)), it + 1
        key = tail.tobytes()
        if key in cut_tails:
            # Same scenario set cut again: the master already contains the
            # supporting hyperplane at x, so x is optimal up to solver
            # precision. Recompute CVaR exactly on the returned x.
            cvar = rk.weighted_cvar(base + G @ x, w, alpha=alpha)
            return x, cvar, it + 1
        cut_tails.add(key)
        rows.append(np.r_[-(w[tail, None] * G[tail]).sum(0), -w[tail].sum(), -1.0])
        rhs.append(float((w[tail] * base[tail]).sum()))
    raise RuntimeError(
        f"cut loop did not converge in {max_iter} iters "
        f"(scale-aware tol={tol:.0e}; last gap {excess - theta:.3e})")


def _solve_cvxpy(prob, cfg):
    """CVXPY formulation of the same CVaR LP (parity prototype).

    Rockafellar-Uryasev in 'profit' space with scenario weights w summing to
    1:  max eta - sum(w*u)/(1-alpha)  s.t.  u >= eta - r, u >= 0, where
    r = base + G x is the scenario profit and CVaR_alpha(r) = max_eta[
    eta - E[(eta - r)_+]/(1-alpha)].  Bug found on 2026-11-16: the earlier
    form used 'loss - eta <= u' (loss = -profit), which flips the sign of eta
    and makes the LP unbounded whenever the solver detects it (small m);
    CLARABEL then returns x.value=None and net_round_trades crashed with
    'index 1 is out of bounds for axis 0 with size 1'."""
    import cvxpy as cp
    n, m = prob["G"].shape
    base, G, w = prob["base"], prob["G"], prob["w"]
    x = cp.Variable(m)
    eta = cp.Variable()
    u = cp.Variable(n, nonneg=True)
    r = base + G @ x
    obj = cp.Maximize(eta - cp.sum(cp.multiply(w, u)) / (1 - cfg.alpha))
    cons = [u >= eta - r, x >= 0, x <= prob["ub"],
            prob["A_ub"] @ x <= prob["b_ub"]]
    pr = cp.Problem(obj, cons)
    ok_status = ("optimal", "optimal_inaccurate")
    try:
        pr.solve(solver=cp.CLARABEL)
        if pr.status not in ok_status:
            # CLARABEL hard-fails / returns user_limit on some large real
            # problems (found 2026-11-16: DAN WILLIAMS days 2025-06-04/12,
            # m~25-27, n_rows=5120). SCS solves the same instances to ~1e-8
            # relative of the cut solver with zero constraint violation.
            pr.solve(solver=cp.SCS, max_iters=200000, eps=1e-5, verbose=False)
    except cp.error.SolverError:
        pr.solve(solver=cp.SCS, max_iters=200000, eps=1e-5, verbose=False)
    # CLARABEL uses optimal_inaccurate on large real problems; the returned x
    # is still feasible and near-optimal (verified on the 2026-11-16 audit:
    # constraint violation ~0, objective within ~6e-4 relative). Report the
    # *exact* CVaR of the returned x (same semantics as the cut solver).
    if x.value is None:
        raise RuntimeError(f"cvxpy solve failed: status={pr.status}")
    xv = np.asarray(x.value).reshape(-1)
    return xv, float(rk.weighted_cvar(base + G @ xv, w, alpha=cfg.alpha))


def net_round_trades(prob, x, cfg):
    """Net sf vs bf per bucket, round to lot_size, drop below min_trade.
    Returns (trades, xr) where xr is the rounded trade vector in the same
    column layout (for CVaR recompute)."""
    trades = []
    m = len(prob["cols"])
    if len(x) != m:
        raise ValueError(
            f"solver returned x of length {len(x)} but problem has {m} columns; "
            f"refusing to round trades (prevents the 'index out of bounds' type "
            f"crash seen in the GUI on 2026-11-16)")
    xr = np.zeros_like(x)
    by_bucket = {}
    for j, c in enumerate(prob["cols"]):
        by_bucket.setdefault(c["bucket"], []).append((j, c))
    for d, items in by_bucket.items():
        sf = bf = 0.0
        j_sf = j_bf = None
        for j, c in items:
            if c["kind"] == "sf":
                sf, j_sf = x[j], j
            elif c["kind"] == "bf":
                bf, j_bf = x[j], j
        net = sf - bf
        if abs(net) >= cfg.min_trade:
            lot = round(abs(net) / cfg.lot_size) * cfg.lot_size
            if lot > 0:
                trades.append({"instrument": "forward", "bucket_date": d,
                               "strike_or_rate": None,
                               "side": "sell" if net > 0 else "buy",
                               "notional_fc": lot})
                xr[j_sf] = lot if net > 0 else 0.0
                xr[j_bf] = lot if net < 0 else 0.0
        for j, c in items:
            if c["kind"] == "bp" and x[j] >= cfg.min_trade:
                lot = round(x[j] / cfg.lot_size) * cfg.lot_size
                if lot > 0:
                    trades.append({"instrument": "put", "bucket_date": d,
                                   "strike_or_rate": prob["F"][prob["buckets"].index(d)],
                                   "side": "buy", "notional_fc": lot})
                    xr[j] = lot
            elif c["kind"] == "sp" and x[j] >= cfg.min_trade:
                lot = round(x[j] / cfg.lot_size) * cfg.lot_size
                if lot > 0:
                    trades.append({"instrument": "put", "bucket_date": d,
                                   "strike_or_rate": c["strike"],
                                   "side": "sell", "notional_fc": lot})
                    xr[j] = lot
    return trades, xr


def cvar_of(prob, x, cfg, weights=None):
    """CVaR of base + G x with given scenario weights (default prob['w'])."""
    wgt = prob["w"] if weights is None else weights
    return rk.weighted_cvar(prob["base"] + prob["G"] @ x, wgt, alpha=cfg.alpha)


def optimise(today, book, market, cfg, z_cache, u_cache, solver="cuts"):
    """Full Stage B-D: scenarios, LP, verification. Returns
    (trades, diag) where diag holds cvar_hold, cvar_opt, cvar_rounded,
    cvar_p_low, cvar_p_high, price_diff, n_rows, premium_used."""
    prob = build_problem(today, book, market, cfg, z_cache, u_cache)
    if prob is None:
        return [], None
    x, cvar_opt = solve_problem(prob, cfg, solver=solver)
    trades, xr = net_round_trades(prob, x, cfg)
    cvar_hold = cvar_of(prob, np.zeros_like(x), cfg)
    cvar_rounded = cvar_of(prob, xr, cfg)
    # price consistency: in-solve scenario mid vs formula mid per bucket
    price_diff = {}
    for k, d in enumerate(prob["buckets"]):
        try:
            fmid = market.put_formula_price(today, d, strike=prob["F"][k])
        except Exception:
            fmid = None
        if fmid and fmid > 0:
            price_diff[str(d)] = (prob["m_new"][k] - fmid) / fmid
    # p_low/p_high stress recompute (same scenarios/uniforms, new weights or
    # re-thresholded win vectors; only for enumerated books)
    cvar_pl = cvar_ph = None
    if cfg.stress_recompute and 1 < prob["W"].shape[0] <= 2 ** cfg.n_enum:
        for tag, which in (("low", 0), ("high", 2)):
            po = [b.p_low if which == 0 else b.p_high for b in book.bids]
            prob2 = build_problem(today, book, market, cfg, z_cache, u_cache,
                                  p_override=po)
            if prob2 is None:
                continue
            v = cvar_of(prob2, xr, cfg)
            if tag == "low":
                cvar_pl = v
            else:
                cvar_ph = v
    # premium actually committed by the rounded bp columns
    premium_used = 0.0
    for j, c in enumerate(prob["cols"]):
        if c["kind"] == "bp" and xr[j] > 0:
            k = prob["buckets"].index(c["bucket"])
            premium_used += xr[j] * prob["m_new"][k] * (1 + cfg.kappa)
    return trades, {"cvar_hold": cvar_hold, "cvar_opt": cvar_opt,
                    "cvar_rounded": cvar_rounded, "cvar_p_low": cvar_pl,
                    "cvar_p_high": cvar_ph, "price_diff": price_diff,
                    "n_rows": prob["n_rows"], "premium_used": premium_used,
                    "budget_rem": prob["budget_rem"]}


# ---------------------------------------------------------------------------
# Trade rule (plan Stage E)
# ---------------------------------------------------------------------------

def is_event_day(today, events):
    """True if an event that changes the book happened today (new bid,
    award, settled expiry, roll, revised probability)."""
    if events is None:
        return False
    kinds = {e.get("type") for e in events}
    return bool(kinds & {"bid_submitted", "award_announced", "bid_withdrawn",
                         "award_date_revised", "probability_revised", "roll"})


def big_move(today, book, market, cfg):
    """Nearest bucket with exposure moved >= k_sigma monthly sigmas since
    the last trade."""
    vol = market.vol_ann(today)
    thresh = cfg.k_sigma * vol * math.sqrt(21.0 / 252.0)
    for d in bucket_dates(book):
        F_now = market.forward(today, d)
        F_prev = book.last_trade_fwd.get(d)
        if F_prev is None:
            continue
        if abs(math.log(F_now / F_prev)) >= thresh:
            return True
    return False


def decide(today, book, market, events, cfg, z_cache, u_cache, solver="cuts"):
    """One decision per day. Returns (action, reason, trades, diag).

    Trade rule (bug fix 2026-12-14, CHANGES issue 2): event days still
    re-solve (solve_today is driven by events / big moves), but a trade is
    executed only if the CVaR gain beats the gain threshold. The old
    `if event_day or gain >= threshold` traded on every event day regardless
    of gain, which churned the book (MARTIN MARIETTA ~140 trade days vs ~86
    for the baselines) and never let the threshold apply when an event and a
    big move coincided."""
    if not book.bids and not book.forwards and not [p for p in book.puts if p.notional_fc > 0]:
        return "hold", "empty book", [], None
    event_day = is_event_day(today, events)
    if cfg.trade_mode == "event_only":
        solve_today = event_day
    elif cfg.trade_mode == "event_trigger":
        solve_today = event_day or big_move(today, book, market, cfg)
    elif cfg.trade_mode == "daily":
        solve_today = True
    else:
        raise ValueError(f"unknown trade_mode {cfg.trade_mode}")
    if not solve_today:
        return "hold", "no event, move below trigger", [], None
    trades, diag = optimise(today, book, market, cfg, z_cache, u_cache, solver=solver)
    if diag is None:
        return "hold", "nothing to optimise", [], None
    gain = diag["cvar_opt"] - diag["cvar_hold"]
    open_home = book.open_volume_home(market, today)
    if gain >= cfg.gain_min_pct * open_home:
        return "trade", "gain threshold", trades, diag
    return "hold", "gain below threshold", [], diag
