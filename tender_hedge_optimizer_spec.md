# Tender FX Hedge Optimiser: Build Specification

Version 0.1, 11 November 2026. Written for a coding agent.
Target: Python 3.10+, numpy, scipy (HiGHS through `scipy.optimize.linprog`). No other solver, no GPU, no paid data.

Companion file: `reference_kernels.py` (the three numerical functions in Appendix A, with passing tests). Start from it.

> **Drift note (2026-12-14).** This spec is the original v0.1 build brief and is kept
> as uploaded, except for the kappa value in section 8. The governing design is
> `docs/optimizer_plan.md`; section 10 there describes what the code actually does.
> Where the code differs from this spec: kappa 0.05 (not 0.10); the CVaR is taken on
> the FX P&L of won bids against the bid-date rate, not on total home-currency cash
> flow (sections 10.2 and 10.5 here); the premium budget is a rolling 365-day budget of net
> premium paid, 1% of p-weighted open volume (not "minus held puts", section 10.4);
> option prices use realised vol + 1 vol point; `default_margin` is 0.07 and is used
> for reporting only (not 0.04, section 17); a Monte Carlo engine and a
> train/tune/test win-probability model ("the thirds") were added.

---

## 1. What to build

A company with costs in a home currency (EUR) submits bids priced in a foreign currency (USD). It learns weeks or months later whether each bid is won. Until then the foreign-currency inflow is uncertain in two ways: the exchange rate, and whether the inflow exists at all.

Build an event-driven optimiser that keeps a hedge book of forwards and options for all open bids, and a simulator that replays one company's bid history day by day.

The core is one function:

```
decide(book, market_snapshot, today, todays_events) -> Decision(trades, diagnostics)
```

It is called once per trading day inside the loop in section 7. It must return immediately usable trades. It must only use information available on `today`.

### In scope

- Book state and accounting (section 6)
- Daily loop with events (section 7)
- Pricing of forwards and options with trading costs (section 8)
- Scenario set for exchange rates and bid outcomes (section 9)
- Optimisation of trades (section 10)
- Rule for when to trade (section 11)
- Award, expiry and roll handling (section 12)
- Baseline policies with the same interface (section 13)
- Logs, evaluation and tests (sections 14 to 16)

### Out of scope (other modules supply these)

- Market data download and cleaning
- Volatility estimates
- Win-probability and award-delay statistics from the large data set
- Selection of the company and construction of its event stream
- Bid pricing, hedging after award, counterparty risk, payment schedules

---

## 2. Decisions already made

Do not redesign these. Each has a reason or a prototype result (Appendix B).

| Decision | Choice | Reason |
|---|---|---|
| Objective | Minimise the 95% CVaR of the book's future home-currency cash flows | Expected value cannot recommend a hedge; variance punishes upside; CVaR is a linear programme |
| Pooling | One optimisation over all open bids of a currency | Optimising bids one by one buys 56% more options for a worse result (B1) |
| Same-day events | Apply all awards, then all new bids, then solve once | One consistent book per day |
| Quiet days | Value and check every day, trade only on event days or after a large move | Daily trading costs a quarter of expected margin with no reliable tail benefit (B2) |
| History | The decision depends only on the current book and market, not on past profit or sunk premiums | CVaR shifts one-for-one with a constant, so constants cannot change the optimum (test T6) |
| Bid outcomes | Enumerate win/lose combinations exactly for small books | Sampling them adds noise where the distribution is lumpiest |
| Option prices in the solve | Mean payoff on the scenario set, not the closed formula | A mismatch between price and scenarios looks like free money to the solver |
| Random numbers | Fixed per bucket date for the whole run | Day-to-day changes must come from the market, not from resampling |
| Solver | Aggregated cuts (Appendix A); plain LP only as a reference | 128,000 scenarios solve in 0.1 s against more than a minute |

---

## 3. Assumptions to confirm with the project owner

Mark each as an assumption in the README. Make every one a config value.

