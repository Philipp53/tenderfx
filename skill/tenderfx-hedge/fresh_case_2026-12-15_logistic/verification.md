# Verification — I2 logistic fresh-case run (RAGLE CONSTRUCTION, INC.)

Label: **second fresh-case run with frozen logistic win-probability model** — 2026-12-15
Runner: fx-run-exec · Seed: 20261215 · 100 Monte Carlo FX paths · Outcomes: real
Window: 2026-03-04 .. 2026-09-30 · Win-prob model: `data/winprob_model.json` (frozen logistic)
Policies: no_hedge, forward_expected, rule_50, optimiser, param_a0.5_b0
Verified by: fx-verify-analyst (independent recomputation from raw CSVs)

## 1. Acceptance checks (`python checks/run_checks.py`)

Run by the executor from the skill root; independently re-run by the verifier:

```
python checks/run_checks.py
```

Result: **SUMMARY: 20 passed, 0 failed** — exit code **0** (verified independently).
Covered: (a) reference_kernels known-answer tests T1–T6 (six-state case: forward 0, put 3.3333,
CVaR −0.0550; LP vs cuts agreement; premium-capped T1b/T5b; T6 shift invariance);
(b) six-state hand case (repo spec §16); (c) GK/Black-76 put vs Monte Carlo
(|diff| 0.000036 < 3×MC-SE 0.000657).

## 2. Case run (I2)

Executed into `fresh_case_2026-12-15_logistic/` (results.md, summary.csv, paths.csv, pnl_hist.png),
window 2026-03-04..2026-09-30, outcomes real, 100 paths, seed 20261215, policies
[no_hedge, forward_expected, rule_50, optimiser, param_a0.5_b0]. `results.md` labels the
win-probability model as `winprob_model.json` (real, frozen JSON) — the frozen logistic model,
not the walk-forward shrinkage prior used in the first run. Runtime ≈ 3.5 min of path simulation
per the run transcript (214 s for 100 paths), outputs stamped 15:27.

## 3. Verification checklist (expected vs actual + PASS/FAIL)

### (1) results.md structure: CIs present, no_hedge cost = 0, inputs labelled
- Expected: every policy CVaR95 with a 95% bootstrap CI; no_hedge mean cost exactly 0; inputs
  labelled real/synthetic.
- Actual: `results.md` table shows `CVaR95 [95% CI]` on every row (e.g. `no_hedge -826,990
  [-957,447, -606,835]`, `optimiser -2,238,058 [-2,559,774, -1,725,619]`) and states
  "CI = percentile bootstrap 95% interval (1000 resamples)". no_hedge mean cost = 0;
  `summary.csv` `cost_mean` = 0.0; `paths.csv` no_hedge `trading_cost`/`premium` = 0 on all rows.
  "Inputs (all real or synthetic as labelled)" table labels every input (company real, FX paths
  synthetic MC, interest rates real, bid outcomes real, win-probability model real frozen JSON,
  option vol real historical + fixed add-on). "no paths were skipped".
- **PASS.**

### (2) no_hedge IDENTICAL between the two runs (same seed 20261215, no hedge) — path-level
- Expected: bit-identical no_hedge results (same RNG seed ⇒ identical simulated FX paths; no
  hedge ⇒ no policy effect).
- Actual: joined `fresh_case_2026-12-15_logistic/paths.csv` vs `fresh_case_2026-12-15/paths.csv`
  on the 100 no_hedge rows (all columns: pnl, planned, fx_effect, premium, trading_cost,
  trade_days, bids_won, fx_move_pct, calib_vol): **max |first − new| = 0 across all rows/cols**;
  fx_effect and calib_vol bit-identical; no_hedge CVaR95 = −826,989.62 in both runs.
- **PASS.**

### (3) Per-policy CVaR95 gain vs no_hedge, PAIRED comparison with CI; state whether CI includes 0
- Method: on the same 100 paths, gain = CVaR95(policy) − CVaR95(no_hedge) per path-block;
  paired percentile bootstrap, resample path indices jointly, fresh `np.random.default_rng(
  seed=20261215)` per policy, 1000 resamples; point estimates equal the `summary.csv`
  `cvar_gain` column exactly. CVaR95 = skill's `montecarlo._cvar_low` (mean of worst 5%).
- Actual (computed from `paths.csv`):

| policy | gain vs no_hedge | 95% CI | CI includes 0? |
|---|---|---|---|
| forward_expected | −1,301,653 | [−1,786,793, −749,078] | **NO** (entirely below 0) |
| rule_50 | −3,532,716 | [−3,776,155, −3,244,945] | **NO** (entirely below 0) |
| optimiser | −1,411,068 | [−1,805,847, −880,934] | **NO** (entirely below 0) |
| param_a0.5_b0 | −242,232 | [−646,726, +92,661] | **YES** (includes 0) |

