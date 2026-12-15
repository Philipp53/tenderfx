# Agent brief — Research & implement the FRED EVZCLS implied-volatility source (v1), built for later multi-source comparison

> Hand this text as the first message of a **new chat** (new agent, no memory of prior chats).
> Working directory: `<repo root>`

## 0. Read first (mandatory, in this order)

1. `PROJECT_JOURNAL.md` — the cross-chat source of truth. Read fully; append your session at the end when done.
2. `docs/option_price_research.md` — prior IV research (Bloomberg OVDV = gold standard; CME settlements; EVZ; Yahoo snapshot). **Two facts in section 5c are wrong and must be corrected**: the FRED id is `EVZCLS` (not `EVZ`), and the series ends **2025-03-11**, not 2018.
3. `scripts/volatility.py` — the realised-vol module. It is your **style template**: constants at top, `parse_date`, `mc.assert_decision_date` validation, `sys.exit("error: ...")` messages, label/value printed output, pure stdlib.
4. `scripts/market_calendar.py` — the single time-calendar source. Use `mc.TARGET`, `mc.assert_decision_date`, `mc.count_business_days`. Do not build your own day counter.
5. `data/manifest.md` — provenance-ledger format you must extend.

## 1. Project context (verified state — trust this, don't re-derive)

- Course project (4000H Optimization in Financial Engineering): a company sells parts in USD, pays costs in EUR, bids on contracts awarded months later. FX volatility feeds the hedge optimizer.
- Backtest window is **locked: 2024-09-06 → 2026-09-30** (see `docs/optimizer_plan.md`).
- Option pricing today uses a crude IV proxy: `Market.put_formula_price(t, ...)` prices with `sigma = vol_ann(t) + vol_premium`, `vol_premium` default **0.01** (+1 vol point). Seam: `scripts/optimizer.py` (~line 261) inside `put_formula_price`; `scripts/backtest.py` (~line 128) sets `market.vol_premium = cfg.vol_premium` in `run_simulation`.
- Parameters are **PROVISIONAL** — do not tune anything.
- Hard rules (journal + docs): point-in-time only (decisions at t use data ≤ t); methodology must predate the simulation start; never fabricate data; no silent fallbacks.

## 2. Verified data facts (checked live from this machine — rely on these)

- FRED id **`EVZCLS`** is the correct series. Download: `curl "https://fred.stlouisfed.org/graph/fredgraph.csv?id=EVZCLS"` (no API key, works). The id `EVZ` returns an HTML error page → invalid.
- Header: `observation_date,EVZCLS`. Coverage: **2007-11-01 → 2025-03-11**, 4,529 data rows, **blank values exist** on some days.
- Overlap with the locked window is only **2024-09-06 → 2025-03-11** (values ≈ 6.30 → 10.68). After 2025-03-11 there is **no EVZ data** — CBOE discontinued updates. So EVZ can never cover the last ~18 months of the locked window.
- `2025-02-24..27` are a suspicious flat run at 8.33 — flag flat runs in the research note.
- CME pages return **403** from this network (anti-scraping); don't burn time there.

## 3. Research tasks (short, cited; put in `docs/iv_sources.md`)

- Confirm EVZCLS definition from CBOE primary sources: VIX-style 30-day constant-maturity implied vol computed from **FXE (euro ETF) options**, annualised, quoted in percentage points (10.68 = 10.68%/yr); single tenor only, no skew.
- Confirm discontinuation date and why. Record both facts in `docs/option_price_research.md` §5c (fix the errors) and in your new `docs/iv_sources.md`.
- Document the **as-of convention**: EVZ is a US-close (16:15 ET) value. A decision timestamped ≤16:00 CET on day t can only use the EVZ value dated **t−1** (previous US business day). Implement lag = 1 business day, document it, make it a constant.
- Limitation to state: FXE-ETF-option proxy for spot EUR/USD vol, not the interbank OTC surface.

## 4. Implement (v1 = simple; design for adding sources later)

### 4a. `scripts/fetch_iv_evz.py`
- Download EVZCLS → working file `data/EVZCLS.csv` **and** immutable vault copy `data/vault/EVZCLS_<YYYY-MM-DD>.csv`.
- Print a provenance summary: URL, series id, download timestamp, rows, first/last date, blank count, flat-run count, sha256.
- Never silently overwrite: if a file exists, report and require an explicit `--force`.
- Do **not** hand-edit the CSV.

