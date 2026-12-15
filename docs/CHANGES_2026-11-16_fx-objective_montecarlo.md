# Change overview — FX-P&L objective, realistic cost inputs, Monte Carlo engine

Session date: **2026-11-16** (main chat, Claude) · Written: 2026-11-29
Supersedes the Session 22 "20% margin / N-seed stats batch" setup in
PROJECT_JOURNAL.md. Read this before touching `optimizer.py`, `backtest.py`,
`company_data.py`, `montecarlo.py` or `optimizer_app.py`.

---

## 1. Why (one paragraph)

With the 20% contract margin and CVaR measured on **total profit**, the CVaR
tail was always "bid lost, profit 0" — a hedge can only add risk there, so the
optimiser never traded (demo: 0 trade days, CVaR hold = opt = 0 for margin ≥
10%). In addition all real companies got win probability 0.5 (no pre-window
history exists), the premium budget refilled whenever a put expired, and the
"N simulations" batch only varied the optimiser's internal seed on ONE
historical FX path (all runs identical). All four are fixed below.

---

## 2. Changed defaults (`optimizer.Config`)

| field | old | new | note |
|---|---|---|---|
| `kappa` | 0.10 | **0.05** | option markup each side of mid |
| `default_margin` | 0.20 | **0.07** | heavy-highway net-margin benchmark (CFMA 2024: ~7.2%). **Reporting only** — no longer enters the optimiser |
| `vol_premium` | — | **0.01** | NEW. +1 vol pt added to realised vol when PRICING options (implied-vol proxy). Scenario dynamics keep realised vol |
| `budget_basis` | — | **"expected"** | NEW. budget base = Σ p_base·amount·F ("gross" = old behaviour) |
| `budget_window_days` | — | **365** | NEW. rolling window for premium spent |
| `stress_recompute` | — | **True** | NEW. p_low/p_high CVaR diagnostics; Monte Carlo sets False (speed) |

`SimpleStats.default_margin` → 0.07. GUI default margin field → 0.07; new GUI
field "implied-vol premium for option prices (vol pts)".

---

## 3. Behavioural changes by file

### `scripts/optimizer.py`
- **Objective (build_problem `base`)**: a won bid now contributes
  `amount_fc * (S - S_ref)` = FX P&L vs the bid-date rate (`S_ref =
  bid.spot_submit`; fallback `cost_home/amount_fc` = break-even rate, which
  reproduces the old base exactly when no spot is stored → reference gates
  unchanged). Lost bid = 0. Booked PnL (`Book.resolve_bid`) is unchanged and
  still uses `cost_home`, so the margin appears in reported PnL.
- **Option prices with vol premium**: `Market.put_formula_price(..., sigma=None)`
  now prices at `vol_ann + self.vol_premium` (new optional `sigma` override;
  same for `FakeMarket`). In the LP, `m_new` (new puts) and `mj` (sell-back)
  = scenario mean payoff + add-on `GK(σ+prem) − GK(σ)`. Add-on is 0 when
  `market.vol_premium == 0`. Execution, MTM and LP prices are consistent.
- **Premium budget**: `budget_rem = pct × (p-weighted) open volume −
  max(0, net premium paid in the last 365 days)`, net = `put_buy` − `put_sell`
  from the ledger, *including expired puts* (old version only subtracted held
  puts → budget refilled on expiry).
- **Speed**: `Market.vol_ann` memoised per date (was ~40% of runtime).
- **Robustness**: `solve_problem(solver="cuts")` falls back to the full LP
  (`rk.min_cvar_lp`) on HiGHS failure ("HiGHS Status 15 / model_status
  Unknown", seen in Monte Carlo 2025-01-08) and prints `WARN solve_problem`.
- `optimise()` skips the p_low/p_high recompute when `cfg.stress_recompute`
  is False.

### `scripts/backtest.py`
- `run_simulation` sets `market.vol_premium = cfg.vol_premium` at start.
- Summary gains `pnl_planned` (Σ assumed margin on won bids at bid-date
  rates) and `pnl_fx_effect = pnl_total − pnl_planned` (spot move bid→award
  + hedge P&L + costs). This is the headline "change in PnL" metric.
- `demo_setup(cfg=None, market=None)`: optional market (Monte Carlo passes a
  simulated path market).

### `scripts/company_data.py`
- **Win probability (walk-forward)**: for a bid let on date L:
  `p0 = 1/n_bidders` on that contract (public at bid opening),
  `w, n` = company's wins / resolved bids with `award_date < L`,
  `p = (w + k·p0)/(n + k)`, `k = PRIOR_STRENGTH = 5`; p_low/p_high = ×0.7/×1.3.
  Old prior used pre-window history, which does not exist (timeline starts
  2024-09-06) → everyone got 0.5. Check: AUSTIN BRIDGE mean p 0.145 vs
  actual 9/70 = 0.13; TEXAS MATERIALS 0.305 vs 0.23.
- Bid rank / `low_bidder_flag` is **deliberately NOT used** (low bidder wins
  3875/3886 = 99.7%, public at letting). Project framing (user decision
  2026-11-16): TxDOT is only a source of realistic bid volumes/timing; the
  model represents tenders whose award is uncertain until announced —
  state this on the slides as a proof-of-concept assumption.

### `scripts/montecarlo.py` (NEW)
Runs one company's real bid stream over N simulated EUR/USD paths, all
policies on every path (common random numbers → hedge effect per path).
- `PathMarket(Market)`: real ECB history before the window start, simulated
  after. `model="gbm"` (zero-drift lognormal, σ = realised vol of the 504 days
  before start) or `"bootstrap"` (resampled demeaned real daily returns).
  `drift="zero"` (random walk) or `"carry"` (spot drifts like the forward,
  r_USD − r_EUR from real overnight rates). Rates stay real. O(1) rolling vol.
- `outcomes="simulated"` (default): award events replaced by draws
  `won ~ Bernoulli(p_base)` per bid and path, announced at the expected award
  date → p calibrated by construction = **proof of concept**.
  `outcomes="real"`: actual awards = **stress test** for mis-calibrated p.
- `run_mc(...)` → rows (path × policy); multiprocessing (`ProcessPoolExecutor`,
  Windows-safe); failing paths are skipped and listed in `LAST_ERRORS`.
- `summarize(rows)` per policy: mean/std/p5/p50/p95/CVaR95/worst of the FX
  effect; vs `no_hedge` on the same path: hedge effect mean ± SE, std
  reduction %, CVaR gain, share of paths beating no hedge; avg premium, cost,
  trade days. `verdict()` = one presentation sentence.
- Outputs: `output/montecarlo/<company>_<outcomes>_<timestamp>/paths.csv,
  summary.csv, pnl_hist.png`.
- CLI: `python scripts/montecarlo.py --vendor "NAME" --paths 1000
  [--outcomes simulated|real] [--model gbm|bootstrap] [--drift zero|carry]
  [--n-fx 50] [--mode event_trigger] [--workers N]` (also `--random
  --min-bids 20`, `--demo`).
- Runtime: ~4.7 s per path per core for a 71-bid company (6 policies, n_fx 50).

### `scripts/optimizer_app.py`
- Setup tab: margin default 0.07, new vol-premium field; the old "Statistics
  batch" is replaced by a **Monte Carlo panel** (paths, scenarios per bucket,
  CPU workers, path model, drift, bid outcomes, Run button).
