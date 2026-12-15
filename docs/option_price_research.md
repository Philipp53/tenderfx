# Option-price research — calibration inputs for the tender FX hedge model

Session date: **2026-12-03** (web chat). Read after PROJECT_JOURNAL.md Session 23 /
docs/CHANGES_2026-11-16_fx-objective_montecarlo.md. Purpose: give the model real
market anchors for its option-pricing parameters (vol_premium, kappa,
premium_budget_pct) and answer "can I get actual historical option data
(e.g. Bloomberg)?".

---

## 1. What the model does today (recap from code)

- Puts are Garman–Kohlhagen European puts on the foreign currency, **struck at
  the forward rate** (same convention as the interbank "ATM" quote).
- Pricing vol = **60-day realised vol + `vol_premium` (default +1 vol pt)**.
- Mid price × **(1 + `kappa`)** on buy, × (1 − kappa) on sell-back (kappa = 5%
  of premium, both sides — a bid/ask model, not a vol markup).
- Premium budget = `premium_budget_pct` (1%) × p-weighted open volume, rolling
  365 d.
- Forward rate = spot × (1 + r_home·τ)/(1 + r_fc·τ) from real €STR/SOFR.

Model prices as of the last vault date (2026-11-09, EUR/USD 1.1193, 60 d vol
5.01%), **ATM put, % of notional**:

| tenor | model mid (realised) | model mid (+1 vol pt) | model buy (κ=5%) |
|---|---|---|---|
| 1M (T+31 d) | 0.51% | 0.61% | 0.64% |
| 3M (T+92 d) | 0.89% | 1.07% | 1.12% |
| 6M (T+182 d) | 1.24% | 1.48% | 1.56% |

---

## 2. What actual option prices look like right now (evidence pulled live)

Pulled 2026-12-03 (all from publicly reachable endpoints):

- **EUR/USD spot 1.0823** (Yahoo, close 2026-12-02); 52-wk range 1.0823–1.2018.
- **Realised vol** from daily closes (Yahoo): 20 d 5.6%, 60 d 4.7%, 90 d 4.7%,
  1 y 5.6%. The project vault (ECB rates) shows the same regime: 60 d ≈ 5.0%
  as of 2026-11-09.
- **FXE (CurrencyShares Euro Trust) listed options** — the only free *live*
  euro-option chain reachable from here; real Yahoo bid/ask/last quotes:

  | expiry | T+ | ATM strike (FXE) | ATM put bid/ask | ATM put mid | % of notional | Yahoo put IV |
  |---|---|---|---|---|---|---|
  | 2026-12-18 | 15 d | 100 | 0.50 / 0.60 | 0.55 | 0.55% | 7.2% |
  | 2027-01-15 | 43 d | 100 | 0.20 / 1.15 | 0.675 | 0.675% | 8.3% |
  | 2027-03-19 | 106 d | 100 | 0.10 / 1.50 | 0.80 | 0.80% | 6.95% |
  | 2027-06-17 | 196 d | 100 | 0.40 / 1.80 | 1.10 | 1.10% | 6.15% |

  FXE tracks EUR/USD (≈ ×92.4 in the current feed), so % of FXE notional =
  % of EUR notional. Caveats: FXE options are **retail/illiquid** — half-spreads
  are 9–87% of mid, so treat these as indicative, not as the interbank surface.
- **CBOE VIX = 18.38** (12/02/2026, CBOE official CSV) — equity vol, reference
  only; confirms a low-volatility regime.
- **Implied vs realised gap**: FXE 3 M put IV ≈ 6.9–7.0% vs realised ≈ 4.7–5.0%
  → **implied ≈ realised + ~2 vol pts** in the current regime. This is the
  well-documented EUR/USD vol risk premium (typically +1 to +2.5 vol pts).

Practical interbank rule of thumb for an ATM put (K ≈ F): premium ≈
0.4 · S · σ_imp · √(T). At σ_imp 6.5–7% this gives 3 M ATM puts ≈ **1.3–1.4%**
of notional, 1 M ≈ 0.65–0.75%, 6 M ≈ 1.9–2.0%.

---

## 3. Model vs market — what that means for the parameters

| parameter | current | evidence-based suggestion | why |
|---|---|---|---|
| `vol_premium` | 0.01 (+1 vol pt) | **0.015–0.02** default; stress 0.02–0.03 | realised+1 pt under-prices 3–6 M ATM puts by ~15–20% vs a ~7% IV market; +2 pts lands the model's 3 M buy price (≈1.37%) inside the interbank range (1.3–1.4%) |
| `kappa` | 0.05 (5% of premium) | keep 0.05; sanity band 0.03–0.10 | consistent with institutional OTC quotes; listed/retail (FXE) spreads are far wider (up to ~90% of mid) — don't copy those |
| `premium_budget_pct` | 0.01 (1%) | **0.02–0.03** if you want puts to appear | a real ATM put for the typical bid→award horizon (35–90 d) costs 0.6–1.1% of notional, i.e. one put consumes nearly the whole 1% budget on p-weighted volume (exactly why Session 15/22 show "options never enter") |
| tenor mapping | realised 60 d flat + add-on | keep, but see §5 | if a real IV history is available, replace the flat add-on with the actual ATM vol series (best) |

Note: striking at the forward (K = F) already matches the interbank "ATM"
convention — keep it.

---

## 4. Backtest-integrity rules that apply to any new data

