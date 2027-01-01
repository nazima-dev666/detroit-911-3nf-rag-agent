# 911 Planner: AI assistant for Detroit 911 call data

**Live app:** [open 911 Planner](https://detroit-911-3nf-rag-agent-edgfuwpftg4ilpb46f9hzk.streamlit.app/) (works in any browser, nothing to install).

911 Planner answers questions about Detroit 911 calls in plain words: where help takes longest to arrive, which hours need extra shifts, which call types and addresses come up most. It shows a short answer, a chart, a table and the SQL it used, explained step by step.

Under the hood:
- **Data:** Detroit 911 Calls for Service, January to June 2016 (466,101 calls after cleaning), stored in MySQL as a 3NF database with primary keys, foreign keys, indexes, views and stored procedures.
- **Agent:** Chroma finds the tables, columns and example queries that fit the question, Gemini writes one read-only SQL query, the database runs it.
- **Online version:** the same agent runs on a read-only copy of the database packed into `data/detroit_911.duckdb.xz` (14 MB, same 8 tables, keys and views). The agent still writes MySQL; `sqlglot` translates it to DuckDB. All 41 test queries give the same results on both. Locally, with a MySQL password in `.env`, the app uses MySQL.

## In numbers

| | |
|---|---|
| Calls after cleaning | 466,101 (8 tables in 3NF, 7 of them with 1,000+ rows) |
| Keys and indexes | 8 primary keys, 7 foreign keys, 5 unique keys, 5 extra indexes |
| Views / stored procedures | 5 / 5 |
| Business problems | 8 ([docs/business_problems.md](docs/business_problems.md)) |
| RAG notes in Chroma | 50: 8 tables, 36 columns, 6 rules |
| Question → SQL examples in Chroma | 30, each linked to a business problem |
| Tests | 41: 30 examples + 11 hold-out questions, all with gold SQL |

## Screenshots

Start page with KPI cards and ready questions:

![911 Planner start page](docs/screenshots/home.png)

The agent answers with a short summary, a chart, a table and the SQL it used:

![Answer with a chart](docs/screenshots/answer_chart.png)

![SQL explained in plain words](docs/screenshots/sql_explanation.png)

## ER diagram

Drawn by `sql/make_er_diagram.py` straight from the live database, so it always matches the schema.

![ER diagram](docs/er_diagram.png)

## Project structure

| Path | What it is |
|---|---|
| `01_data_exploration_and_etl.ipynb` | Data exploration, cleaning, split into 8 tables, load into MySQL, checks of keys, orphans and 3NF, dump |
| `02_text_to_sql_rag_agent.ipynb` | Chroma index, agent demo on the business problems, follow-up and vague questions, safety tests, test results |
| `agent.py` | The agent: Chroma RAG → Gemini → safety check → MySQL (or the DuckDB copy) → answer. Used by the notebook, the app and the tests |
| `evaluate.py` | Runs all 41 tests and writes `testing/results/` |
| `app.py`, `charts.py`, `explain.py` | 911 Planner web app (Streamlit), automatic chart choice, SQL explained in plain words |
| `sql/01_schema.sql` | Database, 8 tables, primary keys, foreign keys, unique keys and indexes |
| `sql/02_views_procedures.sql` | 5 views and 5 stored procedures |
| `sql/03_readonly_user.sql` | Optional read-only MySQL user for the agent |
| `sql/detroit_911_db_dump.zip` | Full SQL dump (structure, data, views, procedures) |
| `sql/make_er_diagram.py` | Draws `docs/er_diagram.png` from the live database (needs Graphviz) |
| `sql/make_duckdb.py`, `sql/04_duckdb_views.sql` | Build the read-only copy `data/detroit_911.duckdb.xz` for the online app |
| `rag/schema_descriptions.json` | 50 notes for Chroma: every table (8), every column (36) and 6 rules: joins, time, response time, user words, SQL, what the data does not contain |
| `rag/sql_examples.json` | 30 verified question → SQL examples with their business problem |
| `rag/app_questions.json` | The same 30 questions, grouped by business problem for the app menu |
| `testing/holdout_questions.json` | 11 hold-out questions with gold SQL (not stored in Chroma; earlier versions of the agent's rules were tuned on a larger set that included them) |
| `testing/expected_results.md` | Gold answers for all 41 questions |
| `testing/results/` | Results of the last test run |
| `docs/` | ER diagram, business problems, ER audit, technical report ([PDF](docs/technical_report.pdf)), screenshots |
| `EER-Diagram.mwb` | ER model for MySQL Workbench |

## Data

Source: Detroit 911 Calls for Service from Kaggle, originally published on the City of Detroit Open Data portal ([911 Calls For Service](https://detroitdata.org/dataset/911-calls-for-service-deprecated)). The CSV file `dpd_911_calls_for_service.csv` is 85 MB, so it is not in the repository. Download it and put it next to the notebooks.

What we cleaned (notebook 01):

| Problem | Rows | What we did |
|---|---|---|
| Exact duplicate rows | 40 | removed |
| Same `callno`, different data | 119 | kept the first one |
| Empty `incident_address` | 2,892 | took the address from `location`, which is always filled (no 'UNKNOWN ADDRESS' placeholder) |
| Coordinates (0,0) or outside the Detroit area | 62,328 | set to NULL |
| Negative times | 552 values | set to NULL |
| `precinctsca` stored as float ('612.0') | all | stored as text code '612' |
| `primary_agency` of a unit | 1,749 units | the agency the unit worked for most often |

After cleaning: **466,101 calls**. The notebook checks after loading that there are no orphan rows, no negative times, no zero coordinates, no placeholder addresses and that `call_code → category` holds for every code.

## Database (3NF)

| Table | Rows | Keys |
|---|---|---|
| emergency_calls | 466,101 | PK call_no; FK location_id, shift_id, call_code |
| response_metrics | 466,101 | PK metric_id; FK + UNIQUE call_no (1:1) |
| call_dispositions | 273,342 | PK disposition_id; FK + UNIQUE call_no (1:0..1), FK unit_id |
| locations | 113,013 | PK location_id; FK address_id |
| incident_addresses | 56,494 | PK address_id; UNIQUE address |
| dispatch_shifts | 4,286 | PK shift_id; UNIQUE (call_date, call_hour) |
| responding_units | 1,749 | PK unit_id; UNIQUE unit_code |
| call_types | 293 | PK call_code (call_code → category, needed for 3NF) |

Why this is 3NF is explained in [docs/ER_audit.md](docs/ER_audit.md).

Priority is stored as a two-digit code: **10–19 = priority 1** (most urgent), 20–29 = priority 2, and so on up to 50 = priority 5.

## Business problems

Eight problems. The first four have their own view and stored procedure:

1. **Response speed.** Are the most urgent calls answered fast enough, and where is it slowest? (`v_response_by_precinct`, `sp_slowest_areas`)
2. **Demand by time.** When is demand highest, so shifts can match it? (`v_calls_by_hour_weekday`, `sp_hourly_load`)
3. **Wasted effort.** How much police time goes to calls where nothing was needed? (`v_outcome_by_category`, `sp_category_outcomes`)
4. **Repeat addresses.** Which places call 911 again and again? (`v_repeat_addresses`, `sp_hotspots`)
5. **Units and agencies.** How is the work spread across units and agencies?
6. **Violent crime.** Where and when does it happen?
7. **Domestic violence.** How big is the problem, and how do these calls end?
8. **Traffic safety.** When do accidents happen, and how often do traffic stops end with a ticket?

Plus a general view `vw_call_summary` and the procedure `sp_get_category_performance`. Findings for all 8 are in [docs/business_problems.md](docs/business_problems.md).

## The agent

`agent.ask(question)`:

1. **Retrieval (Chroma).** All 8 table notes and 6 rules, plus the 10 column notes and the 6 solved examples closest to the question. Russian questions are translated for the search.
2. **Planning (Gemini, JSON answer).** Gemini decides what kind of question it is:
   - a data question: it writes one MySQL query; if the question is vague (for example "which area is the worst?") it picks the most useful reading and says which, and the app shows that sentence;
   - a question about the data itself ("what does priority 1 mean?"): answered from the notes, no SQL;
   - a question the data cannot answer (weather, names, other years or cities, fire department times): it says what is missing and suggests close questions it can answer;
   - a request to change data: refused.
3. **Safety check, then MySQL.** If the database returns an error, or an empty result that looks wrong, Gemini sees it and fixes the query (up to 2 times).
4. **Answer.** Gemini writes a 1–3 sentence answer and explains the SQL in plain words, in the language of the question. The app adds a chart, the table and a CSV download.

Follow-up questions work: the app passes the last two questions and their SQL, so "and for burglary?" continues the previous question. Without a Gemini key, or when Gemini is busy, the app answers questions that clearly match a verified example and explains what it cannot do.

## Agent safety

The agent runs only one read-only statement. It must start with `SELECT` or `WITH`, cannot contain `;`, and cannot contain `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, `GRANT`, `CALL`, `SET`, `INTO OUTFILE`, `LOAD_FILE`, `SLEEP`, `information_schema` and similar words. The query is also parsed with `sqlglot` and must be exactly one SELECT. A query that tries to change data is never "fixed" and retried: the agent refuses. As a second layer the agent can connect with the read-only user from `sql/03_readonly_user.sql`; the online DuckDB copy is opened read-only with file and URL access switched off; every query has a 60 s limit and returns at most 5,000 rows.

## How to run

You need MySQL 8 (Server + Workbench), Python 3.12 or newer (3.13 recommended), and a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

**1. Get the code and install the libraries**

```bash
git clone https://github.com/<your-login>/<repo-name>.git
cd <repo-name>
python -m venv .venv
.venv\Scripts\activate          # Windows;  on macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install jupyter              # for the notebooks
```

**2. Settings.** Copy `.env.example` to a new file `.env` and write your MySQL password and Gemini key there.

**3. Database.** Choose one option:

- **From the dump (fast):** unzip `sql/detroit_911_db_dump.zip` and import it with
  `mysql -u root -p < sql/detroit_911_db_dump.sql`
  (or in Workbench: Server → Data Import → Import from Self-Contained File).
- **From the CSV:** put the CSV next to the notebooks and run `01_data_exploration_and_etl.ipynb` from top to bottom. It creates the database from `sql/01_schema.sql`, loads the data and creates the views and procedures (about 2 minutes).
- **No MySQL at all:** leave `MYSQL_PASSWORD` empty. The app, the notebook 02 and the tests then use the packed copy `data/detroit_911.duckdb.xz` (same tables and data).

**4. Agent.** Run `02_text_to_sql_rag_agent.ipynb`. It builds the Chroma index (the first time Chroma downloads its small embedding model) and shows the agent at work.

**5. Web app**

```bash
python -m streamlit run app.py
```

It opens at http://localhost:8501.

**6. Tests**

```bash
python evaluate.py --gold-only     # 1 minute, no Gemini: every gold query runs
python evaluate.py                 # all 41 tests with Gemini, about 5-10 minutes on the free tier
```

## Testing

A data test passes when the agent's query returns the same numbers as our gold SQL. Column names, column order, extra columns and row order do not matter, numbers may differ by rounding (0.1), and rows tied at a LIMIT boundary may be swapped. A ranked list whose first row is the gold answer also counts for "which X has the most" questions. Notebook 02 also shows a vague question, questions outside the data and a request to delete data, which the agent refuses.

Results of the last run are in [testing/results/test_report.md](testing/results/test_report.md) and in [docs/technical_report.md](docs/technical_report.md).

## Online version (Streamlit Community Cloud)

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with GitHub, click **Create app**, pick this repository, branch `main`, file `app.py`.
2. In **Advanced settings** choose Python 3.13 and paste into **Secrets**: `GEMINI_API_KEY = "your key"`.
3. Click **Deploy**. The first start takes 3–5 minutes.

No MySQL settings are needed online: without `MYSQL_PASSWORD` the app opens the packed DuckDB copy read-only. The agent still writes MySQL; `sqlglot` translates it to DuckDB. All 41 gold queries return the same results on MySQL and on the copy.

## Secrets

The MySQL password and the Gemini key are kept only in `.env` (locally) or in Streamlit **Secrets** (online). `.env` and `.streamlit/secrets.toml` are in `.gitignore`, so they are never uploaded. The code contains no passwords or keys.
