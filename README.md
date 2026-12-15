# TenderFX Hedge Optimiser

A reusable finance skill and repository for event-driven FX hedging of construction-materials tenders: a company with costs in EUR bids in USD and, between bid and award, keeps a hedge book of forwards and options that is re-optimised every trading day to minimise the tail risk (CVaR) of the FX P&L of won bids.

**Finance user, task, and supported scope:**
- *User:* a construction-materials supplier (e.g. aggregates / asphalt) domiciled in EUR that submits USD-priced tenders to public agencies (TxDOT in this project). Until award, the USD inflow is uncertain in both amount (win/lose) and exchange rate.
- *Task:* each trading day, decide trades (forwards and European options) over all open bids — minimising CVaR of the FX P&L of won bids (Rockafellar–Uryasev formulation), subject to a rolling 365-day premium budget of 1% of probability-weighted open volume — and evaluate the policy with a Monte Carlo simulator.
- *Supported scope:* event-driven daily loop with bid/award events; Black-76 pricing of forwards and options with trading costs (realised vol + 1 vol point); scenario set over FX paths and bid outcomes; the CVaR optimiser (LP + cutting-plane solvers, scipy HiGHS); baseline policies (no hedge, forward full, forward expected, option full, rule-50, parameterised `param_a{a}_b{b}`); Monte Carlo evaluation; a train/tune/test win-probability model ("thirds") served from a frozen JSON; checks (known-answer tests, `run_checks.py`). Out of scope: bid pricing itself, hedging after award, counterparty risk, payment schedules, live trading, GPU, model training, and paid data (all explicitly not required by the course brief).

**Required software/model access and tested versions:**
- Python **3.10+** (tested on **3.14.6**, Windows).
- Core: `numpy>=2.5.3`, `scipy>=1.18.1` (tested; HiGHS is used through `scipy.optimize.linprog` — no other solver).
- Supporting: `pandas>=3.1.0`, `matplotlib>=3.11.2` (win-probability model and evaluation plots), `openpyxl>=3.1.5` (company-stats Excel export).
- No model API, no GPU, no paid data, and no API keys are required for the core run — all computation is local. Requirements are in `requirements.txt`.

**Input files/fields, units, sources, and data-access instructions:**
The skill ships a small, lawful data set under `skill/tenderfx-hedge/data/` (full provenance and acquisition steps in `skill/tenderfx-hedge/data/DATA.md`):
- `eurofxref-hist.csv` — daily ECB reference FX rates (date, USD, …), 1999-11-04 onward. Units: currency per EUR. Source: ECB (free; attribution expected).
- `ECB Data Portal_20261110122907.csv` — ESTR (euro short-term rate) history, 2019-10-01+. Source: ECB Data Portal (free).
- `SOFR_full_2026-11-11.csv` — columns `observation_date, SOFR`, 2018-04-03 onward. Source: FRED, US Government (public domain).
- `timing_distribution.csv` — award-delay statistics by letting month (`let_month,n,min,p25,p50,p75,p90,p95,max`; overall median 35 days). Derived internally from public TxDOT data.
- `tender_timeline.csv` — reduced public TxDOT bid timeline (fields include `ccsj, vendor, letting_date, bid_rank, low_bidder_flag, bid_total, engineer_estimate, award_date, award_status`). Source: TxDOT public bid tabulations (Socrata/Tableau); public data.
- Units: bid totals and notional in USD; rates as currency per EUR; SOFR/ESTR in percent; P&L and CVaR are reported as fractions of hedged notional in the worked examples.
- The full archive (512 MB Bid_Tabulations archive, CME 6E option/futures chains, and the paid Databento feed used to build IV term structures) is **not** shipped; features needing it are documented as requiring external data.

**How to start: exact command or skill invocation:**
1. (Recommended) create a virtual environment, then install dependencies:
   `pip install -r requirements.txt`
2. Run a case from the repository root (single entry point):
   `python skill/tenderfx-hedge/scripts/run_case.py --company "MARTIN MARIETTA MATERIALS, INC." --start 2026-03-04 --end 2026-09-30 --outcomes real --paths 20 --seed 20261214 --out tmp_check`
3. Run the package checks (known-answer tests):
   `python skill/tenderfx-hedge/checks/run_checks.py`
4. Skill invocation (in a JiuwenSwarm/WorkSwarm session): load the **`tenderfx-hedge`** skill (its `SKILL.md` at `skill/tenderfx-hedge/SKILL.md` describes scope, inputs/outputs, procedure, checks and failure handling) and ask it to run the TenderFX case; the skill procedure invokes `run_case.py` with the documented flags and runs `run_checks.py` to verify.

