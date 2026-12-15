# tables.md: compact tables for the course report

## Table 1 — T3 deployment test: CVaR95 per company and policy (EUR k)

| company | no_hedge | forward_expected | optimiser | optimiser (logistic p) |
|---|---|---|---|---|
| MARTIN MARIETTA | -106k [-118k, -92k] | -97k [-107k, -88k] | -90k [-99k, -83k] | -97k [-103k, -87k] |
| CROSS PLUS | -50k [-57k, -43k] | -211k [-239k, -185k] | -177k [-201k, -150k] | -54k [-61k, -46k] |
| RHINO EQUITY | -194k [-221k, -167k] | -114k [-132k, -97k] | -124k [-132k, -113k] | -114k [-121k, -104k] |

Source: report/numbers.md § Deployment test on T3 (output/thirds/deploy/results.md; T3 window 2026-03-04..2026-09-30, real outcomes, 300 paths, n_fx 50). CVaR95 = mean of worst 5% of FX-effect paths; [CI] = 95% percentile bootstrap.

## Table 2 — Agent E main run, all 6 policies (MARTIN MARIETTA, full window)

| policy | CVaR95 [95% CI] | std red. vs no hedge | mean hedge cost, gross | net expected hedge cost | trade days |
|---|---|---|---|---|---|
| no_hedge | -335k [-383k, -276k] | — |  |  |  |
| forward_full | -1,137k [-1,357k, -970k] |  | 41k |  | 86 |
| forward_expected | -242k [-272k, -213k] | 39% | 10k | 48k | 86 |
| option_full | -632k [-659k, -593k] |  | 918k | 228k | 86 |
| rule_50 | -328k [-350k, -306k] |  | 459k | 114k | 86 |
| optimiser | -265k [-294k, -237k] | 28% | 56k | 58k | 25.1 |

Note: optimiser CVaR95 gain vs no hedge +70k [18k, 115k]; optimiser vs forward_expected -24k [-46k, -2k] (report/numbers.md § Final evaluation). Blank cells: value exists in output/final_eval/results.md but not in numbers.md (flagged, not added ad hoc).

Source: report/numbers.md § Final evaluation (agent E) (output/final_eval/results.md; MARTIN, full locked window 2024-09-06..2026-09-30, simulated outcomes, 300 paths, n_fx 200, proxy vol).

## Table 3 — Policy-search test (G3) — TO BE FILLED

| candidate policy | result (CVaR95 gain vs no hedge) | source |
|---|---|---|
| (to be filled) | (to be filled) | (to be filled) |

To be filled: G3 policy-search test results are not yet available in report/numbers.md; fill from numbers.md once the run is verified. No values quoted here.
