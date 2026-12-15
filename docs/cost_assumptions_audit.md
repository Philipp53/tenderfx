# Cost-assumption audit: how realistic are TenderFX's cost inputs?

Date: 2026-12-14. Read-only audit of `scripts/optimizer.py` (`Config`, `Market`, `Book.execute`,
`build_problem`) against the repo's CME 6E data and public market sources. No code or output
was changed. Figure: `docs/cost_assumptions_audit.png`. Analysis script lived in a scratch folder;
all numbers are reproducible from `output/iv_compare/iv_vs_realised_evz.csv`,
`data/vault/iv_termstructure_20261214.csv`, `data/raw/cme_6e/*_futures.csv`, SOFR, ESTR, ECB FX.

![cost audit](cost_assumptions_audit.png)

Rating scale: **Grounded** = taken from or validated against data. **Reasonable** = a documented
assumption inside the range market evidence supports. **Arbitrary** = a policy or modelling
choice without an external anchor (not wrong, but must be named as a choice).

## 1. Table

| # | Input | Value / where | What it is based on | Market check | Rating | Impact on results |
|---|---|---|---|---|---|---|
| 1 | Forward price | `Market.forward`: F = S(1+r_EUR τ)/(1+r_USD τ), ECB fix + overnight €STR/SOFR, flat across tenors | Covered interest parity, real data | Model forward points vs CME 6E futures (9 contracts, 2,040 obs): mean error -0.2 to +0.7 pips at every horizon (0-1.2 y); daily SD 34-50 pips is timing noise (ECB 14:15 CET fix vs CME settle). Implied r_USD - r_EUR from futures calendar spreads vs SOFR - €STR: mean error -0.08 pts, MAE 0.42 pts (flat O/N curve ignores expected rate cuts) | **Grounded** | Negligible. Forward points are priced correctly on average |
| 2 | Forward transaction cost `c_f` | 0.0005 (5 bp of notional per trade, both sell and unwind), `Config.c_f` | Assumption, not sourced in code | CME 6E: 1 tick = $6.25 = ~0.43 bp, half-spread ~0.2 bp + fee $1.60/side (~0.1 bp) = **~0.3 bp**. OTC EUR/USD forwards to non-financial firms (Hau et al. 2021, 10,087 EU clients): competitive < 2 pips, mean client 6.9 pips, median 10.9 pips. 5 bp ≈ 5.7 pips | **Reasonable** (≈ an average corporate OTC client; ~15x listed cost) | Small. On forward_expected the whole 2-y cost is ~9.7k EUR vs ~170k FX std (MARTIN, 100 paths). Using 6E futures would make forwards almost free |
| 3 | Option pricing model | Garman-Kohlhagen put, struck at the forward (ATM-forward), `Market.put_formula_price` | Textbook; same as Black-76 on the 6E future when F is consistent (row 1) | Strike convention matches interbank "ATM" | **Grounded** | None |
| 4 | Pricing vol = realised + `vol_premium` | 60-day realised + 0.01 (+1 vol pt), `Config.vol_premium`; real IV seam `iv_source="cme_black76"` off by default | Earlier FXE/Yahoo snapshot (retail, +2 pts) and VRP literature (+1 to +2.5 pts) | Repo CME 6E 30-day ATM IV, 520 days 2024-09-06..2026-09-30: mean 6.9% (4.5-12.7%). IV - realised60: **mean +0.08 pts**, median +0.13, p10 -1.2, p90 +1.4. Realised+1 exceeds real IV on 83% of days; proxy/IV ratio mean **1.14**, so puts are **~14% too expensive** on average (≈ +25% in 2025Q2, ≈ fair in 2024Q4 and 2026Q1) | **Reasonable but now measurably high**; real IV available | Small-moderate. vol_premium 0 vs 0.01: optimiser CVaR95 -235.9k vs -243.9k (~3%), cost flat (`output/fixes_2026-12-14`). The REAL-IV variant in the final evaluation gives the grounded number |
| 5 | Option bid-ask `kappa` | 0.05: buy at mid×1.05, sell back at mid×0.95, `Config.kappa` (spec text 0.10; test fixture pins 0.10) | Assumption, "institutional OTC" in `option_price_research.md` | CME 6E listed ATM options: top-of-book spread ~2.5 ticks (tick 0.00005, confirmed from repo settles) → half-spread ~0.7% of a 1M ATM premium. OTC buy-side ATM ~2.6 pips two-way → ~1.4%. Retail FXE: 9-87% | **Reasonable / conservative** (~3.5-7x interbank, in line with the ~5x corporate markup on forwards) | Small. On ~58k premium, 5% ≈ 2.8k per side. Matters mainly for sell-backs (round trip 10%) |
| 6 | Futures margin (initial / variation) | **Not modelled** | Implicit OTC framing with a bank credit line | CME Euro FX (EC) maintenance margin $2,100 per €125k contract (Nov 2026), ~1.5% of notional, plus daily variation margin (a 10% move = ~$14k cash per contract) | **Arbitrary (omitted)**, fine for OTC forwards | No P&L impact; liquidity/funding only (≈ 1.5% × ~4% × 0.5 y ≈ 3 bp). Mention as a limitation if the report says "6E futures" |
| 7 | Contract size / lot | `lot_size` 10,000 USD, `min_trade` 50,000 USD | OTC-style rounding | 6E = €125,000; E-mini €62,500; Micro M6E €12,500. Median TxDOT bid ≈ $1.23M ≈ 8.6 6E contracts | **Reasonable for OTC**; for listed, use micros | Small. With 6E lots, rounding error up to ±€62.5k per bucket (~5% of a median bid); with micros negligible |
| 8 | Premium budget | `premium_budget_pct` 0.01 of p-weighted open volume, rolling 365 d, `build_problem` | Corporate policy choice | Real 35-day ATM put at 6.9% IV ≈ 0.85% of notional (3M ≈ 1.37%) before kappa. One full put on a likely bid uses most of the budget | **Arbitrary (policy)** | **High** for option usage: the binding constraint decides whether puts appear. Report it as a policy knob; a 1/2/3% sensitivity would be informative |
| 9 | Contract margin / "93% EUR cost" | `default_margin` 0.07 → cost_home = amount × S(bid) × 0.93 | CFMA benchmarker (heavy highway ~7%) | CFMA 2024 exec. summary: all contractors 6.3% net before tax (2023), best-in-class 11.9%. 7% is plausible | Margin: **Reasonable**. Cost currency: **Arbitrary (scenario)** | Margin: reporting only (planned PnL). Bigger point: the risk measure (`base = amount × (S - S_ref)`) treats the **whole USD revenue** as EUR-exposed, i.e. implicitly 100% EUR costs. A real EU contractor on a US highway job buys local labour/materials in USD, so true exposure is (1 - USD cost share) × revenue. All FX P&L, hedge notionals and costs scale linearly with that share |
| 10 | Other policy knobs | `gain_min_pct` 0.003, `k_sigma` 1.0, `roll_trading_days` 21, `budget_window_days` 365, `vol_window_days` 60 | Design choices | No market anchor (60-day realised window is common practice) | **Arbitrary (policy)** | gain_min_pct is material (trade days 139.6 → 26.5, `diagnosis.md`); the rest second-order |

