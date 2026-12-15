---
name: tenderfx-hedge
description: Hedge USD/EUR FX exposure on won construction bids with CVaR-optimised forwards and options, backtested by Monte Carlo over real TxDOT lettings or simulated outcomes.
---

# TenderFX Hedge — Regular Skill

## Scope

**User:** treasury analyst at a heavy-civil construction contractor bidding on TxDOT lettings (US state-funded highway/bridge projects with costs or revenues exposed to the USD/EUR rate).

**Decision supported:** whether to hedge, and how — which FX hedging policy (no hedge, forwards, options, or a rule/optimiser combination) to apply to the FX exposure of won USD/EUR bids, given a rolling premium budget and a risk appetite expressed as 95% CVaR (Conditional Value-at-Risk).

**What the skill does:** from a company's bid history (or a synthetic demo book), it simulates FX rate paths (GBM or bootstrap, calibrated to ECB reference rates), marks each bid's FX P&L at award/settlement using a union market calendar (ECB ESTR + FRED SOFR), applies one or more hedging policies, and reports per-policy CVaR95 with bootstrap confidence intervals, hedge cost, trade days, and the recommended hedge positions. The CVaR objective and the pricing engine are independently verified by known-answer kernel tests.

## Inputs

| Input | How it is supplied | Default |
|---|---|---|
| Company name as it appears in `data/tender_timeline.csv` | `--company "MARTIN MARIETTA MATERIALS, INC."` (`--vendor` accepted as an alias) | required (no default) |
| Window start / end | `--start` / `--end` (ISO dates) | `2024-09-06` / `2026-09-30` |
| Outcomes: real or simulated | `--outcomes real` or `--outcomes simulated` | `simulated` |
| Number of Monte Carlo paths | `--paths` | `1000` (demo: `500`) |
| Win-probability model (optional) | `--winprob` or env `TENDERFX_WINPROB` | `data/winprob_model.json` (frozen logistic model); `--winprob none` selects the walk-forward shrinkage fallback |
| Policies to evaluate | `--policies` (comma list; accepts `param_a{a}_b{b}` names) | `no_hedge, forward_expected, rule_50, optimiser, param_a0.5_b0` (frozen rule) |
| Random seed | `--seed` | `20261116` |

**Shipped data files** (loaders expect these exact names under `data/`): `eurofxref-hist.csv`, `ECB Data Portal_20261110122907.csv`, `SOFR_full_2026-11-11.csv`, `tender_timeline.csv` (full public dataset, all bidders of every contract), `timing_distribution.csv`, and optional `winprob_model.json`. See `DATA.md` for sources, licensing and how to acquire more.

## Outputs

- `output/montecarlo/<COMPANY>_<seed>_<timestamp>/summary.csv` — per policy: path mean, FX mean/std/quantiles, CVaR95, worst case, premium & cost, trade days, hedge effect vs `no_hedge`.
- `output/montecarlo/<COMPANY>_<seed>_<timestamp>/paths.csv` — per-path FX P&L for every policy (drives the bootstrap CIs).
- `output/montecarlo/<COMPANY>_<seed>_<timestamp>/pnl_hist.png` — FX P&L histogram.
- `results.md` — formatted report: per-policy table with **CVaR95 [95% CI]**, **cost**, **trade days**, and the **hedge positions** (forward/option quantities) for the recommended policy.

## Step-by-step procedure

1. **Load the skill** in a fresh JiuwenSwarm/WorkSwarm conversation and open the skill directory (paths below are relative to `skill/tenderfx-hedge/`).
2. **Run the checks** (fast, no data beyond the shipped set):
   `python checks/run_checks.py`
   This asserts the known-answer kernel tests T1–T6 (six-state case, Black-76 put, LP-vs-cuts agreement) and executes a small fresh demo run. All must PASS before a case run.
3. **Choose a case.** For a zero-data demo: synthetic 3-bid book. For a real case: pick a vendor that exists in `data/tender_timeline.csv` (e.g. `MARTIN MARIETTA MATERIALS, INC.`, `CROSS PLUS CONSTRUCTION, LLC`, `RHINO EQUITY, LLC`).
4. **Run the case** through the single entry point:
   - Demo (synthetic, zero data): `python scripts/run_case.py --demo --paths 500`
   - Real case: `python scripts/run_case.py --company "MARTIN MARIETTA MATERIALS, INC." --outcomes real --paths 500 --start 2026-03-04 --end 2026-09-30`
   Add `--policies no_hedge,forward_expected,optimiser` to restrict policies, `--seed <int>` for reproducibility, and `--winprob <path>` to point at a different win-probability model (default `data/winprob_model.json`, the frozen logistic model; `--winprob none` switches to the walk-forward shrinkage fallback; env `TENDERFX_WINPROB` overrides the default path).
