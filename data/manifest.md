# data/manifest.md — Market-data provenance ledger (4000H project)

Last audit: **2026-11-11** by `scripts/_audit_market.py` (re-runnable).
Conventions (see docs/decisions.md + scripts/market_calendar.py):
FX same-day ~16:00 CET; ESTR D+1 08:00 CET (value dated t-1); SOFR D+1 08:00 ET
(value dated t-1). "PASS" = audited by the listed script on 2026-11-11.

## Files

### 1. eurofxref-hist.csv — ECB EUR/USD reference rates
- Working: `data/eurofxref-hist.csv` · Vault: `data/vault/eurofxref-hist_2026-11-10.csv`
- Source: ECB eurofxref daily (https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip)
- Downloaded: user-supplied, ~2026-11-10 (exact time not recorded)
- Range: 1999-01-04 .. 2026-11-09 · Rows: 7132 · Values: 7132
- Duplicates: 0 · Weekend values: 0 · Missing USD: 0
- Calendar: TARGET · Lag: same working day ~16:00 CET
- Validation: PASS — Session 4 audit + Session 10 calendar tests (scripts/_check_data.py, scripts/_test_calendar.py)
- Vault integrity: work 74f4e8a6ba1cb76e / vault 74f4e8a6ba1cb76e MATCH

### 2. ECB Data Portal_20261110122907.csv — Euro short-term rate (ESTR)
- Working: `data/ECB Data Portal_20261110122907.csv` · Vault: `data/vault/ECB_Data_Portal_ESTR_2026-11-10.csv`
- Source: ECB Data Portal CSV export, series EST.B.EU000A2X2A25.WT
- Downloaded: 2026-11-10 12:29:07 (from file name)
- Range: 2019-10-01 .. 2026-11-09 · Rows: 1821 · Values: 1821
- Duplicates: 0 · Weekend values: 0 · Missing: 0
- Calendar: TARGET · Lag: D+1 08:00 CET (value dated t-1)
- Validation: PASS — Session 4b audit + Session 10 calendar tests
- Vault integrity: work 8abce4ddb8b98505 / vault 8abce4ddb8b98505 MATCH

