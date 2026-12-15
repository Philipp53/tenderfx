# company_bid_extractor.py — spec & usage

Extracts bid-tabulation data for a randomly chosen company and emits the
tender dataset that feeds the optimizer. Written for the TxDOT bid tabulations
CSV (`data/Bid_Tabulations_20261110 (1).csv`) + Tableau Awarded/Rejected
crosstab as the award source (true Commission award dates).

Stdlib-only (csv, argparse, datetime, random, hashlib), like the rest of
`scripts/`.

## Inputs (user-supplied)

| Flag | Meaning |
|---|---|
| `--first YYYY-MM-DD` | earliest **bid/let date** that may flow into the model |
| `--last YYYY-MM-DD` | **award/signing cutoff**; tenders decided after this are excluded from the window |
| `--min-contracts N` | all-time distinct-contract **exclusion threshold** AND the required number of decided contracts **in the window** (same parameter, per user decision) |
| `--seed N` | random seed → reproducible pick |
| `--bid-csv PATH` | default `data/Bid_Tabulations_20261110 (1).csv` |
| `--award-file PATH` | Tableau crosstab CSV (required for pick runs; not needed for `--list-companies`) |
| `--aliases PATH` | optional 2-col CSV `from,to` to normalize awardee names to bid-CSV vendor names |
| `--cache PATH` | tender-summary cache (default `output/extractor_cache/tender_summary.csv`); rebuilt when bid CSV mtime changes or with `--rebuild` |
| `--out DIR` | output directory (default `output/`) |
| `--list-companies` | write `company_contract_counts.csv` and print top companies; no award file needed |
| `--max-attempts K` | try at most K random survivors (0 = all) |

## Algorithm

1. Stream the bid CSV once (536 MB): drop engineer-estimate pseudo-rows
   (vendor `Txdot Engineer's Estimate`, rank `EE`); group by
   `(CCSJ, VENDOR NAME)`; collapse alternative-bid variants to a primary bid
   (low-bidder flag → best rank → lowest total). One tender = one
   company-bid on one contract.
2. All-time distinct-contract count per company → exclusion list: drop every
   company with `total_contracts < --min-contracts`.
3. Shuffle survivors with `random.Random(--seed)` and try each in order:
   count decided tenders in window (`let ≥ first` and (award date ≤ last or
   REJECTED with let ≤ last)); accept the first company with
   `decided_in_window ≥ --min-contracts`. Continue until `--max-attempts`
   exhausted; error if none is viable.
4. Output the chosen company's full tender set (all its bids, not just the
   window), each classified.

## Award classification (statuses)

- **WON** — award record exists, awardee normalized == bidder.
- **LOST** — award record exists, awardee ≠ bidder (another company won →
  certain the award went elsewhere).
- **REJECTED** — award record says project rejected (everyone lost; kept as a
  loss observation per `docs/decisions.md`).
- **CENSORED** — no award record (right-censored: still in processing, not
  yet awarded, or award data not exported). Never counted as a loss.
- **UNKNOWN** — not let in range / other (should not occur in normal use).

`decided = WON | LOST | REJECTED`; only decided tenders with `in_window=True`
count toward the window minimum. CENSORED tenders are still delivered in the
tender CSV (flagged `in_window=False`) so the optimizer can see the
uncertainty.

## Award-file column requirements

The loader auto-detects columns by normalized name:

- required: `ccsj` (accepts `ccsj`, `controlling project id`, `project id`,
  `project number`), `status` (accepts `status`, `award status`,
  `contract status`), `award date` (accepts `award date`, `awarded date`,
  `commission award date`, `date awarded`).
- optional: awardee/company name (accepts `company`, `contractor`,
  `awarded to`, `vendor name`). If absent, the low-bidder flag is used to
  infer the winner (flagged as such in output).
- Rejected rows have status `Rejected` and an empty award date.

The real Tableau crosstab is exported manually (`docs/tableau_award_export.md`)
→ save as `awardedorrejectedprojects.csv` and pass with `--award-file`.
The header of the real file may differ from the aliases above; the loader
prints the detected header and fails with a clear message if a required
column is missing.

## Outputs

- `output/company_contract_counts.csv` — `vendor,total_contracts` (all
  companies, all-time; this is the exclusion list source).
- `output/<vendor-slug>_tenders.csv` — one row per tender of the chosen
  company: `letting_date, ccsj, county, district, project_name, project_type,
  project_classification, bid_total, bid_rank, low_bidder_flag,
  engineer_estimate, n_variants, award_date, award_status, award_source,
  days_bid_to_award, in_window`.
- `output/<vendor-slug>_run.json` — params, chosen company, attempt log,
  decided-in-window count, status counts, outputs paths.

## Censoring / truncation notes (the "last date" problem)

- Verified live: Recapitulation (Socrata `h3h6-qwdh`) shows lets through
  ~mid-Sep-2026 as `ACTV` and lets after that as `PEND`; at the current data
  end (2026-11-11) the censoring frontier is ≈ mid-Sep-2026.
- Let→execution lag: median 39 d (p25 33 / p75 48 / max 294). The Tableau
  award date is the true Commission decision date and removes most of this
  lag, but the *latest* lets are still genuinely undecided — the extractor
  keeps them as CENSORED rather than guessing.
- If `--last` is set inside the censored zone, `decided_in_window` will be
  smaller than expected; lower `--last` or accept CENSORED tenders in output.
- A company that is known to have **lost** a contract is always determinable:
  either the award record names another awardee (LOST), or the project is
  REJECTED (everyone lost). CENSORED means "not yet decided", never "lost".

## Examples

```
# see who qualifies today (no award file needed)
python scripts/company_bid_extractor.py --list-companies --min-contracts 50

# pick a company with >=50 contracts, window 2025-01-01 .. 2026-09-30
python scripts/company_bid_extractor.py --first 2025-01-01 --last 2026-09-30 \
    --min-contracts 50 --award-file data/vault/awardedorrejectedprojects.csv \
    --seed 7
```

## Tests

`scripts/_test_extractor.py` builds a synthetic 42-column bid CSV + synthetic
Tableau file and asserts classification, exclusion, window counting, variant
collapse, retry loop, and error paths (`python scripts/_test_extractor.py`).
