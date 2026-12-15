# Submission checklist (course project, "Finance with AI Agents")

Checklist for the final course submission. Items and wording mirror the project
instructions PDF, section 4 "Complete and submit the course project" and the
templates in Appendix F. Status assessed against disk state on 2026-12-15
(docs/STATUS_2026-12-14_consolidated.md; PROJECT_JOURNAL.md last entry).

Work individually unless a group option
is announced — owner of every submission item is **Philipp**.

## Required submission items (PDF section 4: "Submit these items")

| # | Item | What to include (PDF wording) | Status | Owner |
|---|------|------------------------------|--------|-------|
| 1 | Report PDF | At least 3 pages, excluding references and short supporting appendices. Explain the finance problem, data/method, actual WorkSwarm use, result, evaluation/limitations, and reusable contribution. Attribute reused work and substantial AI assistance. | in-progress | Philipp |
| 2 | Source and version | Repository URL, exact final Commit URL, and a source ZIP. Include runnable code, skill files if applicable, relevant checks, and lawful examples or data-acquisition steps. Make the starting command/invocation clear. | pending | Philipp (repo) |
| 3 | Demonstration | 5 minutes, live or recorded as announced. Show the user task, core output, an important check, and the reusable component. Label recorded versus live execution. | ready (given live) | Philipp (course) |
| 4 | Execution evidence | Two to four readable screenshots or equivalent compact records showing actual WorkSwarm/tool use and verification. Put supporting results in the repository/archive rather than uploading every chat. | in-progress | Philipp |
| 5 | Community record | Public GitHub URL and exact commit, README openJiuwen link, and fresh-run evidence. Hub/PR details are optional. If GitHub access is blocked, explain the problem. | pending | Philipp (repo) |

### Status basis (source paths)

1. **Report PDF** — scaffold ready: `report/outline.md` (structure, ~2,500 words,
   main text ~5 pages + appendix), `report/numbers.md` (FINAL rows incl. Agent E),
   `report/math_appendix.md`, `report/parameters.md`, `report/limitations_and_decisions.md`,
   `report/audit_findings.md`, `report/numbers_check.md`, 6 figures in `report/figures/`.
   Remaining: write the prose (quote only numbers.md), assemble/export docx/pdf
   (PROJECT_JOURNAL.md, 2026-12-15 entry).
2. **Source and version** — no git repository at the project root (`git` not
   initialised, no remote, no `README.md`, no source ZIP anywhere on disk).
   Runnable pieces exist locally: `scripts/`, lawful examples in `data/`
   (e.g. `data/eurofxref-hist.csv`, `data/SOFR.csv`, `data/EVZCLS.csv`,
   `data/Bid_Tabulations_20261110 (1).csv`), entry point `RunOptimizerApp.bat`.
   Nothing is packaged or published yet.
3. **Demonstration** — already given live, with interim results:
   docs/STATUS_2026-12-14_consolidated.md: "The presentation was given with
   interim results, so the report is all that's left." Confirm per the course
   announcement whether a recording / recorded-vs-live label is required.
4. **Execution evidence** — compact records exist in-project: `PROJECT_JOURNAL.md`
   (session log), `docs/agent_prompt_*.md` (agent briefs), run logs
   (`output/final_eval/protocol.md`, `output/final_eval/results.md`,
   `output/final_eval/convergence.md`, `output/thirds/deploy/_run_logs/*.log`,
   `output/*.log`). Screenshots not yet captured; `report/workswarm_evidence.md`
   (in progress, evidence-scribe) will list screenshot suggestions.
5. **Community record** — no GitHub repository exists yet, so no URL, no exact
   commit, no README openJiuwen link (`https://github.com/openJiuwen-ai/jiuwenswarm`),
   and no packaged fresh-run evidence. Optional Hub/PR: not attempted (nothing to record).

## Final check before submission (PDF section 4)

