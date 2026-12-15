# L: fresh-session run of the tenderfx-onboard skill (WorkSwarm)

GOAL
Show that an agent can onboard a company's own, messy bid history into TenderFX without help: load the skill `skill/tenderfx-onboard/`, map an unseen messy Excel export onto the TenderFX timeline format, validate it, run the T1 train / T2 tune / T3 test split on it, and verify the conversion against a hidden answer key. This run is the WorkSwarm screenshot for the report.

INPUTS
- `skill/tenderfx-onboard/SKILL.md` (read it first and follow its procedure), `scripts/onboard.py`, `scripts/run_thirds.py`, `checks/`.
- A fresh messy export of a company you have not seen, created in step 1 of METHOD: RHINO EQUITY, LLC, as `fresh_case_onboard/messy_bid_history.xlsx`.
- The sibling skill `skill/tenderfx-hedge/` (provides `winprob_model.py` and the ECB rates; do not change it).

METHOD
Work from `skill/tenderfx-onboard/`.
1. `python checks/run_checks.py --fast`, which must end with PASS. Then create the test file: `python checks/make_messy_sample.py --vendor "RHINO EQUITY, LLC" --out fresh_case_onboard --blind`. Do NOT open `fresh_case_onboard/_answer_key/` until step 6.
2. `python scripts/onboard.py fresh_case_onboard/messy_bid_history.xlsx --suggest`. Read the columns and the sample values.
3. Write `fresh_case_onboard/mapping.json` yourself, following the format in SKILL.md: company "RHINO EQUITY, LLC", the column for each field, `dayfirst`, `decimal_comma`, `amount_unit` and any outcome words the built-in list does not know. Give a one-line reason for each choice that is not obvious.
4. `python scripts/onboard.py fresh_case_onboard/messy_bid_history.xlsx --mapping fresh_case_onboard/mapping.json --out fresh_case_onboard/run`. Read `validation.md` and `rejects.csv`. If there is a FAIL, fix the mapping and re-run. Explain every WARN.
5. `python scripts/run_thirds.py fresh_case_onboard/run/timeline.csv`. Read `company_T3.md`.
6. Only now: `python checks/compare_truth.py fresh_case_onboard/run/timeline.csv fresh_case_onboard/_answer_key/messy_truth.csv`.

OUTPUT
- `fresh_case_onboard/mapping.json` (your mapping), `fresh_case_onboard/run/` (timeline, rejects, validation, thirds/).
- `fresh_case_onboard/verification.md`: the mapping decisions with reasons; validation summary (PASS/WARN/FAIL counts and what each WARN means); rows converted and rejected with reasons; the split dates T1/T2/T3; the `company_T3.md` table (frozen logistic vs 1/n_bidders on the company's own T3 bids); the `compare_truth.py` result; the exact commands you ran.

BOUNDARIES
- Do not edit anything in `scripts/` at the repository root or in `skill/tenderfx-hedge/`. Do not edit the onboarding scripts to make a check pass; if a script is wrong, stop and report it.
- Never type numbers into the output by hand. Every value goes through `onboard.py`.
- Do not open the answer key before step 6. Do not write PROJECT_JOURNAL.md. Do not push anything to GitHub.

CHECKS
- `run_checks.py --fast` prints PASS.
- `validation.md` has 0 FAIL. Expected: 4 rejected rows (3 broken rows and 1 total row) and 1 duplicate dropped.
- `run_thirds.py` exits 0, and `split.json` has T1 < T2 < T3 with no overlap.
- `compare_truth.py` prints 6/6 match, PASS.
- Final message: the mapping you chose, the validation summary, the T3 table and the compare_truth result, in under 15 lines.
