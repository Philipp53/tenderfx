# Retrospective review of the implied-vol workstream

Review date: **2026-12-13**. Scope: IV / option-price vol sources across `PROJECT_JOURNAL.md`, the IV docs, and `scripts/black76.py`, `scripts/iv_chain_io.py`, `scripts/_test_iv.py`. Read-only review; the only files created are this report and `docs/verified_facts_draft.md`.

Evidence standard used for every finding: **VERIFIED** (primary source checked this session), **DOC-ONLY** (stated only in a project doc), **UNVERIFIABLE** (blocked this session). Live checks this session: FRED was reachable (`fredgraph.csv?id=EVZCLS` downloaded; `id=EVZ` returns an HTML error page). `cmegroup.com` was unreachable (HTTP 000), `cboe.com` reachable but the EVZ index page 404s, `databento.com` reachable but pricing/docs pages are JS-rendered or 404 — so CME/CVOL/Databento facts could not be confirmed and stay UNVERIFIED.

---

## Summary

- All six known mistakes (K1–K6) are confirmed with file/session evidence; six additional mistakes (N1–N6) were found.
- Recurring root cause #1: **unverified external facts presented as truth** — series ids, coverage dates, cost, "free" availability, instrument style (K1, K2, K3, K5, N4, N5, N6).
- Recurring root cause #2: **corrections logged but never applied to the source docs** (N1 with K1): the journal claims `option_price_research.md` §5c was "corrected", but the doc still contains the wrong id and dates as of this review.
- Recurring root cause #3: **remote-machine debugging without local reproduction** — stale script copies and a wrong diagnostic were asserted as conclusions, costing machine round trips (N2, N3, N4) and ultimately the Bloomberg route (K6).
- VERIFIED this session: FRED id is `EVZCLS`, coverage **2007-11-01 .. 2025-03-11**, 4,529 obs, last value 10.68; id `EVZ` returns an error page.
- CME FTP retirement, DataMine "top-day-only", CVOL/EUVL licensing and Databento credit/cost could **not** be re-checked (network blocked / JS-only pages): they remain DOC-ONLY, consistent with the 2026-12-12 Databento brief.
- Top mitigations: a facts ledger with check dates; a confidence-label rule on every availability/cost claim; a blocked-verification protocol; a correction-propagation rule.

---

## Mistake table

| ID | Claim made | Reality (evidence this session) | Evidence status | Root cause(s) |
|---|---|---|---|---|
| K1 | FRED id `EVZ`, "Published 2008-2018 and discontinued" (`option_price_research.md` §5c) | id is `EVZCLS`; series 2007-11-01 .. 2025-03-11, last 10.68; id `EVZ` 404s | VERIFIED | stale/training memory; verification blocked but claim made; copied forward |
| K2 | "self-built Black-76 from CME's free daily settlement downloads, full window, free" (Sessions 7/35) | CME free settlement files are not historical: FTP retired 2024, DataMine "Settlements" is top-day-only, history must be bought | DOC-ONLY (Databento brief §0.1); CME site UNVERIFIABLE | optimistic framing; blocked verification; unchecked assumption |
| K3 | "CME CVOL — free-ish, low effort, try first" (Sessions 7/35) | EUVL EOD history is licensed via DataMine (licence + fees); single 30d ATM-style index, no term structure | DOC-ONLY (Databento brief §0.2) | optimistic framing; blocked verification |
| K4 | Two consecutive status messages ranked routes in contradictory order with no explanation | Session 7 / Session 26 / Session 35 rankings differ; the 2026-12-12 brief explicitly retracts the last two | DOC-ONLY | recommendation changed without stating new evidence |
| K5 | Confident availability/cost claims while CME/FRED blocked and search quota exhausted (Session 24 -> doc §5b/5c) | Journal records the block (quota exhausted, FRED HTTP 000, CME 403); the doc still made the claims | VERIFIED (block condition) + DOC-ONLY (claims) | verification blocked but claim made anyway; no confidence labelling |
| K6 | Design assumed Bloomberg access; pipeline blocked on it for ~8 sessions | Session 35: "repeated API entitlement / workflow-gate blockers cost too many machine round trips" | DOC-ONLY | unchecked assumption about user resources |
| N1 | Journal says prior doc errors were "corrected" (Session 20) | `option_price_research.md` §5c still says id `EVZ` / 2008-2018; the black76 brief tells agents to "ignore that part" | VERIFIED (doc unchanged) | error copied forward; fix delegated, never verified |
| N2 | Lab machine ran "the PREVIOUS version" of `fetch_bbg_data.py` (Session 31) | Traceback proved the stale copy; updated copy never transferred | DOC-ONLY | no version/checksum handshake for files run on another machine |
| N3 | "historical requests are ALSO gated" catch-all (Session 32 v3) | WRONG; real cause was client-side `rc=393229` from invalid `Per='cd'`, "never the workflow gate" (Session 33) | DOC-ONLY | diagnostic stated as fact; no hypothesis labelling |
| N4 | `Per='cd'` documented as a valid Bloomberg periodicity (Excel formula + xbbg override) | `periodicitySelection` accepts only D/W/M/Q/S/Y; `'cd'` invalid in xbbg 1.8.1; fixed Session 33 | VERIFIED for xbbg (source read 2026-12-04); Excel side UNVERIFIABLE | stale/training memory presented as current fact |
| N5 | "EVZ/FRED from 2008-08" (journal Session 4) | FRED `EVZCLS` starts 2007-11-01; critique (line 116) had already flagged it PLAUSIBLE/UNVERIFIED | VERIFIED (primary data) | stale/training memory; no source label at write time |
| N6 | "6E options are European" stated as blanket fact (Session 26 notes) | CME lists both American- and European-style EUR/USD options; style must be read from the CFI code (Databento brief §4.1) | DOC-ONLY | unchecked assumption about instrument characteristics |

