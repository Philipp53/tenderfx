# Bloomberg terminal — how to pull real EUR/USD option vol data for the model

Session date: **2026-12-04** (web chat). Companion to
`docs/option_price_research.md` (which established that the market prices a 3M
ATM EUR/USD put at ~1.3–1.4% of notional, i.e. implied ≈ realised + ~2 vol pts).

Read this when you are sitting at a terminal with a live login. Everything here
is a *data-acquisition* procedure; nothing in the repo changes until you drop a
file into `data/bloomberg/` or `data/vault/`.

---

## 0. What you actually need (keep the export small)

The optimiser needs, **per trading day**, **per tenor**:

| field | why |
|---|---|
| ATM mid implied vol (%, annualised) | the only pricing input the model is missing (it currently fakes it as 60d realised + 1 pt) |
| pair = EURUSD | fixed |

Optional but useful:

| field | why |
|---|---|
| 25Δ risk reversal, 25Δ butterfly | only if you later strike away from the forward (smile) |
| spot + forward points | cross-check your €STR/SOFR-built forwards |
| realised vol (`HVT`) | sanity-check against your ECB-based 60d vol |

**Minimum viable pull = 6 tenors × 1 column × ~600 days.** Tenors: 1M, 2M, 3M,
6M, 9M, 1Y. That maps onto your real bid→award horizons (p50 = 35 d, p95 = 95.6 d,
max = 330 d).

Dates: **2024-06-01 → 2026-10-31**. Why the extra 3 months at the front? You
start the locked window 2024-09-06, and an interpolation/vol-runway needs data
before the first decision date. Why to Oct-2026? Realized-outcome frontier is
2026-09-30; a month of tail lets you value the last buckets.

---

## 1. Route A — the OVDV screen (no ticker knowledge required)

This is the route that always works, on any FX-entitled seat.

1. On the command line type:
   ```
   EURUSD OVDV <GO>
   ```
   or type `OVDV <GO>` and put `EURUSD` in the amber box top-left, `<GO>`.
2. You get the **vol surface grid**: rows = tenors (ON, 1W, 1M, 2M, 3M, 6M, 9M,
   1Y, 2Y, 3Y), columns = **ATM / 25Δ RR / 25Δ BF / 10Δ RR / 10Δ BF**.
   Sanity check: 3M ATM should read roughly **6.5–7.0** right now (2026-12) and
   realised 60d ≈ 4.7 — if 3M ATM reads ~4.7 you are looking at a realised or
   "hist vol" column, not the implied surface.
3. **Note the timestamp** printed on the screen (usually the 10:00 New York
   cut — see §5). Write it down; it becomes your as-of convention.
4. Get history:
   - click the **3M × ATM cell**, then the **Chart / Graph** tab (some versions:
     right-click → *Graph*), set the date range 2024-06-01 → 2026-10-31;
   - the chart shows the daily ATM vol history;
   - **Export** (toolbar *Export* → *Excel*, or the yellow `<Export>` key) →
     a table of dates × values lands in a workbook.
5. Repeat for 1M, 2M, 6M, 9M, 1Y. Six exports, ~10 minutes.

Version note: menu labels differ between terminal builds ("History", "Hist",
"Chart", "Actions → Export"). The *cell selection + graph + export* pattern is
stable.

**Faster bulk variant on the same screen:** if your build has the **"Hist" /
"History" grid** tab on OVDV, it shows the whole surface (all tenors) per date
and exports as one table — check for it first, it saves the six repeats.

---

## 2. Route B — HP (historical price table) — best text export

`HP` is the classic date × value grid and is the easiest thing to get out of the
terminal as clean numbers.

1. Find the exact ticker for one tenor (Route A step 2 → select cell → the
   security name is shown in the amber box; press the yellow **Copy/Security**
   key, or right-click → *Security Info* / `<DES>`).
2. Type:
   ```
   <THAT_TICKER> HP <GO>
   ```
3. Set the range 2024-06-01 → 2026-10-31, period **Daily**, then **Export →
   Excel / CSV**.
4. Add the other tenors with **More Securities** in the same HP screen so all
   six land in one grid.

Result: a dated grid, no chart parsing, no OCR. This is my recommended export
if your build supports multi-security HP.

---

