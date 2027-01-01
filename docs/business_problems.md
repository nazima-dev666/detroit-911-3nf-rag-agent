# Business problems: Detroit 911 Calls for Service (Jan–Jun 2016)

Stakeholder: Detroit Police Department command staff and city budget office.
All numbers below come from the cleaned database (466,101 calls) and the reference SQL in `rag/sql_examples.json`.

## BP1. Are the most urgent calls answered fast enough, and where is it slowest?

**Why it matters.** For priority 1 calls (shootings, assaults in progress) every minute of waiting matters. The department needs to know which precinct areas lag behind so it can move patrol cars there.

**Questions:** q01, q02, q03, q15.

**What the data shows.** Priority 1 calls wait 15.2 minutes on average, priority 2 wait 49.0 and priority 3 wait 71.7. Almost all the difference is dispatch waiting time (4.1 vs 37.0 vs 59.5 min), not travel (about 10 min for every level), so the delay is in waiting for dispatch, not in distance. Our interpretation is that free cars are short; the data has no number of cars on shift, so it cannot prove this. The slowest areas for priority 1 are 412, 411 and 405 (all in precinct 4, about 20–21 min). The number of priority 1 calls that waited more than 30 minutes grew from 325 in January to 606 in June.

**Suggested SQL objects:** `VIEW v_response_by_precinct`, `PROCEDURE sp_slowest_areas(IN p_priority_level INT, IN p_top INT)`.

## BP2. When is demand highest, so shifts can be staffed to match it?

**Why it matters.** Staffing the same number of officers every hour wastes money at night and leaves people waiting at peak times.

**Questions:** q04, q05, q06, q07.

**What the data shows.** Calls peak at 16:00 (28,499 calls over six months), followed by 17:00 and 18:00, and are lowest at 06:00 (8,546), more than three times fewer. Saturday is the busiest day for citizen calls (60,047 in total, 2,310 per day). Tuesday is the quietest per day (2,027); Wednesday has the lowest total (52,366) only because the period has 25 Wednesdays and 26 Tuesdays. Assault calls peak later, at 22:00–00:00. 25.8% of all calls arrive between 22:00 and 05:59.

**Suggested SQL objects:** `VIEW v_calls_by_hour_weekday`, `PROCEDURE sp_hourly_load(IN p_category VARCHAR(100))`.

## BP3. How much police time goes to calls that turn out to need nothing?

**Why it matters.** Calls that end with "NO PROBLEM FOUND", pranks and hang ups take dispatcher and officer time away from real emergencies.

**Questions:** q08, q09, q10, q16.

**What the data shows.** 45.4% of all calls are in the PRANK/OTHER category (hang ups, prank calls, referrals to other agencies). 68.3% of calls never had a unit dispatched. Among calls with a recorded outcome, "NO PROBLEM FOUND" is the most common result (48,190 calls); Special Attention checks end that way 83.8% of the time, disorderly person calls 31.6%. Police spent 12,484 hours on scene at calls where no problem was found (about 16 minutes per call).

**Suggested SQL objects:** `VIEW v_outcome_by_category`, `PROCEDURE sp_category_outcomes(IN p_category VARCHAR(100))`.

## BP4. Which places call 911 again and again?

**Why it matters.** A few addresses generate a large share of calls. Targeting them with prevention (social services, landlords, businesses) can cut repeated calls.

**Questions:** q11, q12, q17.

**What the data shows.** 11000 MANNING ST alone produced 2,261 citizen calls in six months (plus 960 more written as "11000 MANNING S", the same place), 3000 E GRAND BLVD 1,616. 501 addresses called at least 100 times in six months. Family trouble calls cluster at a few addresses such as 22100 MOROSS RD (112 calls).

**Suggested SQL objects:** `VIEW v_repeat_addresses`, `PROCEDURE sp_hotspots(IN p_category VARCHAR(100), IN p_min_calls INT)`.

## BP5. How is the workload spread across units and agencies?

**Why it matters.** If a few units carry most of the work, the department can move cars or shifts to help them.

**Questions:** q13, q14, q18.

**What the data shows.** The busiest units (0201, 0210) handled over 3,400 calls each with about 35 minutes on scene per call. Wayne State Police calls are 67% officer-initiated, versus 14.7% for DPD. Unit 0610 made the most arrests (85).

## BP6. Where and when does violent crime happen?

**Why it matters.** Assaults, robberies, sexual assaults and shootings need the fastest response and targeted patrols.

**What the data shows.** Violent calls (ASSAULT, ROBBERY, RAPE or a shooting in the description) grew from 3,437 in January to 4,993 in May and 4,724 in June. Shootings peak late in the evening (22:00: 687 calls, 23:00: 648, midnight: 643) and cluster in precinct 9 (areas 907, 906, 902 have the most shooting calls).

Robbery calls are answered faster than assault calls: 18.8 against 32.4 minutes on average.

**Questions:** q19, q20, q21, q22.

## BP7. How big is the domestic violence problem?

**Why it matters.** Family trouble calls are the second largest group of real incidents and repeat at the same homes.

**What the data shows.** 33,496 family trouble calls (7.2% of all calls). They are most common on Sunday (5,705) and Saturday (5,305). Only 4.6% of family trouble calls with an outcome end in an arrest, and 347 addresses had 10 or more family trouble calls in six months, a clear list for prevention work.

**Questions:** q23, q24, q25, q26 (and q12 in BP4).

## BP8. Traffic safety: accidents and traffic stops

**Why it matters.** Crashes take patrol time, and traffic stops are the main officer-initiated activity.

**What the data shows.** Accident calls grew from 2,227 in January to 3,228 in May; they peak at 16:00–17:00, the evening rush hour. 3,235 accident calls mention injuries. 58.5% of traffic stops with an outcome end with a ticket.

**Questions:** q27, q28, q29, q30.

## Coverage

Every question/SQL example in `rag/sql_examples.json` has a `business_problem` field (BP1–BP8): 4 questions for BP1, BP2, BP3, BP6, BP7 and BP8, 3 for BP4 and BP5. The 11 hold-out questions in `testing/holdout_questions.json` also cover all 8 problems.

## Indexes that these queries rely on

`emergency_calls(priority)`, `emergency_calls(agency)`, `locations(precinct_sca)`, `call_types(category)`, `call_dispositions(disposition)`, unique `dispatch_shifts(call_date, call_hour)`, plus the indexes MySQL creates on every foreign key.
