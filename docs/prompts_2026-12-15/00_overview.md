# WorkSwarm prompts for 2026-12-15

All prompts use the course six-part format (GOAL, INPUTS, METHOD, OUTPUT, BOUNDARIES, CHECKS).
Run every agent from `<repo root>`. Keep each session short and phased.

## What can run in parallel right now
| Agent | Prompt | Writes to | Starts |
|---|---|---|---|
| G1 | 01_G1_policy_code_protocol.md | scripts/backtest.py, scripts/policy_search.py, output/policy_search/ , PROJECT_JOURNAL.md | now |
| H  | 04_H_skill_package.md | skill/tenderfx-hedge/, README.md, LICENSE, .gitignore | now |
| J  | 06_J_report_support.md | report/ only | now |

## Sequential follow-ups
| Agent | Prompt | Starts after |
|---|---|---|
| G2 | 02_G2_training_grid.md | G1 done (protocol.md written, pilot timed) |
| G3 | 03_G3_T3_test.md | G2 done (a*, b* frozen in protocol.md) |
| I  | 05_I_fresh_case.md | H done; run it in a NEW, clean WorkSwarm conversation with only the skill loaded |

## Ownership rules (avoid collisions)
- Only G1/G2/G3 edit `scripts/` and write `PROJECT_JOURNAL.md`. H and J never edit `scripts/`.
- H copies scripts into the skill folder at the END of its session, and copies `backtest.py` again after G1 is done.
- CPU: G2 and G3 get priority (use up to 6 workers). Everyone else runs no long jobs.
- Nothing is pushed to GitHub by an agent. Philipp pushes himself (see `tenderfx/repo/PUSH_GUIDE.md`; the repo must be PUBLIC).

## Cutoff
If G3 has no T3 result by 15:00, stop policy search, keep the protocol and training result, and list it as future work.

## Things only Philipp can do
- 2-4 screenshots of WorkSwarm runs (good candidates: G1's regression check passing, G3's results table, I's fresh-case run).
- Push the public repo, copy the exact commit URL, make the source ZIP.
- Write the report text (J only prepares numbers, tables and evidence lists).

## Done outside the agents (2026-12-15, cost-audit thread)
- IV figure fixed: `docs/optimizer_plan.md` §10.3 and `docs/STATUS_2026-12-14_consolidated.md` item 4 now say real 30d ATM IV is **+0.08 vol pt** above 60d realised (median +0.13), not ~0.4 (that was the IV-EVZ overlap gap, -0.39). Backups `.bak-2026-12-15` next to both. `docs/` is not owned by any agent today.
- For J (if still open): in `report/parameters.md` §3, the `vol_premium` bullet can drop "rather than the plan's ~0.4 pt figure", since the plan now matches. `report/numbers.md` and `limitations_and_decisions.md` already use +0.08.
- For G3 / J (no rerun needed, wording only): G1's cost cap (protocol §7) is 1% of **annual** p-weighted volume per year and also counts forward costs. The optimiser's premium budget is 1% of **open** p-weighted volume per rolling year. With bids open ~49 days (8-10x turnover per year), the optimiser's allowance is ~8-10x tighter. So "same rule" in the protocol is not literally true. G3's results and J's tables should say that param(a*, b*) had a larger option allowance than the optimiser. Details: `docs/cost_assumptions_audit.md` §4.2.
- No config changes from the cost audit for today. Margin, lot size, premium budget, gain_min_pct and the exposure definition stay as they are. Report wording for each is in `docs/cost_assumptions_audit.md` §4.
