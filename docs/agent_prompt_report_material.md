# Hand-off brief D: final-report material (structure, figures, verified numbers)

**Context:** IEDA 4000H final project (solo, Philipp). The interim presentation is done. The report is graded
on quality. **Course AI policy:** AI may assist with brainstorming, drafting and
writing, but the project may not be done entirely by AI. So you build the
**scaffold**: structure, figures, tables, verified numbers and source notes.
Philipp writes and owns the argument. Draft prose only where section 4 says so,
and mark it clearly as a draft for him to rewrite.

## Other agents running in parallel

A (IV data), B (docs), C (optimizer fixes; **C's results will change the headline
numbers**). Write **only** inside `report/` (create it). Do not edit code, docs
or the journal. Do not run the big Monte Carlo evaluation yourself; that is brief E.
For results, build the tables and figure scripts so they can be **re-run on
E's output** with one command, and fill them with the current interim numbers
labelled INTERIM.

## 1. Find the format requirements first

Look in `../00_Admin/`, `../00_START_HERE.md` and anything about the project in
the course folder for length, template and required sections. If you find none,
**stop and ask Philipp** for page/word limit and template before you size the
outline. Don't guess them.

## 2. Sources (cite file + section for every fact)

`tender_hedge_optimizer_spec.md`, `docs/optimizer_plan.md`, `docs/decisions.md`,
`docs/CHANGES_2026-11-16_fx-objective_montecarlo.md`, `docs/data_dictionary.md`,
`data/manifest.md`, `docs/option_price_research.md` (note: section 5c EVZ facts
were wrong; use `docs/verified_facts.md` if present), the journal (grep by topic),
`output/montecarlo/`, and the project doc "application-brief" (a summary of the
project as of 2026-11-22, which may be stale against the code).
If the code and the docs disagree, the code wins. List each disagreement.

## 3. Deliverables in `report/`

1. `outline.md`: section structure sized to the limit. Suggested spine:
   problem and motivation (win/lose plus timing uncertainty, why CVaR) ->
   data (TxDOT, ECB, ESTR/SOFR; locked window and why) -> model (scenario
   CVaR LP, Rockafellar-Uryasev, decision variables, premium budget, trade
   threshold; the math written out) -> no-look-ahead backtest design ->
   baselines -> results -> limitations (award-date proxy, GBM paths, vol
   proxy vs real IV, few CVaR tail observations) -> conclusion.
   Under each heading: key points as bullets, the figures and tables used, and
   source references.
2. `math_appendix.md`: the full LP formulation in LaTeX, consistent with
   `optimizer.py` (check variable names and constraints against the code;
   note any mismatch with the spec).
3. `figures/`: a script `make_figures.py` plus PNGs: problem diagram (reuse or
   redo `diagram.png`), bid/award-delay distributions, bidders-per-contract
   versus win rate, an example timeline of hedges for one company, and
   results charts (CVaR / std / cost by policy, with CI bars once E provides
   them). Read inputs from files, so the script re-runs on E's output.
4. `numbers.md`: every number the report may quote, with value, source file,
   date produced and status (INTERIM / FINAL / UNVERIFIED). No number goes
   into the report unless it is in this file.
5. `limitations_and_decisions.md`: the honest list (assumptions, proxies,
   parameters not tuned, what the IV work does and doesn't cover).

Draft prose (marked `DRAFT - rewrite`) only for: data description, backtest
methodology and limitations. Do not write the introduction, the results
discussion or the conclusion.

## 4. Final message

Short: what exists in `report/`, open questions for Philipp (format, which
company to use as the main case), and the code-versus-docs disagreements you found.
