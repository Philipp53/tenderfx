# M: WorkSwarm reflection for report section 5 (read only, ~10 min)

GOAL
Write a short, factual account of how the AI agents were used in this project, what went well, and what went wrong, for section 5 of the final report. Philipp will rewrite it in his own words.

INPUTS
- PROJECT_JOURNAL.md
- docs/agent_prompt_*.md and docs/prompts_2026-12-15/*.md
- report/workswarm_evidence.md, report/audit_findings.md, output/fixes_2026-12-14/diagnosis.md

METHOD
1. List the agent sessions (label, task, key output) in one compact table, at most 15 rows.
2. Write about 200 words in first person from Philipp's view: how work was split, how agents were briefed (six-part prompts), how results were checked (known-answer tests, verification agents, audit).
3. List 3-5 concrete problems with agents, each with how it was caught. Examples: the gain-threshold bug, the double-counted premium, a parameter set to an unrealistic value, stream/compaction errors in long sessions. Quote the file where each is recorded.
4. Write 2-3 sentences of lessons learned (for example: short phased sessions, one writer at a time, checks before trust).

OUTPUT
- report/workswarm_reflection.md

BOUNDARIES
- Read only, except the one output file. No code changes, no runs.
- No claim without a file that records it. If something is not recorded, say "not recorded".

CHECKS
- Every problem in step 3 cites a file path.
- Final message: the 200-word text and the problem list.
