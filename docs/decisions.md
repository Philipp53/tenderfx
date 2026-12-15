# decisions.md — Data-agent conventions (4000H project)

Decided: **2026-11-11** · Decided by: **Data Agent** (executing the user's
2026-11-11 hand-off "Exact To-Do List"; every convention below is a working
default — user may override any line, each choice is logged for traceability).

**User sign-off (2026-11-11 20:32)**: window 2024-09-06 → 2026-09-30 approved;
EUR pre-2019 = restrict (no EONIA) approved. No changes needed.

---

## 1. Timeline convention for the hedge window (Phase 0)

- **bid date** = **TxDOT Letting Date** ("Project Actual Let Date" — the
  official bid-opening day from the Bid Tabulations data). This is THE decision
  date used everywhere in the backtest.
- **advertise date** (optional marker) = the earlier ESBD / Notice to
  Contractors date, recorded as `advert_date` only when obtainable; it marks
  "contract went out", never used as the decision date.
- **award date** = **Texas Transportation Commission award** (Commission
  meeting date; meetings are public, ~monthly). When a true Commission award
  date is unavailable per record:
  - **documented proxy**: Recapitulation `execution_date` (contract signing) —
    measured let→execution gap median 39 d / mean 45 d (Session 8) — flagged as
    `award_source="execution_proxy"` (an upper bound / post-award milestone),
    **never** silently equal to award.
  - **REJECTED** contracts carry `status=REJECTED`, `award_date=NULL`, and are
    KEPT as loss-case observations (dropping them would bias P(win)).
- **Consistency rule**: every tender record carries `letting_date` (always),
  `award_date` + `award_source` (Commission | execution_proxy | NULL-REJECTED).
  The window `days_bid_to_award` is only comparable across records with the
  same `award_source` class.

## 2. Target backtest window (Phase 0)

Market-leg constraints (point-in-time, computed by `scripts/_earliest.py` via
`market_calendar.py`):
- ESTR starts 2019-10-01 → first decision with an ESTR value as-of: **2019-10-02**.
- SOFR full history (re-downloaded from FRED 2018-04-03+) → SOFR not binding.
- EUR/USD FX history from 1999 → vol window not binding.
- → **Earliest feasible decision date = 2019-10-02**.
- Conservative interpretation (entire 252d vol window after both legs start):
  **2020-09-28** — this is the default runway for methodology consistency.

**Working target window (revised 2026-11-11, TxDOT archive-depth bound)**:
the TxDOT Bid Tabulations CSV (536 MB, `data/Bid_Tabulations_20261110 (1).csv`)
and its Socrata mirror (`de7b-7dna`) cover only **2024-09-06 → 2026-11-06**
(measured: 1,045,326 let-date rows; 2024=57k, 2025=495k, 2026=493k). So the
earliest decision date is **2024-09-06**, not 2019/2020.
- **Decision dates: 2024-09-06 → 2026-09-30** (last letting with an
  execution-date milestone realistically available by data end 2026-11-09:
  execution lags ~39 d median; Oct-2026 lets were still PEND at the probe).
- Market legs (ESTR/SOFR/FX + 252d vol runway) are NOT binding (verified by
  `scripts/_earliest.py`); TxDOT depth is the binding constraint.
- If a longer history is required later, only winner-level depth exists pre-2024
  (Recapitulation `h3h6-qwdh` from 2002-06-01; no per-bidder distributions) —
  flagged, not adopted.

## 3. EUR-leg pre-2019 policy (Phase 1)

**DECISION: (a) restrict backtests to decision dates ≥ 2019-10-02.** No EONIA
leg is mixed into the ESTR series. If the user later wants pre-2019 backtests,
EONIA (ECB, 1999-01-04 → 2022-01-03) may be downloaded as a SEPARATE documented
leg with an explicit mapping — never silently merged with ESTR.

## 4. Publication-lag conventions (Phase 1, encoded in code)

| Series | Lag | Rule |
|---|---|---|
| ECB EUR/USD reference | same working day ~16:00 CET | `fx_asof(t)` = last TARGET day ≤ t (strict: previous day) |
| ESTR | D+1 08:00 CET | value dated d published next TARGET morning → `estr_asof(t)` = 2nd-latest TARGET day ≤ t |
| SOFR | D+1 08:00 ET | same on US Fed calendar → `sofr_asof(t)` = 2nd-latest US day ≤ t |

All enforced by `scripts/market_calendar.py` (single shared function; no ad-hoc
date math in other scripts).

## 6. Award-status sources (Phase 2, measured 2026-11-11)

