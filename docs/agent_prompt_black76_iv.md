# Hand-off brief: self-built EUR/USD implied vol (Black-76 from CME 6E options)

You are picking up work on an existing, working project. Read this brief fully
before touching anything, then follow the reading order in section 0.

---

## 0. Read first, in this order

1. `PROJECT_JOURNAL.md` - read the **tail** (last ~15 sessions; the file is
   large and covers many workstreams). It is the cross-chat source of truth and
   you must append your own session entry at the end when done. Do not rewrite
   earlier entries.
2. `docs/option_price_research.md` - why options are priced the way they are in
   this project (Garman-Kohlhagen, forward-struck, realised vol + premium).
   Note: its section 5c about FRED EVZ is factually wrong (id is `EVZCLS`, not
   `EVZ`; coverage 2007-11-01 .. 2025-03-11). Ignore that part; it is not your
   task, and do not edit that doc unless you are fixing that factual error.
3. `docs/bloomberg_iv_export.md` - **PART B** is the data-acquisition procedure
   you depend on (listed CME 6E chains via OMON/BDH). If the data files are
   missing, that is the doc you point the user to.
4. `docs/agent_prompt_fred_evz_iv.md` - the earlier EVZ brief. **Do not execute
   it.** It defines the same source-registry and comparison contract; keep your
   design compatible so the EVZ source can be registered later without a
   refactor.
5. Code: `scripts/market_calendar.py` (single TARGET calendar source - all date
   logic must use it), `scripts/volatility.py` (realised vol; **import it, do
   not reimplement**), `scripts/optimizer.py` (Config, Market.vol_ann,
   Market.put_formula_price, Garman-Kohlhagen), `scripts/backtest.py`
   (run_simulation), `data/manifest.md` (provenance ledger style).

---

## 1. Goal

Give the project its first **real** implied-vol source, computed in-house:

> invert listed CME **6E** (EUR/USD futures) European option settlement prices
> with **Black-76** -> implied vol per strike -> ATM (K = F) vol per expiry per
> date -> daily term structure -> annualised vol at any tenor. That value
> replaces `vol_ann(t) + vol_premium` inside the Garman-Kohlhagen pricing.

Why this route:

- **EVZ cannot cover the window.** FRED `EVZCLS` ends 2025-03-11; the locked
  backtest window is 2024-09-06 .. 2026-09-30. Dead end for this purpose.
- **The user has Bloomberg access and chose the self-built route first**: it
  gives actual option prices (usable later to validate the pricing machinery),
  and the inversion is reproducible in Python instead of trusting a vendor vol.
- **OVDV ATM vols remain the cross-check**, not the primary source. That is the
  whole point of the registry in section 4c: later add `bloomberg_otc`, `evz`,
  `cvol` and compare.

Locked window: **2024-09-06 .. 2026-09-30**. If the delivered export covers
less, process what exists, state the actual coverage prominently, and never
interpolate across a missing date range as if it were present.

---

## 2. Hard rules (violating these fails the task)

1. **Point-in-time.** CME settlements are published after the US close. A
   decision on date `t` may use only settlements dated **<= t-1**. Enforce in
   code (assert), and record the vintage in the outputs.
2. **No parameter tuning.** All model parameters are PROVISIONAL and the window
   is locked. You are adding a data source, not calibrating the model.
3. **Do not modify** `market_calendar.py`, `volatility.py`, `reference_kernels.py`,
   the numeric defaults in `optimizer.Config`, or any existing output file. The
   only permitted edits are the additive seam in section 4e.
4. **Never fabricate data.** No synthetic option prices, no invented IVs, no
   "roughly plausible" fills for missing dates. If the exports are absent,
   deliver the template + validator + README (section 3), then stop and ask.
5. **Units are explicit everywhere**: option price and strike in **USD per
   EUR**; vol **annualised decimal** (0.063 means 6.3%). No vol points in code,
   vol points only in printed reports.
6. **stdlib only** (no pandas/numpy), Python 3.11, ASCII-only source files.
   Match project style: constants block at the top, small pure functions,
   `sys.exit("error: ...")` with an actionable hint, printable `label value`
   output.
7. **Every reported number must be reproducible** by a single gate script.

---

## 3. Input data contract (the user supplies; you validate)

The workspace network is blocked by CME (HTTP 403) and FRED cannot cover the
window, so the data arrives as exports from the user's Bloomberg terminal,
produced following `docs/bloomberg_iv_export.md` PART B. Expected layout:

```
data/raw/cme_6e/<CONTRACT>_options.csv     # e.g. ECZ4_options.csv
    quote_date, expiry, option_type, strike, settle[, ivol_mid_bloomberg]
data/raw/cme_6e/<CONTRACT>_futures.csv     # e.g. ECZ4_futures.csv
    quote_date, px_settle
data/raw/bloomberg_otc_vols.csv            # optional now, needed for gate G4
    quote_date, 1m, 2m, 3m, 6m, 9m, 1y     # ATM mid vol, vol points
```