1. One foreign currency per run (USD), home currency EUR.
2. A won bid is converted at the spot rate on the award day. Hedging between award and payment is out of scope.
3. If the data has no cost figure, cost is derived from a margin assumption: `cost_home = amount_fc * forward_at_submission * (1 - margin)`.
4. Win probability comes from general averages, not from the company itself. The tool reports results under low, base and high probability.
5. The expected award date is deterministic. If the award is late, the bid rolls forward (section 12).
6. Trading costs are placeholders: forwards 5 basis points of notional, options 10% above mid to buy and 10% below mid to sell.
7. Exchange-rate scenarios are centred on the forward rate. The tool has no view on direction.
8. The statistics were computed without the simulated company's future outcomes.
9. Cash flows at different dates within the horizon are added without discounting. Forward rates still use both interest rates.

---

## 4. Conventions

- **Quote.** `S` is home currency per one unit of foreign currency (EUR per USD). If the source quotes USD per EUR, invert it on load.
- **Sign.** Profit is positive, loss negative. All results are in home currency.
- **CVaR.** `CVaR_alpha(X)` of profit `X` is the probability-weighted average of the worst `1 - alpha` share of outcomes. It is negative when the tail is a loss. Higher is better.
- **Days.** Trading days are the dates present in the market data. Year fraction `tau = calendar_days / 365`.
- **Rates.** Simple annualised rates for the tenor: `r_home(tau)`, `r_fc(tau)`. Interpolate linearly between tenors, flat outside.
- **Forward.** `F(T) = S * (1 + r_home * tau) / (1 + r_fc * tau)`.
- **Amounts.** Bid amounts and hedge notionals are in foreign currency units.

---

## 5. Inputs (interfaces to implement against)

Use these as abstract classes. Provide a synthetic implementation of each for tests.

### 5.1 Market data

```
snapshot = market.as_of(date)
snapshot.spot                      # float, EUR per USD
snapshot.rate(ccy, tenor_days)     # simple annual rate, ccy in {"EUR", "USD"}
snapshot.vol(tenor_days)           # annualised volatility for that horizon, from the external module
snapshot.history()                 # daily spots up to and including date
```

`as_of(date)` must raise an error if anything after `date` is requested (test T10).

### 5.2 Statistics

```
stats.win_probability(features) -> (p_low, p_base, p_high)   # clip all to [0.02, 0.98]
stats.award_delay_days(features) -> int                       # median days from submission to award
stats.default_margin -> float
```

### 5.3 Event stream

One JSON object per line, sorted by date.

```
{"type": "bid_submitted", "date": "2024-03-04", "bid_id": "B17", "amount_fc": 4000000,
 "cost_home": null, "expected_award_date": null, "features": {"n_bidders": 4}}
{"type": "award_announced", "date": "2024-05-21", "bid_id": "B17", "won": false}
```

Optional types: `bid_withdrawn`, `award_date_revised`, `probability_revised`.

The loop reads only the events dated `today`. The policy never sees later events.

---

## 6. State

```
Bid:       bid_id, amount_fc, cost_home, submit_date, expected_award_date, bucket_date,
           p_low, p_base, p_high
Forward:   bucket_date, notional_fc (positive = sold foreign), rate, trade_date, tag
Put:       bucket_date, strike, notional_fc (>= 0), price_paid_per_unit, trade_date, tag
Book:      open_bids, forwards, puts, cash_home, ledger
```

- `bucket_date` is the hedge maturity for a bid: the last trading day of the month of its expected award date. It must be after today; otherwise use the next month end. Config `bucket: month_end | exact`.
- In the scenario set, a bid's exchange rate is taken at its bucket date.
- For the optimiser there is no link between a hedge and a single bid. Hedges belong to the bucket.
- `tag` is an optional `bid_id`. Only the baseline policies in section 13 use it.

---

## 7. Daily loop

```
for today in trading_days:
    mkt = market.as_of(today)
    ev  = events.on(today)

    book.settle_expiries(today, mkt)        # 1. hedges whose bucket_date <= today
    for e in ev.awards:                     # 2. awards first
        book.resolve(e, mkt)
    for e in ev.new_bids:                   # 3. then new bids
        book.add(e, stats, mkt)
    book.roll_overdue(today, stats)         # 4. open bids whose bucket date has been reached

    decision = policy.decide(book, mkt, today, ev)   # 5. one decision per day
    book.execute(decision.trades, mkt)               # 6. at today's prices, with costs
    recorder.log(today, book, mkt, decision)         # 7.
```

