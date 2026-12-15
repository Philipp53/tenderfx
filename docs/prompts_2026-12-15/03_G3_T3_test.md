# G3: one-shot T3 test of the frozen policy (a*, b*)

GOAL
Test the frozen parametric policy once on the test third T3 with real outcomes, and compare it with the optimiser, forward_expected and no_hedge on the same paths as brief F.

INPUTS
- output/policy_search/protocol.md ("Frozen choice" section gives a*, b*; the test section fixes everything else)
- output/thirds/deploy/results.md and scripts/deploy_analysis.py (brief F; reuse its CVaR and paired bootstrap code)

METHOD
1. `set TENDERFX_WINPROB=output\thirds\winprob_model.json`.
2. For MARTIN MARIETTA MATERIALS, INC., CROSS PLUS CONSTRUCTION, LLC and RHINO EQUITY LLC: montecarlo.py on 2026-03-04 .. 2026-09-30, `--outcomes real`, seed 20261214, 300 paths, `--workers 6`, policies no_hedge, forward_expected, optimiser, param_a{a*}_b{b*}. Copy each run to output/policy_search/test/<company>/.
3. Check that no_hedge, forward_expected and optimiser reproduce brief F's logistic-variant numbers (same seed). If they do, you may skip re-running the optimiser in a later rerun, but say so.
4. Cost-allowance caveat (must be in results.md): the training cost cap (1% of probability-weighted bid volume per year) is NOT the optimiser's budget. The optimiser may spend 1% of the volume that is open at the time, per rolling 365 days, and the book turns over about 8-10 times a year, so its allowance is roughly 0.1% of annual bid volume: about 8-10x tighter. For each company, report each policy's gross cost (trading_cost, which already includes premium; do not add premium again) and premium as a share of (a) probability-weighted bid volume per year and (b) the optimiser's actual rolling budget. State whether param(a*, b*) would have fitted inside the optimiser's budget. If it would not, write plainly that the parametric rule had a larger option allowance than the optimiser, so the comparison is not like for like on cost.
5. Write scripts/policy_search_test.py (based on deploy_analysis.py): per company, fx_mean, std, CVaR95 [CI], cost, trade days, and paired CVaR95 differences param minus forward_expected and param minus optimiser with 95% CIs (2000 resamples, seed 20261214).

OUTPUT
- output/policy_search/test/results.md, results_summary.csv
- output/policy_search/test/cost_vs_cvar.png: per company, CVaR95 (y) against mean cost (x) for the 4 policies, with CI bars
- One PROJECT_JOURNAL.md entry; a short block for report/numbers.md (rows marked FINAL, with source paths) in your final message

BOUNDARIES
- Run T3 once. No re-tuning, no other (a, b) on T3, no extra companies chosen after seeing results.
- Do not edit optimizer.py, company_data.py, winprob files, or anything in output/thirds/.

CHECKS
- Reproduction check of F's numbers (step 3), written in results.md.
- State plainly for each company whether each CI includes 0.
- results.md contains the cost-allowance caveat from step 4.
- Final message: one sentence per company in the form "On T3, the tuned rule changes CVaR95 by X [CI] vs forward_expected and by Y [CI] vs the optimiser, at cost Z."
