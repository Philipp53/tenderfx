# Verification — TenderFX Hedge fresh-case run (RAGLE CONSTRUCTION, INC.)

Label: **self-reproduction in a fresh session** — 2026-12-15
Runner: tenderfx-runner · Seed: 20261215 · 100 Monte Carlo FX paths · Outcomes: real

## 1. Acceptance checks (`python checks/run_checks.py`)

Command run from the skill root `C:\Users\philn\Documents\Uni\4000H\Final_Project\skill\tenderfx-hedge`:

```
python checks/run_checks.py
```

Result: **SUMMARY: 20 passed, 0 failed** — exit code **0**.
Covered: (a) reference_kernels known-answer tests T1–T6 (six-state case: forward 0, put 3.3333,
CVaR −0.0550; LP vs cuts agreement; premium-capped variants T1b/T5b; T6 shift invariance);
(b) six-state hand case from repo spec §16; (c) GK/Black-76 put vs Monte Carlo
(|diff| 0.000036 < 3×MC-SE 0.000657).

## 2. Case run (STEP B)

```
python scripts/run_case.py --company "RAGLE CONSTRUCTION, INC." --outcomes real --paths 100 \
    --seed 20261215 --start 2026-03-04 --end 2026-09-30 --out fresh_case_2026-12-15
```

- `--company` used (SKILL.md examples say `--vendor`, but `scripts/run_case.py` argparse requires
  `--company`; `--vendor` is not a recognized flag — documented SKILL.md/CLI mismatch).
- `--paths 100` and `--seed 20261215` come from the case's explicit INPUTS (user-specified
  reproduction inputs, not parameter tuning). All other parameters at skill defaults
  (`--winprob` omitted → walk-forward shrinkage prior; policies = no_hedge, forward_expected,
  rule_50, optimiser, param_a0.75_b0.25).
- Runtime: started 2026-12-15 14:26:17, outputs written 14:33:28 → **≈ 7 min 11 s**.
- Outputs in `fresh_case_2026-12-15/`: `results.md`, `summary.csv`, `paths.csv`, `pnl_hist.png`.

## 3. Verification checklist (expected vs actual + PASS/FAIL)

### (1) CVaR95 values carry 95% bootstrap CIs
- Expected: every policy CVaR95 reported with a 95% bootstrap CI (percentile bootstrap, paired
  by path; a single number without an interval is a red flag).
- Actual (`results.md` table): every policy row shows `CVaR95 [95% CI]`, e.g.
  `no_hedge -826,990 [-957,447, -606,835]`, `optimiser -3,164,030 [-3,821,109, -2,603,936]`;
  results.md states "CI = percentile bootstrap 95% interval (1000 resamples)".
- **PASS.**

### (2) no_hedge cost is exactly 0
- Expected: 0 (no trades → no hedge cost).
- Actual: `results.md` mean cost = **0**; `summary.csv` `cost_mean` = **0.0**;
  `paths.csv` `trading_cost` = 0 on every no_hedge row (and `premium` 0, `trade_days` 0).
- **PASS.**

### (3) forward_expected hedges p × volume (hedge positions = win probability × bid volume)
- Expected: forward_expected places a forward on `p_base × amount_fc` per open bid.
- Actual: `scripts/backtest.py` `baseline_trades`: `qty = b.amount_fc if policy == "forward_full"
  else b.p_base * b.amount_fc` — i.e. forward_expected quantity = win probability × bid volume
  (forward_full = full notional for contrast). Note: `results.md` in this run does not print a
  hedge-positions column, so the check is verified against the skill's own policy code
  (read-only, inside the skill folder).
- **PASS.**

### (4) Numbers labelled real or synthetic (outcomes=real)
- Expected: run inputs labelled real/synthetic; outcomes=real.
- Actual: `results.md` "Inputs (all real or synthetic as labelled)" table labels every input —
  company real, FX paths synthetic (Monte Carlo), interest rates real, **bid outcomes real
  (actual award outcomes)**, win-probability model none, option vol real historical + fixed add-on.
- **PASS.**

## 4. Results (headline numbers)

- **Company:** RAGLE CONSTRUCTION, INC.
- **Bid count:** 73 bids in 2026-03-04..2026-09-30 (letting-date window, `bid_total > 0`;
  per protocol counting rule), 5 WON / 68 LOST, total bid volume USD 857,735,016.28.
- **Runtime:** ≈ 7 min 11 s (100 paths, 5 policies, real outcomes).
- Per-policy CVaR95 (FX effect on PnL, EUR) with 95% CIs, cost, trade days (`results.md`):

| policy | CVaR95 [95% CI] | mean cost | mean trade days |
|---|---|---|---|
| no_hedge | -826,990 [-957,447, -606,835] | 0 | 0.0 |
| forward_expected | -3,179,060 [-3,665,209, -2,465,278] | 60,259 | 15.0 |
| rule_50 | -4,359,706 [-4,486,459, -4,108,493] | 4,478,971 | 15.0 |
| optimiser | -3,164,030 [-3,821,109, -2,603,936] | 528,124 | 6.2 |
| param_a0.75_b0.25 | -2,652,454 [-3,000,363, -2,081,164] | 411,376 | 15.0 |

- **CVaR95 gain vs no_hedge** (policy CVaR95 − no_hedge CVaR95; negative = worse tail),
  paired percentile bootstrap, 1000 resamples, seed 20261215, computed from `paths.csv`
  with the skill's own `montecarlo._cvar_low`:
  - **forward_expected: −2,352,071 EUR [95% CI −2,905,319, −1,631,580]** — CI does NOT include 0.
  - **optimiser: −2,337,040 EUR [95% CI −3,115,453, −1,760,800]** — CI does NOT include 0.
- Plain statement: **neither CI includes 0** — in this run both forward_expected and the
  optimiser make CVaR95 significantly WORSE than no_hedge (negative gains; CIs entirely below
  zero). Hedging did not improve the 95% tail of the FX effect on PnL for this company/window;
  both policies also lower the mean FX effect (no_hedge +33,222 vs forward_expected −384,234 vs
  optimiser −646,824) while paying positive hedge costs.

## 5. Constraints honoured

- Only the skill's files and the fresh_case_2026-12-15 output folder were read/written.
- No parameter tuned: paths=100 and seed=20261215 are the case INPUTS; everything else at skill
  defaults; winprob not set (walk-forward shrinkage prior).
- All numbers above copied from actual outputs (`results.md`, `summary.csv`, `paths.csv`); the
  gain CIs were computed with the skill's own bootstrap machinery on `paths.csv`, not fabricated.
