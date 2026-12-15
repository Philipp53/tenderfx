# TenderFX hedge analysis: RAGLE CONSTRUCTION, INC.

Generated 2026-12-15 15:27 | seed 20261215 | 100 Monte Carlo FX paths

## Inputs (all real or synthetic as labelled)

| input | value | type |
|---|---|---|
| company | RAGLE CONSTRUCTION, INC. | real (data/tender_timeline.csv) |
| window | 2026-03-04 .. 2026-09-30 | real (user-specified; FX data covers 1999-01-04 .. 2026-11-09) |
| FX paths | gbm, calibrated on real EUR/USD history up to 2026-03-04 (100 paths) | synthetic (Monte Carlo) |
| interest rates | ESTR / SOFR from shipped data | real (historical) |
| bid outcomes | real (actual award outcomes) | real |
| win-probability model | winprob_model.json | real (frozen JSON) |
| option pricing vol | realised vol + 0.01 vol-pt premium (proxy, iv_source=none) | real historical + fixed add-on |
| policies | no_hedge, forward_expected, rule_50, optimiser, param_a0.5_b0 | n/a |

## Results (FX effect on PnL, EUR, per policy across paths)

CVaR95 = mean of the worst 5% of per-path FX effects; CI = percentile bootstrap 95% interval (1000 resamples).

| policy | CVaR95 [95% CI] | mean cost | mean trade days | mean FX effect |
|---|---|---|---|---|
| no_hedge | -826,990 [-957,447, -606,835] | 0 | 0.0 | 33,222 |
| forward_expected | -2,128,642 [-2,539,013, -1,602,170] | 37,894 | 15.0 | -256,464 |
| rule_50 | -4,359,706 [-4,486,459, -4,108,493] | 4,478,971 | 15.0 | -1,544,211 |
| optimiser | -2,238,058 [-2,559,774, -1,725,619] | 265,442 | 2.9 | -354,524 |
| param_a0.5_b0 | -1,069,222 [-1,394,654, -779,005] | 18,947 | 15.0 | -111,621 |

## Notes

- FX effect = final PnL minus planned margin (margin booked at bid-date FX rates on won contracts); the hedge effect is FX effect(policy) minus FX effect(no_hedge) on the same paths.
- costs are hedge trading costs (forward + option premiums paid), averaged across paths.
- no paths were skipped.