---

## Per-mistake detail

### K1 — Wrong FRED series id and coverage
1. **What** — `docs/option_price_research.md` §5c (lines 130–138): "FRED hosts the series (id `EVZ`, free CSV via fredgraph)" and "Published **2008-2018 and discontinued**".
2. **Evidence** — VERIFIED. This session I downloaded `https://fred.stlouisfed.org/graph/fredgraph.csv?id=EVZCLS` (4,530 lines incl. header -> 4,529 obs; first 2007-11-01 = 8.09; last 2025-03-11 = 10.68; blanks present) and `?id=EVZ` returns an HTML error page. The journal had already verified this on 2026-12-04 (Session 20, line 682: "correct FRED id is **EVZCLS** ... coverage 2007-11-01 .. **2025-03-11** (4,529 rows, blanks present)") and again Session 35 (lines 1062–1063).
3. **Root cause** — stale/training-memory knowledge presented as current fact (a category in the brief); verification was blocked when the claim was written (Session 24: paid-search quota exhausted, FRED HTTP 000) but the claim was made anyway; the error was then copied forward into the doc.
4. **Impact** — anyone following the doc fetches nothing (`EVZ` 404s) or builds the wrong window. EVZ was initially ranked as the primary source; its true end (2025-03-11) covers only ~6.3 months of the locked backtest window (2024-09-06..2026-09-30), so the primary-source choice had to be reversed at Session 26.
5. **Detection** — caught 2026-12-04 (Session 20) by a live curl; re-confirmed Session 35 and this review. Earlier detection: a facts ledger with check dates, or a code gate that downloads the CSV and asserts the end date >= window end.

### K2 — "Free, full-window" CME settlement history
1. **What** — `PROJECT_JOURNAL.md` Session 7 (line 110): "self-built Black-76 IV from free CME 6E EOD settlements"; Session 35 (line 1072): "CME public daily settlement files (free downloads, no API entitlement)".
2. **Evidence** — DOC-ONLY: `docs/agent_prompt_databento_iv.md` §0.1 (lines 14–17): "CME's free settlement files are NOT a historical source. The FTP was retired in 2024; the free DataMine 'Settlements' dataset is *top day only* (each day's file overwrites the previous). Historical EOD must be bought." Direct CME verification was blocked this session (HTTP 000), so the underlying fact is UNVERIFIABLE here. The project's own doc contradicts the claim: `option_price_research.md` §5b (lines 123–124) says "~60 trading days visible on the site; longer histories via CME DataMine (paid)".
3. **Root cause** — optimistic framing of cost/effort; verification blocked (CME 403) but claim made anyway; unchecked assumption about data availability.
4. **Impact** — the self-built route was chosen at Session 26 partly on a free-data premise; the acquisition step later had to be re-planned (Databento brief, 2026-12-12) and the "free full window" option formally dropped.
5. **Detection** — corrected in the 2026-12-12 Databento brief. Earlier: a source check of the CME site, or simply reading the project's own §5b note that history is paid.