### 4b. `scripts/iv_sources.py` — the extensible registry (the key design point)
Uniform interface so future sources (CME CVOL, Bloomberg OVDV export, self-built Black-76 from 6E settlements, IVolatility) plug in without refactoring:

```python
SOURCES = {"evz": EvzSource}          # add "cvol": CvolSource, ... later
# every source object provides:
#   .get_ann_iv(asof: date) -> float | None   # annualised decimal (0.1068), None if unavailable
#   .meta -> dict(name, granularity, tenor, first, last, asof_convention, annualization,
#                 proxy_caveat, citation)
```

- `get_ann_iv` must apply the t−1 as-of lag itself and must assert the returned row's date ≤ asof − lag (no look-ahead ever).
- Out of coverage → return `None` (caller decides the fallback and **records** it). Missing/blank quote on the lagged date → previous available quote ≤ that date, documented.
- No classes-with-inheritance needed; a small class or dict-per-source is fine.

### 4c. `scripts/iv_compare.py` — the comparison harness (user explicitly wants this)
```
python scripts/iv_compare.py BID_DATE AWARD_DATE [--sources evz,...] [--csv OUT.csv]
```
- Validate like `volatility.py` (bid/award real TARGET data dates, award > bid, within FX range).
- Scale every series to the horizon with the **same** convention: `sigma_h = sigma_ann * sqrt(K/252)`, `K = mc.count_business_days(mc.TARGET, bid, award)`.
- Print one row per source **plus** the realised-vol row (reuse `volatility.py` logic by import, don't copy-paste), and the gap `IV − realised` in vol points.
- Print "unavailable (outside coverage)" rows explicitly, never omit them silently.
- Later sources appear automatically once registered — no edits to this script.

### 4d. Minimal opt-in wiring (default OFF, bit-identical when off)
- Add `iv_source: str = "none"` to `Config` in `scripts/optimizer.py`.
- In `backtest.run_simulation`: if `cfg.iv_source != "none"`, attach the source to the market (`market.iv_source = SOURCES[name]`).
- In `Market.put_formula_price`, resolve: `sigma = iv.get_ann_iv(t)` if available, else `vol_ann(t) + vol_premium`. Add `market.iv_source = None` default.
- Record per decision which vol was used (e.g. field `pricing_vol_src: "iv"|"proxy"`) so any fallback is **recorded, not silent** (rule 4 in `docs/option_price_research.md`).
- **Out of scope v1** (state so in the journal): `montecarlo.py`, GUI parameter, any paid/blocked source.

## 5. Quality gates (run all, report exact numbers)

1. `_test_optimizer.py` still green; demo backtest with `iv_source="none"` **byte-identical** to before.
2. `iv_compare.py` sanity: 2007-11-01 (first date, blanks note), 2020-03-16 (COVID, high IV), 2017 calm (~7%), `2025-03-11` (last), `2025-03-12` → clean "outside coverage" message, weekend bid, award ≤ bid, invalid format, missing args.
3. Backtest 2024-09-06 → 2025-03-11 with `iv_source="evz"` vs `"none"`: report hedge/PnL deltas and the share of days priced off IV vs proxy.
4. No-look-ahead audit: prove no EVZ row dated after the lagged as-of date is ever read (assert in loader + grep the code path).
5. Manifest entry appended in the established format (range, rows, blanks, calendar/venue, lag, validation, sha256 vault match).

## 6. Deliverables (report all in your final message)

- New files: `scripts/fetch_iv_evz.py`, `scripts/iv_sources.py`, `scripts/iv_compare.py`, `docs/iv_sources.md`; edited: `optimizer.py` (Config + seam), `backtest.py` (wiring + audit field), `docs/option_price_research.md` (§5c corrections), `data/manifest.md`, `PROJECT_JOURNAL.md` (session entry: what, decisions, numbers, open items).
- A short "how to add another source in 3 steps" section in `docs/iv_sources.md`.
- Explicit statement of what is NOT done (CVOL, Bloomberg, Black-76, montecarlo, GUI).

## 7. Constraints
- Python 3.10+ (3.14 available). Data layer stdlib only (`csv`, `math`, `urllib`, `datetime`, `pathlib`, `hashlib`); no pandas/numpy in these new scripts; no new dependencies.
- Reuse `market_calendar` for every date check and day count; keep messages in the `volatility.py` style.
- Do not modify `reference_kernels.py`, `market_calendar.py`, or `volatility.py` (import from it).
- Keep each new script small and readable; no plotting, no logging frameworks, no config files.