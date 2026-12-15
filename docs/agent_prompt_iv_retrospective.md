# Hand-off brief: retrospective review of the implied-vol workstream

You are a **reviewer**, not a builder. Your job is to find out what went wrong
in the implied-vol (IV) work, why it went wrong, and what would stop it from
happening again. Then report to the user (Philipp). **This is read-only work.**
Do not edit code, data, existing docs or the journal. The only exceptions are
the two new files listed in section 5.

---

## 1. Scope

Everything related to implied vol / option-price vol sources, across all sessions:
- `PROJECT_JOURNAL.md` (every session that touches IV, EVZ, Bloomberg, CME, CVOL,
  Black-76, Datastream, vol premium; grep for these, don't skim the whole file)
- `docs/option_price_research.md`, `docs/agent_prompt_fred_evz_iv.md`,
  `docs/agent_prompt_black76_iv.md`, `docs/bloomberg_iv_export.md`,
  `docs/bloomberg_pull_one_shot.md`, `docs/agent_prompt_databento_iv.md`,
  `docs/decisions.md` sec. 9, `data/manifest.md`, `data/raw/cme_6e/README_export.md`
- `scripts/black76.py`, `scripts/iv_chain_io.py`, `scripts/_test_iv.py`
- Two agent status messages the user pasted (summarised in section 2).

## 2. Mistakes already known (confirm, then look for more)

These are starting points. Verify each one against the files, and assume
there are more that nobody has found yet.

| # | Claim made | Reality |
|---|---|---|
| K1 | FRED EVZ id is `EVZ`, coverage implied to fit the window (`option_price_research.md` 5c) | id is `EVZCLS`; series ends 2025-03-11 |
| K2 | "Self-built Black-76 from CME's free daily settlement downloads, full window, free" | FTP retired 2024; free DataMine settlement file is top-day-only (overwritten daily); history must be bought |
| K3 | "CME CVOL - free-ish, low effort, try first" | EUVL EOD history is licensed via DataMine (fees); single 30d index, no term structure |
| K4 | Two consecutive status messages ranked the routes in contradictory orders (uni LSEG / DataMine first, then CVOL / free files first) with no explanation of what changed | recommendation drift |
| K5 | Agent admitted CME/FRED were blocked and search quota exhausted, yet still gave confident availability and cost claims | unverified claims presented as facts |
| K6 | Design assumed Bloomberg access; whole pipeline blocked on it for several sessions before the availability was questioned | dependency risk not surfaced early |

## 3. What to produce in the analysis

For **every** mistake (known and newly found):
1. **What:** the exact claim, with file/session and a short quote (under 15 words).
2. **Evidence:** how you established the truth. Mark each item as
   VERIFIED (you checked a primary source in this session),
   DOC-ONLY (only stated in a project doc) or UNVERIFIABLE (blocked).
   Apply the same standard to your own claims that you apply to theirs.
3. **Root cause:** pick one or more from the list below, or add a new category:
   - stale or training-memory knowledge presented as current fact
   - verification was blocked (network, quota) but the claim was made anyway
   - no confidence or source labelling on factual claims
   - error copied forward between sessions/docs without re-checking
   - recommendation changed without stating what new evidence caused it
   - optimistic framing of cost / effort / coverage
   - unchecked assumption about user resources (terminal, uni access, accounts)
   - scope or design decision taken implicitly instead of asked
4. **Impact:** what it cost (sessions wasted, wrong design, blocked gates,
   false confidence). Be concrete.
5. **Detection:** when it was caught, by whom, and what would have caught it earlier.

Then step back and describe **patterns**: which root causes recur, and which
project mechanisms (journal, decisions.md, gates, briefs) helped or failed to
catch them.

## 4. Suggestions

Give concrete, cheap mitigations, ranked by (impact / effort). Examples of the
kind of thing wanted (evaluate them; do not just copy them):
- a **facts ledger** (e.g. `docs/verified_facts.md`): every external data claim
  stored with its source URL, check date, and status VERIFIED / UNVERIFIED / FALSE
- a rule that any claim about data availability, cost or coverage must carry a
  source + date, or be labelled UNVERIFIED in the same sentence
- a rule that when a recommendation changes, the agent must state what changed
- a "blocked-verification" protocol: say what couldn't be checked and give the
  user a 2-minute manual check, instead of guessing
- a session-start step: re-verify facts that the current task depends on
- gates that test data claims (coverage, end date) in code, not only in prose
Say which of these should become **standing guidelines** (e.g. in a future
`docs/agent_guidelines.md` or a CLAUDE.md section) and draft the wording.
**Do not create or apply the guidelines yourself.** The user decides.

## 5. Deliverables (the only files you may create)

1. `docs/review_iv_retrospective.md`: the full report, structured as:
   summary (max 10 lines) -> mistake table -> per-mistake detail -> patterns ->
   ranked suggestions -> draft guideline text -> open questions for the user.
2. `docs/verified_facts_draft.md`: every external fact the IV work depends
   on (series ids, coverage dates, data vendors, costs, exercise styles,
   publication times), each with status, source and check date. Facts you could
   not verify stay UNVERIFIED; do not guess.

Do not append to `PROJECT_JOURNAL.md`; the user will decide whether to log
this review.

## 6. Rules for you

- Quote and cite file + line or session number for each finding.
- If web access is blocked, say so and mark the item UNVERIFIABLE. Never fill gaps from memory.
- Do not soften findings, and do not inflate them. If a past call was
  reasonable given what was known then, say so.
- No fixes, no refactors, no doc edits, even when the fix is obvious. List them
  as suggestions.

## 7. Final message to the user

Keep it short: the 3-5 most important root causes, the top 3 mitigations,
the number of mistakes found (known vs new), and the paths of the two files.
