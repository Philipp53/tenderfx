# tenderfx-hedge — Data sources, licensing and acquisition

This skill ships a **small, lawful, self-contained** data set so the core workflow runs offline from a clean checkout. Everything under `data/` is public or derived-from-public data. Nothing paid, licensed-restricted, or personal is included.

## Shipped files

| File | Content | Source | License / attribution |
|---|---|---|---|
| `eurofxref-hist.csv` | Daily ECB reference rates (USD per EUR, 1999-11-04…2026-11-09) | European Central Bank | Free to use with attribution — "ECB reference rates" |
| `ECB Data Portal_20261110122907.csv` | ESTR overnight euro rates (2019-10-01+) | ECB Data Portal | Free (ECB Data Portal terms) |
| `SOFR_full_2026-11-11.csv` | Secured Overnight Financing Rate (2018-04-03…2026-11-09) | FRED, US Federal Reserve / US Government | Public domain (US Government work) |
| `tender_timeline.csv` | **Full** public TxDOT-derived bid timeline: all original columns, **every bidder of every contract** — 18,835 rows (one row per (ccsj, vendor) bid), letting window 2024-09-06..2026-11-05, 4,706,413 B (~4.7 MB) | Derived from public TxDOT bid tabulations (Socrata/Tableau lettings) | Public data (no login, no license restriction) |
| `timing_distribution.csv` | Award-delay statistics by letting month (ALL row p50 = 35 days) | Derived from the same public TxDOT data | Public data (derived, attribution to TxDOT) |
| `winprob_model.json` | Optional frozen win-probability model (logistic, thirds split) | Trained on the public timeline above | Public data (model artifact) |

Total shipped data ≈ 6.7 MB (6,743,684 B) — includes the full public bid timeline (~4.7 MB) so the packaged skill reproduces the repository's results exactly.

### Why every bidder of a contract must be present

The win-probability logic (`company_data.py`) derives the competitive prior for a contract from the **number of bidders on that contract**: `p0 = 1 / n_bidders(ccsj)`, counting all bids with a positive `bid_total` for the same `ccsj`. A contract trimmed by *company* would show fewer bidders than reality, inflating each remaining vendor's win probability and changing event-triggered outcomes — so the packaged skill would no longer reproduce the repository's `montecarlo.py` results. Keeping **all bidders of every contract** (trimming only by date window, never by vendor/company) preserves the true per-contract bidder counts and keeps the packaged run identical to the repository. (Date-window trimming is safe because it drops whole contracts, never individual bidders of a kept contract; this package ships the full file with no trimming at all.)

## NOTICE — excluded licensed / large data

The following were **intentionally NOT shipped** (repository hygiene per the course requirements: no secrets, private data, environments, or large caches):

- **`data/raw/databento_6e/*.dbn` (≈ 815 MB)** — PAID Databento feed (fetched with a paid key, USD 7.70). Do not redistribute. Excluded.
- **`data/Bid_Tabulations_20261110 (1).csv` (≈ 512 MB)** — full raw TxDOT bid archive. Public but too large to ship; used only by optional statistics tooling (`company_stats.py`), not by the core run.
- **CME 6E option/futures chains (`data/raw/cme_6e/`, ≈ 56 MB)** — CME market data used only by the optional implied-vol term-structure builder (`iv_termstructure.py`). Not core; not shipped.
- **Bloomberg exports** — references only; no Bloomberg data on disk.
- **`.env`, API keys, personal absolute paths** — never shipped. The Databento fetcher (`fetch_databento_6e.py`) that reads an API key is excluded from this skill.

Consequences: implied-vol features (`iv_sources.py`) and real-IC features that depend on the above default to **off**; the core run (FX scenarios from ECB rates, event-triggered outcomes from the full bid timeline, Black-76 pricing, CVaR optimisation) needs only the shipped files.

## How to acquire more data

- **Full TxDOT bid timeline / tabulations:** TxDOT publishes bid tabulations and letting data via their Socrata open-data portal (`https://data.txdot.gov` and the TxDOT letting page). Rebuild `data/tender_timeline.csv` from the full tabulations if you need a longer or refreshed letting window (the shipped file covers 2024-09-06..2026-11-05 with all bidders); keep the same CSV columns so the loaders work unchanged.
- **ECB reference rates / ESTR:** free downloads from the ECB website and ECB Data Portal (`https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html`). Replace `eurofxref-hist.csv` with a newer daily export (same `Date,USD,…` layout) to refresh rates.
- **SOFR:** free CSV from FRED (`https://fred.stlouisfed.org/series/SOBFRATE` / `https://fred.stlouisfed.org/series/SOFR`). `black76.py` picks the newest `SOFR_full_*.csv` in `data/` automatically.
- **Optional win-probability model:** retrain with `winprob_model.py` (in the source repository's `scripts/`) on the full timeline, then point the skill at it via `--winprob` or env `TENDERFX_WINPROB`.
- **CME 6E chains / Databento:** only if you want implied-vol / real-IC features; they are paid/derived and intentionally outside the shipped package. See the source repository's `iv_termstructure.py` and `fetch_databento_6e.py` (which requires your own paid key — do not commit keys).