## 2. Consistency issues found

1. ~~`docs/optimizer_plan.md` §10.3 said real 30-day IV averages ~0.4 vol pt above realised.~~
   **Fixed 2026-12-15:** §10.3 and STATUS item 4 now say +0.08 (mean) / +0.13 (median). The 0.4 was
   the IV - EVZ overlap gap (-0.39).
2. `docs/option_price_research.md` §3 recommends raising `vol_premium` to 0.015-0.02 based on the
   retail FXE chain (+2 pts). The CME 6E data contradicts this for 2024-2026: the premium was
   near zero, so +1 pt already overprices. That section is superseded by the CME data.
3. Spec text has kappa 0.10, code 0.05 (already noted in the spec drift note; the test fixture pins 0.10 on purpose).

## 3. Verdict (for the report's limitations section)

> The market-price inputs are grounded or conservative. Forward prices follow covered interest
> parity on real €STR/SOFR and match CME 6E futures to within one pip on average. Option prices use
> Garman-Kohlhagen with a realised-plus-one-vol-point proxy; against CME 6E implied vols for
> 2024-2026 (mean 6.9%, only +0.1 pt above realised), this proxy overprices puts by about 14% on
> average, so option-based strategies are, if anything, penalised. Transaction costs (5 bp per
> forward, 5% of premium per option side) sit at the level an average corporate OTC client pays
> and well above listed CME costs, which again errs on the conservative side. Futures margin and
> exchange lot sizes are not modelled, which only affects liquidity, not P&L, under an OTC
> framing. The inputs that are genuinely assumptions are policy choices, chiefly the 1% rolling
> premium budget and the trade-gain threshold, which strongly shape how many options the optimiser
> buys, and the exposure definition: the model treats the full USD contract value as exposed,
> i.e. an exporter whose costs are entirely in euros. For a firm with local USD costs the exposure,
> and every hedge result, scales down proportionally.

## Sources