Step details:

1. **Settle.** Forward: `cash += notional * (rate - S)`. Put: `cash += notional * max(strike - S, 0)`. Remove the position.
2. **Resolve.** Won: `cash += amount_fc * S - cost_home`. Lost: nothing. Remove the bid in both cases. Do not touch hedges here.
3. **Add.** Fill missing fields from `stats` (assumptions 3 and 5). Assign the bucket.
4. **Roll.** See section 12.
5. **Decide.** The policy sees the book, the snapshot and today's events only.
6. **Execute.** Apply each trade at the execution prices in section 8. Record cash, cost and a ledger line.

Removing a bid lowers the bucket's cap, so the optimiser unwinds surplus hedges on the same day. This one mechanism covers both won and lost bids.

---

## 8. Pricing and costs

- **Forward.** New forward at `F(bucket_date)`. Cost `c_f * F` per unit traded (`c_f = 0.0005`), charged to cash on the trade day.
- **Unwinding a forward.** Book an opposite forward at today's forward rate (negative notional). Both settle at the bucket date.
- **Option.** European put on the foreign currency: the right to sell one unit for `K`. New options are struck at today's forward for the bucket (`K = F`).
- **Option mid price for execution.** Garman-Kohlhagen with `sigma = snapshot.vol(tenor)`:

```
r_d = ln(1 + r_home * tau) / tau,   r_f = ln(1 + r_fc * tau) / tau
d1  = (ln(S / K) + (r_d - r_f + sigma^2 / 2) * tau) / (sigma * sqrt(tau)),   d2 = d1 - sigma * sqrt(tau)
put = K * exp(-r_d * tau) * N(-d2) - S * exp(-r_f * tau) * N(-d1)
```

- **Option costs.** Buy at `mid * (1 + kappa)`, sell back at `mid * (1 - kappa)`, `kappa = 0.05` (production `Config.kappa`, lowered from 0.10 on 2026-11-16; the T1-T12 reference fixture in `scripts/_test_optimizer.py` keeps 0.10 on purpose so the gate values in this spec still hold).
- **Option mid price inside the solve.** `mid_lp = sum_s w_s * payoff_s` on the scenario set of section 9. Log the relative difference to the formula price and warn above 3%.
- **Mark to market.** Forward: `notional * (rate - F_today(bucket))`. Put: `notional * mid`.

---

## 9. Scenario set

Built fresh at every solve from today's snapshot.

### 9.1 Exchange rates

Let `d_1 < ... < d_K` be all bucket dates that hold an open bid or a hedge.

```
v_k = vol(tau_k)^2 * tau_k                      # total variance to d_k
v_k = max(v_k, v_{k-1} + 1e-10)                 # must not decrease; log a warning if corrected
ln S_k = ln F_k - v_k / 2 + sum_{j <= k} sqrt(v_j - v_{j-1}) * z_j
```

- `z_j` is a column of `n_fx` standard normals tied to bucket date `d_j`. Generate it once per run from `seed` and the date, in antithetic pairs, and reuse it every day.
- After simulating, rescale each column so its mean equals `F_k` exactly.
- If `K = 1`, use the deterministic grid `z = N^-1((i - 0.5) / n_fx)` instead of random numbers.

### 9.2 Bid outcomes

Let `n` be the number of open bids, each won independently with probability `p_base`.

- `n <= n_enum` (default 8): enumerate all `2^n` win/lose combinations with their exact probabilities.
- `n > n_enum`: draw `n_win` (default 256) win vectors. Use one fixed uniform number per `(bid_id, draw)` so vectors stay stable from day to day.

### 9.3 Combined

Cross every outcome combination with every exchange-rate row. Row weight = outcome probability / `n_fx`. Weights must sum to 1 (assert).

Instrument payoffs depend only on the exchange-rate row, so build that matrix once and tile it.

