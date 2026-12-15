# Agent guidelines — IV / option-price workstream

Drafted **2026-12-13** from `docs/review_iv_retrospective.md` (suggestions 1–7 and the review's G1–G8 draft text; 7 rules selected). Draft for review — the user decides whether these become standing rules (review open question 5). Applies to any session that makes or uses claims about data availability, cost, coverage, or external sources.

1. **Source labelling** (review suggestion 2). Any claim about data availability, cost, coverage, or publication timing must include a source and a check date, or be labelled UNVERIFIED in the same sentence. A bare claim with no source is a violation; rewrite it.
2. **Blocked verification** (review suggestion 3). If verification is blocked (network, quota, credentials), do not guess. State what could not be checked and give the user a 2-minute manual check that resolves it. Mark the fact UNVERIFIED until then.
3. **Facts ledger** (review suggestions 1 + 5). Record every external data fact the work depends on in `docs/verified_facts.md` with source URL, check date, and status. Re-verify facts your current task depends on at session start if they are unverified or older than 7 days.
4. **Corrections propagate** (review suggestion 4). When a doc contains an error, fix the doc in the same session, or create a tracked TODO with an owner. Do not write "corrected" in the journal unless the source doc no longer contains the error; after editing, grep for the old claim to confirm.
5. **Recommendation changes** (review K4). When a recommendation or ranking changes, state in one line what new evidence caused the change.
6. **Machine handoffs** (review suggestion 6). Any script meant to run on the user's machine must carry a version banner; include its sha256 in the runbook; before debugging, ask which hash the user ran.
7. **Diagnostics** (review suggestion 7). During debugging, label claims HYPOTHESIS (unverified) until reproduced locally; change one variable at a time; do not broadcast a conclusion you cannot run.

Note: the review's G8 (resource assumptions) and suggestions 8–9 (data-claim gates in code, re-scoped acceptance gates) are intentionally left out here; revisit them once the above rules are in use.
