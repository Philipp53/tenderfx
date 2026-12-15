# numbers.md: every number the report may quote (as of 2026-12-15 10:30 UTC+8)

Status: FINAL = produced by the final runs; INTERIM = superseded once E finishes; CHECK = verify before quoting.

## Data
| number | value | source | status |
|---|---|---|---|
| Bids in locked window (bid_total > 0) | 17,891 bids, 303 letting days | data/tender_timeline.csv, output/thirds/split.json | FINAL |
| Window | 2024-09-06 .. 2026-09-30 | protocol.md / CHANGES | FINAL |
| Award status split | LOST 13,709 / WON 3,875 / REJECTED 181 / UNMATCHED 122 / CENSORED 4 | timeline | FINAL |
| Award lag letting -> award date | median 38 d, p90 63 d, p99 186 d (calendar) | timeline (rows with award_date) | FINAL |
| WON/LOST rows without award_date | ~half; mostly 2026 lettings | timeline crosstab | FINAL |
| Win rate by #bidders | exactly 1/n by construction (one winner per contract) | timeline | FINAL |
| Win rate vs bid / engineer estimate | 50% (lowest decile, ratio < 0.77) to 3.5% (top decile, > 1.39) | timeline | FINAL |

## Thirds / win probability (output/thirds/)
| number | value | source | status |
|---|---|---|---|
| T1 / T2 / T3 | 2024-09-06..2025-06-25 / 2025-06-26..2026-03-03 / 2026-03-04..2026-09-30 | split.json | FINAL |
| Brier T3: current k=5 / 1/n / logistic | 0.154 / 0.150 / 0.127 | scores.csv | FINAL |
| Predicted won-volume share T3 (actual 15.6%) | current 17.2%, logistic 12.2% | scores.csv | FINAL |
| Per-company volume error, median abs (>= 20 bids) | current 0.082, logistic 0.053 | per_company_T3.csv | FINAL |
| Chosen on T2 | logistic lambda = 100; shrinkage k = 50 would be best for M1 | scores.csv | FINAL |
| CROSS PLUS T3 won-volume share | actual 3.5%, current 15.8%, logistic 5.1% | per_company_T3.csv | FINAL |

## Optimizer fixes (agent C, output/fixes_2026-12-14/)
| number | value | status |
|---|---|---|
| Trade days before / after gain-threshold fix (MARTIN, 100 paths) | 139.6 -> 26.5 | FINAL |
| Hedge cost before / after | 80,165 -> 58,558 EUR | FINAL |
| Optimiser CVaR95 after fix vs forward_expected (n_fx 50) | -243,928 vs -226,626 | SUPERSEDED (100 paths, no CI; replaced by Final evaluation section below: n_fx 200, 300 paths -265k vs -242k) |

## n_fx convergence (output/final_eval/convergence.md)
| number | value | status |
|---|---|---|
| Max hedge dispersion across seeds, worst date (% of open volume) | n_fx 50: 17.5%, 100: 10.1%, 200: 6.7%, 400: 3.2% | FINAL |
| Chosen n_fx | 200 (NOT converged vs 5% target) | FINAL |
| Runtime MARTIN full window, 7 workers | ~14 s / path (6 policies, n_fx 200) | FINAL |

## Implied vol (output/iv_compare/, docs/decisions.md sec 9)
| number | value | status |
|---|---|---|
| Databento cost | USD 7.70 | FINAL |
| Term-structure rows kept by QC filter | 10,902 of 14,775 | FINAL |
| 30d ATM IV over window | mean 6.9%, range 4.5-12.7% | FINAL |
| IV - 60d realised | mean +0.08 vol pt (median +0.13) | FINAL |
| IV - EVZ on overlap | median -0.3..-0.4 vol pt | FINAL |
| Demo: mean pricing sigma real IV vs proxy | 6.80% vs 6.86%; PnL delta -4.3k USD | FINAL |

## Deployment test on T3, real outcomes (output/thirds/deploy/results.md), 300 paths, n_fx 50
| number | value [95% CI] | status |
|---|---|---|
| Optimiser CVaR95 gain vs no hedge: MARTIN (current p) | +16k [2k, 28k] | FINAL |
| ... MARTIN (logistic p) | +9k [-6k, 25k] (not significant) | FINAL |
| ... RHINO EQUITY (current / logistic) | +70k [41k, 101k] / +80k [54k, 107k] | FINAL |
| ... CROSS PLUS (current / logistic) | -126k [-152k, -100k] / -4k [-7k, -1k] | FINAL |
| Optimiser CVaR95 logistic minus current, CROSS PLUS | +122k [97k, 149k] | FINAL |
| Optimiser vs forward_expected CVaR95: MARTIN logistic / RHINO logistic | +15k [5k, 31k] / -34k [-43k, -24k] | FINAL (MARTIN: forward_expected worsens with logistic p, -97k -> -112k) |
| T3 CVaR95 per company (current p): no_hedge / forward_expected / optimiser - MARTIN | -106k [-118k, -92k] / -97k [-107k, -88k] / -90k [-99k, -83k] | FINAL |
| ... CROSS PLUS | -50k [-57k, -43k] / -211k [-239k, -185k] / -177k [-201k, -150k] | FINAL |
| ... RHINO EQUITY | -194k [-221k, -167k] / -114k [-132k, -97k] / -124k [-132k, -113k] | FINAL |
| Optimiser CVaR95 under logistic p: MARTIN / CROSS PLUS / RHINO | -97k [-103k, -87k] / -54k [-61k, -46k] / -114k [-121k, -104k] | FINAL |
| Optimiser trade cost, gross, T3 | 21-33k (corrected, premium no longer double-counted) | FINAL |
| Share of bid volume still open at T3 end (FX P&L dropped, hedges kept) | MARTIN 17%, CROSS PLUS 23.5%, RHINO 8.7% | FINAL (audit B1) |
| Optimiser trade days vs baselines | 1.5-9.2 vs 23-25 | FINAL |
| Std reduction vs no hedge: optimiser RHINO | 40-45% | FINAL |

