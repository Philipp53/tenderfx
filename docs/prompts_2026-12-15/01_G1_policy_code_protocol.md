# G1: parametric hedge policy, regression test, protocol, pilot timing

GOAL
Add a simple parametric hedge rule ("policy search") to TenderFX so it can be tuned for whole-window CVaR95, as a remedy for the myopic optimiser objective (C's finding d). This session only builds and tests the code, writes the protocol, and times a pilot. No training runs yet.

INPUTS
- scripts/backtest.py (`baseline_trades`, `baseline_unwinds`, `POLICIES`), scripts/montecarlo.py (CLI, `run_mc`, `summarize`, `bootstrap_ci`)
- output/thirds/split.json, output/thirds/winprob_model.json, output/thirds/README.md
- output/thirds/deploy_protocol.md and output/thirds/deploy/results.md (brief F, the T3 test this extends)
- output/final_eval/results.md and output/fixes_2026-12-14/diagnosis.md (suspect d: myopic objective)

METHOD
1. In `baseline_trades`, accept policy names of the form `param_a{a}_b{b}` (for example `param_a0.75_b0.25`). For each new open bid, not yet hedged and with bucket_date > today: sell a forward on a * p_base * amount_fc, and buy a put struck at `market.forward(today, d)` on b * p_base * amount_fc. Skip zero quantities. Use the same hedge-once and unwind-on-award logic as the existing baselines (`baseline_unwinds` must handle the new names). Do not change the behaviour of any existing policy.
2. Make the montecarlo CLI `--policies` option accept these names (keep `POLICIES` as the default set).
3. Create `scripts/policy_search.py` with a helper that builds the grid names: a in {0, 0.25, 0.5, 0.75, 1.0, 1.25}, b in {0, 0.25, 0.5, 0.75, 1.0} (30 candidates).
4. Write `output/policy_search/protocol.md` BEFORE any run. It must fix:
   - Win probability: frozen logistic (`set TENDERFX_WINPROB=output\thirds\winprob_model.json`).
   - Training window: T1+T2 = 2024-09-06 .. 2026-03-03, `--outcomes real`, seed 20261116, 300 FX paths (fewer only if the pilot shows it does not fit by 13:30; cut companies before paths).
   - Training companies, rule fixed in advance: the 10 companies with the most bids in T1+T2 among those with >= 20 bids in T1 and >= 20 in T2. List them by name.
   - Score per company: CVaR95 of whole-window fx_effect divided by that company's total bid volume in the window, in EUR at the forward on the letting date. Training objective: the mean of this normalised CVaR95 across the 10 companies.
   - Cost cap: a candidate is eligible only if its mean total cost (premium + trading cost) is at most 1% of the company's probability-weighted bid volume per year (same rule as the optimiser's premium budget), on average across companies. State the exact formula.
   - Selection: the eligible candidate with the best objective. Ties within 1% of the best go to the cheaper one. Report the full grid.
   - Test (G3): T3 = 2026-03-04 .. 2026-09-30, real outcomes, seed 20261214, 300 paths, the same 3 companies as brief F (MARTIN MARIETTA, CROSS PLUS, RHINO EQUITY), policies no_hedge, forward_expected, optimiser and param(a*, b*). Paired bootstrap CIs (2000 resamples, seed 20261214) of CVaR95 differences vs forward_expected and vs optimiser.
   - The statement: "Nothing will be tuned after looking at T3."
5. Pilot: one training company, 10 paths, all 30 grid policies plus forward_expected, 6 workers. Record seconds per path.

OUTPUT
- Modified scripts/backtest.py and scripts/montecarlo.py (keep `.bak-2026-12-15` copies first), new scripts/policy_search.py
- output/policy_search/protocol.md, output/policy_search/pilot/ (run folder copy), output/policy_search/regression_check.md
- One PROJECT_JOURNAL.md entry for this session

BOUNDARIES
- Do not touch optimizer.py, company_data.py, winprob_model.py or winprob_model.json.
- Do not run anything on T3. Do not start the full training grid (that is G2).
- No changes to existing defaults. Only you write PROJECT_JOURNAL.md today (G2/G3 continue it).

CHECKS
- Regression: on MARTIN MARIETTA, T3 window, real outcomes, seed 20261214, 20 paths, logistic p: `param_a1.0_b0` must give per-path fx_effect, cost and trade_days identical to `forward_expected`, and `param_a0_b0` identical to `no_hedge`. Write the max absolute difference in regression_check.md. If not identical, stop and explain.
- Existing tests still pass (scripts/_test_fixes.py and reference_kernels.py tests).
- Final message: pilot seconds per path, projected runtime for 10 companies x 300 paths, and whether it fits before 13:30.