## 3. Route C — get the exact tickers (needed for Excel/Python)

Do **not** guess vol ticker strings — Bloomberg's FX-vol security names are
built from pair + tenor + quote type and get reformatted per seat. Get them from
the terminal:

| method | what to do |
|---|---|
| **Copy Security key** | OVDV → click the cell → yellow **Copy** / **Security** key → ticker on clipboard |
| **`DES <GO>`** | with the cell selected, shows "Security" line = full ticker |
| **`SECF <GO>`** (Security Finder) | type e.g. `EURUSD 3M 25 delta risk reversal`, pick from results — gives the canonical ticker |
| **`SRCH <GO>`** | same idea, free-text search across Bloomberg securities |
| **`BDP` check** | in Excel: `=BDP("<ticker>","NAME")` — must return a human description, not `#N/A Security`. Also `=BDP("<ticker>","SECURITY_TYP")` |

A common shape is `EURUSD<tenor>V Curncy` for ATM and `EURUSD<tenor>25R Curncy`
for 25Δ RR, but **verify each one with BDP/NAME before the bulk pull** — a
silently wrong ticker is the single most common way this goes wrong, and it
returns plausible-looking numbers.

---

## 4. Route D — Excel Bloomberg add-in (BDH)

For a grid you can re-run any time.

**One-off**: install the Bloomberg Excel add-in (lab machines usually have it;
otherwise terminal → `INSTALL <GO>` / Software Updates). Ribbon shows
*Bloomberg* tab when logged in.

Layout:

| A (tenor) | B (ticker) | C (name check) |
|---|---|---|
| 1M | `EURUSD1MV Curncy` | `=BDP(B2,"NAME")` |
| 2M | … | … |
| 3M | … | … |
| 6M | … | … |
| 9M | … | … |
| 1Y | … | … |

Then in **F1** `2024-06-01`, **G1** `2026-10-31`, and in **F3**:

```excel
=BDH($B2,"PX_LAST",$F$1,$G$1,"Per=D","Days=A","Fill=P")
```

Drag down for the six tickers, drag right for dates.

Overrides that matter:

| override | effect |
|---|---|
| `Per=D` | daily periodicity (valid codes: D/W/M/Q/Y; there is no `cd` code) |
| `Days=A` | include non-trading days |
| `Fill=P` | fill holidays with previous value (so your as-of lookups never hit a gap) |
| `Quote=M` | mid (if the ticker offers bid/ask, use `BID`/`ASK` fields instead) |

Modern alternative on the same add-in (cleaner for many securities / long
ranges):

```excel
=BQL.Query("get(px_last) for(members('EURUSD1MV Curncy','EURUSD3MV Curncy'))", "2024-06-01", "2026-10-31")
```

BQL is nicer about date ranges and returns a tidy table; if `BQL.Query` is not
enabled on your seat, stay with `BDH`.

**Verify before you save**: spot-check 3 dates against the OVDV screen (same
day, same tenor). If BDH shows 4.9 and the screen shows 6.9, you have a realised
vol series, not ATM implied.

---

## 5. Route E — Python (xbbg / blpapi)

Run this **on the machine that has the terminal logged in** (the API talks to
the local terminal process — it will not work from a random server).

Setup:

```bash
pip install xbbg            # pulls pandas + blpapi
# if blpapi complains about the SDK: terminal -> API <GO> to install/enable
# the Bloomberg API, or set BLPAPI_ROOT to the terminal's C:\blp\dapi folder
```

Script (drop in `scripts/fetch_bbg_vol.py`):

