# Technical report: Detroit 911 Text-to-SQL agent

## 1. Goal and data

We built a system that lets a non-technical user (police command staff, city budget office) ask questions about 911 calls in plain English or Russian and get an answer backed by SQL. Data: Detroit 911 Calls for Service, 1 Jan – 28 Jun 2016, 466,260 rows and 20 columns (call number, agency, priority, call code and category, address and coordinates, precinct area, responding unit, outcome, six timing columns).

**Cleaning.** We found and fixed five problems: 40 exact duplicate rows and 119 repeated call numbers (removed), 2,892 empty addresses (taken from the always-filled `location` column instead of writing "UNKNOWN ADDRESS", which earlier became the top "hotspot"), 62,328 coordinates that were (0,0) or outside Detroit (set to NULL), 552 negative time values (set to NULL), and precinct codes stored as floats. 466,101 calls remain.

## 2. Database design

![ER diagram](er_diagram.png)

Eight tables in 3NF (details in `ER_audit.md`):
- `emergency_calls` is the fact table (466,101 rows).
- `locations` (113,013) and `incident_addresses` (56,494) describe where; one address can have several geocoded points and precinct areas.
- `dispatch_shifts` (4,286) is a date + hour dimension. Day of week and shift are calculated in queries, because they depend on only part of the key.
- `call_types` (293) holds `call_code → category`, a transitive dependency that would break 3NF in the fact table.
- `response_metrics` (1:1) and `call_dispositions` (1:0..1) hold timings and outcomes; `responding_units` (1,749) holds patrol units.

All keys are created in the database by `sql/01_schema.sql` (8 primary keys, 7 foreign keys, 6 unique keys, indexes on priority, agency, precinct, category, disposition). The data is appended into these tables, so pandas does not recreate them without keys. Notebook 01 checks this through `information_schema` and verifies there are no orphan rows.

**Views and procedures** (`sql/02_views_procedures.sql`): one per business problem (`v_response_by_precinct` + `sp_slowest_areas`, `v_calls_by_hour_weekday` + `sp_hourly_load`, `v_outcome_by_category` + `sp_category_outcomes`, `v_repeat_addresses` + `sp_hotspots`) plus a general `vw_call_summary` and `sp_get_category_performance`.

## 3. Business findings

- **BP1, response speed.** Priority 1 calls wait 15.2 min on average, priority 2 49.0 min, priority 3 71.7 min. The difference is almost all dispatch waiting (4.1 vs 37.0 vs 59.5 min); travel is about 10 min for every level. So the bottleneck is free patrol cars, not distance. The slowest areas for priority 1 are 412, 411 and 405 (precinct 4, 20–21 min).
- **BP2, demand.** Calls peak at 16:00 (28,499 in six months) and are lowest at 06:00 (8,546). Saturday is the busiest day for citizen calls.
- **BP3, wasted effort.** 45% of calls are PRANK/OTHER, 41% of calls have no recorded outcome or unit, and "NO PROBLEM FOUND" is the most common outcome.
- **BP4, repeat addresses.** 11000 MANNING ST produced 2,261 citizen calls (plus 960 under a spelling variant), 3000 E GRAND BLVD 1,616.

## 4. The agent

Pipeline (`rag_agent.py`): question → **Chroma** (26 table/column notes + exact category and outcome values read from the database, and 15 question → SQL examples in a second collection) → prompt with all table notes, the 8 most relevant column notes and the 3 most similar examples → **Gemini** (`gemini-3.5-flash-lite`, temperature 0) writes one MySQL query → safety check → **MySQL** → if MySQL returns an error, the error is sent back to Gemini once → Gemini writes a 2–3 sentence answer in the language of the question.

Key decisions:
- The column notes explain things the model cannot guess: priority 10–19 means "priority 1", officer-initiated calls have no response time, 0 minutes means "step did not happen", date lives in `dispatch_shifts`.
- **Safety:** one statement only, it must start with SELECT, WITH or CALL, and must not contain DROP/DELETE/UPDATE/INSERT/ALTER/… or INTO OUTFILE. WITH is allowed because the model often writes CTEs for "top N and their most common X" questions; the first version blocked such a correct query. A read-only MySQL user (`sql/03_readonly_user.sql`) is a second layer.
- Procedures are executed through the raw DB cursor because `CALL` returns several result sets.

## 5. Testing

24 questions with hand-written gold SQL and expected answers (`testing/expected_results.md`): 15 that are also examples in Chroma and 9 hold-out questions the agent never saw (one needs a CTE, one is in Russian, one is the priority-1 question that used to return nothing). A test passes when the agent's numbers equal the gold numbers.

| Set | Correct |
|---|---|
| Examples (q01–q15) | 14 / 15 (93%) |
| Hold-out (h01–h09) | 7 / 9 (78%) |
| **Total** | **21 / 24** |

Failed: q05 (busiest weekday), h04 (priority 2 weekend vs weekday), h06 (units with longest travel time). In all three the SQL ran without errors but the agent interpreted the question differently from the gold query (different filters). All 6 demo questions returned data, including the CTE question and the Russian one. Gemini returned a transient 503 'high demand' error during the first run; we added retries with exponential backoff (10, 20, 40… s).

Safety test: DELETE, DROP, `SELECT …; DROP …`, `WITH … DELETE` and `INTO OUTFILE` are all blocked; SELECT, WITH and CALL pass.

## 6. Limitations

- Examples q01–q15 are in Chroma, so they test retrieval more than generation; the hold-out set is the honest score.
- Some addresses are written in two ways ('11000 MANNING ST' / '11000 MANNING S'); we did not merge them.
- Categories 'TS' and 'T' both mean traffic stop; numeric categories ('93' = prisoner transport) are kept as in the source.
- 16% of calls have no precinct area and 13% no valid coordinates.
- Only six months of 2016.
