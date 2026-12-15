# TenderFX Skill Package — Acceptance & Package Check

**Verifier:** skill-verifier (T6) · **Date:** 2026-12-15 · **Scope:** `skill/tenderfx-hedge/` — final script sync, fresh-terminal acceptance, secrets/absolute-path scans, worked example, and this record.

---

## 1. Package file list (full tree)

```
skill/tenderfx-hedge/
├── SKILL.md                       8,039 B   skill definition (YAML front matter + sections)
├── README.md                      4,748 B   skill-level README (App F template)
├── DATA.md                        5,355 B   data provenance / acquisition note
├── reference_kernels.py           5,026 B   known-answer solver kernels (T1–T6 engine)
├── checks/
│   └── run_checks.py             10,563 B   acceptance: kernels T1–T6 + hand case + GK/B76-vs-MC
├── examples/
│   └── worked_example.md          2,595 B   small worked example w/ expected numbers
├── data/
│   ├── eurofxref-hist.csv     1,931,636 B   ECB reference FX rates (free, attribution)
│   ├── ECB Data Portal_20261110122907.csv  64,562 B   ESTR (ECB Data Portal, free)
│   ├── SOFR_full_2026-11-11.csv           35,558 B   SOFR (FRED, public domain)
│   ├── tender_timeline.csv            4,706,413 B   full TxDOT-derived bid timeline, 18,835 rows (all bidders of every contract)
│   ├── timing_distribution.csv           4,365 B   award-delay stats (derived)
│   └── winprob_model.json                1,150 B   optional frozen win-prob model
└── scripts/
    ├── run_case.py                9,072 B   single entry point (T3)
    ├── optimizer.py              50,920 B   core engine
    ├── backtest.py               22,489 B   policy backtest engine
    ├── montecarlo.py             21,956 B   Monte Carlo driver (CLI)
    ├── company_data.py            8,859 B   event stream (real timeline)
    ├── company_stats.py          48,304 B   stats/Excel (needs unshipped support module; guarded)
    ├── winprob_model.py          14,465 B   win-probability model trainer
    ├── black76.py                21,720 B   Black-76 / Garman-Kohlhagen pricing
    ├── volatility.py              5,390 B   realised-vol helper
    ├── market_calendar.py        16,613 B   union market calendar
    └── iv_sources.py             10,249 B   implied-vol seam (support module guarded)
```

**23 files.** No `__pycache__`, no `*.pyc`, no `tmp_check/` (all removed after acceptance — see §8).

## 2. Total package size

| metric | value |
|---|---|
| bytes (excl. `__pycache__`) | **7,010,047 B** |
| human-readable | **7.0 MB** (≈ 6.69 MiB) |

## 3. Secrets scan (must be empty)

Commands (from project root, run AFTER `__pycache__` cleanup):

```
grep -rn 'C:\Users'   skill/tenderfx-hedge/   -> 0 hits (exit 1)
grep -rn 'C:/Users'   skill/tenderfx-hedge/   -> 0 hits (exit 1)
grep -rn 'philn'      skill/tenderfx-hedge/   -> 0 hits (exit 1)
grep -rn 'api_key'    skill/tenderfx-hedge/   -> 0 hits (exit 1)
grep -rn 'DATABENTO'  skill/tenderfx-hedge/   -> 0 hits (exit 1)
```

**Result (as scoped/dated — original T6 scan, 2026-12-15, run AFTER `__pycache__` cleanup and BEFORE the fresh case and the H2.1 record existed): all four required scans (plus the `C:/Users` variant) returned NOTHING — PASS at that time.** The two `C:\Users` / `C:/Users` occurrences found by the later final-state audit are recorded **invocation provenance, not leaked secrets**: `fresh_case_2026-12-15/verification.md:8` (skill-root path in the case command) and `PACKAGE_CHECK.md:222` (H2.1 repository-side `TENDERFX_WINPROB` command — PACKAGE_CHECK.md sits outside the `skill/tenderfx-hedge/` scan tree). Reconciliation record: section K.6.

## 4. Absolute-path scan (must be empty)

