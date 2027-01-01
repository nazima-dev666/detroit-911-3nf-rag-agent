# Business problems: Detroit 911 Calls for Service (Jan–Jun 2016)

Stakeholder: Detroit Police Department command staff and city budget office.
All numbers below come from the cleaned database (466,101 calls) and the reference SQL in `rag/sql_examples.json`.

## BP1. Are the most urgent calls answered fast enough, and where is it slowest?

**Why it matters.** For priority 1 calls (shootings, assaults in progress) every minute of waiting matters. The department needs to know which precinct areas lag behind so it can move patrol cars there.

**Questions:** q01, q02, q03, q15.

**What the data shows.** Priority 1 calls wait 15.2 minutes on average, priority 2 wait 49.0 and priority 3 wait 71.7. Almost all the difference is dispatch waiting time (4.1 vs 37.0 vs 59.5 min), not travel (about 10 min for every level), so the bottleneck is the lack of free cars, not distance. The slowest areas for priority 1 are 412, 411 and 405 (all in precinct 4, about 20–21 min). The number of priority 1 calls that waited more than 30 minutes grew from 325 in January to 606 in June.

**Suggested SQL objects:** `VIEW v_response_by_precinct`, `PROCEDURE sp_slowest_areas(IN p_priority_level INT, IN p_top INT)`.

## BP2. When is demand highest, so shifts can be staffed to match it?

**Why it matters.** Staffing the same number of officers every hour wastes money at night and leaves people waiting at peak times.

**Questions:** q04, q05, q06, q07.

**What the data shows.** Calls peak at 16:00 (28,499 calls over six months), followed by 17:00 and 18:00, and are lowest at 06:00 (8,546), more than three times fewer. Saturday is the busiest day for citizen calls (60,047), Wednesday the quietest (52,366). Assault calls peak later, at 22:00–00:00. 25.8% of all calls arrive between 22:00 and 05:59.

**Suggested SQL objects:** `VIEW v_calls_by_hour_weekday`, `PROCEDURE sp_hourly_load(IN p_category VARCHAR(100))`.

## BP3. How much police time goes to calls that turn out to need nothing?

**Why it matters.** Calls that end with "NO PROBLEM FOUND", pranks and hang ups take dispatcher and officer time away from real emergencies.

**Questions:** q08, q09, q10.

**What the data shows.** 45.4% of all calls are in the PRANK/OTHER category (hang ups, prank calls, referrals to other agencies). 68.3% of calls never had a unit dispatched. Among calls with a recorded outcome, "NO PROBLEM FOUND" is the most common result (48,190 calls); Special Attention checks end that way 83.8% of the time, disorderly person calls 31.6%.

**Suggested SQL objects:** `VIEW v_outcome_by_category`, `PROCEDURE sp_category_outcomes(IN p_category VARCHAR(100))`.

## BP4. Which places call 911 again and again?

**Why it matters.** A few addresses generate a large share of calls. Targeting them with prevention (social services, landlords, businesses) can cut repeated calls.

**Questions:** q11, q12.

**What the data shows.** 11000 MANNING ST alone produced 2,261 citizen calls in six months (plus 960 more written as "11000 MANNING S", the same place), 3000 E GRAND BLVD 1,616. Family trouble calls cluster at a few addresses such as 22100 MOROSS RD (112 calls).

**Suggested SQL objects:** `VIEW v_repeat_addresses`, `PROCEDURE sp_hotspots(IN p_category VARCHAR(100), IN p_min_calls INT)`.

## BP5 (extra). How is the workload spread across units and agencies?

**Questions:** q13, q14. The busiest units (0201, 0210) handled over 3,400 calls each with about 35 minutes on scene per call. Wayne State Police calls are 67% officer-initiated, versus 14.7% for DPD.

## Indexes that these queries rely on

`emergency_calls(priority)`, `emergency_calls(agency)`, `locations(precinct_sca)`, `call_types(category)`, `call_dispositions(disposition)`, unique `dispatch_shifts(call_date, call_hour)`, plus the indexes MySQL creates on every foreign key.