**One small example and its expected checks:**
- *Six-state hand example* (from `tender_hedge_optimizer_spec.md` §16, test T1): bid 10, cost 9.6, win probability 0.4; award rate 0.94 / 1.00 / 1.06 with probabilities 0.25 / 0.50 / 0.25; forward at 1.00 with no cost; put struck at 1.00 for premium 0.0165; premium cap forward + put ≤ 10. Expected optimal decision: **forward 0, put 3.3333 units, CVaR −0.0550** (LP and cutting-plane solvers agree within tol 1e-4); unhedged CVaR −0.2.
- *Fresh case*: the MARTIN MARIETTA command above runs a real-outcome Monte Carlo case into `tmp_check/`.
- *Expected checks*: `run_checks.py` asserts the T1–T6 known-answer table from `reference_kernels.py` (including the six-state case above, an ATM-forward put price 0.0159566, a single-bid grid case, and premium-cap variants) and prints PASS for each.

**Output files and what they mean:**
A run writes into the `--out` directory (e.g. `tmp_check/`, or `output/montecarlo/<COMPANY>_<seed>_…/` in default mode):
- `paths.csv` — the sampled Monte Carlo scenario paths used for evaluation (FX paths and bid outcomes).
- `summary.csv` — per-policy summary: hedged vs unhedged CVaR, expected P&L and statistics for each evaluated policy (no_hedge, forward_full, forward_expected, option_full, rule_50, optimiser, and any requested `param_a{a}_b{b}` policies).
- `pnl_hist.png` — histogram of the simulated FX P&L distribution for the optimiser policy.
- (Supporting scripts also produce `output/thirds/` win-probability model files and `output/txdot_company_bid_stats.xlsx`; these are documented in the skill and not needed for the core run.)

**How to verify/reproduce the important result:**
- *Independent check:* the six-state hand example is a hand-checkable small instance solved by two different methods — the LP reference solver and the aggregated cutting-plane solver — which must agree (forward 0, put 3.3333, CVaR −0.0550). Expected/reference values are recorded in `tender_hedge_optimizer_spec.md` §16 and asserted by `run_checks.py` (T1–T6) with documented tolerances.
- *On a real-data case:* compare the optimiser policy against the baselines in `summary.csv`; the optimiser's CVaR should be ≤ each baseline's CVaR on the same scenario paths. Re-running with the same `--seed` reproduces identical `summary.csv` values.
- *Reproduction:* follow the exact commands above from the repository root in a fresh terminal; `run_checks.py` prints PASS for all known-answer tests.

**Policy search (whole-window tuned rule):** the project additionally tunes a simple parametric hedge rule — `param_a{a}_b{b}`: for each new open bid, sell a forward on `a × p_base × amount_fc` and buy a put struck at the forward on `b × p_base × amount_fc` — over a 30-candidate grid on the T1+T2 training window (2024-09-06..2026-03-03, 8 companies × 300 Monte Carlo paths, real outcomes, frozen win-probability model), scoring each candidate by the mean over companies of the whole-window CVaR95 normalised by bid volume, subject to the rolling 1% premium-cost cap. The complete protocol, training grid and selection are under `output/policy_search/`; section 13 of `protocol.md` records the choice frozen **before** any test-window data was examined: **(a*, b*) = (0.5, 0)** → policy `param_a0.5_b0` — a pure forward hedge of 50% of the probability-weighted bid volume with no put leg (objective J* = −0.00250172, cost share 0.00038135, an improvement over both `forward_expected` and `no_hedge` on the training grid). The frozen rule is shipped as a default policy of the reusable skill below.

**Reusable Skill:** the repository ships a self-contained, reusable regular Skill at `skill/tenderfx-hedge/` (`SKILL.md` describes scope, inputs/outputs, procedure, checks and failure handling; scripts, data and checks live alongside). To run a case from the repository root, use the single entry point `python skill/tenderfx-hedge/scripts/run_case.py --vendor "COMPANY NAME" --start YYYY-MM-DD --end YYYY-MM-DD --outcomes real --paths N --seed S --out DIR` — `--company` is the canonical company flag and `--vendor` is accepted as an alias; the `--winprob` default loads the frozen logistic win-probability model `data/winprob_model.json` (pass `--winprob none` for the walk-forward shrinkage fallback), and the default policy list is `no_hedge, forward_expected, rule_50, optimiser, param_a0.5_b0`. Verify the package with `python skill/tenderfx-hedge/checks/run_checks.py` (known-answer kernel tests T1–T6 plus a fresh demo run — must print PASS).