---

## 10. Optimisation problem

### 10.1 Inputs per bucket `k`

- `E_k`: sum of `amount_fc` of open bids in the bucket (the cap)
- `Q_k`: net forward notional sold in the bucket
- `H_k`: put notional held in the bucket
- `F_k`: today's forward; `S_{k,s}`: scenario rate; `m_k`: scenario mid price of a new put struck at `F_k`

### 10.2 Baseline cash flow of the current book

```
base_s = sum over open bids      W_{i,s} * (amount_i * S_{k(i),s} - cost_i)
       + sum over forwards       notional * (rate - S_{k,s})
       + sum over puts           notional * max(strike - S_{k,s}, 0)
```

`W_{i,s}` is 1 if bid `i` is won in row `s`, else 0. Sunk premiums and past cash are left out on purpose.

### 10.3 Trade variables (all >= 0)

| Variable | Meaning | Payoff per unit in row `s` | Upper bound |
|---|---|---|---|
| `sf_k` | sell forward | `F_k - S_{k,s} - c_f * F_k` | `E_k` |
| `bf_k` | buy forward back | `S_{k,s} - F_k - c_f * F_k` | `max(Q_k, 0)` |
| `bp_k` | buy put struck at `F_k` | `max(F_k - S_{k,s}, 0) - m_k * (1 + kappa)` | `E_k` |
| `sp_j` | sell back held put `j` | `-max(K_j - S_{k,s}, 0) + m_j * (1 - kappa)` | holding of `j` |

Stack the payoffs as matrix `G` (rows = scenarios, columns = variables). Subtract `1e-7` from every entry of `G` so the solver never buys and sells the same thing.

### 10.4 Constraints

```
cap, each bucket k:   sf_k - bf_k + bp_k - sum_{j in k} sp_j  <=  E_k - Q_k - H_k
premium budget:       sum_k bp_k * m_k * (1 + kappa)          <=  B_rem
```

- The cap's right-hand side can be negative after an award. The unwind variables keep the problem feasible.
- `B_rem = max(0, premium_budget_pct * sum_i amount_i * F_k(i) - sum over held puts notional * price_paid)`.

### 10.5 Objective

```
maximise CVaR_alpha(base + G x)     with alpha = 0.95
```

Solve with `min_cvar_cuts(base, G, w, ub, A_ub, b_ub, alpha)` from Appendix A. It returns the trades and the optimised CVaR.

### 10.6 After the solve

1. Net `sf_k` against `bf_k`.
2. Round each trade to `lot_size`. Drop trades below `min_trade`.
3. Recompute CVaR with the rounded trades. Report this value, not the solver's.
4. Recompute CVaR of the rounded book under `p_low` and `p_high`. With enumerated outcomes, change the row weights only. With sampled outcomes, re-threshold the same fixed uniform numbers. Report both.

### 10.7 Size and speed

Measured on a 2-core machine: plain LP 5,000 rows 0.5 s, 38,000 rows 3.9 s. Cuts: 128,000 rows 0.12 s, 640,000 rows 0.41 s. Defaults `n_fx = 500`, `n_enum = 8` give at most 128,000 rows.

---

## 11. When to trade

```
event_day = new bid, award, settled expiry, roll, or revised probability today
move      = abs(ln(F_today / F_at_last_trade))            # nearest bucket with exposure
big_move  = move >= k_sigma * vol * sqrt(21 / 252)        # a one-sigma monthly move

mode "event_only":     solve_today = event_day
mode "event_trigger":  solve_today = event_day or big_move        # default
mode "daily":          solve_today = True

if not solve_today:  return HOLD("no event, move below trigger")
trades, cvar_opt, cvar_hold = optimise(...)
gain = cvar_opt - cvar_hold
if event_day or gain >= gain_min_pct * open_volume_home:  return trades
return HOLD("gain below threshold")
```

- Every day, whether or not a trade happens, log mark-to-market value and `cvar_hold`.
- If the book has no open bids and no hedges, return HOLD without solving.
- All three modes must exist. Comparing them is part of the evaluation.

---

## 12. Awards, expiries, rolls