```python
"""Pull EUR/USD ATM implied vol history from Bloomberg. Run at a live terminal."""
import sys
from pathlib import Path

import pandas as pd
from xbbg import blp

TENORS = ["1M", "2M", "3M", "6M", "9M", "1Y"]

# PLACEHOLDER: replace with the exact strings you copied from OVDV (Route C).
# Verify first: print(blp.bdp(list(SECS.values()), ["NAME"]))
SECS = {t: f"EURUSD{t}V Curncy" for t in TENORS}

START, END = "2024-06-01", "2026-10-31"
OUT = Path("data/bloomberg/eurusd_atm_vol_raw.csv")


def main() -> int:
    # 1) fail fast on a wrong ticker instead of silently storing junk
    names = blp.bdp(list(SECS.values()), ["NAME", "SECURITY_TYP"])
    bad = [t for t, row in names.iterrows() if not str(row.get("name", "")).strip()]
    if bad:
        print("BAD TICKERS (fix before pulling):", bad, file=sys.stderr)
        return 1
    print(names)

    # 2) pull
    df = blp.bdh(list(SECS.values()), ["PX_LAST"], START, END,
                 periodicitySelection="DAILY")
    df.columns = [c[0] for c in df.columns]             # drop the field level
    df = df.rename(columns={v: k for k, v in SECS.items()})   # ticker -> tenor
    df.index.name = "date"
    df = df.sort_index()

    # 3) quality gate
    print(df.tail(3))
    print("coverage:", {c: int(df[c].notna().sum()) for c in df.columns})

    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT)
    print(f"wrote {OUT} ({len(df)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

Practical notes:

- **Rate limits**: Bloomberg meters API usage. One `bdh` call with 6 securities
  × 600 days is trivial; 60 calls a second is not. Batch, don't loop per day.
- `bdh` returns **no row** for non-trading days — that is correct and is what
  you want; your `market_calendar` handles the as-of logic.
- If `blpapi` import fails, the terminal's API is not enabled for your user —
  `API <GO>` on the terminal, or ask the lab admin.
- Alternative if xbbg is blocked: official `blpapi` (same idea, more code), or
  `pdblp`, or just export to CSV from Excel (§4) and read that.

---

## 6. As-of convention (matters for your backtest rules)

- FX options are conventionally struck/valued at the **10:00 New York cut**.
  Bloomberg's OVDV levels are normally that snapshot. So a vol "dated t" is the
  10:00 ET print on t — i.e. **10:00 ET ≈ 16:00 CET**, the same wall-clock moment
  as the ECB FX reference rate you already use.
- Two defensible policies, pick one and write it down in `docs/decisions.md`:
  1. **Conservative (recommended)**: a decision on date t uses vol dated **t−1**.
     Mirrors your existing SOFR/€STR "D+1 publication" convention and can never
     look ahead.
  2. **Same-day**: allowed because the 10:00 ET cut precedes the 16:00 CET ECB
     publication. Only use this if every decision in the loop is timestamped
     after 10:00 ET.
- Never interpolate across a date boundary; interpolate only **in tenor, within
  one date**.
- Keep the raw file as delivered (do not clean in place). Normalisation belongs
  in a loader, so the provenance stays auditable.

---

## 7. Where to put it, and how it enters the model

1. Raw export → `data/bloomberg/eurusd_atm_vol_raw.csv` (working copy).
2. Quality gate → sha256 + row/date coverage check → freeze to
   `data/vault/bloomberg_eurusd_atm_vol_<YYYY-MM-DD>.csv`, add a manifest
   section (§7) and regenerate with `scripts/_audit_market.py`, exactly as you
   did for the ECB/€STR/SOFR/Tableau files.
3. Loader + pricing:

   - **Tenor interpolation must be in total variance, not vol.** For a bucket at
     τ years between tenors τ₁ < τ < τ₂:
     `σ²(τ)·τ = w·σ₁²τ₁ + (1−w)·σ₂²τ₂`, `w = (τ₂−τ)/(τ₂−τ₁)`.
     Linear-in-vol interpolation systematically overprices intermediates. This
     matters for you specifically because your buckets are **exact expected
     award dates**, not month-ends — so you will interpolate on almost every
     bucket.
   - Flat vol beyond the last tenor (>1Y) — your max horizon is 330 d, so 1Y
     covers it.
   - With a real IV series, set `vol_premium = 0` for *pricing* (the surface
     already contains the premium) while scenario dynamics keep realised vol —
     that is the honest split: market prices at implied, P&L simulated at
     realised.

4. Then the model's put premium becomes GK(σ_imp(τ), K = F) × (1+κ), which at
   today's surface is ~1.3–1.4% of notional for 3M — i.e. **the same ballpark as
   the +2 vol pt patch**, but now sourced rather than assumed. It also means
   `premium_budget_pct` needs to be ~0.02–0.03 if you want puts to be selectable.

I can build `scripts/iv_surface.py` (loader + variance interpolation + as-of +
`Market(vol_source="implied")` switch + unit tests + a `_test_iv_surface.py`
gate) once the file exists — say the word.

---

## 8. Gotchas checklist

- [ ] Tickler verified with `BDP(...,"NAME")` — all six, no `#N/A Security`
- [ ] Number level looks like **implied** (3M ≈ 6.5–7.0), not realised (≈4.7)
- [ ] Screen timestamp recorded (10:00 ET?)
- [ ] `Days=A` + `Fill=P` so holidays have a value
- [ ] Spot-check ≥3 dates against OVDV on screen
- [ ] 25Δ RR/BF pulled too, if you want smile strikes later
- [ ] Raw file immutable; checksum + manifest entry
- [ ] `docs/decisions.md` entry: as-of policy (t−1 vs same-day), source, vintage
- [ ] Licence: Bloomberg data stays local — do **not** commit it to a public
      repo or paste tables into the report; cite "Bloomberg Finance L.P." and
      describe the series instead

