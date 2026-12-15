# Hand-off brief C: optimizer fixes for the final report (time-boxed)

**Context:** your output feeds the final evaluation run (brief E) and the report.
A finished, honest result beats a half-finished improvement. Time-box the work and report.

Read first: `docs/agent_guidelines.md` and `docs/verified_facts.md` if they exist
(agent B may still be writing them), then `docs/CHANGES_2026-11-16_fx-objective_montecarlo.md`
(especially section 5), then the journal tail (grep, don't read the whole file).

## Other agents running in parallel: stay out of their files

- Agent A (IV data): `scripts/fetch_databento_6e.py`, `black76.py`, `iv_*.py`,
  `_test_iv.py`, `data/raw/*`, `decisions.md` section 9. A will **not** touch
  `optimizer.Config`. Do not add the `iv_source` seam yourself either.
- Agent B (docs): `docs/` files except `decisions.md`.
- Agent D (report material): `report/` only.
- **You own `PROJECT_JOURNAL.md`** this round: you are the only agent that appends
  to it. When you finish, add one entry for your work and one short entry each
  for A, B and D, but only if the user pastes you their final messages.

## Tasks, in priority order

1. **Bug: the gain threshold is skipped on event days** (`optimizer.py` ~l.1065,
   `if event_day or gain >= ...`). On event days the optimizer should still
   re-solve, but it should trade only if the gain beats the threshold. Fix this,
   add a test, and report the trade-day count before and after on MARTIN MARIETTA.
2. **Bug: `rule_50` never trades** (`backtest.py` ~l.57: `p_base <= 0.5` while
   calibrated p is about 0.15-0.3). The baseline must mean something. The
   preferred fix is to redefine it as "hedge 50% of each open bid's exposure",
   which is what a "50% rule" means in practice. Record the definition in
   `decisions.md` as a new entry (do not edit section 9).
3. **Why does the optimizer lose to `forward_expected`?** Test the suspects from
   CHANGES section 5 issue 1 **one at a time**, each with a small controlled run
   (same seed, same company, same paths):
   (b) n_fx 50 -> 200 scenarios; (c) vol premium on vs off; (d) look at
   per-bucket CVaR vs whole-window CVaR. (a) is task 1.
   Report a table: variant | CVaR95 | std | cost | trade days. **This is a
   diagnosis, not tuning.** Do not search parameter grids on the backtest
   window: that would be overfitting the locked window, and the report has to
   be able to say that parameters were not fitted to the test data.
4. **Tests** (CHANGES issue 7): minimal unit tests for `montecarlo.py`
   (seeded reproducibility, path shape), the FX objective sign, and the rolling
   premium budget (never exceeded). Keep T1-T12 green.
5. If there is time left: issue 5 (bootstrap CI helper for CVaR and std
   reduction in `montecarlo.py`; brief E will use it). Write it as a function
   with a test; do not run the big evaluation yourself.

## Rules

- Parameter defaults stay as they are unless a bug fix requires a change. If one
  changes, log it in `decisions.md` with the reason. Never change one because
  "it scores better".
- If the optimizer still loses to `forward_expected` after the fixes, that is a
  valid result. Report it plainly, with the diagnosis table. Do not hide it.
- Every number you report must come from a run in this session, with the
  command, seed, company and paths recorded in `output/fixes_2026-12-14/`.

## Deliverables

- Code fixes + tests, all tests green (paste the test output summary).
- `output/fixes_2026-12-14/diagnosis.md`: before/after table and suspect table,
  with commands.
- New `decisions.md` entries, and the journal entry.
- Final message (short): what changed, the before/after numbers, whether the
  optimizer now beats `forward_expected`, and what brief E should run.
