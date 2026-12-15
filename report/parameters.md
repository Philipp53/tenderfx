# Optimizer Parameter Report — `optimizer.Config`

**Source files:**
- `scripts/optimizer.py` — `Config` dataclass, lines 48–85 (field values, defaults, inline comments)
- `docs/cost_assumptions_audit.md` — cost-assumption audit, dated 2026-12-14 (provenance source)

**Report date:** 2026-12-14

> **Status note:** per the header of `scripts/optimizer.py` (and `docs/optimizer_plan.md` §7), all
> `Config` parameters are **provisional (NOT FINAL)** placeholders. This report documents them as
> they stand today; it changes no code.

## 1. Parameter table

Every field of `optimizer.Config` is listed exactly as declared (23 fields — none skipped, none
merged). Column `Provenance` uses the audit's rating scale mapped as follows:
**Grounded → `fitted`**, **Reasonable → `chosen`**, **Arbitrary → `arbitrary`**.

| # | Field | Value (as written) | Unit | Meaning | Provenance |
|---|-------|--------------------|------|---------|------------|
| 1 | `alpha` | `0.95` | dimensionless (tail fraction) | Confidence level of the CVaR objective: maximises the worst (1 − α) = 5% tail of home-currency profit. | `chosen` † (code cites lecture plan L12 p15) |
| 2 | `n_fx` | `500` | dimensionless (count) | Number of Monte-Carlo FX paths simulated per bucket date in scenario construction. | `arbitrary` † |
| 3 | `n_enum` | `8` | dimensionless (count) | Bid-count threshold: when the number of open bids n ≤ n_enum, all 2ⁿ win/lose combinations are enumerated exactly; otherwise win vectors are sampled. | `arbitrary` † |
| 4 | `n_win` | `256` | dimensionless (count) | Number of fixed win-vector draws used for bid outcomes when the open bid count exceeds n_enum. | `arbitrary` † |
| 5 | `seed` | `20261111` | N/A (integer identifier) | Master random seed driving stable per-(seed, date) and per-(seed, bid) RNG streams (`seed_for` / `seed_for_str`). | `arbitrary` † |
| 6 | `c_f` | `0.0005` | dimensionless (fraction of notional; 5 bp) | Per-trade forward transaction cost, charged as a share of notional on both sell and unwind. | `chosen` (audit #2: **Reasonable** ≈ average corporate OTC client, ~15× listed CME cost) |
| 7 | `kappa` | `0.05` | dimensionless (fraction of mid premium) | Option bid–ask markup around mid: buys pay mid × (1 + κ), sell-backs receive mid × (1 − κ). (Was 0.10, lowered 2026-11-16.) | `chosen` (audit #5: **Reasonable / conservative**, ~3.5–7× interbank; audit flags spec text still says 0.10) |
| 8 | `premium_budget_pct` | `0.01` | dimensionless (share of open bid volume; 1%) | Maximum net option premium allowed per rolling window, as a share of open bid volume (home currency). | `arbitrary` (audit #8: **Arbitrary (policy)**; the binding constraint on option usage) |
| 9 | `budget_basis` | `"expected"` | N/A (mode selector) | Volume basis for the premium budget: `"expected"` = p_base-weighted open volume, `"gross"` = full amount. | `chosen` † (documented policy choice; audit #8 references the p-weighted basis but does not rate it independently) |
| 10 | `budget_window_days` | `365` | calendar days | Length of the rolling window over which net premium spent (buy − sell-back) is accumulated for the budget constraint. | `arbitrary` (audit #8, #10: **Arbitrary (policy)**) |
| 11 | `vol_premium` | `0.01` | absolute volatility points (0.01 = +1 vol pt) | Implied-over-realised volatility add-on used only to PRICE options; scenario dynamics keep realised vol. | `chosen` (audit #4: **Reasonable but now measurably high** — proxy overprices puts ~14% on average vs CME 6E IV) |
| 12 | `iv_source` | `"none"` | N/A (source selector) | Pricing-vol seam: `"none"` = realised + vol_premium proxy (byte-identical to prior G6 golden behaviour); otherwise a registered source in `scripts/iv_sources.py`. | `chosen` † (deliberate default for reproducibility; audit #4 notes the seam exists, off by default, without rating it) |
| 13 | `lot_size` | `10000.0` | foreign-currency units (USD) | Lot size in foreign-currency units used to round executed hedge notionals. | `chosen` (audit #7: **Reasonable for OTC**; vs 6E €125k / M6E €12.5k listed lots) |
| 14 | `min_trade` | `50000.0` | foreign-currency units (USD) | Minimum trade size; candidate hedges below this are dropped after lot rounding. | `chosen` (audit #7: **Reasonable for OTC**) |
| 15 | `trade_mode` | `"event_trigger"` | N/A (mode selector) | Re-solve schedule: `"event_only"` on book events, `"event_trigger"` also on big moves, `"daily"` every day. | `chosen` † (deliberate, documented behaviour in `decide()`; audit does not cover) |
| 16 | `k_sigma` | `1.0` | dimensionless (× monthly sigma) | Big-move trigger: re-solve when the nearest exposed bucket's forward has moved ≥ k_sigma monthly sigmas since the last trade. | `arbitrary` (audit #10: **Arbitrary (policy)**) |
| 17 | `gain_min_pct` | `0.003` | dimensionless (share of open bid volume, home) | Minimum CVaR gain (vs hold) required to execute a trade, as a share of open bid volume; below it → HOLD. | `arbitrary` (audit #10: **Arbitrary (policy)**; audit notes it is material — trade days 139.6 → 26.5) |
| 18 | `roll_trading_days` | `21` | trading days | Overdue open bids are rolled forward to the 21st trading day after today. | `arbitrary` (audit #10: **Arbitrary (policy)**) |
| 19 | `default_margin` | `0.07` | dimensionless (profit-margin share; 7%) | Assumed profit share if a bid is awarded: cost_home = amount_fc × S(bid date) × (1 − margin). **REPORTING ONLY** — the optimiser's risk measure is FX P&L vs the bid-date rate. | `chosen` (audit #9: margin value **Reasonable**, CFMA 2024 heavy-highway ~7% benchmark; audit flags the *cost currency* framing as **Arbitrary (scenario)**) |
| 20 | `stress_recompute` | `True` | N/A (boolean) | Enables p_low/p_high CVaR stress diagnostics (recompute with re-thresholded win probabilities); off in Monte Carlo mode. | `chosen` † (deliberate diagnostic feature; audit does not cover) |
| 21 | `vol_window_days` | `60` | trading days (daily log returns) | Window of the last n daily log returns used by the annualised historical volatility estimator. | `arbitrary` (audit #10: **Arbitrary (policy)**; 60-day window noted as common practice) |
| 22 | `vol_min_returns` | `2` | dimensionless (count) | Minimum number of log returns required before the volatility estimator will compute a value. | `arbitrary` † |
| 23 | `bucket` | `"exact"` | N/A (mode selector) | Bucket-date convention: `"exact"` uses the exact expected-award dates (user-confirmed 2026-11-15). | `chosen` † (confirmed with user 2026-11-15; audit does not cover) |

**† = not covered by `docs/cost_assumptions_audit.md`.** For these fields the audit's rating table
neither lists them nor classifies them; the label given reflects the audit's rating definitions
applied to evidence in the code/comments themselves (a documented rationale/source → `chosen`;
no external anchor or stated basis → `arbitrary`). **No field in `Config` was classified `fitted`**
— the audit's only *Grounded* ratings (audit #1 forward price, #3 Garman-Kohlhagen model) apply to
`Market` formulas, not to `Config` parameters.

## 2. Fields not covered by the audit (explicit list)

The audit does not cover: `alpha`, `n_fx`, `n_enum`, `n_win`, `seed`, `budget_basis`,
`iv_source`, `trade_mode`, `stress_recompute`, `vol_min_returns`, `bucket`.
(`iv_source` is *mentioned* in audit #4 as context but is not itself rated.)

## 3. Cross-references and caveats from the audit

- **`kappa` (spec vs code):** the uploaded spec text says 0.10; the code uses 0.05 (lowered
  2026-11-16); the audit's consistency list flags this drift and notes the test fixture pins 0.10
  on purpose.
- **`vol_premium`:** audit recommends citing the exact repo series (+0.1 vol pt, mean) rather than
  the plan's ~0.4 pt figure, and notes `docs/option_price_research.md` §3 (which suggested raising
  the premium to 1.5–2 pts) is superseded by the CME 6E data.
- **`premium_budget_pct` / `gain_min_pct`:** the audit's verdict section names these two policy
  knobs as the inputs that most strongly shape option usage and trade frequency; a sensitivity
  (e.g. 1/2/3% premium budget) is suggested for the report's limitations section.
- **`default_margin`:** reporting-only per the code; the audit's main modelling caveat is the
  exposure definition (full USD revenue treated as EUR-exposed), not the margin value itself.

## 4. Source references

- `scripts/optimizer.py` — `Config` (lines 48–85), header comment (lines 1–20), `decide()` (1091–1121).
- `docs/cost_assumptions_audit.md` — rating table (rows #1–#10), consistency issues §2, verdict §3.