| Source | Coverage | Award date? | Status? | Scriptable? |
|---|---|---|---|---|
| TxDOT legacy `awardeds.htm` / `awardedl.htm` (live on www.dot.state.tx.us, frozen "Last Update 2024-12-17") | lets 2024-11-13 → 2024-12-04 (145 records: 69 state + 76 local; 141 AWARDED, 4 REJECTED) | NO | YES | YES — parsed to `data/raw/txdot_award_status_2026-11-11.csv` |
| Recapitulation `h3h6-qwdh` execution_date (CCSJ join) | all lets since 2002-06-01 (12,713 rows frozen 2026-11-11); execution filled 12,473/12,713; ACTV 12,439 / PEND 274 | NO (proxy, ~award+39 d) | NO | YES — production join verified (`data/raw/recapitulation_2026-11-11.csv`, clean `recapitulation_clean_2026-11-11.csv`) |
| Tableau `AwardedorRejectedProjects` (tableau.txdot.gov) | full 2024-11+ award/reject list | NO (see note) | YES | NO — browser-only; USER EXPORT received 2026-11-11 (`data/hyperfile_data.csv`, 4,058 rows: 4,006 Awarded / 52 Rejected; lets 2024-11-06..2026-11-10) |
| AVN `.../AVN/avninfo/award/construct/` (Wayback) | 2002–2016 per-district pages | n/a | n/a | EXCLUDED — it is the **Aviation Division** bid-awards tree, not highway construction |

**Decision (locked 2026-11-11, Session 12c)**: award milestone = Recapitulation
`execution_date` proxy (`award_source=execution_proxy`, upper bound, ~award+35 d
median from timing_distribution.csv). The Tableau export (hyperfile, frozen in
vault) is authoritative for **status + winner only** — the crosstab has NO
award-date column (only Let Date). True Commission award dates are not available
anywhere in the workbook's exported fields; execution_date is the agreed proxy
and "that would be enough" was treated as sign-off. REJECTED rows (legacy or
hyperfile) are kept as loss observations; hyperfile "Awarded" status for lets
after the award frontier (2026-09-30) is treated as provisional (CENSORED), not
a decision, because a decision is physically impossible by data end 2026-11-11.

## 7. Calendar facts recorded from data (2026-11-11)

- TARGET = FX ∪ ESTR (identical date sets over overlap); ECB does NOT observe
  weekend holidays on adjacent weekdays; exceptions: closed 1999-12-31 &
  2001-12-31, open on Good Friday/Easter Monday 1999.
- US Fed calendar reproduces all 96 SOFR holiday blanks in the full-history
  file exactly; Juneteenth only a holiday from 2021; special closure
  2018-12-05 (Bush mourning day); Independence Day Saturday observed Friday
  (2020-07-03, 2026-07-03); Veterans Day Saturday NOT observed (2023-11-11).

## 8. Realized-outcome window, timeline and timing model (P3–P5, 2026-11-11)

- **`data/tender_timeline.csv`** (18,835 tenders, one row per CCSJ+vendor):
  joins bid cache → clean Recapitulation (3,151 contracts) → legacy status
  (144 CCSJs) → hyperfile (4,028 CCSJs). Decision logic (priority order):
  1. REJECTED (legacy or hyperfile) → loss; 2. execution_date present →
  WON/LOST by contractor match (`award_source=execution_proxy`); 3. hyperfile
  Awarded AND let ≤ award frontier (2026-09-30) → WON/LOST by winner
  (`award_source=commission-status`); 4. hyperfile Awarded after frontier →
  CENSORED (provisional); 5. Recapitulation present without execution → CENSORED;
  6. nothing → UNMATCHED (never dropped). Tally: WON 3,875 / LOST 13,709 /
  REJECTED 187 / CENSORED 560 / UNMATCHED 504.
- **Censoring curve (P4, `scripts/_censor_curve.py`)**: by let month, % decided
  (WON/LOST/REJECTED). Through **2026-09-30: 3,939/3,970 = 99.2% decided**,
  censored fraction 0.05%, unmatched 29. Oct-2026 lets drop to 1.5% decided and
  Nov-2026 to 0% → **realized-outcome window end = 2026-09-30** (matches plan).
- **Timing distribution (P5, `data/timing_distribution.csv`)**: empirical
  let→execution gap in days by let month + ALL row, computed once from the
  frozen deduped snapshot (2,909 contracts with exec ≥ let). Overall: p25=17,
  p50=35, p75=47, p90=62, p95=95.6, max=330 days. The hedge model reads this
  statically.
- **Window (locked)**: let window start 2024-09-06; realized-outcome window end
  2026-09-30; award milestone execution_date proxy; EUR decision dates
  restricted to ≥ 2019-10-02 (no EONIA merged into ESTR).
- `scripts/market_calendar.py` is the single time-calendar source; `volatility.py`
  now uses it (TARGET day counting + assert_decision_date).

## 9. Self-built implied vol from listed CME 6E options (Black-76, 2026-12-04)

