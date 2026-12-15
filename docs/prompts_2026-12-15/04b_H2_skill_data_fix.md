# H2: fix the trimmed bid data in the Skill package (short session)

Run when G2 has finished (or with --workers 1 if G2 is still running).

GOAL
Make the packaged skill give the same results as the repository. The trimmed `skill/tenderfx-hedge/data/tender_timeline.csv` (649 rows) keeps only the rows of 3 companies, so most contracts show 1 bidder. `company_data.py` sets the prior p0 = 1 / n_bidders (line ~152) and `winprob_model.py` uses the bidders per contract as a feature (line ~57), so win probabilities in the skill are badly wrong (close to 1). It also makes a fresh case on a new company impossible.

INPUTS
- data/tender_timeline.csv (full, 4.7 MB, public TxDOT-derived data)
- skill/tenderfx-hedge/ (SKILL.md, DATA.md, README.md, examples/worked_example.md, scripts/run_case.py), skill/PACKAGE_CHECK.md
- output/thirds/deploy/results.md (brief F reference numbers)

METHOD
1. Replace skill/tenderfx-hedge/data/tender_timeline.csv with a copy of the full data/tender_timeline.csv. Do not trim by company. If size matters, trimming by date to 2024-01-01 .. 2026-09-30 is allowed, but keep every bidder of every contract.
2. Update DATA.md (row count, size, why it must contain all bidders of a contract) and the file list in PACKAGE_CHECK.md.
3. Reproduction check: from a fresh terminal, run run_case.py for MARTIN MARIETTA MATERIALS, INC., 2026-03-04 .. 2026-09-30, --outcomes real, seed 20261214, with --winprob data/winprob_model.json, 20 paths, policies no_hedge and forward_expected. Run the repository's scripts/montecarlo.py with the same settings and TENDERFX_WINPROB set. Per-path fx_effect must be identical. Write the max absolute difference into PACKAGE_CHECK.md.
4. Regenerate examples/worked_example.md with the fixed data (same command as before) and replace its expected numbers.
5. Re-run checks/run_checks.py and the secrets / absolute-path scans.

OUTPUT
- Fixed data file, updated DATA.md, worked_example.md, PACKAGE_CHECK.md (new section "H2 data fix" with the reproduction result).

BOUNDARIES
- Only edit inside skill/. Do not touch repository scripts/, output/ or PROJECT_JOURNAL.md. Do not push.

CHECKS
- Bidders per contract in the skill's data match the full file (print mean bidders per ccsj for both).
- Reproduction difference = 0. run_checks.py all PASS. Scans empty.
- Final message: package size, reproduction result, and 3 companies (not MARTIN, CROSS PLUS, RHINO, TEXAS MATERIALS, GARRET SHIELDS, GREY SKY or the G2 training companies) with >= 40 bids in T3 that could serve as the fresh case.