**Second skill, data onboarding (`skill/tenderfx-onboard/`):** a company that wants to use TenderFX on its own tender history rarely has it in the TxDOT format. This skill lets the agent do the onboarding: it inspects the company's file (CSV, Excel, or an email it first transcribes into `examples/template.csv`), writes a mapping JSON (which column is the contract id, bid date, amount, currency, outcome, award date, number of bidders; date and decimal conventions; company-specific outcome words), and the scripts do the rest deterministically: `python skill/tenderfx-onboard/scripts/onboard.py <file> --mapping map.json --out <dir>` writes `timeline.csv` in the `data/tender_timeline.csv` schema (non-USD amounts converted with the ECB fixing on the letting date), `rejects.csv` and `validation.md` (checks V1-V10), and `python skill/tenderfx-onboard/scripts/run_thirds.py <dir>/timeline.csv [--pool-public]` runs the unchanged T1 train / T2 tune / T3 test pipeline (`winprob_model.py`) on it and scores the frozen model once on the company's own T3 bids (`company_T3.md`). Verify with `python skill/tenderfx-onboard/checks/run_checks.py` (43 checks: parser known answers, a round trip of 215 real TxDOT bids through a deliberately messy German Excel export, negative tests, a free-text example, and a full thirds run; must print PASS).

**Known failures and limitations:**
- `montecarlo.py`'s CLI default `--n-fx` is 50 while the internal `Config.n_fx` default is 500; the packaged entry point documents this mismatch.
- With the older win-probability model, `company_data` drops roughly half of the outcomes; the shipped frozen "thirds" model is the current one (calibrated; underconfident on the T3 segment).
- Real vs proxy implied vol: the +1 vol-point premium may overprice options (documented in the project status).
- The six-state spec uses notional 10, put 3.3333 units, CVaR −0.0550 (not "millions") — see `tender_hedge_optimizer_spec.md` §16.
- The parametric policy *search driver* (`scripts/policy_search.py`) lives in the repository `scripts/` and produced the frozen rule `param_a0.5_b0` described above (results under `output/policy_search/`); the skill package ships the parametric engine and the frozen policy but not the search driver itself — `run_case.py` carries a TODO flag for exposing the full grid search through the skill.
- The ESTR/SOFR loaders expect the exact shipped filenames; replacing the data files requires keeping those names (see `DATA.md`).
- Paid/large data (Databento feed, 512 MB TxDOT archive, CME 6E chains) is excluded; full-archive features need external data and are not part of the core run.
- Tested on Windows with Python 3.14.6; in Git Bash, bare `python` may resolve to the WindowsApps stub — use `py` or PowerShell/cmd.

**Reused work, AI assistance, license, and attribution:**
- Reused work: the build specification (`tender_hedge_optimizer_spec.md`) and the numerical reference kernels (`reference_kernels.py`, CVaR LP + cutting-plane solvers) were produced earlier in this project; the packaged skill generalises the tested workflow from `scripts/` (the repository-root `scripts/` remain owned by the original working agents — the skill ships its own copies).
- Data: ECB reference rates (free, attribution expected), FRED / US Government (public domain), TxDOT public bid tabulations (public data). The paid Databento feed is excluded.
- Substantial AI assistance: this project and package were developed, generalised, and verified with substantial AI assistance via **WorkSwarm** (JiuwenSwarm multi-agent workflows); the openJiuwen team's tooling is used and acknowledged.
- License: **MIT** — see `LICENSE`.

**Community contribution record (Appendix F):**
- *Contribution type/title:* `tenderfx-hedge` plus `tenderfx-onboard` (agent-driven onboarding of a company's own bid history into the TenderFX data format) — a reusable FX-hedging decision-support skill (regular Skill with supporting scripts, data and checks; MIT license, see `LICENSE`).
- *Public GitHub URL + exact commit; package version:* https://github.com/Philipp53/tenderfx; exact commit URL recorded in the course submission and report (a commit cannot name its own hash).
- *README link to the openJiuwen GitHub repository:* https://github.com/openJiuwen-ai/jiuwenswarm (see final section below).
- *Fresh-run case, invocation, output, and verification:* first fresh case — company **RAGLE CONSTRUCTION, INC.**, invoked from the skill root as `python scripts/run_case.py --company "RAGLE CONSTRUCTION, INC." --outcomes real --paths 100 --seed 20261215 --start 2026-03-04 --end 2026-09-30 --out fresh_case_2026-12-15` (the company flag is `--company`; `--vendor` is accepted as an alias); output folder `skill/tenderfx-hedge/fresh_case_2026-12-15/` (`results.md`, `summary.csv`, `paths.csv`, `pnl_hist.png`); verification in `skill/tenderfx-hedge/fresh_case_2026-12-15/verification.md` (checks: 20 passed / 0 failed; per-policy CVaR95 with paired bootstrap CIs).
- *Peer reuse or self-reproduction (label which):* **self-reproduction in a fresh session** (2026-12-15, 100 Monte Carlo paths, real outcomes, seed 20261215).
- *GitHub publication date (or actual access blocker):* 2026-12-15.
- *Optional Hub/PR only:* not attempted.

**openJiuwen GitHub link; public project version:**
- openJiuwen / JiuwenSwarm: https://github.com/openJiuwen-ai/jiuwenswarm
- Public project version: https://github.com/Philipp53/tenderfx (first public version, 2026-12-15).