- CME Euro FX futures specs (€125,000, tick $0.00005 = $6.25): https://help.metrotrade.com/kb/euro-fx-futures-6e-contract-specifications , https://www.cmegroup.com/cn-s/markets/fx/g10/euro-fx.contractSpecs.options.html
- CME clearing advisory 26-372 (Euro FX maintenance margin $2,100): https://www.cmegroup.com/content/dam/cmegroup/notices/clearing/2026/11/chadv26-372.pdf
- Exchange fee $1.60/contract non-member (as passed through by IBKR): https://investors.interactivebrokers.com/en/accounts/fees/CME.php
- CME, "Listed FX options: a capital-efficient, low-cost solution" (listed ~2.5 ticks; OTC 2.6/4.1 pips): https://cmegroup.com/education/brochures-and-handbooks/cme-listed-fx-options-a-capital-efficient-low-cost-solution.html
- Hau, Hoffmann, Langfield, Timmer (2021), Management Science, summarised on VoxEU: https://cepr.org/voxeu/columns/why-many-firms-get-bad-deal-when-hedging-currency-risk
- CFMA 2024 Construction Financial Benchmarker exec. summary: https://beta.cfma.org/articles/cfma-s-2-24-construction-financial-benchmarker-executive-summary
- Repo data: CME 6E settlements via Databento (`data/raw/cme_6e/`), IV term structure (`data/vault/iv_termstructure_20261214.csv`), ECB FX, €STR, SOFR.

## 4. Deeper check of the three "arbitrary" items (2026-12-15)

Bottom line: **keep all three settings for today's reruns** (G2/G3 run on the current config, and
changing them would invalidate the frozen protocol). Each one can be defended. Each also needs one
or two sentences in the report, given below.

### 4.1 Futures margin and the €125k contract size: keep, it is the realistic framing

- A corporate hedging tender exposure would use **OTC forwards and options with its bank**, not CME
  futures. Citi's corporate survey: 82% of firms' policies permit forwards, 45-46% permit options
  (zero-cost or premium-paying). OTC tickets have no fixed contract size, so `lot_size` 10k /
  `min_trade` 50k USD fit.
- **No margin is the regulatory default for such a firm.** Under EMIR, non-financial counterparties
  below the clearing threshold (NFC-) do not have to exchange collateral (ESMA overview table).
  Physically settled FX forwards and swaps are also exempt from *initial* margin under the
  BCBS-IOSCO framework (EU Delegated Reg. 2016/2251, Art. 31a). The bank prices its credit risk into
  the spread or a credit line. That spread is already in `c_f` (5 bp ≈ average corporate client,
  section 1).
- Only for a listed-futures version: maintenance margin is ~$2,100 per €125k (~1.5%), plus daily
  variation margin. That is a funding/liquidity cost of a few bp, not a P&L effect. For MARTIN
  (~$44M bids/yr, ~$4.3M open on average), even a full futures hedge of open volume ties up only
  ~$65k of initial margin. Lot rounding at 6E size is up to ±€62.5k per bucket; Micro EUR/USD
  (€12.5k) removes it.
- **Report sentence:** "Hedges are modelled as OTC bank forwards and options. A non-financial firm
  below the EMIR clearing threshold posts no collateral on these, so margin is omitted. A listed
  CME implementation would add ~1.5% initial margin and daily variation margin (liquidity, not P&L)."

### 4.2 Premium budget (1%) and gain_min_pct (0.3%): keep, but describe them correctly

**Premium budget.** No survey publishes a standard "premium budget"; it is a board/treasury policy
number. The 1% is plausible only once you know what it is 1% *of*:

- The budget is 1% of the **currently open** probability-weighted volume, and the spend is counted
  over a rolling **365 days**. Bids stay open only ~49 calendar days (median, letting to award), so
  the book turns over **8-10 times a year** (MARTIN 10.3x, CROSS PLUS 8.4x, RHINO 8.4x, from
  `data/tender_timeline.csv`, window 2024-09-06..2026-09-30).
- So in annual terms the optimiser may spend only **~0.1-0.12% of p-weighted bid volume per year**
  on premium. A 49-day ATM put at the real 6.9% IV costs ~1.0% of notional (with kappa), so the
  budget covers puts on only ~10-12% of the expected volume. That is why options stay marginal in the
  optimiser. It is a tight policy choice, not a market fact.
- **Inconsistency in today's plan:** G1's protocol (`output/policy_search/protocol.md` §7) calls its
  cost cap "the same rule as the optimiser's premium budget", but its cap is 1% of **annual**
  p-weighted volume per year, i.e. **~8-10x looser**, and it also counts forward costs. Not a bug
  (the protocol is frozen and stated), but G3's comparison must say that param(a*, b*) had a much
  larger option allowance than the optimiser.
