# tenderfx-hedge — FX hedging decision support for construction bidders

**Finance user, task, and supported scope:** A treasury analyst at a heavy-civil construction contractor bidding on TxDOT (Texas DOT) lettings wants to know whether — and how — to hedge the USD/EUR FX exposure of won bids. This skill backtests hedging policies (no hedge, full/expected forwards, options, 50% rule, CVaR-optimised) on FX P&L of won bids, and reports per-policy CVaR95 with bootstrap confidence intervals, cost, trade days and hedge positions. Scope: one company per run, a configurable window (default `2024-09-06..2026-09-30`), real or simulated award outcomes, and a configurable number of Monte Carlo paths.

**Required software/model access and tested versions:** Python 3.10+ (tested on 3.14), `numpy`, `scipy` (core). `matplotlib` only if you want the P&L histogram. The six-state and Black-76 reference kernels run without any data.

**Input files/fields, units, sources, and data-access instructions:** Everything the core run needs ships under `data/` with the exact names the loaders expect — `eurofxref-hist.csv` (daily ECB reference rates, USD per EUR), `ECB Data Portal_20261110122907.csv` (ESTR overnight rates), `SOFR_full_2026-11-11.csv` (FRED SOFR), `tender_timeline.csv` (full public TxDOT-derived bid timeline, all bidders of every contract; vendor names as they appear in the file, e.g. `MARTIN MARIETTA MATERIALS, INC.`), `timing_distribution.csv` (award-delay stats). Optional win-probability model: `winprob_model.json`. All amounts are in USD or EUR as labelled; see `DATA.md` for sources, licensing and how to acquire the full/larger datasets.

**How to start — exact command or skill invocation:** From the skill directory (or with the skill loaded as `tenderfx-hedge`):

```bash
# 1. verify the package (kernel tests + a fresh demo run)
python checks/run_checks.py

# 2a. zero-data demo (synthetic 3-bid book, 500 paths)
python scripts/run_case.py --demo --paths 500

# 2b. real-data case (shipped full timeline, real outcomes)
python scripts/run_case.py --company "MARTIN MARIETTA MATERIALS, INC." \
    --outcomes real --paths 500 --start 2026-03-04 --end 2026-09-30
# (--company also accepts --vendor as an alias; --winprob defaults to
# data/winprob_model.json, the frozen logistic model; --winprob none selects
# the walk-forward shrinkage fallback; default policies = no_hedge,
# forward_expected, rule_50, optimiser, param_a0.5_b0)
```

**One small example and its expected checks:** `python scripts/run_case.py --demo --paths 500` writes `output/montecarlo/<BOOK>_simulated_<seed>_<ts>/summary.csv` and `results.md`. Expected: `no_hedge` has zero cost and zero trade days; `forward_full` hedges the full notional with the largest cost; the `optimiser` policy produces a CVaR95 no worse than `no_hedge` within the premium budget, with a bootstrap CI reported. Independently, `checks/run_checks.py` must print PASS for the six-state kernel case (forward 0, put 3.3333, CVaR −0.0550) and the Black-76 put price (0.0159566).

**Output files and what they mean:** `results.md` — human-readable per-policy table (mean, std, CVaR95 [CI], CVaR gain vs `no_hedge`, cost, trade days, hedge positions). `summary.csv` — same numbers, machine-readable. `paths.csv` — per-path FX P&L for every policy (feeds the bootstrap CIs). `pnl_hist.png` — FX P&L histogram (requires matplotlib).

**How to verify/reproduce the important result:** (1) `python checks/run_checks.py` runs the known-answer tests (T1–T6 from `tender_hedge_optimizer_spec.md` §16) and a fresh demo run. (2) Re-run with a fixed `--seed` and compare the CVaR95 numbers in `summary.csv`/`results.md`. (3) The optimiser's decision on a small hand-solvable case matches the LP/kernel reference to 1e-4 — this is the independent check of the core claim.

**Known failures and limitations:** the shipped timeline is the full public dataset (18,835 rows, every bidder of every contract) — see `DATA.md` for the letting window and how to acquire refreshed or longer data. Implied-vol and real-IC features are disabled by default because CME/Databento/Bloomberg data are excluded. The `--n-fx` CLI default (50) differs from the engine config default (500) — results are still comparable within a run because all policies share the same FX paths. Outcomes are simplified to event-triggered award; CENSORED/UNMATCHED bids are rolled conservatively. No live data refresh; no intraday modelling.

**Known failure mode (overstated win probability):** when the win-probability model overstates `p` — e.g. the walk-forward shrinkage prior applied to a company with a low real win rate — every hedge makes the tail worse than `no_hedge`. First fresh-case evidence (RAGLE CONSTRUCTION, INC., 2026-12-15, shrinkage prior, `fresh_case_2026-12-15/verification.md`): **forward_expected CVaR95 −3.18m EUR vs no_hedge −0.83m EUR**. Prefer the frozen model (default `data/winprob_model.json`); pass `--winprob none` only when the shrinkage prior is known to fit the company.

**Reused work, AI assistance, license, and attribution:** ECB reference rates (free, attribution expected), FRED / US Government (public domain), TxDOT bid tabulations (public data). No paid data is shipped. Licensed under MIT (see repository `LICENSE`). Substantial AI assistance was used in building this project; see the course report.

**openJiuwen GitHub link; public project version:** https://github.com/openJiuwen-ai/jiuwenswarm — this skill is part of a course project packaged for reuse; see the repository root `README.md` for the public repository and exact commit.