5. **Read the report** `results.md`: compare CVaR95 [CI] and cost across policies; the recommended policy minimises CVaR95 within the premium budget while keeping cost and trade days reasonable. `summary.csv` holds the machine-readable numbers behind the table.
6. **Verify the important result independently** (see Checks): the optimiser's decision on a small hand-solvable case equals the LP/kernel reference to 1e-4, and a paired bootstrap CI around CVaR95 gain is reported rather than a single point estimate.

## Checks

- `checks/run_checks.py` — known-answer tests from `tender_hedge_optimizer_spec.md` §16 (six-state case T1: bid 10, cost 9.6, win prob 0.4, rates 0.94/1.00/1.06 with probs 0.25/0.5/0.25 → forward 0, put 3.3333, CVaR −0.0550; plus T1b/T2/T3/T4/T5/T5b/T6) and a fresh demo run. Every run must exit PASS.
- **Reference kernels** (`reference_kernels.py`): `min_cvar_lp` (Rockafellar–Uryasev LP) vs `min_cvar_cuts` (production solver) agree to 1e-6 on the test table; the six-state CVaR is verified by exact probability-weighted tail mean (atom-aware), not an approximate quantile shortcut.
- **Bootstrap CIs**: CVaR95 is reported with percentile-bootstrap 95% CIs (paired by path across policies); a single number without an interval is a red flag.
- **Load check**: `data/tender_timeline.csv` must load with `csv.DictReader` (`encoding="utf-8"`) and contain the chosen vendor; `data/timing_distribution.csv` must contain the `ALL` row (p50 delay = 35 days).

## Failure handling

- **Vendor not found** in the timeline → error lists the closest vendor names; either choose one of them or extend the timeline with refreshed lettings (see `DATA.md`) and re-run. The demo book never fails on data.
- **Dates out of range** → data requested after `today` raises an error (kernel test T10); keep `--end` within the shipped window `2024-09-06..2026-09-30`.
- **Missing dependency** → install `numpy` and `scipy` (core); `matplotlib` is needed only for `pnl_hist.png`; `pandas`/`openpyxl` only for optional stats tools. Tested on Python 3.14.
- **CLI default mismatch (known)**: `--n-fx` defaults to 50 while the engine config defaults to 500 — results are comparable within a run (all policies share the same FX paths); state the chosen value in the report.
- **Known failure mode (overstated win probability)**: if the win-probability model overstates `p` — e.g. the walk-forward shrinkage prior applied to a company with a low real win rate — every hedge (forward_expected, rule_50, optimiser, parametric rules) hedges too much and makes the tail *worse* than no_hedge. First fresh-case evidence (RAGLE CONSTRUCTION, INC., 2026-12-15, shrinkage prior, `fresh_case_2026-12-15/verification.md`): **forward_expected CVaR95 −3.18m EUR vs no_hedge −0.83m EUR**. Prefer the frozen model (`data/winprob_model.json`, the default) unless the shrinkage prior is known to fit the company.
- **No live data**: the shipped set is a snapshot; rates/term structure are not refreshed automatically. For current data, re-download per `DATA.md`.

## Limitations

- **Full data**: `data/tender_timeline.csv` ships the full public dataset — every bidder of every contract (18,835 rows, letting window 2024-09-06..2026-11-05).
- **Excluded data**: the 512 MB `Bid_Tabulations` archive, 815 MB paid Databento feed, CME 6E option/futures chains, Bloomberg exports and any `.env`/API keys are NOT shipped (see `DATA.md` NOTICE). Implied-vol and real-IC features that depend on them are disabled by default.
- **Simplified modelling**: outcomes are event-triggered on award; CENSORED/UNMATCHED bids stay open (conservative roll). One FX rate per day; intraday and basis risk are out of scope.
- **Win-probability**: the default is the frozen logistic model (`data/winprob_model.json`, thirds split of the shipped period); `--winprob none` opts into the walk-forward shrinkage prior. No parameter tuning is performed on test companies.
- **Not investment advice**: the output is a decision-support backtest, not a live trading system; premium budgets and risk limits must be set by the user's treasury policy.

## Attribution & license

ECB reference rates (free, attribution expected), FRED/US Government (public domain), TxDOT bid tabulations (public data). See `DATA.md` and the repository `LICENSE` (MIT). Skill and scripts authored for the HKUST "Finance with AI Agents" course; see repository `README.md` for the openJiuwen link.