- Plain statement: **forward_expected, rule_50 and optimiser each make the CVaR95 tail
  significantly WORSE than no_hedge** (negative gains, CIs exclude 0). **param_a0.5_b0 is not
  significantly different from no_hedge** (its CI includes 0 — the small negative point estimate
  −242,232 is within sampling uncertainty). In this window, no evaluated hedge policy improves the
  95% tail of the FX effect on PnL.
- **PASS** (result is honestly negative for hedging; a null result is reported as such).

### (4) CVaR95 change of forward_expected and optimiser: shrinkage p (first run) → logistic p (this run)
- Expected: report the change in CVaR95 for the two p-sensitive policies.
- Actual (results.md values): forward_expected **−3,179,060 → −2,128,642 (change +1,050,418
  EUR)**; optimiser **−3,164,030 → −2,238,058 (change +925,972 EUR)**. Both tails improve by
  ≈1.0M EUR under logistic p, and hedge costs fall (forward_expected 60,259 → 37,894;
  optimiser 528,124 → 265,442). rule_50 is p-independent and unchanged (−4,359,706 both runs) —
  a natural control confirming the p-change only moves p-sensitive policies.
- **PASS.**

### (5) Calibration: mean predicted win probability vs ACTUAL win rate (5 of 73)
- Expected: report mean predicted p for BOTH models vs the actual win rate 5/73 = 0.068493.
- Actual (computed from the same window bids the run consumes, via `company_data.build_events`,
  clip [0.02, 0.98]):
  - shrinkage prior (first run): mean p_base = **0.163118** (≈2.4× the actual rate)
  - logistic model (this run): mean p_base = **0.108271** (≈1.6× the actual rate)
  - actual win rate: **0.068493** (5 of 73 window bids)
- Both models still overstate the win probability (the logistic model roughly halves the
  shrinkage overstatement but does not eliminate it — consistent with SKILL.md's documented
  "overstated win probability" failure mode, and the reason the hedged tails improve yet never
  beat no_hedge: hedging is sized from p that is still too high).
- **PASS** (reported honestly; the mismatch is a finding, not a pass of the model itself).

### (6) Comparison table vs first run
- Shared policies compared (see §4 below); param policy differs by design: first run used the
  walk-forward-tuned param_a0.75_b0.25, this run the frozen param_a0.5_b0 — noted, not a failure.
- **PASS.**

## 4. Comparison table — first run (shrinkage p) vs I2 (frozen logistic p)

| policy | first CVaR95 | I2 CVaR95 | Δ (I2 − first) | first cost | I2 cost |
|---|---|---|---|---|---|
| no_hedge | −826,990 | −826,990 | 0 | 0 | 0 |
| forward_expected | −3,179,060 | −2,128,642 | **+1,050,418** | 60,259 | 37,894 |
| rule_50 | −4,359,706 | −4,359,706 | 0 | 4,478,971 | 4,478,971 |
| optimiser | −3,164,030 | −2,238,058 | **+925,972** | 528,124 | 265,442 |
| param_a0.75_b0.25 (first only) | −2,652,454 | — | — | 411,376 | — |
| param_a0.5_b0 (I2 only) | — | −1,069,222 | — | — | 18,947 |

Cost = mean hedge cost (forward + option premiums) per path, EUR.

## 5. Headline conclusions

- Checks: **20/20 pass**; results.md structure correct; **no_hedge bit-identical** across runs.
- With frozen logistic p, forward_expected and optimiser CVaR95 tails improve by ≈1.0M EUR vs the
  shrinkage run, but **all three p-driven or full hedging policies still make the tail
  significantly worse than no_hedge** (CIs exclude 0); **param_a0.5_b0 is statistically
  indistinguishable from no_hedge** (CI includes 0).
- Calibration: shrinkage mean predicted 0.163 vs actual 0.068 (≈2.4×); logistic mean predicted
  0.108 vs actual 0.068 (≈1.6×). The logistic model reduces the overstatement but remains
  overconfident — hedging still cannot be recommended for this company/window on tail-of-FX-effect
  grounds.

## 6. Constraints honoured

- Only the skill's files and the two fresh-case folders were read/written (verification.md
  authored here; no tuning, no other writes).
- All numbers above recomputed from the raw CSVs (`paths.csv`, `summary.csv`) and `results.md`;
  gain CIs recomputed with a documented paired percentile bootstrap (seed 20261215, 1000
  resamples) using the skill's own `montecarlo._cvar_low`; nothing fabricated.
- A failing/non-significant result is reported as such (param_a0.5_b0 CI includes 0; both models
  remain miscalibrated).
