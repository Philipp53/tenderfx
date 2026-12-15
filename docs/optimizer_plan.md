# Optimizer Plan - Tender FX Hedge (lecture-based, convex optimization)

Version 0.2, 14 December 2026 (v0.1: 15 November 2026). Work process designed from
the IEDA 4000H lectures (convex optimization L04-L09, portfolio optimization L10-L13,
option pricing L14-L16, tutorial T1 CVXPY).

> **Read section 10 first.** Sections 1-8 are the original plan (15 Nov). Section 9 is
> the build log. **Section 10 describes the model as built on 2026-12-14** (FX P&L
> objective, rolling premium budget, vol premium, Monte Carlo, the thirds). Where
> sections 1-9 and section 10 disagree, section 10 and the code win.

---

## 1. Purpose and place in the pipeline

The optimizer chooses the FX hedge for a company that bids on USD-denominated
construction contracts (TxDOT) while its costs / home currency are EUR. Exposure is
contingent (win/lose) and arrives at an uncertain award date (let-to-award lag). It
must answer, on each decision date: how much forward to sell and how many put options
to buy per future "bucket" (month), within caps and a premium budget, using only
information known at that date.

Pipeline (from PROJECT_JOURNAL.md architecture):
`data extractor -> volatility -> optimizer -> evaluator`, deterministic Python
modules orchestrated by the agent; backtest loop repeats the optimizer over dates.

## 2. Inputs - current format (verified 2026-11-15)

| Input | File / source | Current shape |
|---|---|---|
| Company tenders | `output/extractor_cache/tender_summary.csv` | 13 cols: vendor, ccsj, letting_date, county, district, project_name, project_type, project_classification, bid_total, bid_rank, low_bidder_flag, engineer_estimate, n_variants |
| Per-company output | `company_bid_extractor.py` -> `output/<vendor-slug>_tenders.csv` + `_run.json` | not yet generated (no `*_tenders.csv` exists) |
| Full timeline | `data/tender_timeline.csv` (18,836 rows) | ccsj, vendor, letting_date, bid_rank, low_bidder_flag, bid_total, engineer_estimate, n_variants, county, district, project_name, project_type, project_classification, award_date, award_source, award_status, contract_status, contractor, contract_number, original_contract_bid_price, status_hint, winner_hint |
| Award timing | `data/timing_distribution.csv` | let->exec gap percentiles by let_month + ALL (p25=17, p50=35, p75=47, p90=62, p95=95.6, max=330 d; n=2,909) |
| Company profiles (synthetic, outside window) | `output/company_profile_parameters.csv` | 117 rows: log-normal bid fits, Gini 0.8392, bidders PMF, win share ~1/k, seasonality, project mix |
| FX spot | `data/vault/eurofxref-hist_2026-11-10.csv` | EUR per USD daily history (2026-11-09 row: 1.1193) |
| Rates | `data/vault/ECB_Data_Portal_ESTR_2026-11-10.csv` (EUR), `SOFR_full_2026-11-11.csv` (USD) | daily overnight series |
| Vol | `scripts/volatility.py` (on `market_calendar` TARGET count) | estimator, not yet wired to buckets |
| Award/status | `data/vault/tableau_awardedorrejectedprojects_2026-11-11.csv`, recapitulation | used for win/lose status + award dates |

Decisions locked in `docs/decisions.md`: backtest window 2024-09-06 to 2026-09-30;
award milestone = execution_date proxy; realized-outcome window ends 2026-09-30;
hyperfile = status/winner only; EUR rates >= 2019-10-02.

**Optimizer input contract (proposed):** per decision date, a snapshot of open bids
(amount in USD, cost in EUR, expected award date/bucket, win probability), current FX
spot, forward curve (from ESTR/SOFR), volatility term structure, current hedge book
(forwards/puts per bucket), premium budget remaining. This matches the abstract
interfaces of `tender_hedge_optimizer_spec.md` (sec.3 market/stats/event stream).

## 3. Objective specification (default, since the notes do not specify one)

No course note or journal entry specifies the optimizer's objective. Therefore the
default applies:

> **Minimize the biggest X% of losses**, i.e. maximize the conditional value at risk
> CVaR_a of the book's future home-currency profit, with **X = 5 -> a = 0.95**
> (worst 5% tail), a configurable.
>
> **Confirmed by user on 2026-11-15: X = 5% is the default (a = 0.95).**

> **Changed 2026-11-16 (see sec.10.1):** the "home-currency profit" inside the CVaR is
> now the **FX P&L of won bids against the bid-date rate** (lost bid = 0). The contract
> margin is left out of the risk measure and used for reporting only.

Lecture basis: L12 p14 (VaR is a loss quantile; CVaR = average loss in the worst
(1-a) tail; same volatility can hide different tail shapes, so use a tail measure)
and L12 p15 (scenario CVaR minimization is an LP). Expected value alone cannot
recommend a hedge (L10 p05: ignoring risk gives a corner solution); variance
penalises upside, which a hedging company should not do (L12 p13-14 motivation).