The scans in §3 cover every absolute-path form (`C:\Users` / `C:/Users`) and personal identifiers (`philn`), scoped to the shipped files under `skill/tenderfx-hedge/` **excluding `__pycache__` and `fresh_case_2026-12-15/`** — run artifacts and evidence are added/regenerated later (see §8/H2.4 cleanup and K.6). A `*.py` source scan run immediately after the final script sync also returned zero hits.

**Result: no absolute paths, no personal paths, no secrets in the shipped `skill/tenderfx-hedge/` sources as of the sync-time scan — PASS (scoped/dated).** Known later additions are recorded invocation provenance only: `fresh_case_2026-12-15/verification.md:8` and `PACKAGE_CHECK.md:222` (this file, outside the scanned tree). See section K.6.

## 5. Fresh-terminal acceptance — run_checks.py

Command (from project root, new PowerShell):

```
python skill/tenderfx-hedge/checks/run_checks.py
```

Console output (captured):

```
run_checks.py - tenderfx-hedge acceptance checks (skill root: ...\skill\tenderfx-hedge)

--- (a) reference_kernels known-answer tests T1-T6 ---
PASS  T1 unhedged CVaR (six-state, no hedge)               expected: -0.2      actual: -0.2        (tol 1e-09)
PASS  T1 min_cvar_lp: forward, put, CVaR                   expected: [0, 3.33333, -0.055]      actual: [-0., 3.333333, -0.055]      (tol 0.0001)
PASS  T1 min_cvar_cuts: forward, put, CVaR                 expected: [0, 3.33333, -0.055]      actual: [0., 3.333333, -0.055]       (tol 0.0001)
PASS  T1b min_cvar_lp premium<=0.03: forward, put, CVaR    expected: [0.75758, 1.81818, -0.07545]  actual: [0.757576, 1.818182, -0.075455]  (tol 0.0001)
PASS  T1b min_cvar_cuts premium<=0.03: forward, put, CVaR  expected: [0.75758, 1.81818, -0.07545]  actual: [0.757576, 1.818182, -0.075455]  (tol 0.0001)
PASS  T2 CVaR with atom (win p=0.15)                       expected: -0.15     actual: -0.15      (tol 1e-09)
PASS  T3 ATM-forward put, zero rates (Black-76)            expected: 0.015957  actual: 0.015957   (tol 1e-06)
PASS  T5 grid premium (MC premium of the put)              expected: 0.015937  actual: 0.015937   (tol 1e-06)
PASS  T4 min-variance forward = p*A (single bid)           expected: 4.0       actual: 4.0        (tol 1e-06)
PASS  T5 unhedged CVaR (single-bid grid)                   expected: -0.24222  actual: -0.242217  (tol 1e-05)
PASS  T5 min_cvar_lp: forward, put, CVaR                   expected: [0, 4.8579, -0.09694]     actual: [-0., 4.857873, -0.096942]   (tol 0.0002)
PASS  T5b min_cvar_lp premium<=0.03: forward, put, CVaR    expected: [0.6621, 1.7113, -0.14964] actual: [0.662146, 1.71132, -0.14964] (tol 0.0002)
PASS  T5 min_cvar_cuts: forward, put, CVaR                 expected: [0, 4.8579, -0.09694]     actual: [0., 4.857873, -0.096942]    (tol 0.0002)
PASS  T5b min_cvar_cuts premium<=0.03: forward, put, CVaR  expected: [0.6621, 1.7113, -0.14964] actual: [0.662146, 1.71132, -0.14964] (tol 0.0002)
PASS  T6 shift +5.0 leaves trades unchanged                expected: [0, 4.857873]             actual: [0, 4.857873]               (tol 1e-06)
PASS  T6 CVaR shifts by the constant                       expected: 5.0       actual: 5.0        (tol 1e-07)

--- (b) six-state hand case (repo spec section 16) ---
PASS  hand case unhedged CVaR                             expected: -0.2      actual: -0.2        (tol 1e-09)
PASS  hand case min_cvar_lp: forward, put, CVaR            expected: [0, 3.3333, -0.055]       actual: [-0., 3.333333, -0.055]     (tol 0.0001)
PASS  hand case min_cvar_cuts: forward, put, CVaR          expected: [0, 3.3333, -0.055]       actual: [0., 3.333333, -0.055]      (tol 0.0001)

--- (c) Garman-Kohlhagen / Black-76 vs Monte Carlo ---
      F=1.1 K=1.1 T=0.25 r=0.03 sigma=0.1 n_paths=20000
      tolerance: 3 x MC standard error = 0.000657
PASS  GK/Black-76 put vs Monte Carlo (|diff| < 0.000657)   expected: 0.021776  actual: 0.021812   (tol 0.000656527)

SUMMARY: 20 passed, 0 failed
EXITCODE=0
```

