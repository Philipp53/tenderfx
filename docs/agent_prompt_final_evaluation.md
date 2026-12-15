# Hand-off brief E: final evaluation run (start ONLY after agent C reports done)

**Context:** this run produces the FINAL
numbers. Agent C fixed optimizer bugs and added a bootstrap helper; read C's
`output/fixes_2026-12-14/diagnosis.md` and C's journal entry first.

## Protocol (fix it before running, and write it down first)

Write `output/final_eval/protocol.md` **before** any run: companies, policies,
paths, seeds, metrics, CI method. Do not change it after seeing results. If you
must change it, keep the original and log why.

- Policies: no_hedge, forward_full, forward_expected, option_full, rule_50, optimiser.
- Companies: MARTIN MARIETTA (main case) + at least 2 more with enough bids
  (pick by bid count from `output/company_contract_counts.csv`, rule stated in advance).
- Monte Carlo: >= 1000 FX paths per company, fixed seeds, same paths for all policies.
- Metrics: mean P&L, std, CVaR95, total cost (premium + transaction costs), trade days;
  95% bootstrap CIs for CVaR95 and for the CVaR/std **difference** versus no_hedge and
  versus forward_expected (paired across paths).
- Also run the real-history walk-forward backtest over the locked window for the same companies.
- Vol input: the existing proxy (`vol_ann + vol_premium`). If agent A has finished the
  `cme_black76` source AND the user approves wiring the seam, run one extra
  sensitivity variant with real IV. Otherwise state "proxy vol" in every output.
- Parameters: current defaults. No tuning.

## Runtime

Estimate runtime with a 50-path pilot first. If the full plan doesn't fit by
**Monday 2026-12-14 22:00 UTC+8**, cut companies before paths, and report the cut.

## Deliverables in `output/final_eval/`

`protocol.md`, raw per-path CSVs, `results_summary.csv` (tidy: company,
policy, metric, value, ci_lo, ci_hi), `results.md` with tables, plus a note to
agent D's `report/figures/make_figures.py` input format (read it; produce matching files).
Do not edit `report/` yourself. Final message: headline table + whether the
optimizer beats each baseline with CI, plus anything that surprised you.

## Addendum (2026-12-14, after agent C): scenario count n_fx

C found that n_fx 50 -> 200 was the only change that closed the CVaR95 gap to
forward_expected (single run, 100 paths, MARTIN MARIETTA). n_fx is the number of
scenarios in the sample-average CVaR LP, so it sets how accurately the LP
approximates the true objective. It is not a model parameter. But it was chosen
**after** seeing results, so it has to be handled openly:

1. **Convergence check first (before the main run, written into protocol.md):**
   on 3-5 decision dates of MARTIN MARIETTA, solve with n_fx = 50, 100, 200, 400
   using different scenario seeds. Measure how much the **decision**
   (forward and put notionals) and the optimal CVaR value vary across seeds. Choose
   the smallest n_fx at which the decisions are stable (for example, notional
   dispersion < 5% of open volume). This criterion looks only at the
   optimizer's own in-sample stability, never at backtest P&L.
2. **Main run with the chosen n_fx.** Also report the n_fx = 50 default as a
   row, so the report shows both.
3. **Claim nothing without CIs.** CVaR95 from 100 paths rests on 5 observations;
   C's -222k vs -227k is very likely inside the noise. Use >= 1000 paths and
   paired bootstrap CIs on the difference before writing "beats".
4. **Runtime:** n_fx 200-400 makes the LP larger. Time it in the 50-path pilot and
   cut companies before cutting paths or n_fx.

Also record C's finding (d) in results.md as a structural limitation: the
optimizer minimises the CVaR of the open book on each decision date (myopic),
while the evaluation scores realised FX P&L over the whole window. This
mismatch explains part of the gap and belongs in the report's limitations.

## Addendum 2 (2026-12-14 13:40 UTC+8): real-IV variant APPROVED by Philipp

Philipp approved exactly **one** extra sensitivity variant with real implied vol.
Agent A's seam already exists (`Config.iv_source`, default "none"; registry in
`scripts/iv_sources.py`, source `cme_black76` reads the newest
`output/iv_termstructure_*.csv`). Do not edit optimizer.py / iv_* files.

- Variant: `Config(..., iv_source="cme_black76")`, everything else identical to the
  main run (same companies, n_fx, seeds, paths). `vol_premium` is ignored where IV
  exists (seam falls back to realised + vol_premium only on dates without IV).
- The `montecarlo.py` CLI has no `--iv-source` flag. Either add a small flag that
  only passes `iv_source` into `o.Config(...)` (default "none", nothing else
  changes), or call `run_mc` from a tiny driver script in `output/final_eval/`.
- Record the pricing-vol tally (`pricing_vol_tally` from `backtest.run_simulation`)
  so the report can say what share of put prices used real IV vs the fallback.
- Interpretation (put in results.md): in the Monte Carlo the FX path is simulated
  but the IV is the historical market IV for that date, so this variant answers
  "what if puts are priced at real market IV instead of the proxy". CORRECTED
  14:20: real 30d ATM IV is on average only ~0.4 vol pt above 60d realised
  (quarterly means 5.5-9.6%), i.e. slightly BELOW the proxy realised+1pt, so
  expect a small effect (A's G7 demo: mean sigma 6.61% IV vs 6.86% proxy).
  Report it as a sensitivity row, not as the headline.
- If runtime is short: run the IV variant for MARTIN MARIETTA only, after the main run.
- Also note: the "thirds" deployment test (brief F, `docs/agent_prompt_thirds_deploy_test.md`)
  runs in parallel with at most 2 workers. Leave `TENDERFX_WINPROB` unset in your shell.
- UPDATE 14:55: `iv_sources.py` now applies `qc_filter` to the cme_black76 term
  structure (>= 10 strikes, >= 7 days to expiry, IV 1-30%; 10,902 of 14,775 rows
  kept). Before this, ~7% of rows were garbage (IV 0.02%-240%). Run the real-IV
  variant only with this version; if you already ran it, rerun it.
  30d IV now: mean 6.9%, IV - realised60 mean +0.08 pts (output/iv_compare/summary.txt).
