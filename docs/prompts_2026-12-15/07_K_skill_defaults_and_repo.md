# K: skill defaults + repository ready to push (no simulations; start now)

GOAL
Make the skill's defaults match the project's final model, fix the documented CLI mismatch, and get the repository ready for Philipp to push publicly with the fresh-case evidence recorded.

INPUTS
- skill/tenderfx-hedge/ (SKILL.md, README.md, scripts/run_case.py, fresh_case_2026-12-15/verification.md), skill/PACKAGE_CHECK.md
- output/policy_search/protocol.md (section 13: frozen (a*, b*) = (0.5, 0))
- Repository README.md, .gitignore, requirements.txt, LICENSE, the existing .git folder
- final project_instructions (2).pdf, Appendix F ("Community contribution record")

METHOD
1. run_case.py defaults: `--winprob` defaults to data/winprob_model.json (the frozen logistic model; `--winprob none` keeps the shrinkage fallback); the default policy list is no_hedge, forward_expected, rule_50, optimiser, param_a0.5_b0 (the frozen rule; remove param_a0.75_b0.25 as a default). Accept `--vendor` as an alias of `--company`.
2. SKILL.md and the skill README: fix the `--vendor`/`--company` mismatch, state the new defaults, and add a "Known failure mode" note: when the win probability is overstated (shrinkage prior on a company with a low real win rate), every hedge makes the tail worse. Cite the first fresh case (RAGLE CONSTRUCTION, shrinkage p: forward_expected CVaR95 -3.18m vs no_hedge -0.83m).
3. Copy the current repository scripts/backtest.py and scripts/montecarlo.py into the skill again if they differ (diff first, report).
4. Repository README: add sections "Policy search (whole-window tuned rule)" (one paragraph, pointing to output/policy_search/), "Reusable Skill" (path, invocation, checks) and the Appendix F "Community contribution record" with the fresh case (company, invocation, output folder, verification, labelled "self-reproduction in a fresh session"). Leave the public URL and commit as placeholders.
5. Git readiness (do NOT commit or push): run `git status` and `git remote -v` and report them. Check that .gitignore keeps out data/raw/, Databento files, .venv, __pycache__, large caches and any .env. List the 20 largest files that would be committed and the total size. Run a secrets scan (api_key, token, password, DATABENTO, philn, C:\Users) over the files that would be committed.

OUTPUT
- Updated run_case.py, SKILL.md, skill README, repository README; skill/PACKAGE_CHECK.md section "K"; a file docs/PUSH_READY.md with git status, remote, size, largest files, scan result and the exact push commands for Philipp.

BOUNDARIES
- No simulations (G3 owns the CPU). Do not edit repository scripts/, output/ or PROJECT_JOURNAL.md. Do not commit, push or create remotes.

CHECKS
- `python skill/tenderfx-hedge/checks/run_checks.py` still passes. `python skill/tenderfx-hedge/scripts/run_case.py --help` shows the new defaults and the --vendor alias.
- Final message: what changed, git status summary, total commit size, scan result.
