# Onboarding validation - messy_bid_history.xlsx

Company: **CROSS PLUS CONSTRUCTION, LLC**

| id | check | status | detail |
|---|---|---|---|
| V1 | required fields mapped to existing columns | **PASS** | contract_id<-'Ausschreibung Nr.', letting_date<-'Datum Angebot', bid_amount<-'Angebotssumme', currency<-'Währung', outcome<-'Ergebnis', award_date<-'Entscheidungsdatum', n_bidders<-'Anzahl Bieter', estimate<-'Kostenschätzung AG', project_name<-'Projekt', project_type<-'Kategorie', county<-'Region' |
| V2 | rows converted | **WARN** | 216 of 220 data rows converted, 4 rejected (see rejects.csv), 1 blank rows skipped |
| V3 | duplicate bids | **WARN** | 1 duplicate (contract, company, letting date) rows dropped, kept first |
| V4 | award_date on/after letting_date | **PASS** | 82 award dates, all consistent |
| V5 | currencies converted to USD with ECB fixing on letting date | **PASS** | {'USD': 158, 'EUR': 57}; 0 rows without a rate |
| V6 | outcome labels plausible | **PASS** | {'LOST': 184, 'WON': 28, 'REJECTED': 2, 'CENSORED': 1}; win rate 13.2% |
| V7 | amount scale (thousands/millions mix-up) | **PASS** | median 504,768 USD; 0 rows >100x median, 0 rows <1/100 median |
| V8 | number of bidders per tender | **PASS** | present for 215/215 rows |
| V9 | enough history for T1/T2/T3 | **PASS** | 212 resolved bids, 28 wins, 87 letting days, 2024-11-07..2026-09-22 |
| V10 | letting dates covered by shipped market data | **PASS** | ECB data ends 2026-11-09; 0 lettings after that |

Summary: 8 PASS, 2 WARN, 0 FAIL