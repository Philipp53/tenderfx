# WorkSwarm collaboration evidence — TenderFX (IEDA/4000H)

Purpose: record of the WorkSwarm (separate agent chats) sessions that built the
project, for the final-report attribution paragraph. Every row is traceable to
`PROJECT_JOURNAL.md` (journal section) or a `docs/` file. Prepared 2026-12-15,
read-only: no scripts, outputs, journal or docs were modified. Dates and figures
are quoted as recorded in the journal; the journal file is GB18030-encoded, so
decoded arrows/dashes appear here as `→` / `—` (in the source they are `→` / `—`).

---

## 1. Session log (one row per WorkSwarm session, as recorded in PROJECT_JOURNAL.md)

| # | Agent / chat (as recorded) | Task | Date (as recorded) | Key output file | Concrete result (as recorded) | Source |
|---|---|---|---|---|---|---|
| 1 | main chat | Orientation & setup | 2026-11-10 | `PROJECT_JOURNAL.md` | Journal created; folder layout `data/scripts/output/docs/report` proposed and kept | Journal § S1 |
| 2 | main chat | Workflow visualization & pipeline architecture | 2026-11-10 | — (design decision) | Hybrid design agreed: deterministic Python modules (data_extractor, volatility, optimizer, evaluator) orchestrated by the agent; LLM sub-agents for research/interpretation/report writing | Journal § S2 |
| 3 | main chat | Working mode preference | 2026-11-10 | — (protocol) | Separate chats per workstream; journal = shared source of truth | Journal § S3 |
| 4 | main chat | Data context | 2026-11-10 | `data/eurofxref-hist.csv` (7,132 rows, 1999-01-04 → 2026-11-09); `ECB Data Portal_20261110122907.csv` (1,821 rows) | ECB EUR reference rates + ESTR loaded; forward rate not derivable from current data (needs SOFR/ESTR CIP) | Journal § S4 |
| 4b | main chat | SOFR data check | 2026-11-10 | `data/SOFR.csv` | 1,305 rows, 2021-11-08 → 2026-11-06, 58 holiday blanks, no dupes; trajectory matches known history | Journal § S4b |
| 5 | main chat | Public auction/bid data survey (no downloads) | 2026-11-10 | — (survey) | TxDOT, FDOT, USASpending, SAM.gov, UK Contracts Finder, TED probed live; bid distributions only from state DOT tabs | Journal § S5 |
| 6 | main chat | Award date & bid date in state DOT bid data (verified) | 2026-11-10 | — (verdict) | TxDOT best for bid distributions but award-date column unverified; NYSDOT easiest downloads; WSDOT explicit bid date + award status | Journal § S6 |
| 7 | main chat | Samples (TxDOT header, WSDOT PDF, NYSDOT attempt) | 2026-11-10 | `data/Bid_Tabulations_20261110 (1).csv` (536 MB header read); `data/_tmp/wsdot_sample.pdf` | TxDOT CSV: 42 columns, **no award-date column**; WSDOT PDF contains "BIDS OPENED ON" / "AWARDED ON"; NYSDOT not script-friendly | Journal § S7 |
| 6 | main chat | Volatility design — simple historical-vol anchor | 2026-11-10 | — (convention) | Standard calc agreed: rolling log-return std × √252, horizon scaling √(K/252); examples as of 2026-11-09: 20d ≈5.16%, 60d ≈5.01%, 252d ≈5.53% | Journal § S6 (vol design) |
| 6b | main chat | volatility.py v0 built & tested | 2026-11-10 | `scripts/volatility.py` | CLI built; example bid 2026-11-09 → award 2027-02-09 → ann vol 5.01%, scaled horizon vol 2.57% (66 weekdays) | Journal § S6b |
| 6c | main chat | Award date must exist in data | 2026-11-10 | `scripts/volatility.py` (updated) | Award date now validated as a real data day; tested bid 2026-08-17 → award 2026-11-09 → ann 4.91%, scaled 2.40% (60 business days) | Journal § S6c |
| 7 | main chat | Implied-volatility data-source comparison (decision prep) | 2026-11-10 | — (ranking) | FRED `EVZCLS` verified live (2007-11-01 → 2025-03-11, 4,529 obs); route ranking agreed (EVZ → CME CVOL → self-built Black-76 → paid → OTC → retail) | Journal § S7 (IV) |
| 7 | critique chat | Critique role (separate chat) | 2026-11-10 | — (verdicts) | VERIFIED FX 7,132 rows (2026-11-09 = 1.1193), ESTR 1,821, SOFR 1,305 / 58 blanks; vol examples reproduce exactly; loopholes flagged (contingent exposure, historical vol ≠ market prices, etc.) | Journal § S7 (critique) |
| 8 | critique chat | Data date-coverage audit for hedging window | 2026-11-11 | — (audit) | FX/ESTR date sets identical over common period (1,821 = 1,821, 0 mismatches); calendars genuinely diverge → joint TARGET/US as-of engine required | Journal § S8 (critique) |
| 9 | critique chat | Can one DOT supply both bid date and award date? | 2026-11-11 | — (verdict) | YES for TxDOT: bid tabulations + AwardedorRejectedProjects + legacy award pages, join key CCSJ; award-date field inside Tableau not confirmed | Journal § S9 (critique) |
| 13 | critique chat | Award-date audit — is bid/award extraction possible? | 2026-11-11 | — (verdict) | Recapitulation `h3h6-qwdh` verified: 12,713 rows, let range 2002-06-01..2026-10-08, execution_date 12,473/12,713 (98%); bid date exact; **true award date NOT bulk-extractable**; proxy = execution_date | Journal § S13 (critique) |
| 8 | main chat | TxDOT award dates — is there a simple way? | 2026-11-10 | `scripts/_recap_join_check.py` | Execution-date proxy measured: let→execution gap median 39 d, mean 45 d, p75 49 d, max 294 d (ACTV >$1M, n=1000); Contract Bonding `accepted_date` disqualified | Journal § S8 (TxDOT) |
| 10 | main chat | Joint TARGET/US calendar + as-of asserts (built & tested) | 2026-11-11 | `scripts/market_calendar.py`; `scripts/_test_calendar.py` | ALL CHECKS PASSED; rule calendar reproduces all 58 SOFR blanks exactly; snapshot(2026-11-09): fx 1.1193, estr 2.443% (11-06), sofr 3.89% (11-06) | Journal § S10 |
| 11 | data agent (web) | DATA AGENT hand-off — Phases 0–3 | 2026-11-11 | `data/SOFR_full_2026-11-11.csv` (2,245 rows); `data/raw/txdot_award_status_2026-11-11.csv` (145 records); `docs/decisions.md`, `docs/data_dictionary.md`, `docs/tableau_award_export.md` | SOFR full history re-downloaded; TxDOT archive depth 1,045,326 rows 2024-09-06..2026-11-06 → decision window locked **2024-09-06 to 2026-09-30**; EUR pre-2019 restrict | Journal § S11 |
| 12 | main chat | Feasibility review — company-bid extractor | 2026-11-11 | — (verdict) | Feasible in Python; 235,203 engineer-estimate rows must be excluded; 656 distinct vendor strings; top company TEXAS MATERIALS GROUP, INC. 515 contracts | Journal § S12 |
| 11b | main chat | Tableau export received + user sign-offs | 2026-11-11 | `data/vault/tableau_awardedorrejectedprojects_2026-11-11.csv` (sha d2eb610ab5653fd5) | 4,058 rows, 4,006 Awarded / 52 Rejected; **no award-date column**; user signed off window 2024-09-06 → 2026-09-30 and EUR pre-2019 restrict | Journal § S11b |
| 12b | main chat | company_bid_extractor built & tested | 2026-11-11 | `scripts/company_bid_extractor.py`; `scripts/_test_extractor.py`; `docs/company_bid_extractor.md` | All 26 checks PASS (EE-row exclusion, WON/LOST/REJECTED/CENSORED classification, in-window rules) | Journal § S12b |
| 13 | stats chat | Company & bidding statistics → xlsx | 2026-11-11 | `output/txdot_company_bid_stats.xlsx` (12 sheets, 9 charts) | 656 vendor strings; 4,145 contracts; 18,835 bids; avg 4.54 bids/contract; total bid value $109.5B; bid/estimate mean 0.900; 77.5% of low bids at/below estimate | Journal § S13 (stats) |
| 13b | stats chat | Simulation Profiles + critique check note | 2026-11-11 | `output/company_profile_parameters.csv` (117 rows) | Distribution fits added (13 sheets, 11 charts); ln(low bid) vs ln(EE) Pearson r = 0.9895; Gini 0.8392; critique check requested | Journal § S13b |
| 12c | data agent (web) | P1–P6 execution | 2026-11-11 | `data/tender_timeline.csv` (18,835 tenders); `data/timing_distribution.csv` | Tally WON 3,875 / LOST 13,709 / REJECTED 187 / CENSORED 560 / UNMATCHED 504; let→exec gap ALL p25=17 p50=35 p75=47 p90=62 p95=95.6 max=330 d; realized-outcome window locked 2026-09-30 | Journal § S12c |
| 14 | optimizer chat | Optimizer plan only | 2026-11-15 | `docs/optimizer_plan.md` v0.1 | Objective = maximize CVaR_α, α=0.95 (4000H L12; matches `reference_kernels.min_cvar_lp`); bucket = exact expected-award dates; parameters NOT FINAL | Journal § S14 |
| 15 | optimizer chat | Optimizer build | 2026-11-15 | `scripts/optimizer.py` (~36 KB); `scripts/_test_optimizer.py`; `scripts/backtest.py` | T1–T12 pass; demo: no_hedge -1,145,413; optimiser -1,301,562 | Journal § S15 |
| 16 | optimizer chat | User-facing app (GUI executable) | 2026-11-15 | `scripts/optimizer_app.py` (Tkinter); `RunOptimizerApp.bat` | GUI with CSV export built | Journal § S16 |
| 17 | optimizer chat | Real-company mode in the GUI | 2026-11-15 | `scripts/company_data.py` | Verified with 3LW CIVIL LLC (85 bids in window, 83 inside) | Journal § S17 |
| 18 | optimizer chat | Date-bug audit and fixes | 2026-11-15 | `scripts/optimizer.py` (fixed) | Cuts solver non-convergence fixed (relative tol); window past FX data end crash fixed; T1–T12 green; demo byte-identical | Journal § S18 |
| — | main chat | Status check | 2026-11-16 | — | Status confirmed; remaining = validation runs, tuning, evaluator protocol | Journal § status 2026-11-16 |
| 19 | optimizer chat | GUI real-company crash fixed | 2026-11-15 | `scripts/optimizer.py` (_solve_cvxpy) | Bug A: CVXPY sign error fixed (u ≥ η − r, SCS fallback); Bug B: cuts duplicate-tail spin fixed; parity \|x_cuts − x_cvxpy\|max 3.1e-05 | Journal § S19 |
| 20 | optimizer chat | Results scorecard (user request) | 2026-11-16 | `scripts/optimizer_app.py` Tab 3 | Scorecard panel added; fixed min()→max() bug ("best policy" was reporting worst) | Journal § S20 |
| 21 | optimizer chat | Optimizer input/process/output diagram | 2026-11-16 | — (inline SVG) | INPUTS→PROCESS→OUTPUTS diagram delivered; nothing changed in code | Journal § S21 |
| 22 | optimizer chat | Presentation round: 20% margin, N-sim stats page, progress bar, timeline simplification | 2026-11-16 | `scripts/optimizer_app.py` Tab 4 | Margin 0.04→0.20 (NOT FINAL); stats batch 20 sims; demo no_hedge 1,971,178.07, optimiser equals no_hedge; real company TEXAS MATERIALS GROUP (488 bids): optimiser pnl 57,375,549.38, won 110/470, margin assumed 20.0% → realised 18.29% | Journal § S22 |
| 23 | optimizer chat | FX-P&L objective, realistic costs, Monte Carlo engine | 2026-11-16 | `scripts/montecarlo.py`; `docs/CHANGES_2026-11-16_fx-objective_montecarlo.md` | Objective switched to FX P&L of won bids; kappa 0.05; T1–T12 green | Journal § S23 |
| 24 | main chat | Option-price research for calibration | 2026-12-03 | `docs/option_price_research.md` | FXE ATM put premium 0.55% (15 d) … 1.10% (196 d) of notional; recommendation vol_premium 0.01 → 0.015–0.02, premium_budget_pct 0.01 → 0.02–0.03 | Journal § S24 |
| 24 | optimizer chat | Configurable contract margin, finished (persistence) | 2026-12-03 | `scripts/optimizer_app_settings.json` | Settings persistence added | Journal § S24 (persistence) |
| 20 | main chat | Hand-off prompt for FRED EVZCLS IV agent | 2026-12-04 | `docs/agent_prompt_fred_evz_iv.md` | Brief written; EVZCLS verified 4,529 rows 2007-11-01..2025-03-11 (corrected prior doc errors: id is EVZCLS not EVZ; not "discontinued 2008–2018") | Journal § S20 (hand-off) |
| 25 | main chat | Bloomberg route for real FX IV, written up | 2026-12-04 | `docs/bloomberg_iv_export.md` (9 sections) | Route documented; 10:00 NY cut convention; tenor interpolation in total variance | Journal § S25 |
| 26 | main chat | Choosing the SELF-BUILT IV route; agent brief + CME 6E exports | 2026-12-04 | `docs/agent_prompt_black76_iv.md` (NEW, ~13.8 KB); `docs/bloomberg_iv_export.md` PART B (B.0–B.8) | Primary = `cme_black76` (in-house Black-76 inversion); OVDV cross-check; EVZ dropped for the locked window; gates G1–G7 defined | Journal § S26 |
| 27 | IV agent (brief A) | Black-76 IV source started; BLOCKED on the exports | 2026-12-04 | `scripts/black76.py`; `scripts/iv_chain_io.py`; `scripts/_test_iv.py` | G1/G2/G2b/G6 PASS (max abs IV error 3.366e-11; SOFR 3.620% r-vs-0 diff EXPLAINED); G3/G4/G5/G7 BLOCKED (no export data) — reported BLOCKED, never PASS | Journal § S27 (1st) |
| 27 | main chat | Excel export broken at the terminal; alternatives mapped | 2026-12-04 | — (answer, no repo change) | Alternative routes mapped: local Python API (xbbg/blpapi), terminal-native text exports | Journal § S27 (2nd) |
| 28 | main chat | Route 1 setup steps + fetch script | 2026-12-04 | `scripts/fetch_bbg_data.py` (NEW) | Step-by-step terminal setup written (go to %USERPROFILE%, copy script, run; venv optional, `pip install xbbg`); t+0/t+1 basis clarifications | Journal § S28 |
| 29 | main chat | Terminal transcript: Python env fixed, API needs approval | 2026-12-04 | — (diagnosis) | `python fetch_bbg_data.py --test` reached Bloomberg but got BlpLimitError -4002 WORKFLOW_REVIEW_NEEDED (workflow gate, not a Python/network fault); guidance given | Journal § S29 |
| 30 | main chat | No WORKFLOW/API screen; added --bdh-test | 2026-12-04 | `scripts/fetch_bbg_data.py` (updated) | `--test` wrapped in try/except with actionable guidance; new `--bdh-test` mode to test whether historical requests are also gated | Journal § S30 |
| 31 | main chat | User ran a STALE copy; --bdh-test never executed | 2026-12-04 | `scripts/fetch_bbg_data.py` (v3 banner) | Traceback line numbers proved stale copy; added "[fetch_bbg_data v3 …]" banner so user can verify; bdp gated on every attempt confirmed | Journal § S31 |
| 32 | main chat | --bdh-test: NOT the gate; request-build error | 2026-12-04 | `scripts/fetch_bbg_data.py` (do_bdh_test rewrite) | xbbg raised BlpInternalError rc=393229 — a CLIENT-SIDE request-construction error, NOT the -4002 workflow gate; rewrote as staged 5-case isolation test (A–E) | Journal § S32 |
| 33 | main chat | ROOT CAUSE found: Per='cd' invalid + kwarg dates | 2026-12-04 | `scripts/fetch_bbg_data.py`; `docs/bloomberg_iv_export.md` (Per=cd → Per=D) | Installed xbbg==1.8.1, read source: Per→periodicitySelection, 'cd' NOT a valid enum; dates must be positional; original rc=393229 was never the workflow gate | Journal § S33 |
| 34 | main chat | Everything staged for a one-shot terminal run | 2026-12-04 | `scripts/fetch_bbg_data.py` (FULLY bdp-free); `scripts/fetch_bbg_blpapi_test.py` (new); `docs/bloomberg_pull_one_shot.md` (new) | do_full now bdh-only with per-tenor row-count gate; statics parsed from OMON ticker strings; bdh_wide_batched chunk=50; single-security KeyError fixed | Journal § S34 |
| 35 | main chat | Bloomberg route abandoned; re-evaluating IV options | 2026-12-04 | — (decision) | User decision: stop the Bloomberg terminal; route parked NOT deleted (scripts + docs remain as fallback); EVZCLS re-verified frozen at 2025-03-11; updated candidate ladder | Journal § S35 |
| 36 | IV agent (brief A: databento) | Databento IV route: fetch, convert, self-built source | 2026-12-13/14 | `data/raw/databento_6e/` (4 DBN files, ~USD 7.70); `data/EVZCLS.csv` + `data/vault/EVZCLS_20261214.csv` (sha 63989d41…); `scripts/fetch_databento_6e.py`, `scripts/iv_termstructure.py`, `scripts/iv_sources.py`, `scripts/iv_compare.py`; `docs/iv_selfbuilt.md` | Full-window CME 6E option/futures settlement data; `Config.iv_source` seam added ("none" default, G6 byte-identical); _test_iv.py G5/G7/G8 PASS; G3/G4 BLOCKED; daily vs as-of check (01-14 → 09-30): no_hedge 0.3 bps, optimiser 0.3 bps, rel. 2.1e-06 | Journal § S36 |
| 37 | optimizer agent (brief C) | Optimizer-fixes round (time-boxed, one working day) | 2026-12-14 | `output/fixes_2026-12-14/diagnosis.md` (+ .csv); `scripts/optimizer.py` fixes; `docs/optimizer_fixes_martin_0.20.md`; `scripts/montecarlo.py` (bootstrap_ci) | Gain-threshold bug fixed (trade days 139.6→26.5, cost 80,165→58,558); `rule_50` redefined as hedge 50% of open exposure; 8 fix test groups pass; T1–T12 still green; verdict: optimiser still does NOT beat forward_expected at n_fx=50 on this company/seed | Journal § S37 |
| 38 | final-eval protocol + Agent F (thirds deploy) + Agent E | Consolidated status; thirds deployment test; final-eval protocol changes 1–3 | 2026-12-14 | `docs/STATUS_2026-12-14_consolidated.md`; `output/thirds/` (README.md, scores.csv, winprob_model.json, reliability.png); `output/thirds/deploy/results.md`, `output/thirds/deploy/deploy_protocol.md` | Brief F T3 real-outcome hedge test (300 FX paths, seed 20261214): MARTIN MARIETTA mean diff -7k [-10k,-4k]; thirds calibration Brier 0.127 vs 0.150/0.154; final-eval protocol changes 1–3 documented | Journal § S38 |
| — | main chat | Status check (disk state verified) | 2026-12-15 | `output/final_eval/` (final_eval_cvar.png, results.md, results_summary.csv); `report/` scaffold | final-eval plan COMPLETED (backtest + main 300 paths n_fx 200 proxy vol + realiv 100 paths cme_black76); report scaffold COMPLETED (outline.md, numbers.md, math_appendix.md, parameters.md, limitations_and_decisions.md, audit_findings.md, numbers_check.md + figures/ 6 PNGs) | Journal § status 2026-12-15 |

