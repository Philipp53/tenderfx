# TenderFX hedge analysis: RAGLE CONSTRUCTION, INC.

Generated 2026-12-15 14:33 | seed 20261215 | 100 Monte Carlo FX paths

## Inputs (all real or synthetic as labelled)

| input | value | type |
|---|---|---|
| company | RAGLE CONSTRUCTION, INC. | real (data/tender_timeline.csv) |
| window | 2026-03-04 .. 2026-09-30 | real (user-specified; FX data covers 1999-01-04 .. 2026-11-09) |
| FX paths | gbm, calibrated on real EUR/USD history up to 2026-03-04 (100 paths) | synthetic (Monte Carlo) |
| interest rates | ESTR / SOFR from shipped data | real (historical) |
| bid outcomes | real (actual award outcomes) | real |
| win-probability model | none | real (walk-forward shrinkage on company history) |
| option pricing vol | realised vol + 0.01 vol-pt premium (proxy, iv_source=none) | real historical + fixed add-on |
| policies | no_hedge, forward_expected, rule_50, optimiser, param_a0.75_b0.25 | n/a |

## Results (FX effect on PnL, EUR, per policy across paths)

CVaR95 = mean of the worst 5% of per-path FX effects; CI = percentile bootstrap 95% interval (1000 resamples).

| policy | CVaR95 [95% CI] | mean cost | mean trade days | mean FX effect |
|---|---|---|---|---|
| no_hedge | -826,990 [-957,447, -606,835] | 0 | 0.0 | 33,222 |
| forward_expected | -3,179,060 [-3,665,209, -2,465,278] | 60,259 | 15.0 | -384,234 |
| rule_50 | -4,359,706 [-4,486,459, -4,108,493] | 4,478,971 | 15.0 | -1,544,211 |
| optimiser | -3,164,030 [-3,821,109, -2,603,936] | 528,124 | 6.2 | -646,824 |
| param_a0.75_b0.25 | -2,652,454 [-3,000,363, -2,081,164] | 411,376 | 15.0 | -409,077 |

## Notes

- FX effect = final PnL minus planned margin (margin booked at bid-date FX rates on won contracts); the hedge effect is FX effect(policy) minus FX effect(no_hedge) on the same paths.
- costs are hedge trading costs (forward + option premiums paid), averaged across paths.
- no paths were skipped.
