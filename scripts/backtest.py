"""backtest.py - walk-forward backtest loop for the tender FX hedge optimizer.

Drives a Book through a daily loop over the locked window
(2024-09-06 -> 2026-09-30, see docs/decisions.md), applying one policy per
run: the CVaR optimizer (scripts/optimizer.py) or the baseline policies
(no_hedge, forward_full, forward_expected, option_full, rule_50) or the
parametric hedge rules param_a{a}_b{b} (policy search, G1; see
scripts/policy_search.py). Records
daily states and decision records, then cuts the run into calendar quarters
and reports per-policy mean PnL, 95% CVaR, total cost and trade days.

Daily loop order (spec sec.11, plan Stage F):
    settle expiries -> resolve awards -> add new bids -> roll overdue ->
    decide -> execute -> record.
"""

import csv
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import market_calendar as mc          # noqa: E402
import optimizer as o                 # noqa: E402

POLICIES = ("no_hedge", "forward_full", "forward_expected",
            "option_full", "rule_50", "optimiser")

# Parametric hedge rule (policy search, G1): for each new open bid sell a
# forward on a * p_base * amount_fc and buy a put struck at the forward on
# b * p_base * amount_fc. Names are canonical strings param_a{a}_b{b} with
# a in {0, 0.25, 0.5, 0.75, 1.0, 1.25} and b in {0, 0.25, 0.5, 0.75, 1.0}
# (see scripts/policy_search.py). str(float) is the canonical spelling:
# a=0 -> "0", a=1.0 -> "1.0".
_PARAM_RE = re.compile(r"^param_a([0-9]+(?:\.[0-9]+)?)_b([0-9]+(?:\.[0-9]+)?)$")


def parse_param_policy(policy):
    """Return (a, b) floats if policy is a param_a{a}_b{b} name, else None."""
    m = _PARAM_RE.match(policy)
    if m is None:
        return None
    return float(m.group(1)), float(m.group(2))


def baseline_trades(policy, book, market, today, cfg, hedged):
    """Trade list for the non-optimiser baselines (spec sec.13).

    Each open bid is hedged once (at submission / first sight); already-hedged
    bids are skipped. hedged is a dict bid_id -> list of hedge trade dicts.
    Parametric rules param_a{a}_b{b} (G1): forward on a*p_base*amount_fc and
    a put struck at the forward on b*p_base*amount_fc per new open bid;
    zero quantities are skipped and such bids stay unhedged (reconsidered
    daily, same as forward_expected with p_base = 0)."""
    out = []
    for b in book.bids:
        if b.bid_id in hedged:
            continue
        d = b.bucket_date
        if d is None or d <= today:
            continue
        if policy == "no_hedge":
            continue
        if policy in ("forward_full", "forward_expected"):
            qty = b.amount_fc if policy == "forward_full" else b.p_base * b.amount_fc
            if qty > 0:
                hedges = [{"instrument": "forward", "bucket_date": d,
                           "strike_or_rate": None, "side": "sell",
                           "notional_fc": qty}]
                out.extend(hedges)
                hedged[b.bid_id] = hedges
        elif policy in ("option_full", "rule_50"):
            # rule_50 (redefined 2026-12-14, decisions.md section 10): hedge
            # 50% of each open bid's exposure regardless of win probability.
            # The old gate `p_base <= 0.5 -> skip` never traded because the
            # walk-forward calibrated p is ~0.15-0.3, so rule_50 was identical
            # to no_hedge. option_full keeps the full notional.
            qty = b.amount_fc * (0.5 if policy == "rule_50" else 1.0)
            hedges = [{"instrument": "put", "bucket_date": d,
                       "strike_or_rate": market.forward(today, d),
                       "side": "buy", "notional_fc": qty}]
            out.extend(hedges)
            hedged[b.bid_id] = hedges
        else:
            fwd_frac, put_frac = parse_param_policy(policy) or (None, None)
            if fwd_frac is None:
                raise ValueError(f"unknown baseline {policy}")
            # G1 parametric rule: sell a forward on a * p_base * amount_fc and
            # buy a put struck at the forward on b * p_base * amount_fc. Zero
            # quantities are skipped; a bid is marked hedged only if at least
            # one hedge was placed (same hedge-once semantics as the other
            # baselines: unhedged bids are reconsidered each day).
            hedges = []
            fwd_qty = fwd_frac * b.p_base * b.amount_fc
            if fwd_qty > 0:
                hedges.append({"instrument": "forward", "bucket_date": d,
                               "strike_or_rate": None, "side": "sell",
                               "notional_fc": fwd_qty})
            put_qty = put_frac * b.p_base * b.amount_fc
            if put_qty > 0:
                hedges.append({"instrument": "put", "bucket_date": d,
                               "strike_or_rate": market.forward(today, d),
                               "side": "buy", "notional_fc": put_qty})
            if hedges:
                out.extend(hedges)
                hedged[b.bid_id] = hedges
    return out