## 4. Why the problem is convex / an LP (lecture mapping)

- **Scenario approach (L01 p28):** uncertainty = a finite set of future FX scenarios
  per bucket. Basis of scenario-based stochastic programming.
- **CVaR is an LP (L12 p15):** for M scenarios with losses l_s(x), maximize
  CVaR_a = eta + 1/((1-a)M) * sum_s u_s subject to u_s >= l_s(x) - eta, u_s >= 0.
  At the optimum eta = VaR_a. Linear scenario losses -> LP. Implemented exactly by
  `reference_kernels.min_cvar_lp` (Rockafellar-Uryasev) and `min_cvar_cuts`
  (aggregated cuts).
- **Hedging is a linear program (L15 p3-4):** "buy the cheapest hedge that covers
  the payoff in every state" - min cost subject to payoff coverage. Its dual gives
  the pricing weights (risk-neutral probabilities). Our LP is the same idea: choose
  hedge amounts to reshape the scenario payoff distribution.
- **Convexity preserved (L05 p02-05):** put payoff max(K-S,0), forward payoff
  (F-S), max of affine functions, pointwise max, and sums of convex functions are
  convex in the hedge amounts, so scenario book value is affine in hedge sizes and
  the CVaR objective over affine losses is convex. (Also L15 p16/p22: convexity
  across strikes.)
- **Portfolio view (L10 p07, p20; L11 p04):** co-movement matters - hedge the whole
  book (all open bids + existing hedges together), not per bid (spec B1: pooling
  beats per-bid). Constraints are convex (L11 p12: position limits, turnover L1,
  exposure caps).
- **Multi-period cash-balance template (L01 p29-32):** one balance/cash-flow
  equation per period (bucket); the hedging LP has one payoff row per (bucket,
  scenario).

## 5. Work process for the optimizer (stages, from the lectures)

### Stage A - Build the book and inputs (before solve)
Per decision date, using only point-in-time data (L12 p17, L13 p09/p14):
1. Open bids: amount USD, cost EUR (= amount x forward at submission x (1-margin)
   if null), expected award date -> **bucket** = exact expected-award date
   (user-confirmed 2026-11-15: use exact dates, not month-end; timing from
   `timing_distribution.csv` percentiles / stats).
2. Win probability per bid from company stats (p_low/p_base/p_high, clipped to
   [0.02, 0.98]) - treat as estimates, not facts (L12 p03; L13 p06).
3. Market: spot S, forward F(T) = S*(1+r_home*tau)/(1+r_fc*tau) with tau = days/365
   from ESTR/SOFR; volatility term structure from `volatility.py`.
4. Current hedge book: forwards and puts per bucket with remaining notional.

### Stage B - Scenario construction (L01 p28; spec sec.9)
- Bucket dates d_1 < ... < d_K (exact expected-award dates, user-confirmed
  2026-11-15; K=1 gives a deterministic grid z = N^-1((i-0.5)/n_fx)).
- Lognormal FX paths: v_k = vol(tau_k)^2 * tau_k (monotone); ln S_k = ln F_k -
  v_k/2 + sum_{j<=k} sqrt(v_j - v_{j-1}) * z_j; z_j from seed+date, antithetic,
  reused daily; rescale each column to mean F_k.
- Bid outcomes: n<=8 -> enumerate all 2^n win/lose combos with exact probabilities;
  n>8 -> fixed win vectors per (bid, draw). Combined scenario weights sum to 1
  (assert).
- Instrument payoffs depend only on the FX row -> build the payoff matrix once,
  tile over bids.

### Stage C - Formulation (the LP; L12 p15, L15 p3)
Variables (per bucket, all >= 0): sf_k sell forward, bf_k buy forward, bp_k buy
put, sp_j sell existing put. Cap: sf - bf + bp - sum sp <= E_k - Q_k - H_k
(E = open exposure, Q = net forward sold, H = puts held). Premium budget:
sum bp_k * m_k * (1+kappa) <= B_rem, with B_rem the rolling 365-day budget of sec.10.2.
Scenario payoff G = stacked instrument payoffs (forward: F - S - c_f*F; put:
max(F-S,0) - m(1+kappa); sell: -max(K-S,0) + m(1-kappa)); base = FX P&L of the
won bids, amount * (S - S_ref), plus existing hedges (sec.10.1). m = scenario mean
put payoff plus the vol-premium add-on (sec.10.3).
Objective: **maximize CVaR_a(base + G x)**, a=0.95, in Rockafellar-Uryasev LP
form. Solve with scipy.optimize.linprog (HiGHS); production scale via aggregated
cuts (min_cvar_cuts); CVXPY per T1 for prototype/teaching parity.

### Stage D - Post-solve verification (L13 p13, p16; L12 p07)
1. Feasibility checks: sums, signs, caps, solver status.
2. Round trades to lot size, drop < min_trade; recompute CVaR with rounded trades -
   report this value, not the unrounded one.