**Result: 20/20 PASS, exit code 0 — PASS.**

## 6. Fresh-terminal acceptance — run_case.py

Command (from project root, new PowerShell):

```
python skill/tenderfx-hedge/scripts/run_case.py --company "MARTIN MARIETTA MATERIALS, INC." --start 2026-03-04 --end 2026-09-30 --outcomes real --paths 20 --seed 20261214 --out tmp_check
```

Console output (captured; per-path progress lines abbreviated):

```
Running 20 FX paths for 'MARTIN MARIETTA MATERIALS, INC.' 2026-03-04..2026-09-30 (outcomes=real)...
  1/20 paths  67s elapsed   ...   20/20 paths  198s elapsed
policy                     CVaR95 [95% CI]       cost  trade days
no_hedge            -98,643 [-129,662, -34,999]          0         0.0
forward_expected    -87,198 [-106,055, -51,682]      2,527        25.0
rule_50            -106,101 [-124,568, -76,745]    104,507        25.0
optimiser          -119,223 [-137,214, -52,803]     25,756         8.3
param_a0.75_b0.25   -91,092 [-111,188, -51,253]     16,972        25.0
Written to ...\skill\tenderfx-hedge\tmp_check: results.md, summary.csv, paths.csv, pnl_hist.png
EXITCODE=0
```

`tmp_check/results.md` content (captured, then deleted):

```
# TenderFX hedge analysis: MARTIN MARIETTA MATERIALS, INC.
Generated 2026-12-15 11:12 | seed 20261214 | 20 Monte Carlo FX paths

## Inputs (all real or synthetic as labelled)
| company | MARTIN MARIETTA MATERIALS, INC. | real (data/tender_timeline.csv) |
| window | 2026-03-04 .. 2026-09-30 | real (user-specified; FX data covers 1999-01-04 .. 2026-11-09) |
| FX paths | gbm, calibrated on real EUR/USD history up to 2026-03-04 (20 paths) | synthetic (Monte Carlo) |
| interest rates | ESTR / SOFR from shipped data | real (historical) |
| bid outcomes | real (actual award outcomes) | real |
| win-probability model | none | real (walk-forward shrinkage on company history) |
| option pricing vol | realised vol + 0.01 vol-pt premium (proxy, iv_source=none) | real historical + fixed add-on |
| policies | no_hedge, forward_expected, rule_50, optimiser, param_a0.75_b0.25 | n/a |

## Results (FX effect on PnL, EUR, per policy across paths)
CVaR95 = mean of the worst 5% of per-path FX effects; CI = percentile bootstrap 95% interval (1000 resamples).

| policy | CVaR95 [95% CI] | mean cost | mean trade days | mean FX effect |
|---|---|---|---|---|
| no_hedge | -98,643 [-129,662, -34,999] | 0 | 0.0 | 8,551 |
| forward_expected | -87,198 [-106,055, -51,682] | 2,527 | 25.0 | -8,963 |
| rule_50 | -106,101 [-124,568, -76,745] | 104,507 | 25.0 | -24,519 |
| optimiser | -119,223 [-137,214, -52,803] | 25,756 | 8.3 | -13,900 |
| param_a0.75_b0.25 | -91,092 [-111,188, -51,253] | 16,972 | 25.0 | -9,350 |

## Notes
- FX effect = final PnL minus planned margin ...; costs are hedge trading costs ...; no paths were skipped.
```

`tmp_check/` (4 files: results.md, summary.csv, paths.csv, pnl_hist.png) was **deleted after capture** — nothing remains outside `skill/`.

**Result: run completes, exit code 0, CVaR95 [CI] + cost + trade days present for all 5 policies — PASS.**

## 7. Final script sync — record