def baseline_unwinds(policy, book, market, today, cfg, hedged, bid_id):
    """Reverse the hedge placed for a resolved bid (spec: unwind on award).

    Hedges whose bucket_date <= today were already cash-settled in
    settle_expiries (step 1 of the loop), so they are skipped here to avoid
    double counting. Only still-held hedges (award before the bucket) unwind.
    The reversal is driven by the stored hedge trade dicts (instrument type),
    not by the policy name, so it handles the parametric names
    param_a{a}_b{b} (forward + put legs) exactly like the other baselines."""
    out = []
    for t in hedged.pop(bid_id, []):
        if t["bucket_date"] <= today:
            continue   # already settled in cash
        if t["instrument"] == "forward":
            out.append({"instrument": "forward", "bucket_date": t["bucket_date"],
                         "strike_or_rate": None, "side": "buy",
                         "notional_fc": t["notional_fc"]})
        elif t["instrument"] == "put":
            out.append({"instrument": "put", "bucket_date": t["bucket_date"],
                         "strike_or_rate": t["strike_or_rate"], "side": "sell",
                         "notional_fc": t["notional_fc"]})
    return out


def apply_trade(book, market, today, cfg, t):
    """Route one trade dict through Book.execute with a total-cost guard."""
    book.execute([t], market, today, cfg)


