# tenderfx-onboard: company bid history to TenderFX training data

**User and task:** a treasury or bid team that wants to run TenderFX on its own tender history. Their records come as Excel sheets, CSV exports or emails, with their own column names, languages, date and number formats. This skill lets an agent map that history onto the TenderFX timeline schema, validate it, and run the T1 train / T2 tune / T3 test split on it, so the win-probability model is fitted to the company's own bids.

**Why an agent:** the mapping step is judgement (is "Status" the bid outcome or the project status? are the amounts in thousands? what does "aufgehoben" mean?). The agent makes those calls and writes them down in a small mapping JSON; the scripts then do every number deterministically and check the result. The agent never types numbers into the output.

**Requirements:** Python 3.10+, `pandas`, `numpy`, `matplotlib`; `openpyxl` for Excel. Uses the sibling skill `../tenderfx-hedge/` (its `scripts/winprob_model.py`, unchanged, and `data/eurofxref-hist.csv`).

**How to start** (from `skill/tenderfx-onboard/`):

```bash
python checks/run_checks.py                                   # 43 checks, ends with PASS
python scripts/onboard.py examples/messy_bid_history.xlsx --suggest
python scripts/onboard.py examples/messy_bid_history.xlsx \
       --mapping examples/messy_mapping.json --out output/onboard/demo
python scripts/run_thirds.py output/onboard/demo/timeline.csv  # add --pool-public for short histories
```

**Example and expected result:** `examples/messy_bid_history.xlsx` is a deliberately messy German export built from 215 real TxDOT bids of CROSS PLUS CONSTRUCTION, LLC (`checks/make_messy_sample.py`). Expected: 215 rows converted, 4 rejected (3 planted broken rows + a total row), 1 duplicate dropped, 8 PASS / 2 WARN / 0 FAIL, and a thirds split T1 2024-11-07..2025-05-19, T2 2025-05-20..2025-11-18, T3 2025-11-19..2026-09-22. On the company's 71 resolved T3 bids the frozen logistic model scores Brier 0.087 vs 0.108 for the 1/n_bidders baseline. `examples/free_text_bids.txt` with `free_text_expected.csv` shows the free-text path (an email turned into rows). For a blind test of a new agent session use `checks/make_messy_sample.py --blind` and `checks/compare_truth.py` (see `SKILL.md`, Checks).

**Outputs:** `timeline.csv` (TenderFX schema), `rejects.csv`, `validation.md/json`, `thirds/` (split, frozen model, scores, calibration, `company_T3.md`). See `SKILL.md` for the full procedure, checks, failure handling and limitations.

**License and attribution:** MIT (repository `LICENSE`). Built with substantial AI assistance in WorkSwarm, https://github.com/openJiuwen-ai/jiuwenswarm.
