---
name: tenderfx-onboard
description: Turn a company's own bid history (CSV, Excel or free text, any column names or language) into the TenderFX timeline format, validate it, and run the T1 train / T2 tune / T3 test split on it.
---

# TenderFX Onboard: bid history to model-ready data

## Scope

**User:** a treasury or bid-management analyst at a company that wants to use TenderFX (`skill/tenderfx-hedge/`) on its **own** tender history instead of the public TxDOT demo data.

**Problem it solves:** the hedging model needs one clean row per bid (contract id, letting date, bid amount in USD, win/loss outcome, award date, number of bidders). Real company records never look like that: German or English headers, dd.mm.yyyy dates, EUR amounts with decimal commas, "Zuschlag" / "Absage" / "offen" as outcomes, total rows, duplicates, emails instead of spreadsheets.

**Division of labour:** the **agent** does the judgement part (which column means what, what an unusual outcome word means, whether amounts are in thousands, how to read free text). The **scripts** do the deterministic part (parsing, currency conversion with ECB fixings, validation, the thirds split). The agent never edits numbers by hand; every number goes through `scripts/onboard.py`.

## Inputs

| Input | Form | Required |
|---|---|---|
| Company bid history | `.csv`, `.tsv`, `.txt` (delimiter sniffed), `.xlsx`; or free text (emails, notes) that the agent first transcribes into `examples/template.csv` format | yes |
| Mapping JSON | written by the agent after step 2 (format below) | yes |
| Company name | inside the mapping (`"company"`) or a vendor column | yes |
| `--pool-public` | add public TxDOT bids from other vendors to the training data | optional |
| `--nb-default` | bidders per tender where the company did not record it (default 4) | optional |

