# data dictionary — 4000H project (frozen 2026-11-11)

One section per input dataset. "Frozen" = original kept byte-identical in
`data/vault/` (see data/manifest.md for market files). All date parsing in code
uses scripts/market_calendar.py conventions (never ad-hoc).

## 1. eurofxref-hist.csv (working) — ECB EUR/USD reference rates
- Path: `data/eurofxref-hist.csv` · vault: `data/vault/eurofxref-hist_2026-11-10.csv`
- 7,132 rows · 1999-01-04..2026-11-09 · TARGET days only · same-day ~16:00 CET
- Columns: `Date` (ISO yyyy-mm-dd), `USD` (1 EUR in USD; blank/N/A = missing)
- Usage: spot S(t) = fx_asof(t); vol window = daily log returns
- No missing USD; validated Session 4 + Session 10.

## 2. ECB Data Portal_20261110122907.csv — Euro short-term rate (ESTR)
- Path: `data/ECB Data Portal_20261110122907.csv` · vault: `.../ECB_Data_Portal_ESTR_2026-11-10.csv`
- 1,821 rows · 2019-10-01..2026-11-09 · TARGET days · lag D+1 08:00 CET
- Columns: `DATE`, `Euro short-term rate (EST.B.EU000A2X2A25.WT)` (percent)
- Usage: EUR risk-free leg; estr_asof(t) = value dated t-1 (published t morning)

## 3. SOFR.csv — user-supplied FRED export (original)
- Path: `data/SOFR.csv` · vault: `.../SOFR_2026-11-10.csv`
- 1,305 rows · 2021-11-08..2026-11-06 · US Fed days · 58 holiday blanks
- SUPERSEDED by #4; kept as original.

## 4. SOFR_full_2026-11-11.csv — FRED full published history (authoritative)
- Path: `data/SOFR_full_2026-11-11.csv` · vault: `.../SOFR_full_2026-11-11.csv`
- 2,245 rows · 2018-04-03..2026-11-09 · 2,149 values, 96 Fed-holiday blanks
- lag D+1 08:00 ET; overlap identical to #3 on all 1,247 shared days
- Usage: USD risk-free leg; sofr_asof(t) = value dated t-1
- Rule-calendar facts it fixed: Juneteenth only a holiday from 2021;
  2018-12-05 special closure; Sat holidays observed Friday; Veterans Sat NOT
  observed. See scripts/_verify_sofr_full.py.

## 5. Bid_Tabulations_20261110 (1).csv — TxDOT bid tabulations (536 MB)
- Path: `data/Bid_Tabulations_20261110 (1).csv` (NOT vaulted — 536 MB)
- 42 columns; header in `data/_tmp/txdot_header.txt`; stream-read only
- let dates: **2024-09-06 .. 2026-11-06** (1,045,326 rows with let date)
- Row granularity: bid ITEM (a project × bidder has many rows, one per bid item)
- Key columns: `PROJECT ACTUAL LET DATE` (format `"2026 Oct 07 12:00:00 AM"`),
  `CONTROLLING PROJECT ID (CCSJ)` (format `0000-00-000`), `CONTROL SECTION JOB
  (CSJ)`, `VENDOR NAME` (bidder), `BID TOTAL AMOUNT`, `LOW BIDDER FLAG`, `BID
  RANK SEQUENCE NUMBER`, `ENGINEER'S ESTIMATE AMOUNT`, `COUNTY`, `DISTRICT/
  DIVISION`, `PROJECT NAME`, `PROJECT TYPE`, `PROJECT CLASSIFICATION`
- NO award date in this file (verified Session 7); no award status.
- Same depth as Socrata mirror `de7b-7dna` (1,045,735 rows, 2024-09-06..2026-11-10).

## 6. Recapitulation Socrata `h3h6-qwdh` — contract execution milestones
- Live dataset, queried by API (not downloaded wholesale)
- Join key: `controlling_project_id_ccsj` (matches bid-tab CCSJ format with dashes)
- Fields used: `controlling_project_id_ccsj`, `project_actual_let_date`,
  `execution_date`, `contract_status` (ACTV/PEND/...), `contractor`,
  `original_contract_bid_price`
- execution_date = contract signing milestone (proxy for award, ~+39 d median)
- Coverage on mature lets: 100% filled (probe 2025-06-12, 2025-12-11); recent
  Oct-2026 lets still PEND → window ends 2026-09-30 for outcome checks.

## 7. txdot_award_status_2026-11-11.csv — legacy award-status snapshot
- Path: `data/raw/txdot_award_status_2026-11-11.csv` (parsed 2026-11-11)
- Source: live www.dot.state.tx.us `.../results/awardeds.htm` (state) +
  `awardedl.htm` (local), frozen "Last Update 2024-12-17"
- 145 records: 69 STATE + 76 LOCAL; lets 2024-11-13..2024-12-04; 141 AWARDED,
  4 REJECTED
- Columns: `source`, `let_date` (MM/DD/YYYY), `seq_no`, `ccsj`, `total_bid`,
  `status` (AWARDED/REJECTED), `company`, `hub`
- Award-status only; NO award date. Provenance HTML kept in data/raw/.

## 8. Derived (to build in next phase, schemas frozen here)
- `tender_timeline.csv`: one row per tender (letting_date, ccsj, seq_no,
  project_id, county, district, bidder, bid_total, rank, status,
  award_date, award_source ∈ {commission, execution_proxy, NULL-REJECTED},
  days_bid_to_award) — build by joining #5 (distinct CCSJ+bidder+rank at item
  level) with #6 (execution) and #7 (status); never drop unmatched rows.