Same rules as the rest of the project (journal header + market_calendar):

1. An IV series used to *price* options in a backtest must be available **as of
   the decision date** (Bloomberg/CME settlements are published end-of-day —
   decide the as-of convention, e.g. previous business day, like SOFR/€STR).
2. Never let a later vol point leak into an earlier decision (assert_no_future
   data equivalent for the IV file).
3. Document the vintage/feed of the IV series (same provenance ledger style as
   data/manifest.md) — dates, tenors, ATM vs delta quotes, source.
4. If the IV series only covers part of the window, restrict the backtest or
   use the realised-vol fallback with the add-on (recorded, not silent).

---

## 5. Getting actual historical option data — yes, and Bloomberg is the best route

### 5a. Bloomberg (best if the university finance lab has a terminal)

- **OVDV <GO>** — FX Option Valuation. Set pair EURUSD; the screen shows the
  full **vol surface**: tenors ON/1W/1M/2M/3M/6M/9M/1Y/18M/2Y × ATM, 25Δ RR,
  25Δ BFV, 10Δ RR, 10Δ BFV. Actions → History (or Graph → export) gives the
  historical time series of each surface point. This is the cleanest source for
  a daily **EUR/USD ATM implied-vol** history.
- **OVML <GO>** — Volatility matrix across the G10 majors (one-screen snapshot
  of all pairs/tenors; also has a history export).
- **Direct tickers** for the API/Excel route: `EURUSD Curncy 3M BFV CURNCY`
  (3 M butterfly), `EURUSD Curncy 3M RR CURNCY` (3 M 25Δ risk reversal) work as
  securities; for ATM use the OVDV history or the ATM field on the vol screen.
  In Excel: `=BDH("EURUSD Curncy 3M BFV CURNCY","PX_LAST",...)`; in Python the
  `xbbg` package (`xbbg.blp.bdh(...)`) is the common academic shortcut, or the
  official `blpapi` / Bloomberg API.
- **Also useful on the terminal**: WIRP/FWPM for forward points (you already
  build forwards from SOFR/€STR; the terminal lets you cross-check), and the
  "FX Options Settlement/Volume" pages for realised-premium checks.
- Practical: export daily ATM vol for the tenors you use (≈ 1 M, 2 M, 3 M, 6 M)
  for 2024-09-06 → 2026-09-30 (the locked backtest window) and store it in
  `data/vault/` with a manifest entry, as-of conventions documented.

### 5b. CME (free, listed EUR/USD options — good cross-check, no terminal needed)

- EUR/USD futures **options (6E)** settlements are published daily on
  cmegroup.com (product page → Settlements). ~60 trading days visible on the
  site; longer histories via CME DataMine (paid) or academic terminals
  (Refinitiv/Datastream). Listed, not OTC-style: strikes/bid-ask differ from
  the interbank ATM surface, but it is a real, scriptable price source.
  (Note: this network's IP is blocked by CME's anti-scraping rule, so it must
  be downloaded from a normal browser or the Bloomberg/terminal route.)

### 5c. FRED EVZCLS (free, but stale — historical sanity check only)

- **CBOE EuroCurrency ETF Volatility Index (EVZCLS)** — the old "VIX for the
  euro", computed from FXE options. Published **2007-11-01 .. 2025-03-11**;
  FRED hosts the series (id `EVZCLS`, free CSV via fredgraph; id `EVZ` returns
  an error page). Coverage verified 2026-12-13 from fredgraph.csv (4,529 daily
  obs, last value 10.68; blanks present). It ends at 2025-03-11, so it covers
  only ~6.3 months of the 2024–2026 backtest window (2024-09-06 → 2025-03-11)
  and cannot cover the full window — useful as a cross-check for that overlap
  and to validate pre-2018 regime behaviour (e.g. 2008 crisis ≈ 20%+, calm
  years ≈ 7–10%).

### 5d. Refinitiv / Datastream (if the university has it)

- Full FX implied-vol surfaces (ATM, RR, BFV per tenor) as time series —
  Datastream codes for EUR/USD ATM vols (e.g. the "G10 vol" family) cover
  decades. This is the standard academic fallback when no terminal is at hand.

### 5e. Free current snapshots (what this session used)

- Yahoo Finance options API for **FXE** (euro ETF): full chain with bid/ask and
  Yahoo's implied-vol field. Fine for a "where are we today" snapshot and for
  the implied-vs-realised gap; not suitable as a historical backtest series
  (illiquid, wide spreads). Scratch script:
  `data/_tmp/fx_research_options.py`, `data/_tmp/parse_fxe.py`.

---

## 6. Bottom line for the model

1. The current pricing (Garman–Kohlhagen, forward-struck, realised vol + 1 vol
   pt, κ 5%) is **structurally right and in the right ballpark**.
2. Easiest realistic calibration from today's market: keep κ = 5%, set
   `vol_premium ≈ 0.02` (or 0.015) so 3–6 M put prices match the interbank
   ~7% IV surface, and raise `premium_budget_pct` to ~2–3% if you want the
   optimiser to actually buy puts (one real 3 M put ≈ 1.3–1.4% of notional).
3. For the report/backtest, the gold standard is a **real ATM IV history for
   2024-2026** from Bloomberg OVDV (or CME settlements as a free fallback),
   stored point-in-time in `data/vault/` — then `vol_premium` can go to 0 and
   the model prices options off the real surface.