3. Recompute CVaR under p_low/p_high (same uniforms) - sensitivity/stress test
   (L12 p04 estimation error, L12 p07 stress-test assumptions).
4. Check option price consistency: in-solve mean payoff vs closed formula, warn
   >3% difference.

### Stage E - Trade rule (L12 p09-12 cost-aware rebalancing; spec sec.11)
- Solve on event days (new bid, award, settled expiry, roll, revised probability);
  quiet days: only after a large move (|ln F change| >= k_sigma * vol *
  sqrt(21/252)) or if gain = cvar_opt - cvar_hold >= gain_min_pct * open volume.
- Otherwise HOLD (no trade) - trading costs (kappa, c_f, unwind spread) charged at
  execution; empty book -> HOLD without solving.
- Lecture principle: only trade when the predicted gain is worth the cost of moving
  (L12 p19 question 3; L13 p11 hold/partial/cap examples).

### Stage F - Backtest loop (L12 p17-18; L13 p14-16)
- Walk-forward: estimate/decide only on data known at the decision date; evaluate
  on the following block; never use the test block to tune the weights tested there.
- Compare against benchmark (e.g., no-hedge / equal hedge) on the same dates, fees,
  execution assumptions (L12 p18: wealth after fees, volatility/Sharpe, large
  losses and max drawdown, total fees/turnover).
- Guardrails in code, not prompts (L13 p17): fixed allowed tools, no look-ahead
  into later events, LLM training-data leakage considered; human approval before
  action.

### Stage G - Evaluation protocol (L12 p18 four questions; L13 p16)
Evaluate assistant and strategy separately; check input sensitivity, risk-measure
fitness, trade-cost justification, and out-of-sample evidence.

## 6. What the lectures say is important (checklist for the build)

1. Use **only point-in-time information**; pay **all** costs (L13 p14-15 planted
   bug audit).
2. Objective must be a **tail measure** (CVaR), not mean or variance (L12 p13-15).
3. **Scenario approach** with probabilities summing to 1; deterministic where K=1
   (L01 p28).
4. One optimization over the **whole book** (diversification/co-movement,
   L10 p07/p20).
5. Convex constraints (caps, premium budget) and convex objective -> certified
   optimum (L11 p12, L12 p15).
6. **Sensitivity**: re-solve under plausible alternative inputs (p_low/p_high)
   before committing (L12 p04, L12 p07).
7. **Verification levels**: feasibility by code, optimality by re-solving/objective
   check, forecasts by calibration not agreement (L13 p13, p18-19).
8. **Honest backtest**: walk-forward, no data snooping, freeze procedure after
   tuning (L12 p17-18).
9. Deterministic Python for the math; agent for interpretation/reporting only
   (L02 p35, L13 p07, p10).

## 7. Parameters and assumptions

**Confirmed by user on 2026-11-15:**
- a = 0.95 (worst 5% tail) - default X = 5%; a configurable.
- Bucket = exact expected-award date (NOT month-end).
- `docs/optimizer_plan.md` is the governing plan; `tender_hedge_optimizer_spec.md`
  stays separate and is NOT used in its exact form - deviations adopted only where
  they bring a real use case (see sec.8.3).

**Provisional parameters - NOT FINAL, to be adjusted later (user-confirmed
2026-11-15):**
- n_fx = 500, n_enum = 8, lot_size, min_trade, kappa = 0.05, c_f = 0.0005,
  premium_budget_pct, k_sigma, gain_min_pct - placeholders for the first build,
  to be tuned/validated before they are relied upon.
- Current values in `optimizer.Config` (2026-12-14): alpha 0.95, n_fx 500 (the
  `montecarlo.py` CLI default is `--n-fx 50`), n_enum 8, c_f 0.0005, **kappa 0.05**
  (was 0.10), premium_budget_pct 0.01, budget_basis "expected", budget_window_days
  365, vol_premium 0.01, iv_source "none", lot_size 10,000, min_trade 50,000,
  trade_mode event_trigger, k_sigma 1.0, gain_min_pct 0.003, default_margin 0.07
  (reporting only), vol_window_days 60.
- Win probabilities from company stats (p_low/p_base/p_high clipped [0.02, 0.98]);
  award delay from timing-distribution percentiles.
- Home currency EUR; contract amounts USD; S = EUR per USD.

## 8. Comparison to the two new files (2026-11-15)

### 8.1 `tender_hedge_optimizer_spec.md` (v0.1, 11 Nov 2026)

The spec is a full production build-spec (sections 1-19 + appendices) and is
**aligned with the lecture-based plan on every design decision the lectures
prescribe**:

| Design point | This plan (lectures) | Spec v0.1 | Verdict |
|---|---|---|---|
| Objective | CVaR_a of home-currency profit, a=0.95, LP (L12 p15) | max CVaR_95% via min_cvar_cuts/min_cvar_lp; translation-invariant (T6) | same |
| Uncertainty | scenario approach (L01 p28) | lognormal bucket scenarios, antithetic, rescaled to forward | same (spec adds concrete construction) |
| Hedge = LP | cheapest-hedge LP + dual (L15 p3-4) | G-matrix LP with cap + premium constraints | same idea, spec operationalises it |
| Pooling | whole-book optimization (L10 p07/p20) | one solve over all open bids of a currency (B1 pooling beats per-bid) | same |
| Trade only if worth it | L12 p19, L13 p11 | event-driven + move/gain threshold, else HOLD | same |
| Backtest honesty | walk-forward, past-only, pay fees (L12 p17, L13 p14-16) | daily loop, event stream, costs at execution, no look-ahead | same |
| Verification | L13 p13/p16 levels | asserts, rounding, CVaR recompute, >3% price warning, p_low/p_high recompute | same |
| Solver | LP (L12 p15); CVXPY per T1 | scipy linprog HiGHS; aggregated cuts for 128k scenarios | spec more concrete; no conflict |

**What the spec adds beyond the lectures** (implementation detail the lectures do
not cover): Garman-Kohlhagen option pricing, lot-size rounding, JSON event stream,
ledger/accounting, roll-over rules, bid-outcome enumeration cap, random-seed
discipline per bucket date. These are compatible with the lecture plan and can be
adopted as-is.

**Where I would flag or differ (minor, non-blocking):**
1. The lectures express trading cost as an explicit L1 penalty in the objective
   (tau * ||w - w_old||_1, L12 p09-12; also HW3 Q1d), while the spec charges costs
   at execution and gates trades with a gain threshold. Both are convex and honest;
   the plan follows the spec's execution-accounting (costs are paid regardless)
   and treats the in-objective L1 penalty as a documented alternative.
2. Lecture emphasis on stress-testing input assumptions (L12 p07) maps to the
   spec's p_low/p_high recomputation; the plan additionally proposes keeping the
   p_low/p_high CVaR delta in the log for the evaluator.
3. The plan makes bucket assignment from `timing_distribution.csv` explicit as an
   input contract so the extractor/stats modules own it, keeping the optimizer
   pure (L13 p10: solve is one step).

### 8.2 `reference_kernels.py` (89 lines, 3 tested functions)

- `weighted_cvar(x, w, alpha=0.95)` - exact CVaR via sorting + cumulative weights;
  used for the post-rounding recompute in Stage D and for `cvar_hold` in Stage E.
- `min_cvar_lp(...)` - Rockafellar-Uryasev LP via scipy linprog/HiGHS; the direct
  implementation of L12 p15; plan uses it as reference / small-scale solver.
- `min_cvar_cuts(...)` - aggregated-cuts solver for 128k-scenario production scale;
  plan adopts it as the production path (Stage C), with the LP kept for verification
  on small cases.

Verdict: the kernels implement exactly the convex/LP core the lectures prescribe
(L12 p15 form, convex max-of-affine payoffs), so the plan uses them as-is rather
than re-deriving. The plan adds the surrounding work process (input contract,
scenario construction, verification, trade rule, backtest loop) that the kernels
do not cover.

### 8.3 How the uploaded spec is used (user-confirmed 2026-11-15)

`tender_hedge_optimizer_spec.md` is kept **separate** (untouched as uploaded) and
is **not used in its exact form**. This plan (`docs/optimizer_plan.md`) is the
governing design. Where the spec's concrete choices (Garman-Kohlhagen pricing,
lot-size rounding, JSON event stream, ledger/roll-over, seed discipline, aggregated
cuts) differ from this plan, adopt them **only when they bring a real use case**
(e.g., solver scale for 128k scenarios, exact-date buckets vs month-end). Anything
without a demonstrated benefit is left to this plan's defaults.

## 9. Build status (built 2026-11-15, user-confirmed "begin with the build")

1. **`scripts/optimizer.py`** implements the plan stages A-E: `Market` (real ECB/ESTR/SOFR
   point-in-time adapter + Garman-Kohlhagen), `SimpleStats`, `Bid/Forward/Put/Book`,
   scenario construction (lognormal FX per exact-date bucket, bid-outcome enumeration
   <= n_enum else sampled), CVaR LP via `reference_kernels` (cuts production / LP verify /
   CVXPY parity prototype), post-solve rounding + CVaR recompute + p_low/p_high stress +
   price-consistency warning, and the trade rule (event_trigger / event_only / daily).
   Parameters are provisional NOT FINAL (sec.7).
2. **`scripts/_test_optimizer.py`** runs the spec's T1-T12 gate; all 12 groups pass.
3. **`scripts/backtest.py`** is the walk-forward loop (settle -> awards -> new bids ->
   roll -> decide -> execute -> record) with the six policies (no_hedge, forward_full,
   forward_expected, option_full, rule_50, optimiser), quarter metrics and evaluation
   table; demo run writes `output/backtest_demo/summary.csv`. Baselines hedge each bid
   once (at submission) and unwind on award / re-hedge after roll.
4. Demo findings: 2026-04-06 is Easter Monday (TARGET holiday) so award events must use
   valid business days; with the provisional 1% premium budget, full forwards dominate
   (options too expensive per unit of tail risk) - a genuine CVaR optimum, not a bug.
