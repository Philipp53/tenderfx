# Audit findings: Final_Project (code, assumptions, report material)

2026-12-14, full read of optimizer.py, backtest.py, montecarlo.py, company_data.py, iv_sources.py,
winprob_model.py, run_final_eval.py, e_analysis.py, deploy_analysis.py and report/*.md.
No code changed, no simulation rerun. Already known items (cost audit, myopic objective, optimiser
worse than forward_expected, 3 doc mismatches in math_appendix) are not repeated.
Ranked by impact on the report's conclusions.

## A. Fix now (cheap, safe, no simulation rerun)

### A1. The "cost" column double-counts option premium (BUG, FIXED 2026-12-14: both scripts rerun, results.md, figures and numbers.md updated; CVaR/mean/std unchanged)
`e_analysis.py:18-19` and `deploy_analysis.py:48-49` compute cost = premium + trading_cost, but
`backtest.py:268-270` already includes `put_buy` in `trading_cost`. Checked on `final_eval/main/paths.csv`:

| policy | premium | trading_cost (already incl. premium) | reported "cost" | correct gross cost | net expected cost (mean fx_effect vs no_hedge) |
|---|---|---|---|---|---|
| optimiser | 46k | 56k | 102k | **56k** | 58k |
| forward_expected | 0 | 10k | 10k | 10k | 48k |
| option_full | 918k | 918k | 1,836k | **918k** | 228k |
| rule_50 | 459k | 459k | 918k | **459k** | 114k |

Same doubling in `output/thirds/deploy/results.md` (e.g. MARTIN optimiser 39k), the right panel of
`final_eval_cvar.png`, and probably `usability/cost_vs_cvar.png`. This is a likely source of the
known "7% vs ~14% of margin" cost inconsistency (doubled vs single count).
Fix: use `trading_cost` alone in both scripts, rerun `e_analysis.py` and `deploy_analysis.py` (read CSVs
only, seconds), update numbers.md. Better still, report the **net expected cost** (last column): it is
what the company actually loses on average, and it shows optimiser 58k vs forward_expected 48k.

### A2. The real-IV variant does not show that real IV helps the optimiser
Its +11k vs forward_expected (vs -24k in the main run) comes from the 100-path subset, not from IV:
- forward_expected uses no options, yet its CVaR moves -242k -> -227k between the two tables. That is the subset.
- On the same 100 paths, real-IV minus proxy for the optimiser is only +6k CVaR [0k, 14k].
- CVaR95 on 100 paths = 5 tail paths.
Also, the variant is internally inconsistent: historical CME IV (mean 7.2%) prices puts on GBM paths
simulated with 7.9% vol, so puts are cheaper than fair in that world (option_full's net loss drops from
228k to ~20k). Keep "real IV changes little"; do not quote +117k / +11k as improvements.

### A3. "No-look-ahead backtest" (outline sec. 1) is not true for award timing
`company_data.py:177-178`: expected award date = the **real** award date when the timeline has one
(64 of 188 MARTIN bids), else letting + fixed delay. Hedges mature on that date (bucket = expected award).
With simulated outcomes the award happens exactly on that date (`montecarlo.py:199`); in T3 50/51,
57/58 and 53/54 bids use the proxy date, which is also the date the real outcome is announced.
So every hedge matures exactly on award day: the "when" uncertainty that sec. 1 sells as half the problem
is never tested. Prices, FX and win probabilities are point-in-time; timing is not.
Fix (text): "no look-ahead in market data and win probability; award dates are taken as known" + one line
in limitations.

### A4. Deployment-test wording (outline 4.2) is selective
- MARTIN with the **logistic** p (the better model): optimiser vs no hedge +9k [-6k, 25k], **not significant**.
  numbers.md quotes only the current-p +16k.
- MARTIN logistic optimiser vs forward_expected +15k: forward_expected got worse with logistic p
  (-97k -> -112k); the optimiser itself also got slightly worse (-90k -> -97k).
- CROSS PLUS logistic: still -4k [-7k, -1k] vs no hedge (significantly harmful, just small).
  "Repairs" -> "removes almost all of the damage".
Interview sheet: "~15% out-of-sample CVaR gain" is the current-p MARTIN number; with logistic p it is ~8%, n.s.

### A5. Doc/code mismatches in report text
- math_appendix: gain threshold is 0.3% of **gross** open volume (`optimizer.py:1118`,
  `Book.open_volume_home`), not p-weighted. (The premium budget is p-weighted; the threshold is not.)
- outline sec. 2: "real IV ≈ realised + 0.1 pt, so the proxy is adequate". The proxy is realised + **1** pt,
  so it overprices puts by ~0.9 pt (~14%); say that, then point to the real-IV sensitivity.
- Award delay: report says median 38 days; the code uses p50 = 35 from `timing_distribution.csv`
  (let -> execution, all years), see B3.

## B. State as limitation (needs reruns to fix; do not attempt today)

### B1. End-of-window asymmetry (biases the T3 deployment test against hedging)
`backtest.py:258`: final P&L = cash + MTM of open hedges. Bids still open at the window end contribute
no FX P&L, but their hedges are marked to market, i.e. they count as naked positions.
Share of bid volume still open at the end (award/proxy date after end, or censored/unmatched):
MARTIN full window 3.8%; T3: MARTIN 17%, CROSS PLUS 23.5%, RHINO 8.7%.
Adds noise to every hedging policy, most to the ones that hedge more. Fix later: run the loop until
the last award, or mark open bids p-weighted.

### B2. Carry: the optimiser and the evaluation disagree on the forward
The optimiser's scenarios have mean = forward (`optimizer.py:662`), so a forward costs only c_f.
The evaluation paths have zero drift (`drift="zero"`). With USD rates ~2 pt above EUR, selling USD
forward loses ≈ Δr·τ ≈ 0.3% of notional in expectation. This explains most of the forward policies'
net cost (forward_expected 48k net vs 10k transaction cost; forward_full 219k vs 41k).
The optimiser cannot see this cost. `drift="carry"` exists but was not run. One sentence in limitations;
zero drift itself is defensible ("no view", forward premium puzzle).

### B3. Award-delay units
p50 = 35 is **calendar** days (`_timing_dist.py`: `(ed - ld).days`) but is added as 35 **business** days
(`company_data.py:183` TARGET days, `winprob_model.py:65` pandas BDay) ≈ 49 calendar days.
Affects about half of all bids and almost all T3 bids. It is the same for all policies, so rankings
are not biased, but horizons (and the carry in B2) are ~40% longer than the data says.

### B4. Scope ends at award
A won bid is converted at the award-date spot (`Book.resolve_bid`). The receivable during construction
(the longer exposure) is out of scope; implicitly it is hedged at award. One line.

### B5. Minor
- Trade gate uses the unrounded LP gain (`decide`, cvar_opt) but executes rounded trades (cvar_rounded exists, unused).
- With real IV below realised, `_vol_addon` is clipped at 0, so the LP prices puts at realised vol while
  execution charges the IV price (`optimizer.py:714-723`).
- Logistic model: lambda = 100 is the edge of the grid; T2 Brier differences across lambda are tiny
  (0.1227 vs 0.1232). log(bid / engineer estimate) comes from the same bid tabulation as the rank and
  carries much of its information (win rate 50% in the lowest decile vs 3.5% in the top): fine, but say so
  next to "bid rank ignored".
- The current p model is worse than plain 1/n on T3 (Brier 0.154 vs 0.150). E uses it, but with simulated
  outcomes that does not matter (calibrated by construction).

## C. Checked and fine
Sign/quote conventions, forward (covered parity) and Garman-Kohlhagen put; CVaR LP and cut solver
(Rockafellar-Uryasev, verified recompute); paired bootstrap (same resample index for both arrays);
thirds embargo (labels used only after eff_award); IV as-of lag d+1; numbers_check.md rows;
award-date availability is not tied to the outcome (2025: 62% of WON vs 63% of LOST rows have a date).

## D. IV pipeline check (2026-12-14, on request)
Works: _test_iv.py G1, G2, G2b, G5 (no look-ahead, 603 lookups), G8 (E-style only) PASS; G7/G6 failed in the
audit VM only (no scipy there). Spot values plausible (30d ATM ~9% Apr 2025, ~5.5% quiet). realiv run: 4,221/4,221
put prices from real IV, mean 7.2%. Caveats: see A2 (historical IV on simulated paths) and B5 (addon clipped at 0);
quarterly 6E only, flat extrapolation beyond ~120d near the window end; G3/G4 (Bloomberg) still blocked.

## E. Fix status (2026-12-15 00:45 UTC+8)
- A1 fixed in code (analysis scripts only), tables/figures/numbers.md regenerated.
- A2-A5 fixed in report text: outline.md (look-ahead claim, IV wording, 4.2/4.3 wording), numbers.md (MARTIN logistic row, real-IV caveat, T3 cost, open-at-end shares), math_appendix.md (gross-volume gain threshold, bucket = award date).
- B1-B4 and the real-IV inconsistency added to limitations_and_decisions.md. Not fixed in code: each needs full reruns.
- Backups of the four edited report files: none on disk in the project (edits are small; old wording is quoted in sections A/B above).
