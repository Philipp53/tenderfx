# J: report support (numbers, tables, evidence lists; Philipp writes the text)

GOAL
Prepare everything the final report needs except the prose: final numbers, small tables, the evaluation record, and the evidence lists the course requires. The course allows AI help with drafting but not doing the project, so do not write report sections.

INPUTS
- report/outline.md, report/numbers.md, report/numbers_check.md, report/limitations_and_decisions.md, report/math_appendix.md, report/parameters.md, report/figures/
- output/final_eval/results.md, results_summary.csv, protocol.md, convergence.md
- output/thirds/deploy/results.md, output/thirds/scores.csv
- PROJECT_JOURNAL.md (read only), docs/decisions.md
- final project_instructions (2).pdf (section 4 "Submit these items" and Appendix F templates)

METHOD
1. numbers.md: fill the PENDING "Final evaluation (agent E)" rows from output/final_eval/results.md (main run, real-IV variant, real-history backtest), each with source path and status FINAL. Mark the INTERIM row as superseded. Add a row for the optimiser vs forward_expected CVaR95 in E's main run (-24k, CI -46k..-2k) and the real-IV run (+11k, CI -13k..28k).
2. Flag the two known inconsistencies in a new section "To resolve": (a) hedge cost as share of margin (7% in interview notes vs about 14% from the T3 table: 39k / 273k); state both definitions and their sources. (b) Which bug is "the main one" (gain threshold in diagnosis.md vs baselines re-hedging daily); quote what the files say.
3. report/tables.md: Table 1 (T3 deployment: optimiser, forward_expected, no_hedge per company, logistic p) and Table 2 (E main run, all 6 policies), compact, numbers only from numbers.md. Leave a placeholder Table 3 for the policy-search test (G3).
4. report/evaluation_record.md: the Appendix F "compact evaluation record" table (case/input version; method/baseline; expected/reference result; actual result; pass/fail; correction or limitation) covering: reference_kernels tests, six-state hand example, Black-76 vs MC, forward rates vs CME futures, IV vs realised, gain-threshold bug, win-prob history bug, n_fx convergence, T3 test.
5. report/workswarm_evidence.md: from PROJECT_JOURNAL.md and the agent prompts in docs/, list the WorkSwarm sessions (agent label, task, date, key output file, one actual result). Suggest 2-4 screenshot candidates. Draft a short factual list of where AI assistance was used, for Philipp's attribution paragraph.
6. report/submission_checklist.md: the items from section 4 of the PDF (report PDF, repo URL + commit URL + source ZIP, demonstration, execution evidence, community record) with status and owner.

OUTPUT
- Updated report/numbers.md; new report/tables.md, evaluation_record.md, workswarm_evidence.md, submission_checklist.md

BOUNDARIES
- Write only inside report/. Do not edit scripts/, output/ or PROJECT_JOURNAL.md. Do not run simulations.
- No numbers without a source file. Do not write report prose.

CHECKS
- Every number in tables.md appears in numbers.md with a source path. Re-open the cited file for each new FINAL row and confirm the value.
- Final message: list of rows added, anything that did not match, and the open items in submission_checklist.md.