- **Award before the bucket date.** The bid is removed. The cap falls. The same day's solve sells back or unwinds the surplus at market prices.
- **Expected award date passes, bucket date not yet reached.** Nothing happens. The bid stays in its bucket.
- **Bucket date reached, bid still open.** The hedges settle in cash (step 1).
- **Roll.** For every open bid with `bucket_date <= today`: set `expected_award_date = today + roll_trading_days` (default 21) and reassign the bucket. This counts as an event, so the book is re-optimised. Rolling only at the bucket date avoids unwinding and rebuying hedges mid-month.
- **Withdrawn bid.** Treat as lost.
- **Revised probability.** Update the bid. Counts as an event.

---

## 13. Baseline policies

Same `decide` interface, same execution and costs, same award and roll handling. On an award, each baseline unwinds the hedge it placed for that bid.

| Name | Rule at bid submission |
|---|---|
| `no_hedge` | nothing |
| `forward_full` | sell `amount` forward to the bucket date |
| `forward_expected` | sell `p_base * amount` forward |
| `option_full` | buy a put on `amount`, struck at the forward |
| `rule_50` | `option_full` if `p_base > 0.5`, else nothing |
| `optimiser` | section 10, in the three modes of section 11 |

---

## 14. Outputs

### 14.1 Decision record (one JSON line per day)

```
date, events, open_bids, open_volume_fc, spot, forward_nearest,
action ("trade" | "hold"), reason, cvar_hold, cvar_opt, cvar_opt_p_low, cvar_opt_p_high,
expected_cash_flow, premium_budget_remaining, lp_vs_formula_price_diff,
trades: [{instrument, bucket_date, strike_or_rate, side, notional_fc, price, cost_home}]
```

### 14.2 Daily state (CSV)

`date, cash_home, mtm_hedges, pnl_total (= cash + mtm), open_bids, open_volume_fc, forwards_net_fc, puts_fc, cost_cumulative, premium_cumulative`

### 14.3 Run summary (JSON)

Per policy: final `pnl_total`, total trading cost, total premium paid, number of trade days, worst quarter, number of bids, bids won.

---

## 15. Evaluation across companies

1. Run every policy on the same companies, market data and seed.
2. Cut each run into calendar quarters. For each company-quarter compute `pnl_total` change divided by the home-currency volume of bids resolved in that quarter.
3. Per policy report the mean, the 95% CVaR across company-quarters, total cost and trade days.
4. Report paired differences against `no_hedge` and against `rule_50`.
5. State the number of companies and quarters. Do not tune parameters on the test companies. If any tuning was done, say so.

---

## 16. Tests with known answers

All must pass before the loop is built. T1 to T6 are already implemented in `reference_kernels.py`.

| Test | Setup | Expected |
|---|---|---|
| T1 | Six-state case below, no premium cap | forward 0, put 3.3333, CVaR -0.0550 |
| T1b | Same, premium cap 0.03 | forward 0.7576, put 1.8182, CVaR -0.07545 |
| T2 | T1 profits unhedged with win probability 0.15 | CVaR -0.15 (the shortcut "mean of everything at or below the 5% quantile" gives about -0.008 and is wrong) |
| T3 | Put, `S = K = 1`, zero rates, vol 8%, `tau = 0.25` | 0.0159566 |
| T4 | Single-bid grid case, forward only, minimise variance | forward = 4.0000 = probability x amount |
| T5 | Single-bid grid case below | forward 0, put 4.8579, CVaR -0.09694, unhedged CVaR -0.24222 |
| T5b | Same, premium cap 0.03 | forward 0.6621, put 1.7113, CVaR -0.14964 |
| T6 | Add 5.0 to every row of `base` in T5 | same trades, CVaR higher by exactly 5.0 |
| T7 | Two bids: optimise together, and separately then add | together is at least as good on the same rows |
| T8 | Bid lost, hedges held | surplus above the new cap is unwound the same day |
| T9 | Next day, same market, no event, mode `event_trigger` | HOLD, no trade |
| T10 | Request data after `today` | error raised |
| T11 | Any full run | final `pnl_total` equals the sum of all ledger cash flows |
| T12 | Plain LP against cuts on 20 random small books | trades and CVaR agree to 1e-6 |