### 3. SOFR.csv — user-supplied FRED export (original, kept as-is)
- Working: `data/SOFR.csv` · Vault: `data/vault/SOFR_2026-11-10.csv`
- Source: FRED series SOFR (https://fred.stlouisfed.org/series/SOFR), user export
- Downloaded: user-supplied, ~2026-11-10 (exact time not recorded)
- Range: 2021-11-08 .. 2026-11-06 · Rows: 1305 · Values: 1247
- Duplicates: 0 · Weekend values: 0 · Holiday blanks: 58
- Calendar: US Fed · Lag: D+1 08:00 ET (value dated t-1)
- Validation: PASS — Session 4b + Session 10 (58 blanks == Fed holidays)
- Status: SUPERSEDED by file #4 for forward pricing (shorter history)
- Vault integrity: work ce19be675f14d82b / vault ce19be675f14d82b MATCH

### 4. SOFR_full_2026-11-11.csv — FRED full published history (authoritative)
- Working: `data/SOFR_full_2026-11-11.csv` · Vault: `data/vault/SOFR_full_2026-11-11.csv`
- Source: FRED (https://fred.stlouisfed.org/graph/fredgraph.csv?id=SOFR)
- Downloaded: 2026-11-11 by agent
- Range: 2018-04-03 .. 2026-11-09 · Rows: 2245 · Values: 2149
- Duplicates: 0 · Weekend values: 0 · Holiday blanks: 96
- Calendar: US Fed · Lag: D+1 08:00 ET (value dated t-1)
- Validation: PASS — scripts/_verify_sofr_full.py (no dups; 96 blanks == Fed
  holidays incl. 2018-12-05 special closure; overlap with original SOFR.csv
  identical on all 1247 shared days;
  last value 2026-11-09 respects D+1 lag at download time)
- Note: FRED series starts 2018-04-03 (first published value), not 2018-04-02.
- Vault integrity: work 28a361fd37bc0e35 / vault 28a361fd37bc0e35 MATCH

### 5. hyperfile_data.csv — Tableau AwardedorRejectedProjects crosstab (user export)
- Working: `data/hyperfile_data.csv` · Vault: `data/vault/tableau_awardedorrejectedprojects_2026-11-11.csv`
- Source: Tableau dashboard (https://tableau.txdot.gov/views/AwardedorRejectedProjects/AwardedContracts), Download → Crosstab
- Downloaded: user export, 2026-11-11 ~20:30
- Rows: 4058 · Let-date range: 2024-11-06 .. 2026-11-10
- Status: Awarded 4006 · Rejected 52
- Columns (16): Seq Nr, District, County, Highway, Ccsj, Let Date,
  Combo Project Let Low Bid Total, Status, Vendor Name, Hub,
  Kennzahlnamen, Bid Tabs Link, Project Information Link, Vendor's List Link,
  Max. Links, Max. Vendor Name
- NOTE: crosstab carries status + winner but NO award-date column (only Let Date
  is a date). True Commission award date still pending (see docs/decisions.md);
  award outcome/status IS authoritative for lets 2024-11-06..2026-11-10.
- Validation: PASS — scripts/_analyze_tableau.py (status counts, let range,
  no date-like cells outside Let Date; CCSJ dashed format matches bid CSV)
- Vault integrity: work d2eb610ab5653fd5 / vault d2eb610ab5653fd5 MATCH

### 6. recapitulation_2026-11-11.csv — TxDOT Recapitulation contracts (award/signing source)
- Working: `data/raw/recapitulation_2026-11-11.csv` · Vault: `data/vault/recapitulation_2026-11-11.csv`
- Source: Socrata dataset h3h6-qwdh full CSV export
  (https://data.texas.gov/api/views/h3h6-qwdh/rows.csv?accessType=DOWNLOAD; no key, no login)
- Downloaded: 2026-11-11 by agent (DNS-patched fetch, scripts/_fetch_recap.py)
- Rows: 12713 · distinct contract_number: 3151 · distinct CCSJ: 3156
- Let range: 2002-06-01 .. 2026-10-08 · execution_date filled: 12473
- Status: ACTV 12439 · PEND 274
- NOTE: live dataset — frozen 2026-11-11 snapshot; duplicate rows are funding
  variants (same contract repeated, e.g. 10243001 x5). CCSJ = CONTROLLING
  PROJECT ID (CCSJ). execution_date is the signing milestone (award proxy,
  ~+39 d after let; see docs/decisions.md section 6).
- Validation: PASS — scripts/_verify_recap.py (row/let/execution counts above)
- Vault integrity: work b174e9f29505ff9bd9d473d047cece59f8307b4a69870a6f0f935a1589417322 / vault b174e9f29505ff9bd9d473d047cece59f8307b4a69870a6f0f935a1589417322 MATCH

## Earliest feasible decision date (recorded in docs/decisions.md)
2019-10-02 (ESTR-bound; SOFR full history makes SOFR non-binding). Conservative
(252d vol window after both legs): 2020-09-28.

### Databento GLBX.MDP3 - CME 6E options + futures (fetched 2026-12-13 17:01)
- Dataset: GLBX.MDP3 (CME Globex MDP 3.0) - official venue statistics
- Window: 2024-09-06 .. 2026-09-30 (API end exclusive 2026-10-01)
- stype_in: parent. Parents: 6E.FUT + EUU.OPT,2EU.OPT,3EU.OPT,4EU.OPT,WE1.OPT,WE2.OPT,WE3.OPT,WE4.OPT,MO2.OPT,MO3.OPT,MO4.OPT,MO5.OPT,SU1.OPT,SU2.OPT,SU3.OPT,TU1.OPT,TU2.OPT,TU3.OPT
- Raw DBN files under data/raw/databento_6e/ (git-ignored).
- get_cost estimates below are the free pre-download quotes; the actual charged amount is on the Databento portal billing page.
- definition  definition_6efut_2024-09-06_2026-10-01.dbn  627499 bytes  cost USD 0.067195
- definition  definition_options_all_2024-09-06_2026-10-01.dbn  72221161 bytes  cost USD 2.606210
- statistics  statistics_6efut_2024-09-06_2026-10-01.dbn  21382327 bytes  cost USD 0.075438
- statistics  statistics_options_all_2024-09-06_2026-10-01.dbn  759520321 bytes  cost USD 4.952091
- fetched total estimated USD 7.700934

### Convert (2026-12-14, `scripts/fetch_databento_6e.py convert`)
- Input: the 4 raw DBN files above (definition + statistics for 6E.FUT and the
  18 option parents); local-only step, no extra API cost.
- Rules applied (each auditable in the validator + gates):
  1. keep only `security_type OOF`, `instrument_class C/P` (exclude spreads
     `instrument_class T` / CFI OMXFPS);
  2. European only: CFI 3rd char == E (audit `exercise_style_report.csv`,
     gate G8; 0 non-E rows in the pull);
  3. underlying joined via `underlying_id` to the futures map (not by name);
  4. final settlement message per contract/day (flags final + actual, last by
     sequence);
  5. drop `expiry <= quote_date` (T<=0);
  6. drop `expiry > 2026-12-31` (iv_chain_io validator range; far quarterlies
     such as 6EZ7 2027-12-03 excluded);
  7. drop negative option settles (feed artifacts; 3 rows);
  8. drop option rows whose quote date has no futures settle in the same
     contract (CME holidays in the options feed, e.g. 2025-04-18, 2025-07-04;
     180 rows) - Black-76 needs F on that date.
- Outputs (9 real contract pairs + TEMPLATE fixtures):
  - `data/raw/cme_6e/6EH5,6EH6,6EM5,6EM6,6EU5,6EU6,6EZ4,6EZ5,6EZ6`
    `_options.csv` / `_futures.csv` (1,342,582 option rows, 2,834 futures rows);
  - `data/raw/databento_6e/exercise_style_report.csv` (C/P CFI audit);
  - `data/raw/databento_6e/coverage_report.csv` (25 months 2024-09..2026-09:
    min 17 dates/month, expiries per month 32..171, strikes with settle
    1,491..2,760).
- Futures settle sanity: min 1.0236, max 1.2145 (expect ~1.00-1.25).
- Validation: PASS - `python scripts/iv_chain_io.py --check` (20 files, 0 problems).

### EVZCLS (frozen cross-check, 2026-12-13)
- Working: `data/EVZCLS.csv` · Vault: `data/vault/EVZCLS_2026-12-13.csv`
- Source: FRED fredgraph `https://fred.stlouisfed.org/graph/fredgraph.csv?id=EVZCLS`
- Range: 2007-11-01 .. 2025-03-11 · Rows: 4529 · header `observation_date,EVZCLS`
- Values ~6.30 .. 10.68 (index /100 = annualised decimal); frozen at 2025-03-11
  (CBOE stopped publishing; confirmed by agent re-check).
- sha256 (work = vault): 63989d41d502661e9f7bc9276af6a33124d0d71ca0057214affb99725b75c420
- Use: cross-check only (G3-alt), not a Black-76 source.

### Term structure ATM (2026-12-14) - `scripts/iv_termstructure.py`
- Inputs: `data/raw/cme_6e/*_options.csv` + `*_futures.csv` (9 contracts), Black-76
  via `scripts/black76.py` (SOFR rate per quote date; ACT/365F year fraction).
- Window: 2024-09-06 .. 2026-09-30 (--start --end; --vault copy).
- Outputs: `output/iv_termstructure_20261214.csv` = `data/vault/iv_termstructure_20261214.csv`
  sha256 731002508a3d627841a1d71bd7a9f629258b94417e2f5cd0231b49d7cc3a3a03 (MATCH).
- Built 14,775 ATM rows across 520 dates; expiries per day min 12 median 30 max 41.
- Skips (counters): no_futures_settle 0, no_sofr 0, f_le_0 0, no_informative_strikes 6,453,
  no_bracket 13,150, t_le_0 0. (no_bracket = strikes do not bracket F on that
  (qd, ex, contract) group after informative-filter; those groups get no ATM row.)
- ATM snapshots (annualised decimal): 2024-09-06 1M 5.75% / 3M 6.16% / 6M 6.09%;
  2025-01-02 8.83/8.55/8.26; 2025-06-02 8.52/8.24/8.03; 2026-01-02 5.15/5.51/5.72;
  2026-06-02 5.04/5.18/5.56; 2026-09-30 5.93/6.12/6.12 (90d flat-extrapolated at grid edge).
- Fixed this session: exact-hit branch for listed strike == F (was IndexError in the
  `(below or above)[0]` path); rebuild exited 0.
