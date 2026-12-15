# I2: second fresh-case run with the final model (after K and after G3 has finished)

Run in a NEW, clean WorkSwarm conversation with only the tenderfx-hedge skill loaded (same as I). Take a screenshot of the run and the result.

GOAL
Re-run the fresh case on the same new company with the project's final settings (frozen logistic win probability and the frozen policy-search rule), and compare with the first fresh run.

INPUTS
- The loaded tenderfx-hedge skill only.
- Case: RAGLE CONSTRUCTION, INC., window 2026-03-04 .. 2026-09-30, real outcomes, 100 paths, seed 20261215 (identical FX paths to the first run).
- Win probability: data/winprob_model.json. Policies: no_hedge, forward_expected, rule_50, optimiser, param_a0.5_b0.
- New output folder: fresh_case_2026-12-15_logistic/
- First run for comparison: fresh_case_2026-12-15/results.md

METHOD
1. Show the loaded skill files and the plan. Wait for approval.
2. Run checks/run_checks.py, then run_case.py with the inputs above.
3. Open results.md and verify it as in the first run (CIs present, no_hedge cost 0, inputs labelled). Then compare with the first run: no_hedge must be identical (same paths, no hedge). Report the CVaR95 change of forward_expected and optimiser between shrinkage p and logistic p.

OUTPUT
- fresh_case_2026-12-15_logistic/ with results.md, paths.csv, summary.csv and verification.md (expected vs actual, pass/fail, comparison table vs the first run).

BOUNDARIES
- Only the skill's files and the two fresh-case folders. No tuning.

CHECKS
- run_checks.py passes; no_hedge identical to the first run; for each policy, the CVaR95 gain vs no hedge with a paired CI, saying plainly whether the CI includes 0. Report the mean predicted p vs the actual win rate (5 of 73) for both models.