| # | Check (PDF wording) | Status | Owner |
|---|--------------------|--------|-------|
| F1 | The finance task and core output are clear, and the required files are accessible. | in-progress | Philipp |
| F2 | Evaluation and an independent check support the important claims; limitations are stated. | in-progress | Philipp |
| F3 | A new-case execution demonstrates reuse beyond the original conversation. | pending | Philipp (repo) |
| F4 | The GitHub package is public and includes the openJiuwen link; any optional Hub/PR status is accurate. | pending | Philipp (repo) |
| F5 | The source ZIP and repository contain the needed scripts, but no secrets, private data, environments, or large caches. | pending | Philipp (repo) |
| F6 | Links work for the intended reviewer; the report, demonstration, and source agree. | pending | Philipp |

### Status basis (source paths)

- F1: core output accessible: `output/final_eval/results.md`,
  `output/final_eval/results_summary.csv`, `output/thirds/deploy/results.md`;
  final report PDF not yet produced.
- F2: independent checks on disk: `report/numbers_check.md`,
  `report/audit_findings.md`, `output/final_eval/convergence.md`; limitations in
  `report/limitations_and_decisions.md`; compact evaluation record being compiled
  as `report/evaluation_record.md` (eval-recorder).
- F3: no fresh run on a new case yet (Appendix D: load, execute, verify — a
  load-and-plan check does not establish successful execution).
- F4: no GitHub package yet; Hub/PR not attempted.
- F5: no ZIP/repo yet. Note: Bloomberg data stays local, never committed
  (PROJECT_JOURNAL.md); exclude keys, tokens, environments, caches per PDF section 4/B.
- F6: no links exist yet; must be re-verified once repo + PDF exist.

## Appendix F template mapping (use where helpful; not separate submissions)

| Appendix F template | Where it lands | Status | Owner |
|--------------------|----------------|--------|-------|
| README: what a new user needs (all fields incl. openJiuwen GitHub link) | GitHub package `README.md` | pending | Philipp (repo) |
| Community contribution record (type/title, public GitHub URL + commit, README openJiuwen link, fresh-run case/invocation/output/verification, peer reuse or self-reproduction label, publication date or blocker, optional Hub/PR status) | `report/workswarm_evidence.md` (in progress) + GitHub | in-progress | evidence-scribe → Philipp (repo) |
| Compact evaluation record (case/input version; method/baseline; expected/reference; actual; pass/fail; correction/limitation; add time/tokens when relevant) | `report/evaluation_record.md` (in progress) | in-progress | eval-recorder |

## Open items

1. Write the final report prose (~2,500 words, main text ~5 pages + appendix)
   following `report/outline.md`, quoting only `report/numbers.md`, embedding
   `report/figures/`. — **Report PDF**
2. Assemble/export the final document (docx → PDF, ≥ 3 pages excluding
   references and appendices). — **Report PDF**
3. Create the public GitHub repository for the reusable package (Skill / Team
   Skill route per PDF section 3 + Appendix D); push runnable source, checks,
   lawful examples; provide repository URL and exact final Commit URL. — **Source and version / Community record**
4. Create the source ZIP (runnable code, skill files if applicable, relevant
   checks, lawful examples / data-acquisition steps; no secrets, private data,
   environments, or caches; Bloomberg data stays local). — **Source and version**
5. Write `README.md` per the Appendix F README template, including the openJiuwen
   link `https://github.com/openJiuwen-ai/jiuwenswarm`. — **Community record**
6. Capture 2–4 readable screenshots / compact records of actual WorkSwarm/tool
   use and verification (use the screenshot suggestions in
   `report/workswarm_evidence.md`); supporting results stay in the
   repository/archive. — **Execution evidence**
7. Run a fresh case on a different valid input / new output folder per the
   packaged README (load → execute → verify); record fresh-run evidence and label
   peer reuse vs self-reproduction honestly. — **Community record**
8. Confirm whether the demonstration needs a recording or a recorded-vs-live
   label per the course announcement (currently: given live, with interim
   results). — **Demonstration**
9. Record optional Hub/PR status only if attempted (currently not attempted; not
   required for the normal route). — **Community record**
10. Before submitting via the course LMS: verify F6 — links work for the intended
    reviewer; report, demonstration, and source agree. — **Final check**
11. If GitHub access is blocked (no evidence of a blocker found on disk): submit
    the package and explain the problem per PDF section 4. — **Community record**