**Six-state case (T1).** Bid 10, cost 9.6, win probability 0.4. Rate at award 0.94, 1.00 or 1.06 with probabilities 0.25, 0.50, 0.25. Forward 1.00 with no cost. Put struck at 1.00 for 0.0165. Cap: forward + put <= 10.

**Single-bid grid case (T5).** Bid 10, cost 9.6, win probability 0.4, vol 8%, `tau = 0.25`, zero rates, forward 1. Rates: `z_i = N^-1((i - 0.5) / 200)`, `S_i = exp(-0.5 v + sqrt(v) z_i)` with `v = 0.0016`, divided by their mean. Rows: 200 won (weight 0.4/200) and 200 lost (weight 0.6/200). Put mid = mean of `max(1 - S_i, 0)` = 0.015937, bought at mid x 1.10. Forward cost 0.0005. Cap: forward + put <= 10.

---

## 17. Configuration (defaults)

```yaml
home_ccy: EUR
foreign_ccy: USD
alpha: 0.95
bucket: month_end
n_fx: 500
n_enum: 8
n_win: 256
seed: 20261111
forward_cost: 0.0005          # share of notional
option_markup: 0.10           # each side of mid
premium_budget_pct: 0.01      # of open bid volume in home currency
lot_size: 10000               # foreign currency units
min_trade: 50000
trade_mode: event_trigger     # event_only | event_trigger | daily
k_sigma: 1.0
gain_min_pct: 0.003           # of open bid volume in home currency
roll_trading_days: 21
default_margin: 0.04
```

---

## 18. Build order

1. `reference_kernels.py` passes T1 to T6. Add T12.
2. Pricing module: forward, option, costs, mark to market. T3.
3. Scenario set. Check the mean equals the forward and weights sum to 1.
4. Single decision without history: reproduce T5 through the full `optimise` path, not by calling the kernel directly.
5. Book, loop and baselines on a synthetic event stream of five bids. T7, T8, T11.
6. Trade rule with its three modes. T9.
7. Adapters to the real market, statistics and event inputs. T10.
8. Evaluation script and run summary.

Commit after each step with its tests.

---

## 19. Known limitations (state these in the README)

- Future bids are unknown to the optimiser. It looks only at the current book.
- Re-solving a CVaR problem every day is not the same as one optimal multi-period plan. The trade rule limits the damage; the mode comparison measures it.
- Win probabilities are general averages. A company that is better or worse than average is mis-hedged. The `p_low` and `p_high` results show the size of this.
- Winning is assumed independent of the exchange rate.
- A bid's exchange rate is taken at the bucket date, up to one month after the expected award.
- Only one option strike is offered.
- Cost levels are placeholders, and the quiet-day result in B2 depends on them.

---

## Appendix A. Reference kernels

Tested code. Copy without changes. `base` and `G` are in profit terms; `ub` are upper bounds of the trade variables; `A_ub x <= b_ub` are the cap and budget rows.

