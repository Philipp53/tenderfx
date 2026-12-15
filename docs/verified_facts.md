# Verified facts — external facts the implied-vol work depends on

Standing ledger, created **2026-12-13** from `docs/verified_facts_draft.md` per suggestion 1 of `docs/review_iv_retrospective.md`. Treat this file as the single source of truth for external data facts; docs may cite it. Entries older than ~7 days or marked UNVERIFIED should be re-checked before a task depends on them.

Status legend:
- **VERIFIED** — checked against a primary source this session (or on the stated check date).
- **DOC-ONLY** — stated only in a project doc/brief/journal; not independently confirmed. Treat as true-for-planning, re-verify before relying on it.
- **UNVERIFIED** — could not be confirmed this session (network blocked, page JS-rendered/404, terminal unavailable); do not rely on it without a manual check.

Live-check environment on 2026-12-13: FRED reachable; `cmegroup.com` unreachable (HTTP 000); `cboe.com` reachable but EVZ index page 404s; `databento.com` reachable but pricing/docs pages JS-rendered or 404. So all CME/CVOL/Databento rows below are UNVERIFIED unless noted.

| # | Fact | Status | Source | Check date | Relied on where |
|---|---|---|---|---|---|
| 1 | FRED series id for the CBOE EuroCurrency ETF Volatility Index is **EVZCLS**, not `EVZ` | VERIFIED | `fredgraph.csv?id=EVZCLS` downloaded this session; FRED series title | 2026-12-13 | `option_price_research.md` §5c (doc still wrong — see N1), all IV briefs |
| 2 | `EVZCLS` coverage **2007-11-01 .. 2025-03-11**, 4,529 daily obs, last value 10.68; blanks present | VERIFIED | `fredgraph.csv?id=EVZCLS` (4,530 lines incl. header) | 2026-12-13 | EVZ as cross-check source; window-fit decisions |
| 3 | FRED id `EVZ` returns an HTML error page ("Error - St. Louis Fed") | VERIFIED | `fredgraph.csv?id=EVZ` | 2026-12-13 | K1: doc's claimed id is unusable |
| 4 | "EVZ published 2008-2018 and discontinued" (`option_price_research.md` §5c) | **FALSE** vs primary data | FRED series (see #2); doc still contains the claim | 2026-12-13 | K1/N1; anyone reading the doc |
| 5 | `EVZCLS` is the CBOE EuroCurrency (FXE ETF options) Volatility Index | VERIFIED | FRED series title / description | 2026-12-13 | source semantics of EVZ |
| 6 | EVZCLS end date 2025-03-11 covers only ~6.3 months of the locked window 2024-09-06..2026-09-30 | VERIFIED (arithmetic on #2) | `fredgraph.csv?id=EVZCLS` + brief | 2026-12-13 | Session 26 decision to drop EVZ as primary |
| 7 | CME's free settlement files are **not** a historical source; FTP retired in 2024 | UNVERIFIED (DOC-ONLY) | `agent_prompt_databento_iv.md` §0.1; CME site blocked HTTP 000 | 2026-12-13 | K2; self-built Black-76 route |
| 8 | Free DataMine "Settlements" dataset is **top-day-only** (each day's file overwrites the previous) | UNVERIFIED (DOC-ONLY) | `agent_prompt_databento_iv.md` §0.1 | 2026-12-13 | K2; data-acquisition plan |
| 9 | ~60 trading days of CME settlements visible on the public site; longer history via DataMine (paid) | UNVERIFIED (DOC-ONLY) | `option_price_research.md` §5b; written while CME blocked (403) | 2026-12-13 | K2/K5; availability claims |
| 10 | CVOL EUVL EOD history is **licensed**, sold via DataMine (licence + fees) | UNVERIFIED (DOC-ONLY) | `agent_prompt_databento_iv.md` §0.2 | 2026-12-13 | K3; CVOL ranking |
| 11 | CVOL is a single 30-day ATM-style index; cannot give a term structure | UNVERIFIED (DOC-ONLY) | `agent_prompt_databento_iv.md` §0.2 | 2026-12-13 | K3; term-structure goal |
| 12 | Databento: new accounts get free usage credit; cost can be priced before download via `metadata.get_cost` | UNVERIFIED (DOC-ONLY) | `agent_prompt_databento_iv.md` §1; databento.com pricing page JS-only | 2026-12-13 | Databento route cost assumption |
| 13 | Databento dataset GLBX.MDP3 covers CME 6E option+futures settlement prices, full window 2024-09-06..2026-09-30 | UNVERIFIED (DOC-ONLY) | `agent_prompt_databento_iv.md` §1; docs URLs 404 this session | 2026-12-13 | Databento route coverage |
| 14 | CME lists **both** American- and European-style EUR/USD (6E) options under different codes; style is in the CFI code (3rd char A/E) | UNVERIFIED (DOC-ONLY) | `agent_prompt_databento_iv.md` §4.1 | 2026-12-13 | N6; which series to invert with Black-76 |
| 15 | "6E options are European" (Session 26 blanket claim) | superseded by #14; NOT verified | journal Session 26 (~line 759) | 2026-12-13 | N6; Black-76 applicability |
| 16 | CME settlement prices are published after the US close; decision date t may use settlements dated <= t-1 | DOC-ONLY | `decisions.md` §9, `data/raw/cme_6e/README_export.md` | 2026-12-13 | as-of conventions in the pipeline |
| 17 | FRED publishes value-date d on the next US morning (D+1, ~08:00 ET); use value-dated <= t-1 at decision date t | DOC-ONLY (data-validated in manifest: SOFR blanks coincide with US holidays) | `data/manifest.md`, `decisions.md` §9 | 2026-12-13 | SOFR discounting in `black76.py` |
| 18 | EVZCLS as-of lag = previous US business day | DOC-ONLY | `agent_prompt_fred_evz_iv.md` | 2026-12-13 | EVZ cross-check alignment |
| 19 | Bloomberg OVDV ticker family `EURUSD<t>V Curncy` = ATM FX vol; `PX_SETTLE` = official settlement | DOC-ONLY (terminal unavailable; never live-verified) | `docs/bloomberg_iv_export.md` | 2026-12-13 | K6; obsolete Bloomberg route |
| 20 | Bloomberg Excel BDH `Per` codes: D/W/M/Q/Y; there is no `cd` code | VERIFIED for xbbg 1.8.1 (source read 2026-12-04); Excel-formula side UNVERIFIED | xbbg source (journal Session 33, line ~1001) | 2026-12-04 / 2026-12-13 | N4; Bloomberg export fix |
| 21 | FXE option chain ATM put IV ~6.2–8.3%, vol premium ~+2 vol pts (3M) at Session 24 | DOC-ONLY (Yahoo/CBOE pull reported in journal; not re-verified) | journal Session 24 | 2026-12-13 | vol-premium expectations |
| 22 | Black-76 is the correct model for European options on futures (6E European series) | DOC-ONLY (standard result; applies only to European series per #14) | `scripts/black76.py`, `decisions.md` §9 | 2026-12-13 | N6; model choice |

Notes
- Rows 7–14 are exactly the facts the 2026-12-12 Databento brief treats as settled; they were **not** independently confirmed here because the sources were unreachable. Before the Databento route commits money, each should get a 2-minute manual check (CME DataMine product page, Databento billing page).
- Row 4 marks the only confirmed FALSE fact in the ledger (the doc claim contradicts primary data).
- Seeded from `docs/verified_facts_draft.md` on 2026-12-13; the draft is superseded by this file.