- Tab 4 renamed "Monte Carlo (FX paths)": per-policy statistics table,
  verdict line, embedded matplotlib histogram (falls back to a note), file
  location.
- Results scorecard: new row "FX effect on PnL (vs planned margin)".
- Statistics-batch seed loop now uses `dataclasses.replace(cfg, ...)` (old
  code rebuilt Config field by field and silently reset unlisted fields).
- Margin validated in [0, 1). One multi-line f-string rewritten so the file
  also compiles on Python < 3.12.
- Help text updated (objective, margin 7%, vol premium, budget, Monte Carlo,
  tab 4).

### `scripts/_test_optimizer.py`
- `base_cfg()` now sets `budget_basis="gross"` and `vol_premium=0.0`: the
  spec reference gates T1–T12 (e.g. T5b budget 0.03 = 0.3% × gross 10) were
  derived on that basis. Kappa in the fixture stays 0.10 (pinned on purpose).
  **T1–T12 all pass** after every change.

### `docs/optimizer_plan.md`
- Parameter line: `kappa = 0.05`. (Rest of the plan NOT yet updated — see §5.)

---

## 4. Results so far (GBM, zero drift, simulated outcomes)

| company (paths) | policy | std FX effect | CVaR95 | hedge effect ± 95% CI | std red. |
|---|---|---|---|---|---|
| AUSTIN BRIDGE (24) | no_hedge | 12.9M | −27.9M | — | — |
| | forward_expected | 10.9M | −23.6M | −0.35M | 15% |
| | optimiser | 10.2M | −17.3M | −1.66M ± 4.1M | 21% |
| MARTIN MARIETTA (100) | no_hedge | 170k | −333k | — | — |
| | forward_expected | 94k | −227k | −29k ± 29k | 45% |
| | optimiser | 127k | −265k | −64k ± 37k | 26% |

AUSTIN BRIDGE, real outcomes (20 paths): every hedge worsens the tail
(optimiser CVaR −15.1M vs −1.1M unhedged) because the company wins 13% of
bids by count but only 2% by volume → p-weighted hedges ~8× real exposure.

---

## 5. Known open issues (not fixed)

1. **Optimiser loses to `forward_expected` out of sample** (MARTIN MARIETTA,
   100 paths: worse CVaR, worse std, ~2× the cost). Suspects, untested:
   (a) event days bypass the gain threshold → 140 trade days vs 86;
   (b) n_fx = 50 scenarios → noisy LP optimum; (c) vol premium makes every
   put a pure cost in the GBM world; (d) myopic per-bucket CVaR vs
   whole-window evaluation.
2. `decide()`: `if event_day or gain >= ...` — gain threshold never applies
   on event days (churn).
3. `rule_50` hedges only bids with p_base > 0.5; with calibrated p (≈0.15–0.3)
   it never trades → identical to `no_hedge`.
4. Win probability ignores contract size (real-outcome failure above).
5. CVaR95 from 100 paths rests on 5 observations; no CI on CVaR / std
   reduction yet (bootstrap needed). Use ≥ 1000 paths for slides.
6. Docs lag: `tender_hedge_optimizer_spec.md` still says kappa 0.10;
   `optimizer_plan.md` does not describe the FX objective, rolling budget,
   vol premium or Monte Carlo; `decisions.md` has no entry for the
   win-probability prior or the bid-rank decision.
7. No unit tests for `montecarlo.py`, `simulate_outcomes`, the FX objective,
   the rolling budget or the vol add-on.
8. Test-run folders from 2026-11-16 in `output/montecarlo/` (`demo_*`,
   `AUSTIN_BRIDGE_*`) are scratch and can be deleted.