Accept a single merged long CSV as an alternative. If the export shape is
ambiguous, ask - do not silently guess which column is the price.

**First deliverable, before any modelling** - `scripts/iv_chain_io.py`:

- `--template` writes `data/raw/cme_6e/TEMPLATE_options.csv` and
  `TEMPLATE_futures.csv` (headers + exactly two rows tagged `EXAMPLE`) plus
  `data/raw/cme_6e/README_export.md` stating the column meanings, units, the
  export procedure reference and the t-1 rule.
- `--check` validates and exits non-zero listing **every** problem found:
  missing/extra column, non-numeric price, `expiry <= quote_date`,
  `strike <= 0`, duplicate `(quote_date, expiry, option_type, strike)`,
  a quote date in options with no matching futures settle, a futures file whose
  contract does not match the file name, dates outside
  2022-01-01 .. 2026-12-31.
- `--summary` prints rows, date range, contracts, expiries per contract, strikes
  per expiry, count of blank settles, count of `ivol_mid` blanks.

Run it on whatever exists and report the summary to the user verbatim.

---

## 4. Modules to build

### 4a. `scripts/black76.py`

- `black76_price(F, K, T, r, sigma, is_call)` - standard Black-76:
  `d1 = (ln(F/K) + 0.5*sigma^2*T)/(sigma*sqrt(T))`, `d2 = d1 - sigma*sqrt(T)`,
  `DF = exp(-r*T)`, call `= DF*(F*N(d1) - K*N(d2))`, put by parity.
- `black76_implied_vol(price, F, K, T, r, is_call)` - **bisection** (bracket
  `1e-4 .. 5.0`, 200 iterations, tol `1e-10`). Return `None` when `price <= 0`,
  `price <= intrinsic + 1e-9`, or the bracket fails. Bisection cannot diverge;
  do not bother with Newton.
- `put_call_parity_gap(call_px, put_px, F, K, T, r)` -> gap in price units and
  in vol points; `implied_from_both(...)` -> `(iv_put, iv_call, gap_volpts)`.
- Discount rate: read SOFR from the newest `data/SOFR_full_*.csv`, point-in-time
  (`rate date <= t-1`), average over `[t, expiry]`. If wiring a full curve takes
  more than ~30 lines, the average is acceptable **provided** you log it.
  Mandatory check: print IV with `r` vs `r = 0` on one sample date - ATM
  difference must be < 0.05 vol pt; larger means a bug, not a modelling choice.
- Unit tests inside the module's `__main__`: price -> IV -> price round trip for
  sigma in {0.02, 0.05, 0.10, 0.20}, T in {30/365, 0.5, 2.0}, K/F in
  {0.90, 0.95, 1.00, 1.05, 1.10}; zero price -> None; exact-price parity gap 0.

### 4b. `scripts/iv_termstructure.py`

Per `(quote_date, expiry)` build the ATM vol:

- If a strike equals `F` within half a strike step: use it; prefer the **OTM**
  side (put when `K < F`, call when `K > F`); if both sides are valid and differ
  by more than 1 vol pt, average them and set a flag.
- Otherwise take the strikes bracketing `F` (one put below, one call above) and
  interpolate **linear in variance along log-strike**:
  `w = (ln F - ln K1)/(ln K2 - ln K1)`,
  `var = (1-w)*var1 + w*var2`, `iv = sqrt(var)`. Say this in a docstring.
- Require `T > 0` (`quote_date < expiry`) and `F > 0`; otherwise skip with a
  counter (report counters at the end, never silently drop).
- Output long format:
  `date, expiry, days_to_expiry, contract, F, iv_atm, n_strikes_used, method,
  flags` -> `data/vault/iv_termstructure_<YYYYMMDD>.csv` once frozen (working
  copy in `output/` until then).
- API for the registry: `atm_iv(date, tau_days) -> float | None` - bracket the
  two expiries around `tau` and interpolate in **total variance**
  (`sigma^2 * tau`); flat-extrapolate with a one-time logged warning outside the
  grid; `None` when the date has no data at all.
- CLI: `python scripts/iv_termstructure.py --start 2024-09-06 --end 2026-09-30`
  prints a coverage table (days with data, expiries per day, and the ATM 1M/3M/6M
  snapshot for a few dates).

### 4c. `scripts/iv_sources.py` - the registry

This is what makes "add the other sources later and compare" possible. Keep it
boring and uniform:

```python
SOURCES = {
    "cme_black76": CmeBlack76Source(),     # this task
    # "bloomberg_otc": ...,  # later
    # "evz": ...,           # later
}
```

Every source implements `get_ann_iv(asof: date, tau_days: int) -> float | None`
(annualised decimal, `None` outside coverage) and a `meta` dict:
`name, source_kind (listed|otc|index|realised), granularity, tenor_grid, first,
last, as_of_lag_days, annualization, proxy_note, citation`.