5. Still to do when real data is wired in: run all companies over the locked window
   (2024-09-06 -> 2026-09-30), tune only after validation, and feed the evaluator the
   p_low/p_high CVaR deltas (plan sec.5 flag 2).
6. **`scripts/optimizer_app.py`** (built same day) is the end-user Tkinter app:
   Setup tab (choose policy incl. compare-all, trade mode, solver, provisional
   parameters, window), Timeline tab (per-day events/action/reason/PnL + expected
   CVaR), Results-vs-Expected tab (per-policy summary, delta vs no-hedge, expected
   CVaR vs realised PnL), Help tab, and CSV export. `RunOptimizerApp.bat` at the
   project root is the double-click launcher.
7. **Real-company mode wired in** (same day, user request): Setup now has a
   "Company data" section. Data source = demo tenders OR real companies from
   `data/tender_timeline.csv`. In real mode the user sets **min bids per company**
   (whole-process bid count, default 20) and clicks **Pick random company** - the
   app picks uniformly at random among qualifying companies and runs the same
   walk-forward backtest on that company's own bid stream. `scripts/company_data.py`
   (new) reads the extractor timeline (read-only), counts bids per vendor inside
   the window, filters by the minimum, and converts rows into the generic event
   stream (bid_submitted on letting date, award_announced from WON/LOST/REJECTED;
   CENSORED/UNMATCHED stay open and roll). Award date defaults to letting + p50
   delay (timing_distribution ALL row, 35 d) when absent; letting/award dates are
   snapped to TARGET business days because TxDOT dates can be TARGET holidays
   (e.g. 2025-05-01). Win-rate prior is computed only from pre-window resolved
   bids (no look-ahead). Verified headlessly: 85-bid real company over the locked
   window (2024-09-06..2026-09-30) runs all six policies in one pass (527 trading
   days), demo path unchanged; T1-T12 still green.
