# Worked example — MARTIN MARIETTA MATERIALS, INC. (real outcomes, 20 paths)

This is the **small, fast example** shipped with the package. It uses a short
window and only 20 Monte Carlo FX paths, so a fresh user can run it and compare
the console table against the expected numbers below (captured from the
package acceptance run on 2026-12-15, Python 3.14 / numpy 2.5.3 / scipy 1.18.1,
full 18,835-row dataset after the H2 data fix).

## How to run

From the directory that contains the `skill/` folder (i.e. the repository
root), in a fresh terminal where `python` works:

```
python skill/tenderfx-hedge/scripts/run_case.py --company "MARTIN MARIETTA MATERIALS, INC." --start 2026-03-04 --end 2026-09-30 --outcomes real --paths 20 --seed 20261214 --out tmp_check
```

The run takes **~12 minutes** on the reference machine (20 paths, full
18,835-row dataset; the ~200 s figure of the earlier T6 acceptance applied to
the trimmed dataset). It writes `tmp_check/results.md` (+ `summary.csv`,
`paths.csv`, `pnl_hist.png`) with the same numbers as the console table.
Delete `tmp_check/` afterwards to keep the workspace clean.

## Expected console table (seed 20261214, 20 paths)

| policy | CVaR95 [95% CI] | mean cost | mean trade days |
|---|---|---|---|
| no_hedge | -98,643 [-129,662, -34,999] | 0 | 0.0 |
| forward_expected | -87,927 [-108,821, -48,480] | 2,168 | 25.0 |
| rule_50 | -106,101 [-124,568, -76,745] | 104,507 | 25.0 |
| optimiser | -103,537 [-119,992, -40,145] | 21,971 | 7.7 |
| param_a0.75_b0.25 | -91,358 [-113,235, -41,405] | 14,564 | 25.0 |

Because Monte Carlo is seeded (`--seed 20261214`), a fresh run on the same
environment must reproduce this table **exactly**. Small differences are
expected only across Python/numpy/scipy versions or platforms (documented in
`PACKAGE_CHECK.md` / skill README limitations).

## What the numbers mean

- CVaR95 = mean of the worst 5% of per-path FX effects on PnL (EUR), CI =
  percentile bootstrap 95% interval (1000 resamples).
- mean cost = hedge trading cost (forwards + option premiums) averaged over
  paths; trade days = mean days with a hedge position.
- Here the `optimiser` policy buys most of `rule_50`'s tail protection
  (CVaR95 −103,537 vs −106,101) for about a fifth of its cost (21,971 vs
  104,507), while `param_a0.75_b0.25` is the cheapest hedged option (14,564)
  with a mild tail (−91,358) — a good sanity discussion point: cost budget
  vs tail protection. Note `no_hedge`'s CVaR95 (−98,643) reflects the
  unhedged EUR/USD drift over the window, not a hedging benefit.

## Verification of the engine itself

Run the package's independent checks (known-answer kernel tests T1–T6, the
six-state hand case, and a Garman-Kohlhagen/Black-76 price vs Monte Carlo):

```
python skill/tenderfx-hedge/checks/run_checks.py
```

Expected output: `SUMMARY: 20 passed, 0 failed` and exit code 0.
