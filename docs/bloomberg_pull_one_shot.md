# Bloomberg pull — one-shot terminal session (no round-trips)

Session date: **2026-12-04**. Everything is staged so that a single visit to
the lab machine with the Bloomberg terminal produces all three raw files. No
Excel, no bdp, no admin approval needed if the staged test passes.

Files you take to the lab machine:
- `scripts/fetch_bbg_data.py`  (main pull; bdp-free)
- `scripts/fetch_bbg_blpapi_test.py`  (fallback diagnostic; only if needed)

---

## 0. Copy the scripts to the lab machine (as you already do)

```
copy C:\...\Final_Project\scripts\fetch_bbg_data.py %USERPROFILE%\
copy C:\...\Final_Project\scripts\fetch_bbg_blpapi_test.py %USERPROFILE%\
```

Then open the script in a text editor and fill the two Part B lists **from the
OMON screen**:

1. `OPTIONS = [...]` — the option ticker strings you copy from OMON
   (OMON → chain for each contract → copy the ticker column). Expected shape:
   `EUZ4C1.08 Comdty` (root + month + year + C/P + strike). Paste exactly what
   OMON shows; the script stops with a clear message instead of guessing.
2. `FUT_AND_EXPIRY = [...]` — one line per contract month:
   `("ECZ4 Comdty", "2024-12-20")` — the **underlying futures ticker** and the
   **option expiry date** shown on the OMON screen. Same expiry for every
   strike of that month; you need one line per contract month in your window
   (2024-09 → 2026-09, roughly 9–10 contract months).

Do NOT touch `TENORS` / `OTCSEC` (Part A tickers) unless the test says a tenor
has 0 rows.

---

## 1. Test first (1 command, ~30 s)

```
python fetch_bbg_data.py --bdh-test
```

Expect five lines `[A] ...[E] OK`. Case E prints a **rows-per-tenor table** —
all six tenors should show nonzero counts.

- A–E all OK → go to step 2.
- E shows a tenor with **0 rows** → that tenor's ticker string is wrong; fix it
  from the OVDV screen (click the cell → Copy Security key), then re-run.
- Any case FAILED → paste the output; do not run the full pull yet.

---

## 2. Run the full pull (1 command)

```
python fetch_bbg_data.py
```

Expected output, in order:
- Part A coverage table (6 tenors, all nonzero)
- `wrote data/raw/bloomberg_otc_vols.csv`
- Part B: option settle coverage (top 10)
- `wrote data/raw/cme_6e/options_all.csv`
- one `wrote data/raw/cme_6e/<CONTRACT>_futures.csv` per contract month

---

## 3. Spot-check (2 minutes, catches garbage before it becomes "data")

- Open `data/raw/bloomberg_otc_vols.csv`: 3M ATM values should be in the
  **implied** range (~6–7 lately), not realised (~4.7); compare a few dates
  with the OVDV screen history.
- Open `data/raw/cme_6e/options_all.csv`: strikes/expiry/option_type should
  match the OMON screen; settles are option premiums (small numbers, e.g.
  0.005–0.02, in USD per EUR).
- Compare one option settle and its futures settle to the OMON/HP screen.

---

## 4. Bring the data back

Copy these back to the project (same transfer you use for the scripts):

```
data/raw/bloomberg_otc_vols.csv
data/raw/cme_6e/options_all.csv
data/raw/cme_6e/*_futures.csv
```

Once they are in the project, tell me — next step is freezing them into
`data/vault/` with sha256 + manifest, then building `scripts/iv_surface.py`
(loader + tenor interpolation in total variance + as-of + Black-76 inversion).

---

## 5. Fallback: if every `--bdh-test` case fails

```
python fetch_bbg_blpapi_test.py
```

- If it prints `BLPAPI BDH TEST: OK` → xbbg's engine is the problem, not your
  terminal. Paste the output; I extend the blpapi script into the full pull.
- If it prints FAILED / cannot start session / cannot open service → the
  login's API data access is genuinely blocked: the lab admin must approve
  (WORKFLOW <GO> / API <GO> under the terminal's primary user), or restore
  Excel export, or we buy CME DataMine / Databento history.

---

## Notes

- All requests are historical (`bdh`); the `Workflow review` gate that blocked
  `bdp` does not apply here. Dates are positional, `periodicitySelection`
  uses `DAILY` (the old `Per="cd"` was invalid and caused the rc=393229 error).
- Bloomberg licence: data stays local, do not commit to a public repo, cite
  "Bloomberg Finance L.P." in the report.