8. **Date-bug audit + fixes** (same day, user request "check for possible errors
   considering the dates used"). Audit (`_date_audit.py`) confirmed: no unparseable
   dates, no award<letting; 325 letting dates and 54 award dates are not TARGET days
   (snapped in `company_data._snap_bday`); 9,839 WON/LOST bids lack award_date (use
   letting + p50). Two real defects found and fixed:
   - **Cuts solver non-convergence** (`RuntimeError: cut loop did not converge`):
     the reference `min_cvar_cuts` uses an absolute tolerance 1e-9 that is not
     reachable on large real problems (observed 2025-05-26 for O. TREVINO; HiGHS
     plateaus at ~2.5e-4 with |base|~1.5M, sum ub~56M). Fix: production
     `min_cvar_cuts_scaled` in `optimizer.py` uses a scale-aware relative tolerance
     `(excess - theta) <= 1e-8 * (1 + |a| + excess)` with max_iter=2000; converges
     in ~60 iters, CVaR matches `weighted_cvar` to ~2e-8 relative. `reference_kernels.py`
     is kept as the read-only parity oracle (not edited).
   - **Window past FX data end crashes**: the TARGET rule calendar runs to
     2027-01-08 but the EUR/USD FX data ends 2026-11-09, so a window beyond the
     data crashed deep inside `snapshot/assert_decision_date`. Fix: `Market.fx_dates`,
     `fx_data_bounds`, `validate_window` (clear error), `normalize_window` (snap
     window edges to TARGET business days so a holiday edge does not silently drop
     bids submitted on the previous business day); wired into `run_simulation` and
     the GUI (`_pick_company`, `_read_cfg`). T1-T12 gate stays green.
9. **GUI real-company crash + latent solver bugs fixed** (same day, user
   screenshot: "Backtest failed: index 1 is out of bounds for axis 0 with
   size 1" for DAN WILLIAMS COMPANY, 71 bids, compare_all). Two defects:
   - **CVXPY formulation sign error** -> unbounded LP -> x.value=None ->
     size-1 array -> IndexError in `net_round_trades`. The Rockafellar-Uryasev
     constraint was written as `loss - eta <= u` with loss = -profit, which
     flips eta's sign and makes the LP unbounded whenever CLARABEL detects it
     (small-m days, e.g. 2024-11-07 m=3 n_rows=100). Fix in `_solve_cvxpy`
     (parity prototype): use profit-space `u >= eta - r` with r = base + G@x;
     on CLARABEL non-optimal status or SolverError, fall back to
     `cp.SCS(max_iters=200000, eps=1e-5)`; recompute CVaR exactly with
     `weighted_cvar` (CLARABEL uses optimal_inaccurate on large problems, obj
     within ~6e-4 relative but x is feasible); raise a clear error if x is
     None. `net_round_trades` also gained a length guard so a malformed solver
     x can never crash the GUI again.
   - **Cuts solver duplicate-tail spin** (`RuntimeError: cut loop did not
     converge in 2000 iters` at n_fx=50, day 2025-06-11, m=34 n_rows=12800):
     HiGHS cycles at solver precision and the cut loop re-appends the same
     scenario-tail cut repeatedly (one tail seen ~1951 times; relative gap
     ~2.6e-8). Fix in `min_cvar_cuts_scaled`: remember cut-tail signatures; if
     a duplicate tail is about to be added the optimum has effectively been
     reached, so return the current x with CVaR recomputed exactly via
     `weighted_cvar`. Production default is still 'cuts'.
   - Verified: T1-T12 gate green; cvxpy/cuts parity on the failing day
     (all three CVaR values -23932.430199, |x_cuts - x_cvxpy|max 3.1e-05);
     cvxpy all-policy run @ n_fx=20 (73 days, pnl 4,436,091); cuts @ n_fx=50
     incl. previously failing day (74 days, pnl 4,857,141); demo regression
     byte-identical; fuzz across random companies both solvers (see journal
     Session 19). GUI code itself was unchanged - it now receives valid x.
10. **Results scorecard** (same day, user request "create a simpler section
    for the results page where it is easy to evaluate how the optimizer
    performed"). Tab 3 now opens with a one-glance panel 'How did the
    optimizer perform?' filled by `_fill_scorecard`: optimizer final PnL vs
    no-hedge final PnL (positive = hedging added value, negative = hedging
    cost money, colour-coded), rank among the policies compared (higher PnL
    = better), expected CVaR at the first optimisation vs realised final PnL
    (gap colour-coded; CVaR is a tail forecast, so a gap is normal), hedging
    cost incl. premium, and bids won; a one-line verdict summarises it. The
    two detail tables (per-policy summary, expected vs realised) stay below.
    Also fixed a GUI evaluation bug: 'best policy by final PnL' used
    `min(...)` (lowest PnL = worst) - now `max(...)` in both the status line
    and the results label. Verified headlessly with stubbed widgets (best /
    cost-money / no-optimiser scenarios) and end-to-end on the demo
    compare_all run (scorecard shows optimiser -1,301,562.34, no-hedge
    -1,145,412.59, delta -156,149.75, rank 5 of 6, expected CVaR
    -534,856.45 -> realised below tail); T1-T12 still green.
11. **Presentation round** (2026-11-16, user request: 20% contract-margin
    assumption, N-simulation statistics page, progress visibility, simplified
    timeline). (a) Simplified margin assumption: a won contract books
    `margin` (= `cfg.default_margin`, now 0.20) of profit at the bid-date FX
    rate; `cost_home = amount_fc * S(submit) * (1 - margin)`, `Bid.spot_submit`
    holds the bid-date rate. On every WON award the run records per-bid
    `won_margins`: contract value (EUR), assumed margin, realised margin
    (`amount_fc*S(award) - cost_home`), realised margin % and the FX move
    bid->award. Scorecard gains a 'Contract margin' row
    ('assumed 20.0% -> realised X% (FX +/-Y ppts)') and Tab 3 a per-won-bid
    margin table; the timeline/CSV rows carry the margin fields on award days.
    Demo bids now derive `cost_home` from the same assumption (optionally from
    the GUI's margin parameter via `demo_setup(cfg=...)`); real-company bids
    were already driven by `cfg.default_margin`. (b) Statistics batch: Setup
    gains 'Statistics batch (presentation)' (runs, default 20; FX paths per
    run, default 50) -> runs the current policy N times with successive seeds
    only (same events; scenario randomness inside the optimizer) and Tab 4
    shows per-run seed/PnL/average realised margin plus mean/std/median/
    min/max/p5/p95/positive count and a plain-language verdict of what an
    average run looks like. (c) Progress: a shared `ttk.Progressbar` (0..1000)
    advances every trading day/policy/run via `run_simulation(progress_cb=...)`
    - on a crash the bar simply stops, making the failure point visible.
    (d) Timeline simplification: daily 'hold because of no event' rows are
    hidden in the timeline, its row count label and the CSV export (rows with
    events, trades or award margins remain). Help text updated (margin
    parameter NOT FINAL; simulated batch; progress bar; no-event holds hidden;
    'optimizer == no_hedge/forward_full' explanation). Demo regression under
    the new assumption (cuts): no_hedge/optimiser 1,971,178.07,
    forward_expected 1,884,161.60, rule_50 1,912,691.75, forward_full
    1,815,028.32, option_full 1,798,642.76; margin assumed 20.0% -> realised
    21.07% (FX +1.07 ppts on the two won demo bids). Real-company check
    (TEXAS MATERIALS GROUP, 488 bids, n_fx=10): 110/470 won, margin assumed
    20.0% -> realised 18.29%. Verified: py_compile + import OK, T1-T12 green,
    27 headless GUI checks (sims batch, stats text, timeline filter, scorecard
    margin row, results margin table, export filter/columns, demo margin
    parameter) all PASS (journal Session 21).

12. **Configurable margin finished** (2026-12-03, user: "Then build in a
    configurable margin" / "Finish the task"). After Session 23 the margin
    was already configurable (Setup 'contract margin if awarded (share,
    reporting)', default 0.07, reporting-only for the FX-P&L objective) and
    wired end-to-end (cost basis -> scorecard margin row, results margin
    table, timeline/CSV margin fields, Monte Carlo 'FX effect = final PnL -
    planned margin'); the missing piece was persistence. Added
    `scripts/optimizer_app_settings.json`: every Setup value (params incl.
    default_margin, policy, trade mode, solver, window, data source, min
    bids, Monte Carlo settings) is saved after a successful backtest or
    Monte Carlo run and on window close, and restored on startup. Load is
    defensive (non-string values and unknown keys ignored, save failures
    non-fatal) and restricts attribute lookup to a whitelist to avoid
    tkinter `__getattr__` recursion (found by the headless check). Help text
    updated ('Settings are remembered'). Verified headlessly with fake vars
    (no Tk window): margin 0.07 vs 0.20 moves the demo bid cost basis by
    exactly (1-0.20)/(1-0.07) and `margin_assumed_pct` to 20.0; persistence
    save->load round-trip restores default_margin/policy/source/nsims; a junk
    file (float margin, unknown key) loads without crashing. Margin remains a
    provisional NOT FINAL parameter (governance sec.8.3).

Previously (planning phase, before build authorization): parameters provisional,
input contract finalised, CVXPY parity prototype planned as validation, module build
deferred until the user said "begin with the build".

---

## 10. The model as built (2026-12-14)

Source of truth: `scripts/optimizer.py`, `backtest.py`, `company_data.py`,
`montecarlo.py`, `winprob_model.py`, `docs/CHANGES_2026-11-16_fx-objective_montecarlo.md`
and `docs/STATUS_2026-12-14_consolidated.md`. Formulas below are copied from the code.

### 10.1 Objective: scenario CVaR of the FX P&L (LP)

Problem with v0.1: with the contract margin inside the profit, the CVaR tail was always
"bid lost, profit 0". A hedge can only add risk there, so the optimiser never traded.

Now, per decision date, scenario row s (FX path x win/lose vector):

```
base_s = sum_{i won in s} amount_i * (S_{k(i),s} - S_ref,i)        (lost bid: 0)
       + sum_forwards notional * (rate - S_{k,s})
       + sum_held_puts notional * max(K - S_{k,s}, 0)
r_s(x) = base_s + (G x)_s                    G = instrument payoff columns (Stage C)
maximise  CVaR_0.95( r(x) )  =  max_{x,eta,u}  eta - 1/(1-a) * sum_s w_s u_s
          s.t. u_s >= eta - r_s(x),  u_s >= 0,  cap rows,  premium-budget row,  0 <= x <= ub
```

- S = EUR per USD; S_ref = spot on the bid date (`Bid.spot_submit`); fallback
  cost_home / amount (break-even rate).
- Rockafellar-Uryasev LP (L12 p15). Solved with `min_cvar_cuts_scaled` (HiGHS, aggregated
  cuts); fallback to the full LP `rk.min_cvar_lp` if HiGHS fails.
- The margin (`default_margin` = 0.07, CFMA 2024 heavy-highway net margin) sets
  `cost_home = amount * S(bid date) * (1 - margin)` and shows up in booked PnL only.
  The headline metric is **FX effect = final PnL - planned margin**.

### 10.2 Premium budget (rolling)

```
open_home  = sum_open_bids p_base,i * amount_i * F(today, bucket_i)    (budget_basis "expected")
spent      = put premium bought - sell-back proceeds, ledger entries in the last 365 days
             (expired puts included, so the budget no longer refills on expiry)
B_rem      = max(0, premium_budget_pct * open_home - max(spent, 0)),  premium_budget_pct = 0.01
LP row:      sum_k bp_k * m_k * (1 + kappa) <= B_rem
```

### 10.3 Option prices

- Garman-Kohlhagen at **realised vol (60 days) + `vol_premium` (0.01 = +1 vol pt)** as an
  implied-vol proxy. Scenario dynamics keep realised vol.
- In the LP: m = scenario mean payoff + add-on GK(sigma + prem) - GK(sigma).
- Buy at mid * (1 + kappa), sell back at mid * (1 - kappa), **kappa = 0.05**.
- `Config.iv_source = "none"` (default) keeps this proxy. Real 6E option IV
  (Databento, `scripts/iv_sources.py`) is a seam that is off by default. Real 30-day ATM
  IV (QC-filtered, 520 dates 2024-09-06..2026-09-30) averages **+0.08 vol pt** above 60-day
  realised (median +0.13; `output/iv_compare/summary.txt`). Realised + 1 pt exceeds real IV on
  83% of days and overprices puts by ~14% on average (`docs/cost_assumptions_audit.md` row 4).
  Corrected 2026-12-15: the earlier "~0.4 vol pt" mixed this up with the IV - EVZ overlap
  (median -0.39 pt).

### 10.4 Trade rule (fixed 2026-12-14)

Solve on event days, after a big move (`event_trigger`), or daily, as in Stage E. A trade
is executed **only if** `cvar_opt - cvar_hold >= gain_min_pct * open volume`, on event days
too (old code traded on every event day). MARTIN MARIETTA, 100 paths: optimiser trade days
139.6 -> 26.5, premium 80k -> 59k (`output/fixes_2026-12-14/diagnosis.md`).

Baselines (`backtest.POLICIES`): no_hedge, forward_full, forward_expected, option_full,
**rule_50 = puts on 50% of each open bid's notional** (redefined 2026-12-14; the old
"hedge only if p > 0.5" never traded), optimiser.

### 10.5 Win probability

Default (`company_data.build_events`), walk-forward, for a bid let on date L:

```
p0 = 1 / n_bidders on that contract (public at bid opening)
w, n = company's wins / resolved bids with award_date < L
p_base = clip((w + k p0) / (n + k)),  k = 5;   p_low = 0.7 p_base,  p_high = 1.3 p_base
```

**Bid rank and `low_bidder_flag` are never used.** The low bidder wins 99.7% of TxDOT
contracts, and that is public at letting. Project framing: TxDOT supplies realistic bid
volumes and timing; the model stands for tenders whose award is unknown until announced
(proof of concept).

Known issue: the default history only counts WON/LOST rows that have an `award_date`
(about half have none). The thirds model below uses award_date, else letting + p50 delay.

### 10.6 Monte Carlo (`scripts/montecarlo.py`)

A single backtest is one FX path, so it cannot separate skill from luck. The Monte Carlo
keeps one company's real bid stream and simulates N EUR/USD paths; **every policy runs on
the same paths** (common random numbers), so `policy - no_hedge` per path is the hedge effect.

- `PathMarket`: real ECB history before the window start, simulated after.
  `--model gbm` (zero-drift lognormal, sigma = realised vol of the 504 days before start)
  or `bootstrap` (resampled demeaned real returns). `--drift zero|carry`. Rates stay real.
- `--outcomes simulated` (default): won ~ Bernoulli(p_base) per bid and path, announced at
  the expected award date. p is calibrated by construction, so this is a proof of concept.
  `--outcomes real`: actual awards, a stress test of a mis-calibrated p.
- `summarize()`: per policy mean / std / p5 / p50 / p95 / CVaR95 / worst of the FX effect;
  hedge effect vs no_hedge with SE, std reduction, share of paths beating no_hedge, premium,
  cost, trade days. `bootstrap_ci(a, stat)` gives percentile CIs (e.g. on CVaR95).
- Outputs: `output/montecarlo/<company>_<outcomes>_<timestamp>/{paths,summary}.csv, pnl_hist.png`.
- CLI defaults: `--paths 1000 --n-fx 50 --mode event_trigger --model gbm --drift zero
  --outcomes simulated --start 2024-09-06 --end 2026-09-30`. Multiprocessing via `--workers`.

### 10.7 The thirds: train / tune / test (`scripts/winprob_model.py`)

Idea (Philipp, 2026-12-14): treat the window like a company deploying the tool.

| Third | Letting dates | Use |
|---|---|---|
| T1 | 2024-09-06 to 2025-06-25 | fit |
| T2 | 2025-06-26 to 2026-03-03 | tune (model choice, shrinkage k, ridge) |
| T3 | 2026-03-04 to 2026-09-30 | test once, frozen model |

- Cuts at equal numbers of letting days. Embargo: a label is usable only after
  `eff_award` = award_date, else letting + p50 delay.
- Models compared on T2: M0 = 1/n_bidders; M1 = current shrinkage (best k = 50 on T2);
  M2 = pooled logistic regression (numpy IRLS, ridge lambda = 100) on features known at
  letting: log bidders, log(bid / engineer estimate), maintenance flag, log amount, the
  company's own record so far. **Bid rank is not used.**
- Frozen M2, refit on T1+T2 labels known before T3: `output/thirds/winprob_model.json`.
- T3 (scored once): Brier 0.127 (logistic) vs 0.154 (current shrinkage) vs 0.150 (1/n).
  Predicted win rate 18.7% vs actual 22.0% (slightly underconfident -> under-hedging).
  Figure: `output/thirds/reliability.png`.
- **Opt-in:** `set TENDERFX_WINPROB=output\thirds\winprob_model.json` before running
  `montecarlo.py` or the GUI. Unset = default shrinkage (10.5), code path unchanged.
- Deployment test (brief F, `output/thirds/deploy_protocol.md`): `montecarlo.py --start
  2026-03-04 --end 2026-09-30 --outcomes real`, current vs logistic p on the same paths.

### 10.8 Still open

- `optimizer.py`'s module docstring still says "CVaR of home-currency profit"; read it as
  the FX P&L of 10.1.
- n_fx: `Config.n_fx = 500`, but `montecarlo.py --n-fx` defaults to 50. State which one a
  reported run used.
- Default win-probability history drops outcomes without `award_date` (10.5).
