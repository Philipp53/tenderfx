# Onboarding validation - free_text_expected.csv

Company: **EXAMPLE BAU GMBH**

| id | check | status | detail |
|---|---|---|---|
| V1 | required fields mapped to existing columns | **PASS** | contract_id<-'contract_id', letting_date<-'letting_date', bid_amount<-'bid_amount', currency<-'currency', outcome<-'outcome', award_date<-'award_date', n_bidders<-'n_bidders', project_name<-'project_name' |
| V2 | rows converted | **PASS** | 5 of 5 data rows converted, 0 rejected (see rejects.csv), 0 blank rows skipped |
| V3 | duplicate bids | **PASS** | none |
| V4 | award_date on/after letting_date | **PASS** | 4 award dates, all consistent |
| V5 | currencies converted to USD with ECB fixing on letting date | **PASS** | {'USD': 4, 'EUR': 1}; 0 rows without a rate |
| V6 | outcome labels plausible | **PASS** | {'LOST': 2, 'WON': 1, 'CENSORED': 1, 'REJECTED': 1}; win rate 33.3% |
| V7 | amount scale (thousands/millions mix-up) | **PASS** | median 1,180,500 USD; 0 rows >100x median, 0 rows <1/100 median |
| V8 | number of bidders per tender | **PASS** | present for 5/5 rows |
| V9 | enough history for T1/T2/T3 | **WARN** | 3 resolved bids, 1 wins, 5 letting days, 2026-03-03..2026-04-28 - consider run_thirds.py --pool-public |
| V10 | letting dates covered by shipped market data | **PASS** | ECB data ends 2026-11-09; 0 lettings after that |

Summary: 9 PASS, 1 WARN, 0 FAIL