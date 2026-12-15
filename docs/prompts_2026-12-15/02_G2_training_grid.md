# G2: run the policy-search training grid on T1+T2 and freeze (a*, b*)

GOAL
Run the training grid fixed in output/policy_search/protocol.md and pick (a*, b*) by the protocol's rule. Freeze it before anyone looks at T3.

INPUTS
- output/policy_search/protocol.md (the single source of truth: companies, window, paths, score, cost cap, selection rule)
- output/policy_search/pilot/ (timing), scripts/policy_search.py, scripts/montecarlo.py

METHOD
1. In Windows cmd from Final_Project: `set TENDERFX_WINPROB=output\thirds\winprob_model.json`.
2. For each training company in the protocol, run montecarlo.py on 2024-09-06 .. 2026-03-03, `--outcomes real`, seed 20261116, the protocol's path count, `--workers 6`, policies = the 30 grid names + no_hedge + forward_expected. Copy each run folder into output/policy_search/train/<company>/.
3. Extend scripts/policy_search.py with an `analyse_train` step: per company and policy, compute fx_mean, std, CVaR95, mean total cost, normalised CVaR95 and cost-cap eligibility, exactly as the protocol defines them. Average across companies and apply the selection rule.
4. Append a dated "Frozen choice" section to protocol.md with (a*, b*), its objective value, the runner-up, and the time of freezing. Do not edit earlier sections; if a change is unavoidable (e.g. fewer paths for runtime), append it as "Change 1" with the reason.

OUTPUT
- output/policy_search/train/ (run folders), train_grid.csv (all companies x policies), train_summary.md
- train_heatmap.png: mean normalised CVaR95 over the (a, b) grid, ineligible cells hatched, forward_expected (a=1, b=0) and the chosen cell marked
- protocol.md with the "Frozen choice" section; one PROJECT_JOURNAL.md entry

BOUNDARIES
- No T3 runs or T3 data. No edits to optimizer.py, company_data.py or winprob_model files.
- Do not change the grid, score or cost cap after seeing results. If the chosen point is on the grid edge (a = 1.25 or b = 1.0), report that as a limitation; do not extend the grid.

CHECKS
- For every company, the forward_expected row must equal the param_a1.0_b0 row (sanity check that G1's regression still holds at scale).
- Report how many paths each company actually used and the runtime.
- Final message: (a*, b*), its training objective vs forward_expected and vs no_hedge, and one sentence on whether options (b > 0) were selected.