## Final evaluation (agent E, output/final_eval/results.md) - MARTIN, full window, simulated outcomes, n_fx 200
| number | value [95% CI] | status |
|---|---|---|
| Main run CVaR95, all 6 policies (300 paths, proxy vol): no_hedge / forward_full / forward_expected / option_full / rule_50 / optimiser | -335k [-383k, -276k] / -1,137k [-1,357k, -970k] / -242k [-272k, -213k] / -632k [-659k, -593k] / -328k [-350k, -306k] / -265k [-294k, -237k] | FINAL |
| Optimiser CVaR95 vs no hedge (300 paths, proxy vol) | -265k vs -335k; gain +70k [18k, 115k] | FINAL |
| Optimiser vs forward_expected CVaR95 | -24k [-46k, -2k] (forward_expected better) | FINAL |
| Std reduction vs no hedge: optimiser / forward_expected | 28% / 39% | FINAL |
| Mean hedge cost, gross (premium + transaction costs): forward_full / optimiser / forward_expected / option_full / rule_50 | 41k / 56k / 10k / 918k / 459k (corrected 2026-12-14: premium was double-counted, see audit_findings.md A1) | FINAL |
| Net expected hedge cost (mean FX effect minus no_hedge): optimiser / forward_expected / option_full / rule_50 | 58k / 48k / 228k / 114k | FINAL |
| Trade days: optimiser vs baselines | 25.1 vs 86 | FINAL |
| Real-IV variant (100 paths): optimiser CVaR95 gain vs no hedge / vs fwd_expected | +117k [64k, 160k] / +11k [-13k, 28k] | FINAL - do not compare with the 300-path main run: different path subset (forward_expected itself moves -242k -> -227k) |
| Real-IV minus proxy, optimiser, same paths | mean +9k [6k, 12k], CVaR95 +6k [0k, 14k] | FINAL |
| Real-history backtest FX effect: no hedge / fwd_expected / optimiser / fwd_full | -248k / -233k / -223k / +165k (one path, no CI) | FINAL |
| Runtime main run | 3,672 s for 300 paths, 7 workers | FINAL |

## To resolve (do not quote without resolving)
Flagged inconsistencies, both sides quoted verbatim with sources. Not final numbers.

### (a) Hedge cost as share of margin: "7%" (interview notes) vs "~14%" (T3 table: 39k / 273k)
- Definition of both figures: gross hedge cost as a share of the planned margin on the T3 window (MARTIN optimiser). "7%" is the interview-notes figure; "~14%" = 39k / 273k from the T3 table.
- report/audit_findings.md A1 (verbatim): "Same doubling in `output/thirds/deploy/results.md` (e.g. MARTIN optimiser 39k), the right panel of `final_eval_cvar.png`, and probably `usability/cost_vs_cvar.png`. This is a likely source of the known "7% vs ~14% of margin" cost inconsistency (doubled vs single count)."
- The interview-notes file itself is NOT present in the project; the only on-disk trace of the "7%" figure is the audit quote above. The 273k margin denominator is not found in any project file. The current (post-A1-fix) T3 table (output/thirds/deploy/results.md) shows MARTIN optimiser cost 21k, not 39k (39k was the doubled, pre-fix cost).

### (b) Which bug is "the main one": gain threshold (diagnosis.md, decisions.md) vs baselines re-hedging daily (PROJECT_JOURNAL.md)
- output/fixes_2026-12-14/diagnosis.md (verbatim): "The fixes are still worth keeping: the gain-threshold fix removed the churn (139.6 -> 26.5 trade days, below forward_expected) and cut cost from 80,165 to 58,558 while improving CVaR95 by ~12,400 and fx_mean by ~19,000; the rule_50 fix made that baseline trade at all."
- docs/decisions.md sec 10 (verbatim): "(a) Gain-threshold bug in `optimizer.py` `decide()` (task 1). The old rule `if event_day or gain >= threshold: trade` traded on *every* event day regardless of CVaR gain, so the optimiser churned the book."
- PROJECT_JOURNAL.md (verbatim): "Fixed two bugs during demo: (1) baselines re-hedged every day (127 trade days) - now hedge once per bid at submission, unwind on award, re-hedge after roll (3 trade days); (2) unwind skip when bucket <= today (already cash-settled)."
- No file literally calls either bug "the main one". The two quotes describe different bugs at different stages: the backtest-demo baseline behaviour (PROJECT_JOURNAL.md) vs the optimiser `decide()` gate (diagnosis.md, decisions.md, which label the gain-threshold as bug "(a)"). Which one "the main bug" refers to is unresolved.