- **Report sentence:** "The premium budget is a policy input: 1% of open expected volume per rolling
  year, which with an 8-10x yearly turnover equals ~0.1% of annual expected volume, enough for ATM
  puts on roughly a tenth of it. A looser budget would let the optimiser use more options."
  (A 1/2/5% sensitivity is future work; there is no time to rerun today.)

**gain_min_pct = 0.003.** Trade only if the CVaR gain is at least 0.3% of open volume. Two anchors
make it defensible, though it was not derived from them:
- **Cost anchor:** a forward round trip costs 2 × 5 bp = 0.1% of notional, so the threshold
  demands roughly a 3x cost cover.
- **Noise anchor:** at n_fx 200 the hedge recommendation varies by up to 6.7% of open volume across
  seeds (`report/numbers.md`), so small CVaR "gains" are mostly scenario noise. The gate stops the
  churn (trade days 139.6 → 26.5, `output/fixes_2026-12-14/diagnosis.md`).
- **Report sentence:** "gain_min_pct is a no-trade band, set at about three times the round-trip
  forward cost. It was not tuned. It mainly controls trading frequency."

### 4.3 "93% EUR cost": the real assumption is 100% EUR-exposed revenue. Rescale, don't recode

- What the code does: the risk measure is `amount × (S - S_ref)`, so the **whole USD contract
  value** is treated as converting into a EUR cost base. The 93% (1 - margin) only enters the
  reported PnL.
- **Is that realistic for TxDOT-type work? Mostly not.** Federal-aid highway projects fall under
  Buy America (23 CFR 635.410): permanently incorporated steel and iron must be US-made, and since
  20 Mar 2025 manufactured products must also meet a domestic-content standard (FHWA final rule,
  14 Jan 2025). Construction materials fall under BABA. Labour is local by nature. A European
  contractor on a Texas highway job therefore has mostly USD costs. Its EUR share is roughly
  overhead, design and imported equipment, plausibly well under half (illustrative, no data).
  European groups in US infrastructure usually work through US subsidiaries, so their exposure is
  mostly the translated profit.
- **Why no code change is needed:** apart from lot rounding and `min_trade`, the model is
  **linear in exposure**. Bid P&L, hedge caps, the premium budget (∝ volume), the gain threshold
  (∝ volume), `c_f` (∝ notional), kappa (∝ premium) and CVaR (positively homogeneous) all scale by
  the same factor. Win probabilities do not depend on it. So for a firm with EUR-cost share *s*:
  **every EUR result (FX effect, CVaR, cost) scales by s**, and results quoted per unit of bid
  volume (like G1's normalised score) stay **unchanged**.
- What does *not* scale is the planned margin (7% of revenue regardless of s), so **hedge cost as a
  share of margin scales with s**. For example, the T3 MARTIN optimiser cost of ~21k EUR
  (`report/numbers.md`, post-fix) becomes ~5k at s = 0.25.
- **Report sentence:** "The model assumes the full USD contract value is exposed (an exporter
  with euro costs). TxDOT supplies realistic bid volumes and timing, but a real contractor on
  federal-aid work would have mostly USD costs (Buy America). Because the model is linear in
  exposure, all EUR results scale with the EUR-cost share s, normalised results are unchanged, and
  hedge cost relative to margin falls in proportion to s." An explicit `exposure_share` parameter
  (multiply `amount_fc` in the risk base and hedge caps) is a one-line future extension.

### 4.4 Extra sources for section 4

- Citi, *Managing Risk and Opportunity through Uncertainty* (2019), instruments permitted by policy: https://www.citi.com/tts/sa/flippingbook/2019/Managing-Risk-and-Opportunity-through-Uncertainty/18-19
- ESMA, clearing obligation and risk-mitigation techniques under EMIR (collateral: FC yes, NFC- no): https://www.esma.europa.eu/post-trading/clearing-obligation-and-risk-mitigation-techniques-under-emir
- BCBS-IOSCO margin requirements for non-centrally cleared derivatives: https://www.bis.org/publ/bcbs261.htm ; EU Delegated Reg. 2016/2251 Art. 31a (FX forwards): https://handbook.fca.org.uk/techstandards/EMIR/2016/reg_del_2016_2251_oj/chapter-ii/section-3/034.html
- FHWA Buy America (steel/iron, manufactured products from 2025-03-20, BABA): https://www.fhwa.dot.gov/construction/cqit/buyam.cfm ; 23 CFR 635.410: https://www.law.cornell.edu/cfr/text/23/635.410 ; final rule 2025-01-14: https://www.federalregister.gov/documents/2025/01/14/2024-31350/buy-america-requirements-for-manufactured-products
- Turnover figures: own computation on `data/tender_timeline.csv` (expected award = award_date, else letting + 49 calendar days ≈ 35 TARGET days).
