# I: fresh-case run of the Skill (NEW, clean WorkSwarm conversation)

Use this only after H is done. Import skill/tenderfx-hedge (absolute path to its folder) in WorkSwarm's Skills interface, confirm it is enabled, and start a NEW conversation with no earlier project context. Paste the prompt below. Take a screenshot of the run and of the result (course execution evidence).

GOAL
Use the tenderfx-hedge skill to evaluate FX hedging for a construction company bidding in USD with EUR costs, on a company and window that the project never used, and verify the result.

INPUTS
- The loaded tenderfx-hedge skill only (its SKILL.md, scripts, checks, data).
- Case: a TxDOT bidder that is NOT one of MARTIN MARIETTA, CROSS PLUS, RHINO EQUITY, TEXAS MATERIALS GROUP, GARRET SHIELDS or the 10 policy-search training companies (list in output/policy_search/protocol.md if available). Pick one with at least 40 bids in 2026-03-04 .. 2026-09-30. Window 2026-03-04 .. 2026-09-30, real outcomes, 100 paths, seed 20261215.
- New output folder: fresh_case_2026-12-15/

METHOD
1. Show me the loaded skill files and your plan for this case. Wait for my approval before running.
2. Run the skill's checks, then run_case.py for the chosen company.
3. Open the saved results.md and check it: CVaR95 values have CIs; no_hedge cost is 0; forward_expected hedges p x volume; numbers are labelled real or synthetic.

OUTPUT
- fresh_case_2026-12-15/ with results.md, the run folder and a short verification.md (expected vs actual for each check, pass/fail).

BOUNDARIES
- Use only the skill's files. Do not read or edit anything outside the skill folder and the new output folder. Do not tune parameters.

CHECKS
- run_checks.py passes. results.md exists and is readable. Report the company, bids, runtime, and the optimiser and forward_expected CVaR95 gain vs no hedge with CIs. Say plainly if a CI includes 0.

Label this in the report as "self-reproduction in a fresh session" (the PDF accepts that if labelled honestly).