### K3 — CVOL "free-ish, low effort, try first"
1. **What** — Session 35 (line 1069): "CME CVOL (6E implied-vol indices) via CME DataMine API / website — official, whole-window if history OK; access & cost need quick verification before committing" — ranked **#1**; Session 7 (line 110) ranked it #2 as the target.
2. **Evidence** — DOC-ONLY: Databento brief §0.2 (lines 18–20): "CVOL history is licensed, not free. EUVL end-of-day history is sold via DataMine (licence + fees). It is also a single 30-day ATM-style index, so it cannot give a term structure."
3. **Root cause** — optimistic framing of cost/effort; the ranking itself admitted "access & cost need quick verification" yet still placed CVOL first.
4. **Impact** — a route ranked first carried hidden licence+fees and structurally cannot deliver a term structure (the project's goal), so following it would have failed the design goal or produced a surprise bill.
5. **Detection** — the 2026-12-12 correction brief. Earlier: a source label on the ranking ("UNVERIFIED cost") would have prevented #1 placement.

### K4 — Recommendation drift without stated evidence
1. **What** — Two consecutive status messages ranked routes in contradictory order; `docs/agent_prompt_databento_iv.md` §0 title (line 12): "Corrections to your last two status messages (do not repeat these claims)".
2. **Evidence** — DOC-ONLY. Session 7 (line 110) ranked: 1) FRED EVZCLS, 2) CVOL, 3) self-built free settlements; Session 26 (lines 728–732) changed primary to `cme_black76` **with a stated rationale** (EVZ ends 2025-03-11 — good practice); Session 35 (lines 1068–1076) ranked: 1) CVOL, 2) free files, 3) Databento, 4) retail, 5) EVZCLS cross-check, 6) realised. The last two status messages (summarised in the brief §0) ranked CVOL/free-files first with no explanation of what changed relative to each other.
3. **Root cause** — recommendation changed without stating what new evidence caused it (brief's category); aggravated by optimistic framing.
4. **Impact** — user confusion about the plan; wasted re-evaluation; the drift is exactly what the 2026-12-12 brief had to retract explicitly.
5. **Detection** — by the user's correction brief. Earlier: a standing rule that every re-ranking states "what changed since last time".

### K5 — Confident availability/cost claims while verification was blocked
1. **What** — `PROJECT_JOURNAL.md` Session 24 (line ~617): "paid_search quota exhausted; FRED unreachable (HTTP 000); CME anti-scraping block" — yet `docs/option_price_research.md` §5b/§5c written around that time asserts "~60 trading days visible on the site" and "Published 2008-2018" as facts without a label.
2. **Evidence** — VERIFIED that the block existed (journal line 109: "Paid search out of quota; FRED page + CME pages blocked from this network (settlements 403, CVOL 403)") and that CME is still unreachable this session; DOC-ONLY for the availability claims themselves.
3. **Root cause** — verification was blocked but the claim was made anyway; no confidence or source labelling on factual claims.
4. **Impact** — the research doc became a source of wrong facts for later sessions (feeds K1, K2); false confidence about what was freely available.
5. **Detection** — this review + the 2026-12-12 corrections. Earlier: the doc should have said "CME availability UNVERIFIED (blocked); check by hand" on every such line.

### K6 — Design assumed Bloomberg access; pipeline blocked ~8 sessions
1. **What** — Sessions 26–34 designed `docs/bloomberg_iv_export.md` PART B and `scripts/fetch_bbg_data.py` around a Bloomberg terminal; Session 35 (line 1056): "repeated API entitlement / workflow-gate blockers cost too many machine round trips".
2. **Evidence** — DOC-ONLY (journal Sessions 27–35). Session 27 kept telling the user they "still need OVDV + CME 6E chains" (line ~845) while the user was already struggling with terminal entitlements and Python setup on the lab machine.
3. **Root cause** — unchecked assumption about user resources (terminal access, API entitlement, machine environment).
4. **Impact** — ~8 sessions / most of one day blocked; numerous machine round trips; the acquisition plan had to be abandoned and re-planned (Databento, 2026-12-12). This is the single largest time cost in the workstream.
5. **Detection** — user decision 2026-12-12 to abandon Bloomberg. Earlier: explicitly list resource assumptions (terminal, entitlement, API) as a pre-condition and gate the design on them before writing fetch scripts; ask the user for a 2-minute entitlement check first.

### N1 — Correction logged in the journal but never applied to the doc
1. **What** — `PROJECT_JOURNAL.md` Session 20 (line 683): "**Corrected prior doc errors**: docs/option_price_research.md §5c says id `EVZ` and 'discontinued 2008-2018' - both wrong; the new agent is instructed to fix them". The doc was never fixed.
2. **Evidence** — VERIFIED this session: `option_price_research.md` lines 133–134 still read "Published **2008-2018 and discontinued**" / "FRED hosts the series (id `EVZ`, free CSV via fredgraph)". The workaround instead became a brief instruction: `docs/agent_prompt_black76_iv.md` lines 16–18: "Ignore that part; it is not your task, and do not edit that doc unless you are fixing that factual error."
3. **Root cause** — error copied forward between sessions/docs without re-checking; the fix was delegated to a future agent with no owner, TODO, or verification, and the journal entry ("corrected") falsely implies the doc was fixed.
4. **Impact** — the wrong fact remains the documented fact; every later reader (including the Databento agent) must carry the "ignore §5c" workaround; the correction effort did not propagate.
5. **Detection** — this review (2026-12-13). Earlier: a correction-application check (grep the doc for the old claim after logging "corrected"), or a facts ledger marking the doc entry stale.

### N2 — Stale script distributed to the lab machine
1. **What** — `PROJECT_JOURNAL.md` Session 31 (lines ~950–955): "they are running the PREVIOUS version of scripts/fetch_bbg_data.py - the updated copy ... was never copied to the lab machine".
2. **Evidence** — DOC-ONLY (journal; we cannot inspect the lab machine). The journal's evidence: the user's `--bdh-test` run fell through to `do_full()` and the traceback lacked the newly added guard, proving the stale copy.
3. **Root cause** — no version/checksum handshake for files run on another machine; unchecked assumption about the execution environment (brief's "unchecked assumption about user resources" category).
4. **Impact** — at least one machine round trip lost (the `--bdh-test` result was still unknown); contributed to the "too many machine round trips" (Session 35) that killed the Bloomberg route.
5. **Detection** — Session 31, by the user's traceback. Earlier: a version banner + sha256 in the runbook and a "report the hash you ran" line (the banner was added only after this).

### N3 — Debugging misdiagnosis asserted as fact
1. **What** — `PROJECT_JOURNAL.md` Session 32 (lines ~972–974): "My v3 catch-all message ('historical requests are ALSO gated') was WRONG and has been corrected."
2. **Evidence** — DOC-ONLY (journal). Session 33 (lines ~1002–1004) establishes the true cause: original `rc=393229` came from client-side request construction (`Per='cd'` invalid enum) and "It was NEVER the workflow gate."
3. **Root cause** — verification was blocked (terminal unavailable) but a conclusion was broadcast anyway; no hypothesis labelling during diagnosis (a variant of "verification blocked but claim made anyway").
4. **Impact** — at least one machine round trip; a wrong conclusion about the account's entitlement could have derailed the entire Bloomberg route (it had already been blamed twice for the gate).
5. **Detection** — Session 33 by local reproduction (installing xbbg 1.8.1 and reading its source). Earlier: treat diagnostics as hypotheses ("HYPOTHESIS, unverified") and isolate variables before messaging the user; the staged 5-case `--bdh-test` plan was the right idea but came one session late.

### N4 — Invalid Bloomberg periodicity `Per='cd'` documented as correct
1. **What** — `PROJECT_JOURNAL.md` Session 28 (line 699): Excel formula "=BDH($B2,"PX_LAST",$F$1,$G$1,"Per=cd","Days=A","Fill=P")"; Session 32 (line 978) test case C used `Per='cd'`; Session 33 (line ~1011) fixed "Excel formula Per=cd -> Per=D".
2. **Evidence** — VERIFIED for xbbg 1.8.1 (Session 33 read its source: `periodicitySelection` accepts only D/W/M/Q/S/Y or full names; alias `Per` maps to it, so `'cd'` is invalid); the Excel-formula side is UNVERIFIABLE this session (no terminal). DOC-ONLY for the journal's statement that the Excel `Per=cd` was the doc's original bug.
3. **Root cause** — stale/training-memory vendor knowledge presented as current fact; no source check before documenting the parameter.
4. **Impact** — the entire Sessions 28–33 debugging arc (BDH failures, two wrong gate hypotheses, several machine round trips) was chasing a documentation error; the pipeline stalled ~5 sessions.
5. **Detection** — Session 33 by reading xbbg source. Earlier: verify the parameter against vendor documentation before writing the brief, or a 2-minute manual Excel test, or a unit test on the request-builder with a known-good ticker.

### N5 — Journal Session 4 "EVZ/FRED from 2008-08"
1. **What** — `PROJECT_JOURNAL.md` line 48 (Session 4): "free implied-vol proxies exist (EVZ/FRED from 2008-08, CME settlements)".
2. **Evidence** — VERIFIED wrong for FRED `EVZCLS` (this session: starts 2007-11-01). The critique (line 116) had already flagged it "PLAUSIBLE/UNVERIFIED - EVZ/FRED from 2008-08 (vendor series starts 2008-08-04; CBOE inception may be earlier)".
3. **Root cause** — stale/training-memory knowledge presented as current fact; no source label at write time.
4. **Impact** — minor fact pollution; persisted ~a month in the journal and could mislead reasoning about window coverage; belongs to the same family as K1.
5. **Detection** — flagged by the Session 7 critique (line 116); confirmed wrong this session. Earlier: a source label ("unverified, vendor claim") at write time.

### N6 — Blanket "6E options are European" assumption
1. **What** — `PROJECT_JOURNAL.md` Session 26 notes (line ~759): "6E options are European, on 6E futures -> Black-76 with F = futures settle is the correct model".
2. **Evidence** — DOC-ONLY; the 2026-12-12 brief contradicts the blanket form: `docs/agent_prompt_databento_iv.md` §4.1 (lines 69–73): "CME lists both American- and European-style EUR/USD options under different codes. Read exercise style from the CFI code (3rd char A/E) and use **European** series for Black-76."
3. **Root cause** — unchecked assumption about instrument characteristics (from memory; a new category close to "unchecked assumption about user resources").
4. **Impact** — if an export/fetch ever picks an American-style series, Black-76 inversion is wrong (early-exercise premium ignored); also affects which OMON/Databento definitions to pull.
5. **Detection** — not yet caught in data; the Databento brief mandates a CFI-code check, and this review flags it. Earlier: verify style from the definitions feed (CFI code) before writing the model note, or label it "assumption, to verify in data".

---

## Patterns

Which root causes recur:

- **Unverified claims presented as facts** is the dominant pattern (K1, K2, K3, K5, N4, N5, N6). In every case the claim was made when verification was blocked (CME 403 / FRED 000 / quota exhausted / no terminal) and no confidence or source label was attached. The claims then entered docs or rankings and were copied forward.
- **Corrections do not propagate** (K1, N1, N5): the journal recorded the truth (Session 20, Session 35) but the source doc stayed wrong; later briefs worked around the doc ("ignore that part") instead of fixing it. The journal is a timeline, not a source of truth.
- **Remote-machine debugging by round trip** (N2, N3, N4): with no local reproduction, hypotheses were shipped to the user as conclusions; each wrong conclusion cost a machine round trip and eroded trust. The productive move (install xbbg locally, read the source, isolate one variable at a time) arrived late, at Session 33.
- **Optimistic framing of cost/effort** (K2, K3, K5): "free", "low effort", "try first" attached to routes whose cost was unknown.
- **Unchecked assumptions about user resources** (K6, N2): terminal entitlement, machine environment, and script distribution were assumed instead of asked or verified.

Which project mechanisms helped or failed:

- **Helped**: the Session 7 critique labels (VERIFIED/PLAUSIBLE/UNVERIFIED); the 2026-12-12 brief's explicit "do not repeat these claims" retraction; the acceptance gates reporting BLOCKED instead of silently passing; Session 33's read-the-source debugging; `decisions.md` §9 recording conventions with rationale.
- **Failed**: no facts ledger (facts are scattered across journal + docs, no check dates, no single source of truth); journal corrections never verified as applied; no rule forcing a source+date on availability/cost claims; no re-verification step at session start for facts the task depends on; no version/checksum handshake for files handed to the user's machine; the brief-level "ignore that part" pattern institutionalised a wrong doc instead of fixing it.

Fairness note: the Session 26 decision to make `cme_black76` primary (with stated rationale), and Session 7's "verify at source" markers, were reasonable given what was known then; they are not counted as mistakes.

---

## Suggestions (ranked by impact / effort)

1. **Facts ledger** (`docs/verified_facts.md`, seeded from `docs/verified_facts_draft.md`): every external data claim (series ids, coverage, vendors, costs, exercise styles, publication times) with source URL, check date, status VERIFIED / DOC-ONLY / UNVERIFIED. Treat it as the single source of truth; docs may cite it. **Impact: high — would have caught K1/K2/K3/K5/N5 early. Effort: low.**
2. **Confidence-label rule**: any claim about data availability, cost, or coverage must carry a source + check date, or the word UNVERIFIED in the same sentence. No bare availability statements in docs, briefs, or status messages. **Impact: high — kills K2/K3/K5 class. Effort: low.**
3. **Blocked-verification protocol**: when a check is blocked, say exactly what could not be checked and give the user a 2-minute manual check, instead of guessing. (E.g., CME pages blocked -> "please open cmegroup.com/market-data/settlements and confirm the date range", rather than inventing it.) **Impact: high — kills the "claim made anyway" pattern. Effort: low.**
4. **Correction-propagation rule**: when a doc error is found, fix the doc immediately (or file a tracked TODO with an owner); never log "corrected" while the doc still contains the error; grep the old claim after editing. **Impact: medium-high — fixes N1/K1 class. Effort: low.**
5. **Session-start fact re-verification**: before a task that depends on external facts, re-check the ledger entries it uses; if an entry is unverified or older than ~7 days, re-verify or mark UNVERIFIED. **Impact: medium. Effort: low.**
6. **Version/checksum handshake** for scripts run on another machine: version banner + sha256 in the runbook; ask the user to report the hash they ran before debugging. **Impact: medium — prevents N2 round trips. Effort: low.**
7. **Hypothesis labelling in diagnostics**: label debug claims HYPOTHESIS (unverified) vs FACT, and isolate one variable per message to the user. **Impact: medium — prevents N3-style wrong conclusions. Effort: low.**
8. **Gates test data claims in code**: e.g., a coverage gate that downloads `EVZCLS` CSV and asserts end date >= window end; a fetch gate asserting the series id resolves; a definition check reading the CFI code (A/E) before Black-76 inversion. **Impact: medium — makes K1/N6 machine-checkable. Effort: medium.**
9. **Re-scope the acceptance gates**: G3/G4 reference a vendor-IV source (Bloomberg OVDV) that is no longer available; decide whether they are permanently informational/BLOCKED or replaced by an obtainable reference, so "BLOCKED" does not masquerade as progress. **Impact: medium. Effort: medium.**

---

## Draft guideline text (for a future `docs/agent_guidelines.md`; NOT created or applied here — the user decides)

- **G1 (source labelling).** "Any claim about data availability, cost, coverage, or publication timing must include a source and a check date, or be labelled UNVERIFIED in the same sentence. A bare claim with no source is a violation; rewrite it."
- **G2 (blocked verification).** "If verification is blocked (network, quota, credentials), do not guess. State what could not be checked and give the user a 2-minute manual check that resolves it. Mark the fact UNVERIFIED until then."
- **G3 (facts ledger).** "Record every external data fact the work depends on in `docs/verified_facts.md` with source URL, check date, and status. Re-verify facts your current task depends on at session start if they are unverified or older than 7 days."
- **G4 (corrections propagate).** "When a doc contains an error, fix the doc in the same session, or create a tracked TODO with an owner. Do not write 'corrected' in the journal unless the source doc no longer contains the error; after editing, grep for the old claim to confirm."
- **G5 (recommendation changes).** "When a recommendation or ranking changes, state in one line what new evidence caused the change."
- **G6 (machine handoffs).** "Any script meant to run on the user's machine must carry a version banner; include its sha256 in the runbook; before debugging, ask which hash the user ran."
- **G7 (diagnostics).** "During debugging, label claims HYPOTHESIS (unverified) until reproduced locally; change one variable at a time; do not broadcast a conclusion you cannot run."
- **G8 (resource assumptions).** "List the external resources a design depends on (terminal, entitlements, accounts, machine) before building; verify or ask about each; gate the design on that list."

---

## Open questions for the user (Philipp)

1. Should `docs/verified_facts_draft.md` become the standing `docs/verified_facts.md` ledger, and should I (or a later session) backfill the remaining DOC-ONLY entries as they get hand-checked?
2. Who fixes `docs/option_price_research.md` §5c/§5b, and should the "ignore that part" instruction in `docs/agent_prompt_black76_iv.md` be replaced by a fix task with an owner?
3. Is the Bloomberg terminal still available for a one-shot manual verification (Excel `Per=D`/`PX_SETTLE`), or is that route definitively closed?
4. Should the exercise-style (CFI-code A/E) check be a hard requirement in the Databento fetch script, i.e., fail if any American-style series is inverted with Black-76?
5. Do you want a `docs/agent_guidelines.md` with the drafted G1–G8, and which of the 9 suggestions should become standing rules versus one-off fixes?