Context: the first real implied-vol source for the model is inverted in-house
from listed CME 6E (EUR/USD futures) European option settlement prices
(`scripts/black76.py`, hand-off brief `docs/agent_prompt_black76_iv.md`).
EVZ (`EVZCLS`) is not a candidate for the locked window 2024-09-06 ..
2026-09-30 (FRED coverage ends 2025-03-11). Three conventions are decided here
ahead of the data; the fallback policy is decided together with the opt-in seam.

- **(a) Settlement lag = 1 day (t-1).** CME option settlements are published
  after the US close, so the settlement stamped `d` is not knowable during
  `d`. A decision on date `t` may therefore use settlements dated `<= t-1` only.
  Implemented as `as_of_lag_days = 1` inside the `cme_black76` source (not at
  the call site, so no caller can look ahead) and enforced by an assert in the
  term-structure build; the vintage used is written into every output row.
  Same rule as the SOFR/ESTR D+1 rows in section 4.
- **(b) Discounting = flat point-in-time SOFR.** Options are struck on the
  futures, so Black-76 needs one discount rate, not a curve.
  `black76.sofr_rate(t)` returns the newest SOFR value with a value date
  `< t` (i.e. `<= t-1`, matching `market_calendar.sofr_asof`) and applies it
  flat for the option's whole life. A full SOFR curve is deliberately NOT
  wired: the brief caps that at ~30 lines and accepts the average provided it
  is logged (this entry is the log). The approximation is bounded and
  verified: inverting an ATM option with `r = 0` instead moves the result by
  `sigma*r*T` (0.019 vol pt at 30d, 0.059 vol pt at 91d with sigma 6.5%,
  r 3.62%), and `black76.check_rate_sensitivity` fails the build if a measured
  gap matches neither the 0.05 vol pt budget nor that analytic prediction -
  i.e. it still catches a discounting or expiry-convention bug. G2b in
  `scripts/_test_iv.py` runs this check.
- **(c) Time to expiry = calendar days / 365 (ACT/365F).** CME 6E options
  expire on a fixed calendar date; there is no business-day roll to model, so
  `days_to_expiry/365` is used and recorded. Any systematic mismatch against
  the vendor `IVOL_MID` would show up as the median offset in gate G3.
- **(d) No parameter tuning.** Every model parameter stays PROVISIONAL and the
  backtest window stays locked: this work adds a data source, it does not
  calibrate the model. `vol_premium` and `premium_budget_pct` are not touched.
- **(e) Data source: Databento GLBX.MDP3** (2026-12-13) instead of Bloomberg.
  Parents: `6E.FUT` + the 18 option parents (EUU.OPT, 2EU.OPT, 3EU.OPT,
  4EU.OPT, WE1-4.OPT, MO2-5.OPT, SU1-3.OPT, TU1-3.OPT), full window
  2024-09-06 .. 2026-09-30, estimated USD 7.70 (ledger in `data/manifest.md`).
  `convert` excludes `instrument_class T` / CFI OMXFPS (option spreads) and
  non-E CFI styles; every C/P single kept is European (CFI 3rd char E, audited
  in `exercise_style_report.csv`, gate G8).
- **Fallback policy (decided 2026-12-13):** `Config.iv_source` seam in
  `optimizer.py`, OFF by default (`"none"` - a `"none"` run is byte-identical
  to the pre-seam behaviour, G6 golden). When set to a registered source
  (`cme_black76`, `realised`, `evz`), `Market._pricing_iv(t, tau)` returns the
  registry value when available for `(t-1, tau)`, otherwise the existing
  `vol_ann(t) + vol_premium` proxy. Every priced option records
  `pricing_vol_src` (`proxy` | `iv:<src>`); the run aggregates the tally and
  mean sigma; an unknown source name raises instead of silently falling back.