The **lag is enforced inside the source** (`asof` -> data dated
`<= asof - lag`), so callers cannot accidentally look ahead. `cme_black76`
uses `as_of_lag_days = 1`.

CLI: `--list`, `--show cme_black76`, `--value 2026-08-17 60`.

### 4d. `scripts/iv_compare.py`

Sources side by side, same scaling for all:

- `realised` - wrap `scripts/volatility.py` (60d window, sqrt(252)); do not
  reimplement it.
- `cme_black76` - this task.
- `bloomberg_otc` - only if `data/raw/bloomberg_otc_vols.csv` exists; register
  it as a second source (linear-in-variance over 1m/2m/3m/6m/9m/1y, flat beyond
  1y, lag 1).

For a `(bid, award)` pair, `K = mc.count_business_days(mc.TARGET, bid, award)`
and every source is scaled with that identical `K`. Print annual vol, scaled
vol, and pairwise gaps in vol points. A source with no data prints
`n/a (coverage)` - **the comparison never falls back silently**.

`--pairs FILE` (csv: `bid,award`) and `--csv OUT`; default to the demo pairs
already used in the project's tests.

### 4e. Integration seam (smallest possible, off by default)

- `optimizer.Config`: add `iv_source: str = "none"` (additive; default keeps
  today's behaviour).
- `Market`: accept that string and store `self.pricing_vol_src` (last used).
  In `put_formula_price`, if `iv_source != "none"` and the registry returns a
  value for `(t - lag, tau_days)`, use it as `sigma` and set
  `pricing_vol_src = "iv:<name>"`; otherwise fall back to
  `vol_ann(t) + vol_premium` and set `"proxy"`.
- `backtest.run_simulation`: pass `cfg.iv_source` to the market; tally decisions
  by `pricing_vol_src` and print the tally in the run summary. With
  `iv_source == "none"` the demo output must be **byte-identical** to today -
  prove it by diffing the CSV.
- `docs/decisions.md`: one entry for the t-1 lag, one for the discounting
  choice, one for the fallback policy.
- **Do not touch** `montecarlo.py`, `optimizer_app.py`, `premium_budget_pct`,
  `vol_premium`.

---

## 5. Acceptance gates - `scripts/_test_iv.py` (prints PASS/FAIL lines)

| gate | criterion |
|---|---|
| G1 | validator: TEMPLATE passes; 6 malformed fixtures each rejected with a specific message |
| G2 | Black-76 round trip: max abs IV error < 1e-6 over the grid; parity gap < 1e-6 on exact prices |
| G3 | vs vendor `IVOL_MID`: median abs diff <= 0.5 vol pt, p95 <= 1.5; print the 5 worst (date, expiry, strike, ours, vendor). A median offset > 0.5 is a **bug** in discounting or in the expiry/T convention - investigate before proceeding |
| G4 | vs OVDV ATM 1M/3M/6M on >= 20 common dates: mean abs diff <= 1.5 vol pt; report mean signed diff and document the basis (listed vs OTC), do **not** "correct" it by shifting |
| G5 | point-in-time: every source returns None/fallback before its first row and never reads a row dated >= asof (assert over a random 200-date sample) |
| G6 | regression: `scripts/_test_optimizer.py` green; demo backtest with `iv_source="none"` byte-identical |
| G7 | baseline vs `iv_source="cme_black76"` on the overlapping window: decision tally (iv vs proxy), mean sigma per policy, delta vs baseline. Report only - no tuning |

---

## 6. Deliverables

1. The five modules above + `scripts/_test_iv.py`.
2. `docs/iv_selfbuilt.md`: method and formulas, strike and tenor interpolation,
   as-of policy, coverage table, gate results, and **known limitations**
   (listed-vs-OTC basis, no smile in v1, expiry grid gaps, discounting
   approximation if used).
3. `data/manifest.md`: entry for the vaulted term structure + checksums of the
   raw exports (style of the existing ledger).
4. A journal session at the end of `PROJECT_JOURNAL.md` (short, factual:
   files, decisions, gate results, open items).
5. Final report to the user: coverage table, gate table, baseline-vs-IV numbers,
   and an explicit list of what is **not** done.

---

## 7. Out of scope

- EVZ / `EVZCLS` (separate brief exists; the registry must accept it later).
- CVOL, OVDV as the *primary* source, FXE/ETF options.
- Skew / 25-delta / risk reversals / butterflies. **ATM only** in v1.
- Tuning `vol_premium`, `premium_budget_pct`, or any locked parameter.
- `montecarlo.py`, `optimizer_app.py`, the GUI.

---

## 8. If the user has no exports yet

Run `iv_chain_io.py --template`, hand the user `README_export.md` plus
`docs/bloomberg_iv_export.md` PART B, and **stop**. Do not invent a data
pipeline output that has not been fed real prices. While waiting, you may build
4a (Black-76 + tests) since it needs no data.