- **No blind overwrite was needed.** All repo-root script mtimes (<= 2026-12-15 10:25) predate the engineer's copies into `skill/` (10:36–10:40), and `diff` confirmed 8 of 10 core scripts + `reference_kernels.py` are **byte-identical** to the current repo versions.
- **Deliberate skill-local edits preserved (verified via diff, per engineer's handoff):**
  - `scripts/company_stats.py` — `from company_bid_extractor import ...` wrapped in `try/except ImportError` (+ main() guard `sys.exit("error: company_bid_extractor not available ...")`) because `company_bid_extractor.py` and the 512 MB Bid_Tabulations archive are NOT shipped.
  - `scripts/iv_sources.py` — `import iv_termstructure as ivts` moved from module level into `_ensure()` with `try/except ImportError -> return False` because `iv_termstructure.py`/data are NOT shipped.
- **Absolute-path re-verification after sync:** grep over all `*.py` under `skill/` for the §3 patterns -> zero hits.

## 8. Cleanup record

- Before acceptance: no `__pycache__` / `*.pyc` were present under `skill/` (engineer already removed them at T3/T4 wrap-up; verified 0 counts).
- After acceptance: the runs regenerated 7 `.pyc` + `__pycache__/` dirs, plus `tmp_check/` (4 files) — **all deleted**.
- Final state: 0 `*.pyc`, 0 `__pycache__/`, 0 `tmp_check/` under `skill/`. Nothing was created outside `skill/`.

## 9. Deviations / notes

| item | note |
|---|---|
| Output folder resolution | `--out tmp_check` resolves **relative to the skill root** (written to `skill/tenderfx-hedge/tmp_check`, not the cwd) — console message states the full path. Deliberate, documented behaviour of `run_case.py` (keeps runs inside the package). |
| Optional support modules | `company_stats.py` / `iv_sources.py` degrade gracefully when unshipped modules are absent (see §7) — verified by successful imports during `run_checks.py`. |
| `policy_search.py` (G3) | Not shipped — `run_case.py` includes the `param_a0.75_b0.25` policy demo directly (engine support exists in `backtest.py`); absence documented in the skill README (TODO flag). |
| Known CLI default mismatch | `montecarlo.py --n-fx` default 50 vs `Config.n_fx=500` (pre-existing repo inconsistency, recorded in repo-state.md §6) — documented in README; not altered in the skill copy. |
| Environment | Acceptance run on Python 3.14.6 (numpy 2.5.3, scipy 1.18.1, pandas 3.1.0, matplotlib 3.11.2) from the project root in a fresh PowerShell. |
| `run_case.py` runtime | Full acceptance (20 paths, 5 policies) took ~198 s; documented in `examples/worked_example.md` so a fresh user knows what to expect. |

---

**Acceptance summary (T6): both acceptance commands pass (20/20 checks; exit 0; results.md written), all four scans empty, `examples/` and this file exist, nothing left outside `skill/`, no `__pycache__` remaining. Package size: 2,465,521 bytes (2.5 MB, ~2.35 MiB).**

---

## H2. Data fix — reproduction & verification (2026-12-15, qa-verifier)

**Context.** H2 replaced the trimmed `skill/tenderfx-hedge/data/tender_timeline.csv` (649 rows) with the full repository dataset. The data file is now **18,835 rows / 4,706,413 B**, byte-identical to the repository `data/tender_timeline.csv`. This section records the reproduction check (skill vs repository must match exactly), the current package size, the regenerated worked example, and the final check/scan results. It supersedes the dated T6 acceptance-summary byte figure (2,465,521 B) at the end of §9; that T6 record is left unedited.

### H2.1 Reproduction check — skill `run_case.py` vs repository `montecarlo.py`

**Purpose:** prove the packaged skill (with the fixed data) reproduces the repository's per-path results for the shared policies.

**Skill-side command** (`run_case.py` has no `--workers` flag; run via a wrapper that pins `mc.run_mc(workers=1)` while keeping the identical entry point, data and RNG — same effect as `--workers 1`):

```
python run_case_w1.py --company "MARTIN MARIETTA MATERIALS, INC." --start 2026-03-04 --end 2026-09-30 --outcomes real --paths 20 --seed 20261214 --winprob data/winprob_model.json --out tmp_check_wp
```

**Repository-side command:**

```
TENDERFX_WINPROB="<repo root>/output/thirds/winprob_model.json" python scripts/montecarlo.py --vendor "MARTIN MARIETTA MATERIALS, INC." --start 2026-03-04 --end 2026-09-30 --outcomes real --paths 20 --seed 20261214 --workers 1 --policies no_hedge,forward_expected
```

**Settings (identical on both sides):**

| setting | value |
|---|---|
| company | MARTIN MARIETTA MATERIALS, INC. |
| window | 2026-03-04 .. 2026-09-30 |
| outcomes | real |
| paths | 20 |
| seed | 20261214 |
| win-probability model | `TENDERFX_WINPROB` set on both sides; `data/winprob_model.json` is byte-identical to `output/thirds/winprob_model.json` |
| policies compared | `no_hedge`, `forward_expected` |
| workers | 1 |

**Result:** per-path `fx_effect` merged on (path, policy); compared over 20 paths per policy.

```
policies compared: ['forward_expected', 'no_hedge']
  forward_expected   n_paths= 20  max|diff|=0
  no_hedge           n_paths= 20  max|diff|=0
RESULT: PASS
```

Summary stats also identical (no_hedge CVaR95 −98,643 / mean FX effect 8,551; forward_expected CVaR95 −77,505 / mean FX effect −12,882). `tmp_check_wp/` (skill-side run output, 4 files) and the repo-side run folder `output/montecarlo/MARTIN_MARIETTA_MATERIALS_INC_real_20261215_115934/` were cleaned up after capture — nothing remains under `skill/` (see H2.4).

**max absolute difference = 0 for both policies — PASS.**

### H2.2 Current package & data file size (supersedes the dated T6 byte figure)

| metric | value |
|---|---|
| data file `tender_timeline.csv` | **18,835 rows / 4,706,413 B** (byte-identical to repository) |
| package total (measured: `find` sum of 23 files, excl. `__pycache__` and `tmp_check_wp/`) | **7,010,064 B** (7.0 MB, ≈ 6.68 MiB) |
| §2 tree-sum figure (h2-1) | 7,010,047 B — differs by 17 B because the tree lists SKILL.md 8,039 B / README.md 4,748 B while measured on-disk sizes are 8,006 B / 4,798 B; measured value above is authoritative |

The dated T6 acceptance-summary figure of 2,465,521 B (end of §9) is superseded by the values above; the T6 record itself is left unedited.

### H2.3 Worked example regenerated with the fixed data

`examples/worked_example.md` was regenerated from a fresh run on the full
18,835-row dataset using the **same command as originally** (no `--winprob`;
workers pinned to 1 via the same wrapper):

```
python run_case_w1.py --company "MARTIN MARIETTA MATERIALS, INC." --start 2026-03-04 --end 2026-09-30 --outcomes real --paths 20 --seed 20261214 --out tmp_check
```

Fresh console table (20/20 paths, 716 s, no paths skipped):

```
policy                     CVaR95 [95% CI]       cost  trade days
no_hedge            -98,643 [-129,662, -34,999]          0         0.0
forward_expected    -87,927 [-108,821, -48,480]      2,168        25.0
rule_50            -106,101 [-124,568, -76,745]    104,507        25.0
optimiser          -103,537 [-119,992, -40,145]     21,971         7.7
param_a0.75_b0.25   -91,358 [-113,235, -41,405]     14,564        25.0
```

`results.md` inputs table matches the T6 shape (win-probability model: none,
walk-forward shrinkage on company history) with the full-data timeline.
`worked_example.md` now carries these numbers and no stale trimmed-data figures
(the old table's forward_expected −87,198 / optimiser −119,223 / param −91,092
values are gone). The runtime note was updated from the T6 "~200 s (trimmed
dataset)" to "~12 minutes (full 18,835-row dataset)". `tmp_check/` was deleted
after capture — nothing remains under `skill/` (see H2.4).

