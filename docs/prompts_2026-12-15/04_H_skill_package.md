# H: reusable Skill package and public-repo preparation

GOAL
Package the tested TenderFX workflow as a regular Skill (folder with SKILL.md at its root) that another WorkSwarm user can load and run on a new company, as required by the course instructions (`final project_instructions (2).pdf`, section 3 and Appendix D). Prepare the repository for a PUBLIC GitHub push. Do not push.

INPUTS
- final project_instructions (2).pdf (sections 3, 4, Appendices D and F: README template and contribution record)
- The project files draft repo kit: README.md, .gitignore, requirements.txt, PUSH_GUIDE.md (Philipp will place them in Final_Project if they are not there yet)
- scripts/ (optimizer.py, backtest.py, montecarlo.py, company_data.py, company_stats.py, winprob_model.py, black76.py, volatility.py, market_calendar.py, iv_sources.py), reference_kernels.py, output/thirds/winprob_model.json
- data/ (check which files the core run needs: tender timeline, ECB FX, rates)

METHOD
1. Create skill/tenderfx-hedge/ with:
   - SKILL.md: YAML `name: tenderfx-hedge` and a one-line `description`; then scope (who the user is, what decision it supports), inputs (company name as in the TxDOT data, window start/end, outcomes real or simulated, number of paths, optional win-probability model), outputs, step-by-step procedure, checks, failure handling, limitations. All paths relative to the skill directory.
   - scripts/: copies of the core scripts above, plus `run_case.py`: a single entry point with arguments `--company`, `--start`, `--end`, `--outcomes`, `--paths`, `--seed`, `--out <new folder>`, `--winprob <json or none>`. It runs the Monte Carlo for no_hedge, forward_expected, rule_50 and optimiser (plus param_a*_b* if G3 has finished; leave a TODO flag otherwise), and writes results.md with CVaR95 [CI], cost and trade days, with every input labelled real or synthetic.
   - checks/: `run_checks.py` that runs (a) the reference_kernels known-answer tests, (b) the six-state hand example (option on 3.33m, CVaR -0.055 from the spec), (c) Garman-Kohlhagen / Black-76 price vs a Monte Carlo price. Print pass/fail and expected vs actual.
   - data/: the smallest lawful data set needed for a run, or acquisition instructions if a file is too large or licensed. No Databento raw files, no Bloomberg data.
   - examples/: one small worked example (expected output numbers for a short window and few paths, so a fresh run can be compared).
2. Fix hard-coded paths: everything must resolve relative to the skill folder or an explicit argument. No `C:\Users\...` paths anywhere.
3. Update the repository README using the Appendix F template, including the required link to https://github.com/openJiuwen-ai/jiuwenswarm, attribution (reused work, substantial AI assistance via WorkSwarm), license (add a LICENSE file, MIT unless Philipp says otherwise), limitations, and the exact skill invocation.
4. At the END of the session (and again once G1 reports done), copy the current scripts into skill/tenderfx-hedge/scripts/.

OUTPUT
- skill/tenderfx-hedge/ (SKILL.md, scripts/, checks/, data/ or DATA.md, examples/, README.md)
- Updated README.md, LICENSE, .gitignore (keep large/licensed data, .venv, caches and secrets out)
- skill/PACKAGE_CHECK.md: file list, total size, secrets scan result, absolute-path scan result, run_checks output

BOUNDARIES
- Do not edit anything in scripts/ at the repository root (G agents own it). Work only on copies inside skill/.
- Do not write PROJECT_JOURNAL.md. Do not push, create remotes or publish anything. Do not include API keys, Databento credentials, .env files or personal paths.

CHECKS
- From a fresh terminal in a different folder: `python skill/tenderfx-hedge/checks/run_checks.py` passes, and `python skill/tenderfx-hedge/scripts/run_case.py --company "MARTIN MARIETTA MATERIALS, INC." --start 2026-03-04 --end 2026-09-30 --outcomes real --paths 20 --seed 20261214 --out tmp_check` runs and writes results.md.
- grep for "C:\\Users", "philn", "api_key", "DATABENTO" in skill/ returns nothing.
- Final message: the exact invocation for the fresh-case test and the package size.