def _quarter(d):
    return (d.year, (d.month - 1) // 3 + 1)


def _copy_bid(b):
    return o.Bid(bid_id=b.bid_id, amount_fc=b.amount_fc, cost_home=b.cost_home,
                  submit_date=b.submit_date, expected_award_date=b.expected_award_date,
                  bucket_date=b.bucket_date, spot_submit=b.spot_submit,
                  p_low=b.p_low, p_base=b.p_base, p_high=b.p_high)


def run_simulation(policy, book0, market, cfg, events, start, end, solver="cuts",
                   z_cache=None, u_cache=None, verbose=False, progress_cb=None):
    """Daily loop from start to end (inclusive, TARGET business days).

    events: dict {date: [event, ...]}, event dict types:
        {"type": "bid_submitted", "bid": Bid}
        {"type": "award_announced", "bid_id": str, "won": bool}
        {"type": "bid_withdrawn", "bid_id": str}
        {"type": "probability_revised", "bid_id": str, "p_base": float}
        {"type": "award_date_revised", "bid_id": str, "expected_award_date": date}
    progress_cb: optional callable(done_days, total_days, today) called after
        every day, used by the GUI progress bar (a crash freezes the bar).
    Returns (records, states, summary)."""
    z_cache = {} if z_cache is None else z_cache
    u_cache = {} if u_cache is None else u_cache
    # Guard against windows that reach past the FX data end (date audit
    # 2026-11-15: TARGET rule calendar runs to 2027-01-08 but FX data stops
    # at 2026-11-09; snapshot() would crash deep inside the loop), and snap
    # window edges to TARGET business days so a bid submitted on the previous
    # business day of a holiday edge is not silently dropped.
    start, end = o.normalize_window(start, end, market)
    # option pricing vol = realised + cfg.vol_premium (implied-vol proxy)
    market.vol_premium = getattr(cfg, "vol_premium", 0.0)
    # pricing-vol seam (Config.iv_source, off by default; with "none" the run
    # is byte-identical to the prior proxy behaviour - G6 golden unchanged)
    market.iv_source = getattr(cfg, "iv_source", "none")
    market.pricing_vol_src = "proxy"
    market.pricing_vol_tally = {}
    market._sigma_log = []
    # Deep-copy the initial book so each policy run is independent.
    book = o.Book(bids=[_copy_bid(b) for b in book0.bids],
                  forwards=list(book0.forwards), puts=list(book0.puts),
                  cash_home=book0.cash_home, ledger=list(book0.ledger),
                  last_trade_fwd=dict(book0.last_trade_fwd))
    records, states = [], []
    hedged = {}   # baseline only: bid_id -> hedge trades placed for it
    won_margins = []   # simplified margin analytics on won contracts

    total_days = sum(1 for d in mc.TARGET.dates if start <= d <= end)
    done_days = 0
    for today in mc.TARGET.dates:
        if today < start or today > end:
            continue
        done_days += 1
        todays_events = events.get(today, [])
        # 1. settle expiring hedges
        book.settle_expiries(market, today)
        # 2. awards / withdrawals
        margin_fields = {}
        for ev in todays_events:
            t = ev["type"]
            if t == "award_announced":
                b = next((x for x in book.bids if x.bid_id == ev["bid_id"]), None)
                if b is not None and ev["won"]:
                    s_sub = b.spot_submit
                    if (s_sub is None and b.cost_home and b.amount_fc
                            and (1.0 - cfg.default_margin) > 0):
                        s_sub = b.cost_home / (b.amount_fc * (1.0 - cfg.default_margin))
                    if s_sub:
                        s_award = market.spot(today)
                        contract_eur = b.amount_fc * s_sub
                        assumed_margin = contract_eur * cfg.default_margin
                        realized_margin = b.amount_fc * s_award - b.cost_home
                        margin_pct = realized_margin / contract_eur * 100.0
                        fx_move = s_award / s_sub - 1.0
                        won_margins.append({
                            "bid_id": b.bid_id, "contract_eur": contract_eur,
                            "assumed_margin": assumed_margin,
                            "realized_margin": realized_margin,
                            "margin_pct": margin_pct, "fx_move": fx_move,
                            "award_date": today.isoformat()})
                        margin_fields = {"margin_assumed_eur": assumed_margin,
                                         "margin_realized_eur": realized_margin,
                                         "margin_pct": margin_pct,
                                         "fx_move": fx_move}
                book.resolve_bid(ev["bid_id"], won=ev["won"], market=market, today=today)
            elif t == "bid_withdrawn":
                book.resolve_bid(ev["bid_id"], won=False, market=market, today=today)
            elif t == "probability_revised":
                for b in book.bids:
                    if b.bid_id == ev["bid_id"]:
                        b.p_base = ev["p_base"]
            elif t == "award_date_revised":
                for b in book.bids:
                    if b.bid_id == ev["bid_id"]:
                        b.expected_award_date = ev["expected_award_date"]
                        b.bucket_date = b.expected_award_date
            elif t == "bid_submitted":
                book.add_bid(_copy_bid(ev["bid"]))
        # 3. roll overdue bids (only their hedges already settled in step 1)
        rolled = book.roll_overdue(market, today, cfg)
        for bid_id in rolled:
            hedged.pop(bid_id, None)   # baseline: re-hedge at the new bucket
        # 4. decide + execute
        trades = []
        reason = ""
        diag = None
        if policy == "optimiser":
            action, reason, trades, diag = o.decide(today, book, market,
                                                    todays_events + [{"type": "roll"}] * bool(rolled),
                                                    cfg, z_cache, u_cache, solver=solver)
            if action != "trade":
                trades = []
        else:
            trades = baseline_trades(policy, book, market, today, cfg, hedged)
            reason = "baseline"
            # unwind hedges for bids resolved earlier today (spec sec.13)
            for ev in todays_events:
                if ev["type"] in ("award_announced", "bid_withdrawn"):
                    trades.extend(baseline_unwinds(policy, book, market, today,
                                                   cfg, hedged, ev["bid_id"]))
        for t in trades:
            apply_trade(book, market, today, cfg, t)
        book.record_last_fwd(market, today)
        # 5. record
        mtm = book.mark_to_market(market, today)
        rec_diag = diag or {}
        ev_desc = "; ".join(_event_desc(ev) for ev in todays_events)
        records.append({"date": today.isoformat(), "events": len(todays_events),
                        "events_desc": ev_desc,
                        "open_bids": len(book.bids),
                        "open_volume_fc": book.open_volume_fc(),
                        "action": "trade" if trades else "hold", "reason": reason,
                        "trades": trades, "pnl_total": book.cash_home + mtm,
                        "cvar_hold": rec_diag.get("cvar_hold"),
                        "cvar_opt": rec_diag.get("cvar_opt"),
                        "cvar_rounded": rec_diag.get("cvar_rounded"),
                        "premium_used": rec_diag.get("premium_used"),
                        "margin_assumed_eur": margin_fields.get("margin_assumed_eur"),
                        "margin_realized_eur": margin_fields.get("margin_realized_eur"),
                        "margin_pct": margin_fields.get("margin_pct"),
                        "fx_move": margin_fields.get("fx_move")})
        states.append({"date": today.isoformat(), "cash_home": book.cash_home,
                       "mtm_hedges": mtm, "pnl_total": book.cash_home + mtm,
                       "open_bids": len(book.bids),
                       "open_volume_fc": book.open_volume_fc(),
                       "forwards_net_fc": sum(f.notional_fc for f in book.forwards),
                       "puts_fc": sum(p.notional_fc for p in book.puts),
                       "cost_cumulative": -sum(x[2] for x in book.ledger
                                               if x[1] in ("forward_buy", "forward_unwind",
                                                           "put_buy")),
                       "premium_cumulative": -sum(x[2] for x in book.ledger
                                                  if x[1] == "put_buy")})
        if verbose and (len(states) % 60 == 0):
            print(f"  {policy}: {today} bids={len(book.bids)} pnl={book.cash_home + mtm:.2f}")
        if progress_cb is not None:
            progress_cb(done_days, total_days, today)

    pnl_final = book.cash_home + book.mark_to_market(market, end)
    tally = dict(getattr(market, "pricing_vol_tally", {}))
    sig_log = getattr(market, "_sigma_log", [])
    mean_sig = sum(sig_log) / len(sig_log) if sig_log else None
    # PnL decomposition (2026-11-16): planned = margin booked at bid-date FX
    # rates on the won contracts; fx_effect = everything else (spot move
    # between bid and award + hedge P&L + trading costs). The optimiser
    # minimises the tail of exactly this FX part.
    planned = sum(m["assumed_margin"] for m in won_margins)
    summary = {"policy": policy, "pnl_total": pnl_final,
               "trading_cost": -sum(x[2] for x in book.ledger
                                    if x[1] in ("forward_buy", "forward_unwind", "put_buy")),
               "premium_paid": -sum(x[2] for x in book.ledger if x[1] == "put_buy"),
               "trade_days": sum(1 for r in records if r["action"] == "trade"),
               "n_bids": sum(1 for x in book.ledger if x[1] in ("award_win", "award_lost")),
               "bids_won": sum(1 for x in book.ledger if x[1] == "award_win"),
               "pnl_planned": planned,
               "pnl_fx_effect": pnl_final - planned,
               "won_margins": won_margins,
               "margin_assumed_pct": cfg.default_margin * 100.0,
               "margin_realized_pct": (sum(m["realized_margin"] for m in won_margins)
                                       / sum(m["contract_eur"] for m in won_margins) * 100.0
                                       if won_margins else None),
               "pricing_vol_tally": tally,
               "mean_sigma": mean_sig}
    print(f"{policy}: pricing_vol_src {tally}"
          + (f" mean_sigma {mean_sig:.6f}" if mean_sig is not None else ""))
    return records, states, summary


def _event_desc(ev):
    """Human-readable one-liner for an event dict."""
    t = ev["type"]
    if t == "bid_submitted":
        b = ev["bid"]
        return (f"bid_submitted {b.bid_id} USD {b.amount_fc:,.0f} "
                f"p={b.p_base:.2f} award {b.expected_award_date}")
    if t == "award_announced":
        return f"award_announced {ev['bid_id']} {'WON' if ev['won'] else 'LOST'}"
    if t == "bid_withdrawn":
        return f"bid_withdrawn {ev['bid_id']}"
    if t == "probability_revised":
        return f"probability_revised {ev['bid_id']} p={ev['p_base']:.2f}"
    if t == "award_date_revised":
        return f"award_date_revised {ev['bid_id']} -> {ev['expected_award_date']}"
    if t == "roll":
        return "roll"
    return str(ev)


def quarter_metrics(states):
    """Per-calendar-quarter PnL change and resolved volume (plan Stage G)."""
    qpnl = {}
    qvol = {}
    for s in states:
        q = _quarter(date.fromisoformat(s["date"]))
        qpnl[q] = s["pnl_total"]
    prev = None
    rows = []
    for q in sorted(qpnl):
        cur = qpnl[q]
        if prev is not None:
            rows.append({"quarter": f"{q[0]}-Q{q[1]}", "pnl_change": cur - prev})
        prev = cur
    return rows


def evaluate(all_summaries):
    """Report per-policy summary table (plan Stage G, spec sec.15)."""
    out = []
    for s in all_summaries:
        out.append({"policy": s["policy"], "pnl_total": s["pnl_total"],
                    "trading_cost": s["trading_cost"], "premium_paid": s["premium_paid"],
                    "trade_days": s["trade_days"], "n_bids": s["n_bids"],
                    "bids_won": s["bids_won"]})
    return out


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow(r)


def demo_setup(cfg=None, market=None):
    """Synthetic demo dataset used by main() and by the GUI app.

    Returns (cfg, mkt, events, book0, start, end). Award dates are TARGET
    business days (2026-04-06 was Easter Monday, a TARGET holiday).
    If cfg is passed (GUI), the bid cost basis uses that cfg's margin
    assumption so the 'contract margin' parameter is honoured in demo mode."""
    cfg = cfg if cfg is not None else o.Config(trade_mode="event_trigger")
    mkt = market if market is not None else o.Market()   # Monte Carlo passes a path market
    start, end = date(2026, 1, 5), date(2026, 7, 3)
    events = {}
    # three synthetic bids on different days (USD amounts ~ $5-8m). Cost basis
    # follows the simplified margin assumption (7% profit if awarded at the
    # bid-date FX rate): cost_home = amount_fc * S(submit) * (1 - margin).
    raw = [
        ("demo-1", 5_000_000.0, date(2026, 1, 5), date(2026, 4, 7),
         0.28, 0.4, 0.52),
        ("demo-2", 8_000_000.0, date(2026, 1, 20), date(2026, 4, 21),
         0.21, 0.3, 0.39),
        ("demo-3", 6_000_000.0, date(2026, 2, 2), date(2026, 5, 4),
         0.49, 0.7, 0.91),
    ]
    bids = []
    for bid_id, amount, submit, award, plo, pbase, phi in raw:
        s_submit = mkt.spot(submit)
        bids.append(o.Bid(bid_id=bid_id, amount_fc=amount,
                          cost_home=amount * s_submit * (1.0 - cfg.default_margin),
                          submit_date=submit, expected_award_date=award,
                          bucket_date=award, spot_submit=s_submit,
                          p_low=plo, p_base=pbase, p_high=phi))
    for b in bids:
        events.setdefault(b.submit_date, []).append(
            {"type": "bid_submitted", "bid": b, "date": b.submit_date})
    # awards: demo-1 won, demo-2 lost, demo-3 won (at expected award dates;
    # 2026-04-06 was Easter Monday, a TARGET holiday - use 2026-04-07)
    events.setdefault(date(2026, 4, 7), []).append(
        {"type": "award_announced", "bid_id": "demo-1", "won": True})
    events.setdefault(date(2026, 4, 21), []).append(
        {"type": "award_announced", "bid_id": "demo-2", "won": False})
    events.setdefault(date(2026, 5, 4), []).append(
        {"type": "award_announced", "bid_id": "demo-3", "won": True})
    return cfg, mkt, events, o.Book(), start, end


def main():
    """Self-contained demo: a few synthetic bids (realistic USD scale), all
    policies, tiny window. Awards resolve some bids so the loop is exercised."""
    cfg, mkt, events, book0, start, end = demo_setup()
    summaries = []
    for policy in POLICIES:
        rec, st, summ = run_simulation(policy, book0, mkt, cfg, events, start, end,
                                       verbose=True)
        summaries.append(summ)
        print(f"{policy}: pnl {summ['pnl_total']:.2f} cost {summ['trading_cost']:.3f} "
              f"premium {summ['premium_paid']:.3f} trade_days {summ['trade_days']} "
              f"bids {summ['n_bids']} won {summ['bids_won']}")
    table = evaluate(summaries)
    outdir = ROOT / "output" / "backtest_demo"
    outdir.mkdir(parents=True, exist_ok=True)
    write_csv(outdir / "summary.csv", table)
    print(f"\nDemo summary written to {outdir / 'summary.csv'}")


if __name__ == "__main__":
    main()
