# Tableau export — Awarded/Rejected status (received 2026-11-11)

The only interactive step in the data pipeline. Agent network is TLS-blocked
from tableau.txdot.gov (verified), so this export must be done from a browser.

## What was received

- File: `data/hyperfile_data.csv` (frozen in `data/vault/tableau_awardedorrejectedprojects_2026-11-11.csv`).
- 4,058 rows / 4,028 distinct CCSJ, lets **2024-11-06 → 2026-11-10**.
- Columns: Seq Nr, District, County, Highway, **Ccsj**, **Let Date**,
  Combo Project Let Low Bid Total, **Status**, **Vendor Name**, Hub, links…
- Status: **Awarded 4,006 · Rejected 52**; Vendor Name = winning low bidder
  (verified vs bid CSV low-bidder flag on 400 sampled CCSJs; the only
  mismatches are re-let projects).
- **NOTE: the crosstab has NO award-date column** — the only date field is
  Let Date (verified by scripts/_analyze_tableau.py and manual inspection).

## What this file is / is not

- **Status + winner are authoritative** for lets 2024-11-06..2026-11-10:
  `Awarded` → that vendor won; `Rejected` → everyone lost; absent → undecided.
- It is **NOT** a source of award dates. True Commission award dates are not
  available in this worksheet.
- Caveat: rows for the newest lets (Oct–Nov 2026) are already marked
  "Awarded", which conflicts with live Recapitulation status (PEND) — treat the
  status of lets after ~mid-Sep-2026 as provisional (see docs/decisions.md §6).

## Award-date policy (final, per user hand-off 2026-11-11)

- `award_date = Recapitulation execution_date` (contract signing),
  `award_source = "execution_proxy"` (documented ~+39 d post-award upper bound),
  built once into `data/tender_timeline.csv` (P3).
- REJECTED rows keep `award_date=NULL`, `award_source=NULL-REJECTED` and are
  kept as loss observations.
- The Tableau export supplies authoritative Awarded/Rejected status + winner;
  the legacy `awardeds.htm`/`awardedl.htm` pages supply status for late-2024
  lets (frozen 2024-12-17, no award date).

## If a true award-date column ever appears

If Tableau **Download → Data** ever exposes an award-date field not shown in
the worksheet, re-export it and we can upgrade `award_source` to
`commission` for those records. Not currently available.