- **Status (2026-12-14):** implemented and running on the Databento data.
  Convert produced 9 real contract pairs (1,342,582 option rows, 2,834 futures
  rows) into `data/raw/cme_6e/`; `python scripts/iv_chain_io.py --check` is
  PASS (20 files, 0 problems). Coverage 2024-09 .. 2026-09 (25 months):
  dates/month min 17, expiries/month 32..171, strikes with settle
  1,491..2,760 (`coverage_report.csv`). Term structure
  `output/iv_termstructure_20261214.csv` = 14,775 ATM rows over 520 dates
  (expiries/day min 12, median 30, max 41), sha256
  731002508a3d627841a1d71bd7a9f629258b94417e2f5cd0231b49d7cc3a3a03 (vault
  MATCH); ATM 1M/3M/6M snapshots 5.04-8.83% (annualised decimal).
  `scripts/iv_sources.py` registry: `cme_black76` 2024-09-06..2026-09-30 lag 1,
  `realised` 1999-01-04..2026-11-09 lag 0, `evz` 2007-11-01..2025-03-11 lag 1.
  `scripts/iv_compare.py` demo pairs: cme_black76 92d scaled vol gap vs
  realised +0.90 / +0.72 / +1.41 vol pts (EVZ cross-check +5.4..+6.1 on the
  frozen index, sanity-only). Gates in `scripts/_test_iv.py`:
  G1 validator PASS, G2 Black-76 round trip PASS (IV err 3.37e-11),
  G2b discounting PASS (30d; 91d EXPLAINED as sigma*r*T), G5 point-in-time
  PASS (603 lookups, no look-ahead, before-first None), G7 seam PASS
  (tally iv:cme_black76 192, mean_sigma 0.0661 vs 0.0686, pnl delta
  +544.43 USD), G8 E-only PASS (36 C/P rows all CFI 3rd char E), G6 regression
  PASS (optimizer 12 groups green; demo CSV byte-identical to golden
  384ad4f847...), G3-alt INFO (EVZ overlap: median diff -0.20 vol pts,
  change corr 0.015), G-RV INFO (IV vs realised median +0.12 vol pts,
  MAD 0.69). G3/G4 remain BLOCKED (no vendor Bloomberg exports;
  `docs/bloomberg_iv_export.md` PART B). Chart: `scripts/iv_chart.py`
  (month-end point-in-time 30d ATM IV vs realised 60d vs EVZ overlap;
  prints ASCII-safe inline SVG, no file writes).
  **Update 2026-12-14 14:55 UTC+8 (coordinating session):**
  (1) The "EVZ +5.4..+6.1" figure above is WRONG: the old EVZ lookup returned
  the frozen 2025-03-11 value (10.68%) for 2026 dates. Fixed in iv_sources.py
  (EVZ returns None after its last observation); on the real overlap IV-EVZ is
  -0.3..-0.4 vol pts. (2) Data-quality filter `iv_sources.qc_filter` on the
  cme_black76 term structure: keep rows with >= 10 strikes, >= 7 days to expiry,
  IV in 1-30% (10,902 of 14,775 rows; the dropped rows held IVs of 0.02%-240%
  from expiries with 2-5 strikes). Not tuned on results. After the filter:
  30d IV mean 6.9%, IV - realised60 mean +0.08 vol pts; _test_iv.py rerun
  7 PASS / 0 FAIL / 2 BLOCKED / 2 INFO, G6 byte-identical, G7 mean_sigma
  0.0680 vs 0.0686, pnl delta -4,341 USD. Report chart + CSV:
  `scripts/iv_compare_chart.py` -> `output/iv_compare/`. (3) Only the 9
  quarterly contracts were converted; the weekly/serial parents in the DBN
  download are unused.

## 10. Optimizer fixes 2026-12-14 (brief `docs/agent_prompt_optimizer_fixes.md`)

Two bug fixes decided this round; both keep every Config default unchanged.
Numbers quoted below are from the session runs recorded in
`output/fixes_2026-12-14/` (100 paths, seed 20261116, MARTIN MARIETTA
MATERIALS, INC., locked window 2024-09-06..2026-09-30, event_trigger mode,
gbm/zero, n_fx=50, vol_premium=0.01 unless stated).

- **(a) Gain-threshold bug in `optimizer.py` `decide()` (task 1).** The old
  rule `if event_day or gain >= threshold: trade` traded on *every* event day
  regardless of CVaR gain, so the optimiser churned the book. `event_day` still
  drives re-solving (`solve_today`), but a trade now happens only when
  `gain >= cfg.gain_min_pct * open_home`; the reason is always "gain
  threshold". Effect on trade days (mean per path): optimiser 139.6 -> 26.5
  (forward_expected 86.0, no_hedge 0.0), and the gap to forward_expected
  closes on CVaR95 (see `diagnosis.md`). Parameter defaults unchanged; the
  rule semantics were the bug.
- **(b) `rule_50` in `backtest.py` `baseline_trades()` never traded (task 2).**
  The old gate `p_base <= 0.5 -> skip` filtered out every open bid because the
  walk-forward calibrated p is ~0.15-0.3, so `rule_50` was identical to
  `no_hedge`. Redefined: hedge 50% of each open bid's exposure (notional
  0.5 * amount_fc, put at the day's forward) regardless of win probability.
  This is a definition fix, not a parameter change. (Old section-9 text is not
  edited; this entry supersedes it for the baseline.)
- **(c) Suspect diagnostics (task 3) are recorded in
  `output/fixes_2026-12-14/diagnosis.md`** — n_fx 50->200, vol_premium
  on/off, and a per-bucket vs whole-window CVaR decomposition. No parameter
  grid was run on the locked window; those are one-factor A/B runs only.
