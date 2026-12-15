# Hand-off brief F: "thirds" deployment test (runs in parallel with A and E)

**Context:** Philipp's idea is to treat the
data like a company deploying the tool: T1 = training, T2 = tuning, T3 = test.
The win-probability part is already done. Read `output/thirds/README.md`, `split.json`
and `scores.csv` first. Do NOT re-fit or change `scripts/winprob_model.py` or
`output/thirds/winprob_model.json`: the model is frozen and T3 has already been scored once.

Your job is the **hedging** test on T3 with **real outcomes**: does a better win
probability make the hedge better when the company actually goes live?

## Rules
- Do not edit `optimizer.py`, `backtest.py`, `montecarlo.py` or `company_data.py`.
  Agents A/E own them. The model is switched on only by an environment variable:
  `TENDERFX_WINPROB=output\thirds\winprob_model.json` (unset = current shrinkage).
- No parameter tuning on T3. Use current defaults, the same as brief E (if E's
  `output/final_eval/protocol.md` exists and fixes n_fx, use that n_fx and say so).
- CPU: agent E has priority. Use `--workers 2` at most.
- Do not write to `PROJECT_JOURNAL.md`. Put your summary in your final message.

## Protocol (write `output/thirds/deploy_protocol.md` BEFORE any run)
- Window: T3 = `--start 2026-03-04 --end 2026-09-30`, `--outcomes real`.
- Companies (rule fixed in advance): MARTIN MARIETTA MATERIALS, INC. plus the two
  companies with the most T1 bids among those with >= 20 bids in every third
  and 40-90 bids in T3 (`per_company_T3.csv` / timeline). Name them in the protocol.
- Two variants per company, **same seed** (20261214) so FX paths are paired:
  `current` (env var unset) and `logistic` (env var set).
- Paths: 30-path pilot first to time it. Then 300 per variant, or as many as fit
  before 20:00 UTC+8. Cut companies before paths.

## Commands (Windows cmd, from Final_Project)
```
set TENDERFX_WINPROB=
python scripts/montecarlo.py --vendor "MARTIN MARIETTA MATERIALS, INC." --start 2026-03-04 --end 2026-09-30 --outcomes real --paths 300 --workers 2 --seed 20261214
set TENDERFX_WINPROB=output\thirds\winprob_model.json
python scripts/montecarlo.py --vendor "MARTIN MARIETTA MATERIALS, INC." --start 2026-03-04 --end 2026-09-30 --outcomes real --paths 300 --workers 2 --seed 20261214
```
Each run writes to `output/montecarlo/<vendor>_real_<time>/`. Copy each into
`output/thirds/deploy/<company>_<variant>/` (copy, don't move).

## Deliverables
- `output/thirds/deploy/results.md`: per company and variant: fx_mean, std, CVaR95,
  hedge effect vs no_hedge with 95% CI, and std reduction for optimiser,
  forward_expected and rule_50. Then the paired difference logistic minus current
  for the optimiser's fx_effect (same paths), with a `montecarlo.bootstrap_ci` CI
  on CVaR95 and on the mean.
- One figure `output/thirds/deploy/deploy_cvar.png`: CVaR95 per policy, current vs
  logistic, one panel per company, with CI bars.
- Final message: a headline table plus one sentence: "With real outcomes in the
  test third, the logistic win probability changes the optimiser's CVaR95 by X
  (CI ...)". Say plainly if the CI includes 0.