```python
import numpy as np
from scipy.optimize import linprog
from scipy.stats import norm


def weighted_cvar(x, w, alpha=0.95):
    """Probability-weighted average of profit x over the worst (1 - alpha) mass.
    Exact when many scenarios share one value (lost bids give exactly 0)."""
    o = np.argsort(x, kind="stable")
    x, w = np.asarray(x, float)[o], np.asarray(w, float)[o]
    c = np.cumsum(w)
    k = int(np.searchsorted(c, 1 - alpha - 1e-12))
    ww = w[: k + 1].copy()
    ww[-1] -= c[k] - (1 - alpha)
    return float((x[: k + 1] * ww).sum() / (1 - alpha))


def min_cvar_lp(base, G, w, ub, A_ub=None, b_ub=None, alpha=0.95):
    """Reference solver (Rockafellar-Uryasev LP). Use for tests and small cases only."""
    n, m = G.shape
    c = np.r_[np.zeros(m), 1.0, w / (1 - alpha)]
    A = np.hstack([-G, -np.ones((n, 1)), -np.eye(n)])
    b = np.asarray(base, float)
    if A_ub is not None:
        A_ub = np.atleast_2d(A_ub)
        A = np.vstack([A, np.hstack([A_ub, np.zeros((A_ub.shape[0], 1 + n))])])
        b = np.r_[b, b_ub]
    bounds = [(0, u) for u in ub] + [(None, None)] + [(0, None)] * n
    r = linprog(c, A_ub=A, b_ub=b, bounds=bounds, method="highs")
    assert r.status == 0, r.message
    return r.x[:m], -r.fun


def min_cvar_cuts(base, G, w, ub, A_ub=None, b_ub=None, alpha=0.95, tol=1e-9, max_iter=500):
    """Production solver: same optimum as min_cvar_lp, by aggregated cuts.
    Variables: trades x (m), threshold a, tail excess theta."""
    base, w = np.asarray(base, float), np.asarray(w, float)
    m = G.shape[1]
    c = np.r_[np.zeros(m), 1.0, 1 / (1 - alpha)]
    big = np.abs(base).max() + np.abs(G).max() * float(np.sum(ub)) + 1.0
    bounds = [(0, u) for u in ub] + [(-big, big), (0, None)]
    rows = [] if A_ub is None else [np.r_[r, 0.0, 0.0] for r in np.atleast_2d(A_ub)]
    rhs = [] if b_ub is None else list(b_ub)
    for it in range(max_iter):
        r = linprog(c, A_ub=np.array(rows) if rows else None, b_ub=np.array(rhs) if rhs else None,
                    bounds=bounds, method="highs")
        assert r.status == 0, r.message
        x, a, theta = r.x[:m], r.x[m], r.x[m + 1]
        loss = -(base + G @ x)
        tail = loss > a
        excess = float((w[tail] * (loss[tail] - a)).sum())
        if excess - theta <= tol:
            return x, -(a + excess / (1 - alpha)), it + 1
        rows.append(np.r_[-(w[tail, None] * G[tail]).sum(0), -w[tail].sum(), -1.0])
        rhs.append(float((w[tail] * base[tail]).sum()))
    raise RuntimeError("cut loop did not converge")
```

---

## Appendix B. Prototype evidence

Results from a prototype, under the stated assumptions. They justify the defaults; they are not final results. Amounts in millions, home currency, forward rate normalised to 1.

### B1. Optimising overlapping bids together

Five bids of 4 each, win probabilities 0.35 to 0.45, margins 3% to 4%, awards in 3 and 6 months, volatility 8%, options 10% above fair value, 32 outcome combinations enumerated.

| Approach | Options bought | Premium | Expected margin | CVaR 95% |
|---|---|---|---|---|
| No hedge | 0 | 0 | 0.288 | -0.476 |
| Each bid optimised alone, hedges added up | 11.67 | 0.243 | 0.265 | -0.207 |
| All bids optimised together | 7.49 | 0.158 | 0.273 | -0.175 |

### B2. Trading on days without events

One bid of 10, cost 9.6, win probability 0.4, award after 63 trading days, volatility 8%, costs as in section 17, 500 simulated paths, 200-point grid per solve.

| Policy | Trade days | Trading cost | Expected margin | CVaR 95% |
|---|---|---|---|---|
| No hedge | 0 | 0 | 0.161 | -0.297 |
| Event only (trade at submission) | 1.0 | 0.008 | 0.159 | -0.108 |
| After a one-sigma monthly move | 2.8 | 0.023 | 0.146 | -0.085 |
| Daily check, trade if gain >= 0.03 | 2.0 | 0.026 | 0.142 | -0.085 |
| Daily check, trade if gain >= 0.01 | 2.8 | 0.035 | 0.133 | -0.089 |
| Weekly | 9.2 | 0.035 | 0.133 | -0.083 |
| Daily | 28.6 | 0.048 | 0.120 | -0.097 |

Cost differences are reliable. With 500 paths, CVaR differences below about 0.02 are within sampling noise, so the tail benefit of the trigger policies over event-only is not established.
