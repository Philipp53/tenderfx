# Company T3 test (frozen model, scored once)

Split: T1 2024-11-07..2025-05-19, T2 2025-05-20..2025-11-18, T3 2025-11-19..2026-09-22

Resolved company bids in T3: 71, wins: 9

| model | Brier | log-loss | predicted win rate | actual win rate | predicted won volume share | actual won volume share |
|---|---|---|---|---|---|---|
| M0 1/n_bidders | 0.1080 | 0.3662 | 0.151 | 0.127 | 0.140 | 0.039 |
| M2 frozen logistic | 0.0867 | 0.2602 | 0.068 | 0.127 | 0.046 | 0.039 |

Lower Brier / log-loss is better. If the logistic model does not beat 1/n_bidders here, do not use it for hedging this company (see SKILL.md).