---

## 2. Parallel-agent round (final stretch, 2026-12-13/14) — agents A–F + reviewer

WorkSwarm parallel round: hand-off briefs under `docs/agent_prompt_*.md`; each
agent worked in its own files and reported back; entries per brief C ("you are
the only agent that appends to PROJECT_JOURNAL.md this round … only if the user
pastes you their final messages").

| Agent | Domain (from brief file) | Files owned / produced | Concrete output (as recorded) | Source |
|---|---|---|---|---|
| A | IV data (real CME 6E implied vol) | `scripts/fetch_databento_6e.py`, `black76.py`, `iv_*.py`, `_test_iv.py`, `data/raw/*`, `docs/iv_selfbuilt.md` | Databento CME 6E settlement data fetched (window 2024-09-06..2026-09-30); self-built Black-76 IV source completed; gates G5/G7/G8 PASS, G3/G4 BLOCKED; `Config.iv_source` seam added | `docs/agent_prompt_databento_iv.md`; `docs/agent_prompt_black76_iv.md`; Journal § S36 |
| B | docs | `docs/agent_guidelines.md`, `docs/verified_facts.md`, §5c fix in `docs/option_price_research.md` | Agent-role guidelines and verified-facts doc produced; §5c correction applied (per brief C ownership note) | Brief C (agent_prompt_optimizer_fixes.md) lines "Agent B (docs): docs/ files except decisions.md"; `docs/STATUS_2026-12-14_consolidated.md` §1 |
| C | optimizer fixes (time-boxed) | `scripts/optimizer.py`, `scripts/montecarlo.py`, `docs/optimizer_fixes_martin_0.20.md`, `output/fixes_2026-12-14/` | Gain-threshold bug fixed; rule_50 redefined; bootstrap_ci added; 8 fix test groups pass; diagnosis table in output/fixes_2026-12-14/diagnosis.md | `docs/agent_prompt_optimizer_fixes.md`; Journal § S37 |
| D | report material | `report/` only (scaffold: outline.md, numbers.md, math_appendix.md, parameters.md, limitations_and_decisions.md, audit_findings.md, numbers_check.md, figures/) | Report scaffold + 6 figures produced; argument/prose left to the user | `docs/agent_prompt_report_material.md`; Journal § status 2026-12-15 |
| E | final evaluation | `output/final_eval/` (results.md, results_summary.csv, final_eval_cvar.png) | Final-eval plan COMPLETED: backtest + main run (300 paths, n_fx 200, proxy vol) + real-IV run (100 paths, cme_black76) | `docs/agent_prompt_final_evaluation.md`; Journal § status 2026-12-15 |
| F | thirds deployment test | `output/thirds/deploy/` (results.md, deploy_protocol.md, deploy_cvar.png); `output/thirds/` (scores.csv, winprob_model.json, reliability.png) | T3 real-outcome hedge test executed (300 FX paths, seed 20261214); MARTIN MARIETTA mean diff -7k [-10k,-4k]; deployment protocol written | `docs/agent_prompt_thirds_deploy_test.md`; Journal § S38 |
| reviewer | IV retrospective review (separate agent) | `docs/review_iv_retrospective.md` (2026-12-13); `docs/verified_facts_draft.md` | Retrospective review of the IV workstream written, including self-identified mistakes; guidelines remain a DRAFT for user decision | `docs/agent_prompt_iv_retrospective.md`; Journal § S36/STATUS §1 |

> Traceability note: no `agent_prompt` file for Agent B exists in `docs/` (its
> ownership is only stated inside brief C and STATUS §1) — gap flagged for the
> final report.

---

## 3. Screenshot candidates (4; all verified on disk 2026-12-15)

1. **`output/final_eval/final_eval_cvar.png`** (copy: `report/figures/final_eval_cvar.png`) —
   final-evaluation CVaR chart. Proves Agent E's final-eval plan completed: main run
   (300 paths, n_fx 200, proxy vol) + real-IV run (100 paths, cme_black76), with
   results.md / results_summary.csv alongside (Journal § status 2026-12-15).
2. **`output/thirds/reliability.png`** (copy: `report/figures/reliability.png`) —
   thirds-calibration reliability plot. Proves Agent F's T3 calibration of the
   logistic win-probability model: Brier 0.127 vs the 0.150/0.154 alternatives
   (STATUS_2026-12-14_consolidated.md §4; output/thirds/scores.csv).
3. **`output/thirds/deploy/deploy_cvar.png`** (copy: `report/figures/deploy_cvar.png`) —
   deployment-test CVaR paired-diff chart. Proves the brief-F T3 real-outcome hedge
   test ran (300 FX paths, seed 20261214); MARTIN MARIETTA mean diff -7k [-10k,-4k]
   (Journal § S38; output/thirds/deploy/results.md).
4. **`output/iv_compare/iv_vs_realised_evz.png`** (copy: `report/figures/iv_vs_realised_evz.png`) —
   implied-vol vs realised-vol vs EVZ comparison chart. Proves the self-built
   `cme_black76` source produced a usable term structure for the locked window
   (Journal § S36; `data/iv_termstructure_20261214.csv`, `output/iv_termstructure_20261214.csv`).

---

## 4. AI-assistance list (factual statements of record, for the attribution paragraph)

- WorkSwarm = separate AI-agent chats per workstream, one shared `PROJECT_JOURNAL.md`
  as source of truth; each agent wrote its own files and reported back (Journal § S3,
  S11, S38; brief C).
- AI agents wrote and tested the analysis scripts: `volatility.py`, `market_calendar.py`,
  `company_bid_extractor.py`, `optimizer.py`, `backtest.py`, `montecarlo.py`,
  `optimizer_app.py`, `iv_*.py`, `fetch_databento_6e.py` (Journal § S6b/S10/S12b/S15/S23/S16/S36).
- AI agents sourced and verified data: ECB FX/ESTR, SOFR, TxDOT bid tabulations and
  award status, Tableau award export, Databento CME 6E settlements (Journal § S4/S4b/S11/S11b/S36).
- AI agents executed simulations and tests and reported results per the project's
  hard rules and user-approved protocols (Journal § S37/S38; briefs C/E/F).
- AI agents produced documentation under `docs/` (decisions.md, data_dictionary.md,
  optimizer_plan.md, CHANGES_*, option_price_research.md, iv_selfbuilt.md,
  agent_guidelines.md, verified_facts.md, STATUS_2026-12-14_consolidated.md) and
  research summaries (Journal § S11/S14/S23/S24/S26/S36/S38).
- AI agents built the report scaffold under `report/` (outline.md, numbers.md,
  math_appendix.md, parameters.md, limitations_and_decisions.md, audit_findings.md,
  numbers_check.md, figures/) — the argument and prose remain the user's
  (brief D; Journal § status 2026-12-15).
- An AI retrospective review of the IV workstream was produced
  (`docs/review_iv_retrospective.md`, 2026-12-13), and agent guidelines derived from
  it remain a draft awaiting the user's decision (Journal § S36; STATUS §1).
- AI assistance was used for brainstorming and route evaluation (IV source
  comparison, Bloomberg vs Databento data routes, option-price calibration research)
  (Journal § S7, S24–S35; docs/option_price_research.md).
- Every figure above is traceable to the cited files; per project hard rules no
  fabricated or untraceable numbers were introduced.