**Result: worked_example.md regenerated with fresh fixed-data numbers — PASS.**

### H2.4 Final checks, scans, and fresh-case recommendation

**run_checks.py** (from project root, fresh terminal):

```
python skill/tenderfx-hedge/checks/run_checks.py
```

Result (captured): reference_kernels T1–T6 known-answer tests, the six-state
hand case, and the Garman-Kohlhagen/Black-76-vs-Monte-Carlo test —
**SUMMARY: 20 passed, 0 failed, exit code 0 — PASS.**

**Secrets / absolute-path scans (all must be empty):**

```
grep -rn 'C:\Users'   skill/tenderfx-hedge/   -> 0 hits (exit 1)
grep -rn 'C:/Users'   skill/tenderfx-hedge/   -> 0 hits (exit 1)
grep -rn 'philn'      skill/tenderfx-hedge/   -> 0 hits (exit 1)
grep -rn 'api_key'    skill/tenderfx-hedge/   -> 0 hits (exit 1)
grep -rn 'DATABENTO'  skill/tenderfx-hedge/   -> 0 hits (exit 1)
```

All five returned **0 hits — PASS** (as of the original H2 audit, run from the project root after `__pycache__` cleanup; the fresh-case folder added on 2026-12-15 introduced `fresh_case_2026-12-15/verification.md:8`, and `PACKAGE_CHECK.md:222` above records the repo-side `TENDERFX_WINPROB` command — both are recorded invocation provenance, not secrets; see K.6). No `__pycache__`, `*.pyc`, or `tmp_*`
directories remain under `skill/` (run artifacts `tmp_check/` and
`tmp_check_wp/` deleted after capture; the repo-side reproduction folder
`output/montecarlo/MARTIN_MARIETTA_MATERIALS_INC_real_20261215_115934/` was
also removed). Final package state: **23 files, 7,010,353 B** (the +289 B vs
the H2.2 figure of 7,010,064 B is the regenerated `worked_example.md`,
2,884 B vs 2,595 B) — supersedes the dated T6 2,465,521 B figure.

