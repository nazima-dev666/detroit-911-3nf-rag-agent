# 911 Planner: a Text-to-SQL AI Agent over a Normalized MySQL Database of Detroit 911 Calls

## Abstract

City managers who plan police shifts have years of 911 records but usually cannot write SQL. We built an agent that answers plain-language questions, in English or Russian, about 466,101 real Detroit 911 calls (January–June 2016). The data is cleaned and stored in MySQL in third normal form. The agent finds the relevant table descriptions and example queries in a Chroma vector database (schema RAG), asks Gemini to write one read-only SQL query, runs it and explains the result. Eight business problems guided the design. In our last test with Gemini, on MySQL 8.0, the agent matched the reference SQL on 41 of 41 questions, 11 of which were not stored among its examples.

## Introduction

**Data.** Detroit Police Department 911 Calls for Service is a public dataset (Kaggle, City of Detroit Open Data): 466,260 rows and 20 columns with the time, place, type, priority, responding unit, outcome and response times of each call. All rows are real; nothing was generated.

**Users and goal.** The system is for planning, not for answering emergency calls: command staff and analysts use past calls to decide where and when to add patrol cars. It answers eight business problems: (1) response speed for urgent calls, (2) demand by hour and weekday, (3) effort spent on calls that needed nothing, (4) repeat addresses, (5) workload of units and agencies, (6) violent crime, (7) domestic violence, (8) traffic safety.

## Methodology

**Cleaning.** We removed 40 exact duplicates and 119 repeated call numbers, filled 2,892 empty addresses from the `location` column, and set to NULL 62,328 coordinates that were (0,0) or outside Detroit and 552 negative times.

**Database.** The model has eight tables, all with primary keys and linked by seven foreign keys (Figure 1). `emergency_calls` is the central table. We moved `category` out of it because it depends on `call_code`, not on the call number: a transitive dependency that breaks 3NF. Weekday and shift are calculated in queries, because they depend on only part of the key (date, hour). Seven tables have from 1,749 to 466,101 rows. The eighth, `call_types`, has only 293: it is a small lookup table that we kept to preserve 3NF. Five extra indexes cover the columns used for filtering (priority, agency, precinct area, category, outcome). Five views and five stored procedures answer the first four problems and give a general summary by category.

![Figure 1. ER diagram: primary keys (PK), foreign keys (FK), unique keys (UQ), indexes (IX) and relationship types.](er_diagram.png)

**Agent.** The code is in Python (`agent.py`) and is used by the Jupyter notebook, the tests and a Streamlit web app.

1. *Retrieve.* Chroma holds 50 notes (8 tables, 36 columns, 6 rules) and 30 verified question → SQL pairs. The prompt gets all table notes and rules, plus the 10 column notes and 6 examples closest to the question.
2. *Plan.* Gemini decides whether the question can be answered from the data. If so, it writes one MySQL query and states any assumption it made; if not, it says what is missing.
3. *Check and run.* Only a single `SELECT` or `WITH` statement is allowed; `sqlglot` parses it and words such as `DROP` or `DELETE` are blocked. On a database error Gemini sees the message and corrects the query, at most twice.
4. *Answer.* The user gets a short text, a chart, a table and the SQL explained in plain words (Figure 2).

**Use of AI tools.** Gemini is part of the product. We also used an AI assistant, Claude (Anthropic), extensively. One of us wrote the first working version: the loading notebook, the agent notebook with Chroma and Gemini, and a Streamlit app. Claude then reviewed it against the project requirements and reworked and extended it: corrected the schema for 3NF and the data cleaning, added keys, indexes, views and procedures, rewrote much of the agent and the app, and prepared the RAG notes, example queries and tests. It also analysed the data for the business problems and drafted the documentation, including this report.

## Results

**Findings from the data.**

| Problem | What the data shows |
|---|---|
| 1. Response speed | Priority 1 calls take 15.2 min on average, priority 2 take 49.0. Travel is about 10 min for both; the difference is waiting for dispatch (4.1 and 37.0 min). |
| 2. Demand | The peak is 16:00 (28,499 calls in six months), the minimum 06:00 (8,546). |
| 3. Wasted effort | 45.4% of calls are in the PRANK/OTHER category. Police spent 12,484 hours on scene where no problem was found. |
| 4. Repeat addresses | 11000 Manning St alone produced 2,261 citizen calls. |
| 5. Units and agencies | The busiest units (0201, 0210) handled over 3,400 calls each. |
| 6. Violent crime | Calls grew from 3,437 in January to 4,993 in May; shootings peak from 22:00 to midnight. |
| 7. Domestic violence | 33,496 calls; 4.6% of those with an outcome ended in an arrest; 347 addresses had 10 or more. |
| 8. Traffic safety | Accidents peak at 16:00–17:00; 58.5% of traffic stops with an outcome ended with a ticket. |

For planners the first result matters most: the delay comes from waiting for dispatch, not from distance. Our interpretation is that free cars are short at busy times; the data does not contain the number of cars on shift, so this needs checking against staffing records.

![Figure 2. The web app answers a ready question: short answer and chart (left), explanation and SQL (right). Screenshot taken in the app's mode without Gemini, which runs verified examples.](screenshots/report_answer.png)

**Accuracy.** A test passes when the agent's numbers equal those of our reference SQL. Gemini (gemini-3.5-flash-lite) passed 40 of 41 tests on the first run. The failure averaged the parts of the response time over different calls; after we added one rule to the prompt and the notes, all 41 passed. Both runs used the DuckDB copy of the database that the online app uses. We then repeated the full test on MySQL 8.0.45, with both notebooks run from start to finish, and again all 41 tests passed.

| Test set | First run | After the fix | On MySQL 8.0 |
|---|---|---|---|
| Example questions (also stored in Chroma) | 29 of 30 | 30 of 30 | 30 of 30 |
| Hold-out questions (not stored in Chroma) | 11 of 11 | 11 of 11 | 11 of 11 |

**Safety.** In our tests the checks blocked every attempt to change data, chain statements, write files or read system tables.

## Conclusion

A normalized schema, short descriptions of every column and a small set of verified examples were enough for a language model to answer business questions about a real database correctly in our tests. The most useful lesson was that valid SQL can still be wrong: priority 1, for example, is stored as codes 10–19, so the notes must explain what values mean.

**Limitations.** Example questions mostly test retrieval. The hold-out set is small and not fully independent: its questions come from a larger set that we used earlier to improve the agent's rules. The data covers six months of 2016. About 16% of calls have no precinct area, and some addresses are spelled in several ways. Answers depend on Gemini and its free-tier limits. Next we would merge address variants, add a map of hotspots and write new test questions that were never used for tuning.