---

## 9. If OVDV is not entitled on your seat

Fallbacks, in order: (a) `OVML <GO>` (G10 vol matrix — ATM only, usually still
entitled), (b) `HP` on a 3M ATM ticker found via `SECF`, (c) CME **6E** listed
option settlements (free, real, but listed not OTC — download from a normal
browser; CME blocks scripted access), (d) Refinitiv/Datastream G10 vol series if
the library has it, (e) last resort: keep the realised-vol + vol_premium patch
from `docs/option_price_research.md` and document it as an assumption.

---

# PART B - listed CME 6E option chains ("self-built" IV via Black-76)

Use this part when you want **option prices**, not a ready-made vol series, so
the IV is computed in-house by inverting the Black-76 model. This is the
"self-built" route chosen for the locked window 2024-09-06 .. 2026-09-30 (EVZ
dies 2025-03-11, so it cannot cover it). OVDV (sections 1-7) stays as the
**cross-check and fallback**, not the primary.

What "self-built" means, precisely: export **listed option settlement prices**
plus the **underlying futures settlement**, invert each price with Black-76 to
get implied vol per strike, then interpolate to the at-the-money (K = F) vol and
to the exact tenor the bid needs. All of that is reproducible Python; nothing is
taken on trust from the vendor's vol model.

## B.0 What you need, per trading day

| item | source on the terminal | why |
|---|---|---|
| option settlement price per strike | option chain (OMON) -> BDH `PX_SETTLE` | the price we invert |
| option strike | chain / `BDP(...,"OPT_STRIKE_PX")` | K |
| option type (C/P) | chain / `BDP(...,"OPT_PUT_CALL")` | Black-76 branch |
| option expiry date | chain / `BDP(...,"OPT_EXP_DT")` | T |
| underlying futures settlement | the 6E futures contract -> BDH `PX_SETTLE` | F (forward for Black-76) |
| `IVOL_MID` (optional) | BDH on the option ticker | vendor IV, validation only |

Strikes needed: only a window around the forward, **F +/- ~2.5%** (about 10-14
strikes per expiry, both C and P). ATM interpolation needs just the strikes that
bracket F. If you later want 25-delta skew, widen to +/-6-8%.

## B.1 Which contracts / expiries

CME 6E is quoted quarterly (Mar/Jun/Sep/Dec) plus serial monthlies. To always
bracket a horizon of up to ~1 year across 2024-09-06 .. 2026-09-30 you need the
expiries from roughly **2024-09 through 2027-03**. Do not hand-pick: enumerate
what is actually listed on each contract via OMON (B.2) and keep every expiry;
the Python loader filters by date anyway.

Contract roots: the futures root is **`EC`** on Bloomberg (e.g. `ECZ4 Comdty` =
Dec-2024 Euro FX future). **Verify, do not assume**: type `EC1 Comdty DES <GO>`
and read the security name; if your seat shows a different root, use what DES
shows. Do the same for the option root before any bulk pull.

## B.2 OMON - the chain screen (no ticker knowledge needed)