Mapping JSON (canonical field <- column name in the company's file; `null`/missing for optional fields it does not have):

```json
{
  "company": "ACME BAU GMBH",
  "columns": {"contract_id": "Ausschreibung Nr.", "letting_date": "Datum Angebot",
              "bid_amount": "Angebotssumme", "outcome": "Ergebnis",
              "currency": "Währung", "award_date": "Entscheidungsdatum",
              "n_bidders": "Anzahl Bieter", "estimate": "Kostenschätzung AG",
              "project_name": "Projekt", "project_type": "Kategorie", "county": "Region"},
  "dayfirst": true, "decimal_comma": true, "default_currency": "USD",
  "amount_unit": 1, "outcome_map": {"Zuschlag erhalten": "WON"}
}
```

Required fields: `contract_id`, `letting_date` (bid submission date), `bid_amount`, `outcome`. `amount_unit` = 1000 if the file is in thousands. `outcome_map` adds company-specific words to the built-in list (WON / LOST / CENSORED = still open / REJECTED = tender cancelled).

## Outputs

`<out>/timeline.csv` (exact `data/tender_timeline.csv` columns + `n_bidders`, `bid_currency`, `bid_amount_original`, `source_row`), `<out>/rejects.csv` (rows not converted, with the reason and the original cells), `<out>/validation.md|json` (checks V1-V10), and after step 6 `<out>/thirds/` (`split.json`, frozen `winprob_model.json`, `scores.csv`, calibration tables, `reliability.png`, `company_T3.md`).

## Procedure (paths relative to `skill/tenderfx-onboard/`)

1. **Check the skill works:** `python checks/run_checks.py --fast` (must end with `PASS`).
2. **Look at the data:** `python scripts/onboard.py <file> --suggest`. It prints every column with sample values and a name-based mapping guess. If the input is free text (email, meeting notes, PDF text), first transcribe it into a CSV with the headers of `examples/template.csv`, one row per bid, copying values verbatim (no arithmetic), and put the sentence it came from in `source_text`.
3. **Write the mapping JSON.** Review the guess against the sample values, not just the header names: a column called "Status" may be the project status, not the bid outcome; "Value" may be the client budget, not the bid. Decide `dayfirst`, `decimal_comma`, `amount_unit`, and add any outcome words the built-in list does not know. Ask the user only when the meaning genuinely cannot be inferred (for example, whether "Betrag" is net or gross).
4. **Convert and validate:** `python scripts/onboard.py <file> --mapping map.json --out output/onboard/<company>`.
5. **Read `validation.md` and `rejects.csv`.** Any FAIL: fix the mapping and re-run step 4. For each WARN, either fix it or tell the user why it is acceptable. Typical fixes: unknown outcome word -> `outcome_map`; win rate > 80% -> outcome mapping inverted; amounts 1000x off -> `amount_unit`; ambiguous dates -> set `dayfirst`. Never "fix" a rejected row by inventing a value; report it.
6. **Run the thirds split:** `python scripts/run_thirds.py output/onboard/<company>/timeline.csv`. Letting days are cut into three equal-count periods: T1 trains the win-probability model, T2 picks its settings, T3 is scored once with the frozen model. If V9 warned about thin history, add `--pool-public` (company rows keep their own `n_bidders`; public rows are other TxDOT vendors in the same window).
7. **Report** to the user: rows converted / rejected and why, the split dates, and `company_T3.md` (frozen logistic model vs the 1/n_bidders baseline on the company's own T3 bids). If the logistic model does not beat 1/n_bidders on T3, say so and recommend `--winprob none` in the hedge skill.
8. **Hand over to the hedge skill** (optional): `output/onboard/<company>/thirds/winprob_model.json` is the frozen model for `tenderfx-hedge --winprob`. To run hedging backtests on the company itself, a copy of `skill/tenderfx-hedge/` with its `data/tender_timeline.csv` replaced by the onboarded timeline is needed (see Limitations).

## Checks

- `checks/run_checks.py` (43 checks): parser known answers (amounts like `1.034.567,12`, `1.2m`, `(500)`; dates as dd.mm.yyyy, text, ISO and Excel serials; outcome words); a **round trip** where 215 real TxDOT bids of CROSS PLUS CONSTRUCTION are turned into a messy German export (`checks/make_messy_sample.py`: shuffled German headers, 30% EUR amounts with decimal commas, mixed date formats, a blank row, a duplicate, a total row, three broken rows) and must come back identical (USD to the cent, EUR rows within 0.001%, outcomes, award dates, bidder counts), with exactly the planted rows rejected, from CSV and XLSX; negative tests (inverted outcome mapping must WARN, missing required column must FAIL); a free-text example (an email transcribed into `examples/free_text_expected.csv`); and a full `run_thirds.py` run with non-overlapping T1 < T2 < T3.
- **Blind test for a new agent session:** `python checks/make_messy_sample.py --vendor "RHINO EQUITY, LLC" --out fresh_case_onboard --blind` hides the answer key in `_answer_key/`; after the agent's own mapping and conversion, `python checks/compare_truth.py <out>/timeline.csv fresh_case_onboard/_answer_key/messy_truth.csv` must print 6/6 PASS.
- `validation.md` V1-V10 on every real conversion: mapping complete, share of rejected rows (> 10% = FAIL), duplicates, award date before letting, currency conversion, outcome mix / win-rate plausibility, amount scale, bidder counts, enough history for three periods (>= 60 resolved bids, >= 10 wins), dates inside the shipped market data.

## Failure handling

- **V1 FAIL (unmapped field):** the file lacks a required field. Ask the user for it; do not guess an outcome or date.
- **V2 FAIL (> 10% rejected):** usually a wrong `dayfirst`/`decimal_comma` or a missing outcome word; read `rejects.csv`.
- **Non-USD tender currency:** amounts in EUR, GBP, CHF, JPY and other ECB currencies are converted to USD with the ECB fixing on (or last before) the letting date. Currencies the ECB does not publish are rejected.
- **`run_thirds.py` FAIL:** too few resolved bids or wins per third for the logistic fit; use `--pool-public` or report that the history is too short.
- **Missing dependency:** `pandas`, `numpy`, `matplotlib`; `openpyxl` for Excel input.

## Limitations

- The model was built on the TxDOT schema (US highway tenders, USD). Other tender markets map onto it, but features like `project_type == "Maintenance"` only carry meaning if the company uses comparable categories.
- A company usually knows only its own bid rows. The bidder count therefore comes from its `n_bidders` column; the hedge skill's loader still counts rows per contract, so for a direct hedge run either keep the `--pool-public` setting or add competitor counts to that loader (future work).
- `bid_rank` / `low_bidder_flag` are left blank on purpose: TenderFX treats the outcome as unknown until award.
- The scripts do not read PDFs or emails directly; the agent transcribes them (step 2), and the transcription is the step a human should spot-check.

## Attribution

Part of the TenderFX course project (MIT, see repository `LICENSE`). Re-uses the unchanged thirds pipeline `skill/tenderfx-hedge/scripts/winprob_model.py` and its ECB reference-rate file. Built with substantial AI assistance in WorkSwarm; see https://github.com/openJiuwen-ai/jiuwenswarm.
