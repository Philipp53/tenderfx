# Hand-off brief: real CME 6E implied vol via Databento (replaces the Bloomberg data step)

Decision (user, 2026-12-12): Bloomberg terminal is off the table. The self-built
Black-76 route from `docs/agent_prompt_black76_iv.md` stays the design; only the
**data acquisition** changes, to Databento's CME Globex feed (`GLBX.MDP3`).
Everything in that brief (hard rules sec. 2, modules sec. 4, gates sec. 5) still
applies unless overridden below. Read it first, then `docs/decisions.md` sec. 9,
then the tail of `PROJECT_JOURNAL.md`.

---

## 0. Corrections to your last two status messages (do not repeat these claims)

1. **CME's free settlement files are NOT a historical source.** The FTP was
   retired in 2024; the free DataMine "Settlements" dataset is *top day only*
   (each day's file overwrites the previous). Historical EOD must be bought.
   The "free, full window, one file per day" option does not exist - drop it.
2. **CVOL history is licensed, not free.** EUVL end-of-day history is sold via
   DataMine (licence + fees). It is also a single 30-day ATM-style index, so
   it cannot give a term structure. It is a *cross-check candidate only*.
3. EVZCLS stays frozen at 2025-03-11 (your own re-check). Cross-check only.

## 1. Why Databento

- Same underlying data Bloomberg would have given: CME 6E option + futures
  **settlement prices**, full window 2024-09-06 .. 2026-09-30.
- Pure Python API, runs on the user's machine - no terminal, no machine hopping.
- New accounts get free usage credit; cost can be priced **before** any
  download with `client.metadata.get_cost(...)` (free call).

## 2. User prerequisites (the user does these, not you)

- Create the Databento account and API key; put it in env var
  `DATABENTO_API_KEY` (or a git-ignored `.env`). **Never** print, log, commit
  or write the key into any file you create.
- `pip install databento` if missing.
If the key is missing, stop and tell the user exactly this; do not proceed.

## 3. Fetch script: `scripts/fetch_databento_6e.py`

Three phases, each a CLI sub-command, each idempotent (skip files already present):

**3a. `probe` (cost-free, run first).**
- `metadata.get_cost` for each request below over the full window; print cost
  per schema and total. **If total > USD 25 or > remaining credit, STOP and
  report to the user** with the numbers. No download in this phase.
- Pull a 3-day sample of `definition` and `statistics` and print the field
  names / stat_type counts so the mapping in 3c is grounded in the real data,
  not in assumptions.

**3b. `fetch`.** Dataset `GLBX.MDP3`, `stype_in="parent"`:
- `definition` for `6E.FUT` and the EUR/USD option parent(s) - instrument_id,
  raw_symbol, expiration, strike_price, instrument_class (C/P), underlying,
  CFI code, currency, display factor. Option definitions are needed for every
  date (new strikes get listed), so pull them for the whole window.
- `statistics` for the same parents - keep only settlement-price records
  (`stat_type == SETTLEMENT_PRICE`); keep `ts_ref`/trade date and `ts_recv`.
- Save raw DBN/parquet under `data/raw/databento_6e/` (+ add to `.gitignore`
  if large). Log the request params and cost in `data/manifest.md`.

**3c. `convert`.** Write exactly the CSV shape `iv_chain_io.py` already
validates (`data/raw/cme_6e/TEMPLATE_options.csv`, `TEMPLATE_futures.csv`):
`quote_date, expiry, C/P, strike, settle` + futures `px_settle`.
`ivol_mid_bloomberg` stays empty (column is optional). Join options to their
underlying future via the definition's underlying id, not by name guessing.

## 4. Things you must verify from the data, not assume

1. **Exercise style.** CME lists both American- and European-style EUR/USD
   options under different codes. Read exercise style from the CFI code
   (3rd char A/E) and use **European** series for Black-76. If only American
   series have usable coverage, stop and report - do not silently invert
   American prices with Black-76.
2. **Option parent symbol(s).** Discover them from the definition sample
   (do not hardcode from memory); record the chosen ones in `decisions.md`.
3. **Price scaling.** Apply Databento's fixed-price scale (1e-9) and the
   instrument's display factor; sanity check: 6E futures settles ~1.0-1.25.
4. **Point-in-time.** Settlement for trade date d is usable only from t = d+1
   (decisions.md 9a). The convert step stamps trade date; the t-1 lag stays
   inside the `cme_black76` source as already designed.
5. **Coverage.** Report per month: #dates, #expiries, #strikes with settle.
   Missing dates stay missing - never interpolate across them.

## 5. Gates

- G1, G2, G2b, G5, G6, G7: run as designed on the Databento-sourced CSVs.
- **G3 (vs IVOL_MID) and G4 (vs OVDV ATM): mark `BLOCKED - no vendor vol
  reference (Bloomberg unavailable)`**. Do not delete them.
- Add **G3-alt (weak, informational):** 30d ATM from our term structure vs
  EVZCLS on the overlap 2024-09-06 .. 2025-03-11 - report median and MAD of
  the difference, plus correlation of daily changes. Label it as a sanity
  check (EVZ is CBOE's FXE-based index, not the same contract), not a pass/fail
  replacement for G3/G4.
- Add **G-RV (informational):** IV vs realised vol from `scripts/volatility.py`
  over the full window (IV should mostly sit above RV; report the spread).

## 6. Then finish the blocked pipeline

With data in hand, complete what decisions.md sec. 9 lists as blocked:
`iv_termstructure.py`, `iv_sources.py` registry (register `cme_black76`;
leave `bloomberg_otc` slot unused; register `evz` as cross-check source),
`iv_compare.py`, and the off-by-default `Config.iv_source` seam with the
`pricing_vol_src` audit field. Record the fallback policy in decisions.md 9.

## 7. Fallback if Databento fails (cost, coverage or exercise-style)

Stop and report with numbers. Options for the user to choose, in order:
(1) CME DataMine purchase of 6E options EOD for the window (same CSV shape);
(2) DataMine CVOL EUVL EOD as an ATM-only source (design change: no Black-76,
G2 inapplicable - needs user sign-off); (3) keep the proxy
`vol_ann + vol_premium`, documented, plus G3-alt and G-RV as evidence.
Do not pick among these yourself.

## 8. Deliverables / reporting

- Scripts above, CSVs in `data/raw/cme_6e/`, `_test_iv.py` output (PASS/FAIL/BLOCKED lines).
- `decisions.md` sec. 9 updated (data source, parent symbols, exercise style,
  fallback policy); `data/manifest.md` provenance rows incl. cost paid.
- One journal entry appended to `PROJECT_JOURNAL.md`.
- Final message to the user: coverage table, total cost, gate results, and
  one chart of 30d ATM IV vs realised vol vs EVZ overlap. No other claims
  about data availability unless you verified them in this session.