1. Command line:
   ```
   ECZ4 Comdty OMON <GO>
   ```
   (swap `ECZ4` for each contract). You get the whole chain: expiry, strikes,
   bid/ask/last/**settle**, and **IV**, with the option ticker for every strike.
2. Note the **option expiry date** shown for that contract: 6E options expire
   *before* the futures; the option expiry (not the futures expiry) is your T.
   Read it off the screen; do not hardcode an expiry rule.
3. Export the chain (toolbar Excel/Export icon): you get a table with tickers,
   strikes, types, IVs. This export is your **ticker map**; keep it.
4. Check entitlement first on one strike: `=BDP("<option ticker>","NAME")` in
   Excel must return a description, not `#N/A Security`.

## B.3 Build the ticker/strike map automatically (Excel)

Rather than typing strikes, let Bloomberg fill the static fields:

```excel
=BDP($A2,"NAME")                ' must be non-empty (entitlement check)
=BDP($A2,"OPT_STRIKE_PX")       ' strike
=BDP($A2,"OPT_PUT_CALL")        ' C or P
=BDP($A2,"OPT_EXP_DT")          ' option expiry (T)
=BDP($A2,"FUT_CUR_GEN_TICKER")  ' underlying futures ticker -> for F
```

Field names are standard, but confirm with **`FLDS <GO>`** on your build if any
returns `#N/A Field`; alternatives are visible in the DES screen field list.

## B.4 Pull the history (Excel, chunked)

One block per expiry (keeps sheets under Excel limits and makes re-runs cheap):

```excel
=BDH("<option ticker>","PX_SETTLE","2024-09-06","2026-09-30")
=BDH("<option ticker>","IVOL_MID","2024-09-06","2026-09-30")    ' validation
=BDH("<futures ticker>","PX_SETTLE","2024-09-06","2026-09-30")  ' F
```

Practical:
- ~10-14 strikes x 2 types = 20-28 option tickers per expiry; 10-12 expiries
  -> 200-330 tickers total. BDH handles that, but do it **one expiry per sheet**.
- Use `PX_SETTLE` (official settlement), not `PX_LAST`. If a strike settle is
  blank/zero (illiquid, delisted), keep the blank: the loader is built to skip
  and count it; never fill it by hand.
- Expired options simply stop printing after `OPT_EXP_DT`; blanks there are
  expected.
- Serial monthlies appear over time; new listings mid-window are normal.

## B.5 Bulk variant - Python (xbbg), same terminal requirement as section 5

```python
from xbbg import blp
opt = [...]                      # tickers from the OMON export
static = blp.bdp(opt, ["OPT_STRIKE_PX", "OPT_PUT_CALL", "OPT_EXP_DT",
                       "FUT_CUR_GEN_TICKER"])
px = blp.bdh(opt, ["PX_SETTLE", "IVOL_MID"], "2024-09-06", "2026-09-30")
fut = blp.bdh(sorted(static["fut_cur_gen_ticker"].unique()),
              ["PX_SETTLE"], "2024-09-06", "2026-09-30")
```

Rate limits: batch by expiry, one call per field set. Do not loop per day.

## B.6 As-of convention for settlements

CME settlement prices are published **after the close** (US afternoon/evening,
i.e. late evening CET). So a decision on date t may only use **t-1
settlements**: stricter than the OVDV 10:00-ET rule in section 6, and the same
D+1 spirit as the SOFR/ESTR convention. Record this in `docs/decisions.md`.

## B.7 Where the files go

```
data/raw/cme_6e/<CONTRACT>_<EXPIRY>_options.csv    # untouched OMON/BDH export
data/raw/cme_6e/<CONTRACT>_futures.csv             # PX_SETTLE series
data/raw/bloomberg_otc_vols.csv                    # Part A (OVDV) export
```
then the agent freezes processed output to `data/vault/` + `data/manifest.md`.

## B.8 Gotchas checklist (Part B)

- [ ] Option root + futures root confirmed via DES (not guessed)
- [ ] Option expiry read per contract (it is not the futures expiry)
- [ ] `BDP(...,"NAME")` sanity on a sample of tickers (entitlement)
- [ ] Settles, not last prices; blanks kept as blanks
- [ ] Underlying futures series pulled for **every** expiry used
- [ ] t-1 as-of lag documented in `docs/decisions.md`
- [ ] Raw exports immutable; vault copy + checksum + manifest
- [ ] OVDV (Part A) pulled for the same dates -> cross-check gate
- [ ] Licence: keep Bloomberg data local; no tables in the report, cite the vendor