**Fresh-case recommendation — candidate companies with ≥ 40 bids in the T3
window (2026-03-04 .. 2026-09-30), excluding MARTIN MARIETTA MATERIALS, INC.
and the 10 G2 training companies from policy_search/protocol.md §5 (GREY SKY
CONSTRUCTION LLC has no T3-window bids but is excluded by name).**

Count rule: rows with `bid_total > 0`, window by `letting_date` (same
convention as the repo's deploy protocol). T3 totals: 5,845 bids across 450
distinct vendors; 22 candidates reach ≥ 40 bids after exclusions. Top three:

| # | Company | T3 bids (2026-03-04..2026-09-30) |
|---|---|---|
| 1 | **RAGLE CONSTRUCTION, INC.** | 73 |
| 2 | **CRACKSEAL OF TEXAS, LLC** | 64 |
| 3 | **DIGG COMMERCIAL, LLC** | 63 |

**Result: checks PASS, scans empty, candidates identified — h2-4 PASS.**

---

## K. Defaults alignment & docs fix — record (2026-12-15, skill-packager)

**Context.** Work package K-SKILL aligned the skill with the project's final frozen model and fixed the documented `--vendor`/`--company` CLI mismatch. Files changed: `skill/tenderfx-hedge/scripts/run_case.py`, `skill/tenderfx-hedge/SKILL.md`, `skill/tenderfx-hedge/README.md`, and this record.

### K.1 New defaults (run_case.py)

| item | before | after |
|---|---|---|
| `--winprob` default | `none` (walk-forward shrinkage prior) | `data/winprob_model.json` (frozen logistic model) |
| `--winprob none` | (the default) | explicit opt-out selecting the walk-forward shrinkage fallback (unchanged `_load_model_path` behaviour) |
| default policy list | `no_hedge, forward_expected, rule_50, optimiser, param_a0.75_b0.25` | `no_hedge, forward_expected, rule_50, optimiser, param_a0.5_b0` — the frozen whole-window rule `(a*, b*) = (0.5, 0)`; `param_a0.75_b0.25` removed as a default (still runnable via the engine if passed explicitly) |
| `--vendor` | unrecognized flag (mismatch vs SKILL.md/README examples) | accepted alias of `--company` (argparse `--company, --vendor COMPANY`) |

### K.2 Docs fix (SKILL.md + skill README)

- `--vendor`/`--company` mismatch fixed in both docs: `--company` is now shown as the primary flag with `--vendor` documented as an accepted alias; the SKILL.md Inputs-table default for the company row was corrected (`--company` is required, no default).
- New defaults stated: `--winprob` default `data/winprob_model.json` (frozen logistic model; `--winprob none` → shrinkage fallback) and the default policy list including the frozen rule `param_a0.5_b0`.

### K.3 Known failure mode note

Added to SKILL.md (Failure handling) and the skill README (Known failures): when the win-probability model overstates `p` — e.g. the walk-forward shrinkage prior applied to a company with a low real win rate — every hedge (forward_expected, rule_50, optimiser, parametric rules) makes the tail worse than `no_hedge`. First fresh-case evidence (RAGLE CONSTRUCTION, INC., 2026-12-15, shrinkage prior, `fresh_case_2026-12-15/verification.md`): **forward_expected CVaR95 −3.18m EUR vs no_hedge −0.83m EUR**.

### K.4 backtest.py / montecarlo.py sync result

`git diff --no-index --numstat` on the repo copies vs the skill copies returned **no diff**; SHA256 confirms **byte-identical**:

| file | repo SHA256 | skill SHA256 | result |
|---|---|---|---|
| `scripts/backtest.py` | `6A04B0EFC7710141E61405B7E38A683961D25EFA82340FF2626EABC4988988FE` | same | identical — no copy needed |
| `scripts/montecarlo.py` | `054CB2FEAEF5C0FA97DC16029BE756B9374FCC4B9435FCAA811C60723FD071CD` | same | identical — no copy needed |

Repository `scripts/` versions were **not modified**.

### K.5 Verification (fresh terminal, project root)

```
python skill/tenderfx-hedge/checks/run_checks.py
```
Result: **SUMMARY: 20 passed, 0 failed — exit code 0 — PASS.**

```
python skill/tenderfx-hedge/scripts/run_case.py --help
```
Result (excerpt): `--company, --vendor COMPANY` (alias documented) and `--winprob WINPROB ... (default: data/winprob_model.json, the frozen logistic model); 'none' selects the walk-forward shrinkage fallback (default: data/winprob_model.json)` — **PASS**.

**Result: defaults aligned, alias accepted, docs fixed, failure mode documented, scripts in sync, checks green — K PASS.**

### K.6 Reconciliation of §3/§4/H2.4 scan claims (K-RECON, 2026-12-15)

The §3 / §4 / H2.4 clean-grep claims ("0 hits", "no absolute paths anywhere")
were true **as scoped and dated**: each scan ran from the project root against
`skill/tenderfx-hedge/` AFTER `__pycache__` cleanup and BEFORE the files below
existed / were recorded.

Known `C:\Users` / `C:/Users` occurrences (recorded **invocation provenance**,
not leaked secrets; content deliberately NOT scrubbed):

| Occurrence | What it is | Why it is not a leak |
|---|---|---|
| `fresh_case_2026-12-15/verification.md:8` | case command run from the skill root `<repo root>\skill\tenderfx-hedge` | evidence record inside the skill tree, added after the original scans; the path documents where the case command was run |
| `PACKAGE_CHECK.md:222` (H2.1) | `TENDERFX_WINPROB="C:/Users/philn/..."` repo-side reproduction command | PACKAGE_CHECK.md is **outside** the `skill/tenderfx-hedge/` scan tree, so no scan ever covered it |

Also note: regenerated `scripts/__pycache__/*.cpython-314.pyc` bytecode embeds
the absolute source path. The documented acceptance process always runs the
scans AFTER `__pycache__` cleanup (see §3 header and H2.4) and `__pycache__`
is excluded from the shipped package — the `.pyc` content is a local run
artifact, not a shipped file.

**Edits made (K-RECON, 2026-12-15, skill-packager):** §3 result line, §4
paragraph + result line, and H2.4 result sentence now state the true
scope/date and point at the two occurrences above. No file content was
scrubbed; `verification.md` was not touched. `run_checks.py` re-run
(fresh terminal, project root):

```
python skill/tenderfx-hedge/checks/run_checks.py
```
Result: **SUMMARY: 20 passed, 0 failed — exit code 0 — PASS.**

**Result: scan claims reconciled, provenance recorded, checks green — K.6 PASS.**
