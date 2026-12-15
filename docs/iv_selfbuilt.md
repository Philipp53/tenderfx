# Self-built implied vol: CME 6E listed options (Databento GLBX.MDP3)

This document describes the in-house implied-vol source built from listed CME
6E (EUR/USD futures) European option settlements, the modules that feed it, and
the gates that verify it. Design decisions are logged in `docs/decisions.md`
section 9; the data provenance ledger is `data/manifest.md`.

## 1. Purpose and scope

The model needs an implied-vol number for each decision date `t` and horizon
`tau` (calendar days to the option bucket) inside the locked backtest window
2024-09-06 .. 2026-09-30. The value must be **knowable at `t`** (point-in-time,
settlement lag 1 day) and reproducible by one gate script.

Units everywhere: **annualised vol as a DECIMAL** (0.065 = 6.5%), USD per EUR
for prices, ACT/365F for time to expiry.

## 2. Data provenance (Databento GLBX.MDP3)

- Dataset `GLBX.MDP3` (CME Globex MDP 3.0, official venue statistics), window
  2024-09-06 .. 2026-09-30, `stype_in=parent`.
- Futures parent `6E.FUT`; option parents `EUU.OPT, 2EU.OPT, 3EU.OPT, 4EU.OPT,
  WE1.OPT..WE4.OPT, MO2.OPT..MO5.OPT, SU1.OPT..SU3.OPT, TU1.OPT..TU3.OPT`
  (all 6E option expiries on the standard monthly / weekly cycle).
- Raw DBN files in `data/raw/databento_6e/` (git-ignored): definitions
  (futures + options-all) and statistics (futures + options-all). Total
  estimated cost USD 7.70 (see `data/manifest.md`; actual billing on the
  Databento portal).
- Convert step (`python scripts/fetch_databento_6e.py convert`) turns the DBN
  files into per-contract CSVs `data/raw/cme_6e/<symbol>_options.csv` and
  `<symbol>_futures.csv`, plus the audits
  `data/raw/databento_6e/exercise_style_report.csv` and
  `coverage_report.csv`.

### Exclusion rules applied by convert (user-mandated)

1. **instrument_class T / CFI OMXFPS excluded** - option spreads, not singles.
   Only `security_type OOF` with `instrument_class` C or P is kept.
2. **European-only** - CFI 3rd character must be `E` (OCEFPS / OPEFPS).
   Non-E rows are excluded from the CSVs and audited in
   `exercise_style_report.csv`; gate **G8** fails the acceptance run if any
   C/P row in the audit is not E.
3. **Underlying joined by `underlying_id`** (never by name guessing) to the
   `6E.FUT` outrights (`instrument_class F`).
4. **Final settlement message per contract/day** - `stat_type == 3` rows,
   ranked by `stat_flags` bit0 (final) then bit1 (actual) then sequence, one
   row per `(instrument_id, ts_ref)`. `ts_ref` is the session date.
5. **T <= 0 dropped** - rows whose expiry is on/before the quote date carry no
   vol information.

### Published conventions

- Settlement dated `d` is usable only from `d+1` (`as_of_lag_days = 1`,
  decisions.md 9a).
- Discounting: flat point-in-time SOFR (`black76.sofr_rate`), ACT/365F.
- Time to expiry: calendar days / 365.

## 3. Module map

| Module | Role |
|---|---|
| `scripts/fetch_databento_6e.py` | fetch + convert (rules above), manifest append |
| `scripts/black76.py` | Black-76 price / IV inversion / parity / SOFR |
| `scripts/iv_chain_io.py` | export validator + summaries (iv_chain_io shape) |
| `scripts/iv_termstructure.py` | per-date ATM vol term structure from the CSVs |
| `scripts/iv_sources.py` | registered point-in-time sources + registry |
| `scripts/iv_compare.py` | source comparison harness for decision horizons |
| `scripts/optimizer.py` / `backtest.py` | pricing-vol seam (`Config.iv_source`) |
| `scripts/_test_iv.py` | acceptance gates G1..G8 + informational G3-alt / G-RV |

### `iv_termstructure.py`

For each quote date, builds the ATM vol from the listed singles:
- strikes on the futures settle ladder are optional - the ATM strike is
  bracketed by the two strikes straddling the forward, each side inverted with
  Black-76 on the final futures settlement of the same contract/day;
- per-expiry ATM vol is total-variance interpolated to the requested tau
  (30/60/90d), flat-extrapolated past the last listed expiry with a one-time
  warning;
- every row records the as-of date so no consumer can confuse vintage.

Output: `output/iv_termstructure_<YYYYMMDD>.csv` and, with `--vault`, a frozen
copy in `data/vault/` (the copy `iv_sources` prefers).

### `iv_sources.py`

`SOURCES` registry, each answering `get_ann_iv(asof, tau_days) -> float | None`
(annualised decimal; None = nothing knowable at asof - never fabricated):

- `cme_black76` (listed, lag 1): reads the newest frozen term-structure CSV;
- `realised` (lag 0): realised vol of EUR/USD ECB reference rates, 60-day
  window / min 30 returns / sqrt(252), same estimator as `volatility.py`;
- `evz` (lag 1): CBOE EVZ index / 100, frozen 2025-03-11 - cross-check only
  (different contract, single 30d tenor);
- `bloomberg_otc`: reserved slot, not registered (no vendor exports -> G3/G4
  BLOCKED).

Each source records `last_data_date` / `last_tau_days` for auditability.

### Pricing-vol seam (`optimizer.py` / `backtest.py`)

`Config.iv_source: str = "none"` is **off by default**; with `"none"` every
run is byte-identical to the pre-seam behaviour (G6 golden). When set to a
registered source name, `Market._pricing_iv(t, tau_days)` returns the source
value for the pricing branch and the run records:

- `market.pricing_vol_src`: `"proxy"` (realised + `vol_premium`) or
  `"iv:<source>"` - the origin of the last priced option;
- `market.pricing_vol_tally`: `{origin: count}` over the run;
- `market._sigma_log`: every sigma used, for the mean.

Unknown sources raise `ValueError` - the seam fails loudly on configuration
bugs instead of silently falling back.

### `_test_iv.py` gates

- G1 validator, G2 round trip, G2b discounting sanity (always run);
- G8 European-only gate (user-mandated; FAIL on non-E CFI);
- G5 real point-in-time (200 random as-of dates x tenors, plus before-first
  probes; each answer must equal the value recomputed from rows dated before
  the lag);
- G7 demo backtest `iv_source="none"` vs `"cme_black76"` (tally / mean sigma /
  pnl delta);
- G3/G4 vendor comparison: **BLOCKED** until Bloomberg exports exist
  (`docs/bloomberg_iv_export.md` PART B) - a blocked gate is not a pass;
- G3-alt / G-RV: informational sanity only (never FAIL);
- G6 regression: `_test_optimizer.py` green and the demo CSV byte-identical to
  the pre-seam golden `b8b5f5d4...`.

## 4. Reproducibility

```
python scripts/fetch_databento_6e.py convert        # one-time, from the DBN files
python scripts/iv_chain_io.py --check && --summary  # export validation
python scripts/iv_termstructure.py --start 2024-09-06 --end 2026-09-30 --vault
python scripts/iv_sources.py                        # registry + sample lookups
python scripts/iv_compare.py --csv iv_compare.csv   # horizon-scaled comparison
python scripts/_test_iv.py                          # full gate suite
```

Every number reported in the IV workstream is reproducible from
`python scripts/_test_iv.py` (plus the CSVs above).
