# Detroit 911 Calls: 3NF database + Text-to-SQL agent

Final project for our Database course, by **Aike** and **Nazima**.

We took the Detroit 911 Calls for Service dataset (January to June 2016, 466,260 rows), cleaned it, and loaded it into MySQL as a database in third normal form with primary keys, foreign keys and indexes. On top of it we wrote views and stored procedures for four business problems, and then built an agent that answers questions about the data in plain English (or Russian): Chroma finds the tables, columns and example queries that fit the question, Gemini writes the SQL, and MySQL runs it.

We also made a small web app, **911 Planner**, for people who plan shifts and patrol cars in the 911 service.

**Live app:** `https://<your-app>.streamlit.app` (Streamlit Community Cloud, works in any browser, nothing to install).

The online version runs the same agent (Chroma + Gemini) on a read-only copy of our MySQL database packed into `data/detroit_911.duckdb.xz` (14 MB, same 8 tables, keys and views). The agent still writes MySQL; `sqlglot` translates it to DuckDB before it runs. All 24 test queries give the same results on both. Locally, with a MySQL password in `.env`, the app uses MySQL as before.

## Screenshots

Start page with KPI cards and ready questions:

![911 Planner start page](docs/screenshots/home.png)

The agent answers with a short summary, a chart, a table and the SQL it used:

![Answer with a chart](docs/screenshots/answer_chart.png)

![SQL explained in plain words](docs/screenshots/sql_explanation.png)

## ER diagram

![ER diagram](docs/er_diagram.png)

## Project structure

| Path | What it is |
|---|---|
| `01_data_exploration_and_etl.ipynb` | Data exploration, cleaning, split into 8 tables, load into MySQL, checks |
| `02_text_to_sql_rag_agent.ipynb` | Chroma index, agent demo on the business questions, safety tests, accuracy test |
| `rag_agent.py` | The agent used in notebook 02 |
| `app.py` | 911 Planner web app (Streamlit) |
| `agent.py`, `charts.py`, `explain.py` | The app's agent (Chroma + Gemini + MySQL), automatic chart choice, SQL explanation |
| `app_simple.py` | Our first simple Streamlit chat, kept for reference |
| `sql/01_schema.sql` | Database, 8 tables, primary keys, foreign keys, unique keys and indexes |
| `sql/02_views_procedures.sql` | 5 views and 5 stored procedures |
| `sql/03_readonly_user.sql` | Optional read-only MySQL user for the agent |
| `sql/detroit_911_db_dump.zip` | Full SQL dump (structure, data, views, procedures) |
| `data/detroit_911.duckdb.xz` | Read-only copy of the database for the online app (built by `sql/make_duckdb.py`, views in `sql/04_duckdb_views.sql`) |
| `rag/` | Table and column descriptions and 15 question/SQL examples for Chroma, ready questions for the app |
| `testing/` | 9 hold-out questions with gold SQL and the expected answers for all 24 test questions |
| `docs/` | ER diagram, business problems, ER audit, technical report, reflection, screenshots |

## Data

Source: Detroit 911 Calls for Service from Kaggle, originally published on the City of Detroit Open Data portal ([911 Calls For Service](https://detroitdata.org/dataset/911-calls-for-service-deprecated)). The CSV file `dpd_911_calls_for_service.csv` is 85 MB, so it is not in the repository. Download it and put it next to the notebooks.

What we cleaned (notebook 01):

| Problem | Rows | What we did |
|---|---|---|
| Exact duplicate rows | 40 | removed |
| Same `callno`, different data | 119 | kept the first one |
| Empty `incident_address` | 2,892 | took the address from `location`, which is always filled |
| Coordinates (0,0) or outside Detroit | 62,328 | set to NULL |
| Negative times | 552 values | set to NULL |
| `precinctsca` stored as float ('612.0') | all | stored as text code '612' |

After cleaning: **466,101 calls**.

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

1. **Response speed.** Are the most urgent calls answered fast enough, and where is it slowest? (`v_response_by_precinct`, `sp_slowest_areas`)
2. **Demand by time.** When is demand highest, so shifts can match it? (`v_calls_by_hour_weekday`, `sp_hourly_load`)
3. **Wasted effort.** How much police time goes to calls where nothing was needed? (`v_outcome_by_category`, `sp_category_outcomes`)
4. **Repeat addresses.** Which places call 911 again and again? (`v_repeat_addresses`, `sp_hotspots`)

Plus a general view `vw_call_summary` and the procedure `sp_get_category_performance`. Results are in [docs/business_problems.md](docs/business_problems.md).

## How to run

You need MySQL 8 (Server + Workbench), Python 3.10 or newer, and a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

**1. Get the code and install the libraries**

```bash
git clone https://github.com/<your-login>/<repo-name>.git
cd <repo-name>
pip install -r requirements.txt
pip install jupyter   # for the notebooks
```

**2. Settings.** Copy `.env.example` to a new file `.env` and write your MySQL password and Gemini key there.

**3. Database.** Choose one option:

- **From the dump (fast):** unzip `sql/detroit_911_db_dump.zip` and import it with
  `mysql -u root -p < sql/detroit_911_db_dump.sql`
  (or in Workbench: Server → Data Import → Import from Self-Contained File).
- **From the CSV:** put the CSV next to the notebooks and run `01_data_exploration_and_etl.ipynb` from top to bottom. It creates the database from `sql/01_schema.sql`, loads the data and creates the views and procedures (about 5 minutes).

**4. Agent.** Run `02_text_to_sql_rag_agent.ipynb`. It builds the Chroma index and tests the agent.

**5. Web app**

```bash
python -m streamlit run app.py
```

It opens at http://localhost:8501. Without a Gemini key (or without internet) the app still answers the ready questions from the verified example SQL.

## Online version (Streamlit Community Cloud)

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with GitHub, click **Create app**, pick this repository, branch `main`, file `app.py`.
2. In **Advanced settings** choose Python 3.13 and paste into **Secrets**:
   ```toml
   GEMINI_API_KEY = "your key"
   ```
3. Click **Deploy**. The first start takes 3–5 minutes (libraries, unpacking the database, Chroma's embedding model).

No MySQL settings are needed online: without `MYSQL_PASSWORD` the app opens the packed DuckDB copy read-only.

## Agent safety

The agent runs only one read-only statement. It must start with `SELECT`, `WITH` or `CALL`, it cannot contain `;`, and it cannot contain `DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `TRUNCATE`, `CREATE`, `GRANT`, `INTO OUTFILE`, `LOAD_FILE`, `SLEEP` and similar words. The query is also parsed with `sqlglot` and must be exactly one SELECT. As a second layer, the agent can connect with the read-only user from `sql/03_readonly_user.sql`; the online DuckDB copy is opened read-only with file and URL access switched off.

## Testing

`evaluate()` in notebook 02 runs 24 questions through the agent and compares its result with our gold SQL: the 15 examples from Chroma and 9 hold-out questions the agent never saw (including a CTE question, a question in Russian and the priority 1 question that failed in our first version). The results are in [docs/technical_report.md](docs/technical_report.md).

## Secrets

The MySQL password and the Gemini key are kept only in `.env` (locally) or in Streamlit **Secrets** (online). `.env` and `.streamlit/secrets.toml` are in `.gitignore`, so they are never uploaded.

## Authors

- **Aike**: 3NF schema design, ER diagram and ER audit, business problems, RAG schema descriptions and question/SQL examples, agent testing, documentation
- **Nazima**: data cleaning and loading, views and stored procedures, RAG index and agent, web app
