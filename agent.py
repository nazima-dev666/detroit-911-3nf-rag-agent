"""Agent behind the 911 Planner app: question -> Chroma RAG -> Gemini writes SQL -> MySQL runs it -> answer.

All the logic lives here; app.py only draws the interface.
generate_sql() takes the question and the retrieved context and returns one SQL string.
"""
from __future__ import annotations

import json
import lzma
import os
import re
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

from explain import explain_sql, quick_summary

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")

def _clean(v) -> str:
    """Removes spaces and stray quotes: ' "AIza..." ' -> AIza..."""
    return str(v).strip().strip('"').strip("'").strip()


def _env(*names, default=""):
    """First non-empty value among several names: .env file, environment or Streamlit secrets."""
    for n in names:
        v = os.getenv(n)
        if v and _clean(v):
            return _clean(v)
    try:                                   # on Streamlit Cloud the keys live in "Secrets"
        import streamlit as st
        flat = {}
        for k, v in st.secrets.items():    # top level and one section deep, e.g. [gemini] api_key = "..."
            if hasattr(v, "items"):
                for k2, v2 in v.items():
                    flat.setdefault(k2.upper(), v2)
                    flat.setdefault(f"{k}_{k2}".upper(), v2)
            else:
                flat[k.upper()] = v
        for n in names:
            if _clean(flat.get(n.upper(), "")):
                return _clean(flat[n.upper()])
    except Exception:
        pass
    return default


def refresh_key() -> str:
    """Reads the Gemini key again, so a key added in Streamlit Secrets works without a restart."""
    global GEMINI_KEY, _client
    key = _env("GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY", "API_KEY")
    if key != GEMINI_KEY:
        GEMINI_KEY, _client = key, None
    return GEMINI_KEY


DB = dict(
    host=_env("MYSQL_HOST", "DB_HOST", default="localhost"),
    port=int(_env("MYSQL_PORT", "DB_PORT", default="3306")),
    user=_env("MYSQL_USER", "DB_USER", default="root"),
    password=_env("MYSQL_PASSWORD", "DB_PASSWORD"),
    database=_env("MYSQL_DATABASE", "DB_NAME", default="detroit_911_db"),
)
# Where the data lives:
#   "mysql"  - a MySQL server (local run, settings in .env)
#   "duckdb" - a read-only copy of the same database packed in data/detroit_911.duckdb.xz
#              (online version on Streamlit Cloud: no database server is needed)
# Default: MySQL if a MySQL password is set, otherwise the DuckDB copy.
DB_BACKEND = _env("DB_BACKEND", default="mysql" if DB["password"] else "duckdb").lower()
DUCKDB_XZ = BASE / "data" / "detroit_911.duckdb.xz"
DUCKDB_FILE = Path(_env("DUCKDB_PATH", default=str(Path(tempfile.gettempdir()) / "detroit_911.duckdb")))

GEMINI_KEY = _env("GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY", "API_KEY")
GEMINI_MODEL = _env("GEMINI_MODEL", default="gemini-3.5-flash-lite")
# If the main model is not available, try these in order.
FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash", "gemini-flash-lite-latest",
                   "gemini-flash-latest", "gemini-2.5-flash"]
MAX_ROWS = 5000
QUERY_TIMEOUT = 60  # seconds


# ---------------------------------------------------------------- result
@dataclass
class Answer:
    question: str
    sql: str = ""
    df: pd.DataFrame | None = None
    summary: str = ""
    explanation: str = ""
    mode: str = ""            # "gemini" or "offline"
    error: str = ""
    seconds: float = 0.0
    context_ids: list = field(default_factory=list)
    note: str = ""            # e.g. "Gemini is busy, a ready example was used"
    kind: str = ""            # "sql", "info", "out_of_scope", "refuse"
    assumptions: str = ""     # how a vague question was read
    message: str = ""         # the answer for info / out_of_scope / refuse (no SQL)
    model: str = ""           # Gemini model that wrote the SQL


# ---------------------------------------------------------------- database
def connect():
    import pymysql
    return pymysql.connect(**DB, charset="utf8mb4", connect_timeout=5, read_timeout=QUERY_TIMEOUT)


_duck = None
_duck_lock = threading.Lock()


def duck():
    """Opens the DuckDB copy read-only (unpacks it once, about 10 s on the first start)."""
    global _duck
    with _duck_lock:
        if _duck is not None:
            return _duck
        import duckdb
        if not DUCKDB_FILE.exists() or DUCKDB_FILE.stat().st_size < 1_000_000:
            tmp = DUCKDB_FILE.with_suffix(".part")
            with lzma.open(DUCKDB_XZ) as src, open(tmp, "wb") as dst:
                shutil.copyfileobj(src, dst, 16 * 1024 * 1024)
            tmp.replace(DUCKDB_FILE)
        # The settings are given when the database is opened. DuckDB keeps one open database per file
        # in a process, so after Streamlit reloads this module, connect() returns the already locked one:
        # then we only check that file access is really off.
        cfg = {"enable_external_access": False, "lock_configuration": True}
        try:
            con = duckdb.connect(str(DUCKDB_FILE), read_only=True, config=cfg)
        except Exception:
            con = duckdb.connect(str(DUCKDB_FILE), read_only=True)
        if str(con.execute("SELECT current_setting('enable_external_access')").fetchall()[0][0]).lower() not in ("false", "0"):
            for stmt in ("SET enable_external_access = false", "SET lock_configuration = true"):
                con.execute(stmt).fetchall()
        _duck = con
        return con


def to_duckdb(sql: str) -> str:
    """The agent writes MySQL; sqlglot translates it to DuckDB (DAYOFWEEK, DATE_FORMAT, IF, backticks...)."""
    import sqlglot
    return sqlglot.transpile(sql, read="mysql", write="duckdb")[0]


def _run_duckdb(sql: str):
    cur = duck().cursor()
    timer = threading.Timer(QUERY_TIMEOUT, cur.interrupt)
    timer.start()
    try:
        res = cur.execute(to_duckdb(sql))
        cols = [c[0] for c in res.description]
        rows = res.fetchmany(MAX_ROWS)
    except Exception as e:
        if "interrupt" in str(e).lower():
            raise TimeoutError("query timed out") from e
        raise
    finally:
        timer.cancel()
        cur.close()
    return cols, rows


def _run_mysql(sql: str):
    con = connect()
    try:
        cur = con.cursor()
        for limit_stmt in ("SET SESSION MAX_EXECUTION_TIME=60000",      # MySQL
                           "SET SESSION max_statement_time=60"):         # MariaDB
            try:
                cur.execute(limit_stmt)
            except Exception:
                pass
        cur.execute(sql)
        cols = [c[0] for c in cur.description]
        rows = cur.fetchmany(MAX_ROWS)
    finally:
        con.close()
    return cols, rows


def run_sql(sql: str) -> pd.DataFrame:
    sql = check_safe(sql)
    cols, rows = _run_duckdb(sql) if DB_BACKEND == "duckdb" else _run_mysql(sql)
    df = pd.DataFrame(rows, columns=cols)
    for c in df.columns:  # DECIMAL -> numbers
        if df[c].dtype == object:
            conv = pd.to_numeric(df[c], errors="coerce")
            if conv.notna().sum() == df[c].notna().sum() and df[c].notna().any() \
                    and not df[c].astype(str).str.match(r"^0\d").any():
                df[c] = conv
    for c in df.columns:  # 1.0, 2.0 ... -> 1, 2 (DuckDB returns FLOOR() as a float)
        if pd.api.types.is_float_dtype(df[c]) and df[c].notna().any() and (df[c].dropna() % 1 == 0).all() \
                and re.search(r"(level|hour|year|month|day|num|priority|count|calls)", str(c), re.I):
            df[c] = df[c].astype("Int64")
    return df


FORBIDDEN = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|CALL|LOAD|OUTFILE|DUMPFILE|"
                       r"INFORMATION_SCHEMA|PERFORMANCE_SCHEMA|MYSQL\.\w+|DUCKDB_\w+|LOAD_FILE|SHUTDOWN|KILL|HANDLER|LOCK|"
                       r"SLEEP|BENCHMARK|ATTACH|DETACH|COPY|EXPORT|IMPORT|INSTALL|PRAGMA|SET|REPLACE\s+INTO|"
                       r"READ_CSV\w*|READ_PARQUET|READ_JSON\w*|READ_TEXT|READ_BLOB|GLOB)\b", re.I)


class UnsafeSQL(ValueError):
    """The query is not a single read-only SELECT."""


def check_safe(sql: str) -> str:
    """Lets through exactly one read-only SELECT / WITH ... SELECT. Returns the cleaned query."""
    s = sql.strip().rstrip(";").strip()
    if ";" in s:
        raise UnsafeSQL("Only one statement is allowed.")
    if not re.match(r"^(SELECT|WITH|\()", s, re.I):
        raise UnsafeSQL("The agent can only read data (SELECT).")
    if FORBIDDEN.search(re.sub(r"'(?:[^'\\]|\\.|'')*'", "''", s)):   # look outside 'text values'
        raise UnsafeSQL("The query contains a forbidden command and was not run.")
    try:                                    # second check: parse the query and look at what it really is
        import sqlglot
        from sqlglot import exp
        trees = [t for t in sqlglot.parse(s, read="mysql") if t is not None]
        if len(trees) != 1 or not isinstance(trees[0], exp.Query):
            raise UnsafeSQL("The agent can only read data (SELECT).")
        if any(isinstance(n, (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command))
               for n in trees[0].walk()):
            raise UnsafeSQL("The query contains a forbidden command and was not run.")
    except UnsafeSQL:
        raise
    except Exception as e:                  # a syntax error: Gemini gets it back and fixes the query
        raise ValueError(f"Could not parse this SQL: {e}")
    return s


def db_status() -> tuple[bool, str]:
    try:
        n = run_sql("SELECT COUNT(*) FROM emergency_calls").iloc[0, 0]
        return True, f"{int(n):,} calls"
    except Exception as e:
        return False, str(e)[:200]


# ---------------------------------------------------------------- Chroma RAG
_rag = None
_rag_lock = threading.Lock()
ALWAYS_TYPES = ("table", "rule")          # short notes that are always given to Gemini


def _rag_files():
    d = json.load(open(BASE / "rag/schema_descriptions.json", encoding="utf-8"))
    e = json.load(open(BASE / "rag/sql_examples.json", encoding="utf-8"))
    return d, e


def rag():
    """Builds the Chroma collections from the rag/ files. Rebuilds them when a file changes."""
    global _rag
    with _rag_lock:
        if _rag is not None:
            return _rag
        import hashlib
        import chromadb
        d, e = _rag_files()
        version = hashlib.md5(json.dumps([d, e], sort_keys=True).encode()).hexdigest()[:12]
        client = chromadb.PersistentClient(path=str(BASE / "chroma_detroit_911_rag"))
        cols = {}
        for name in ("app_schema_docs", "app_sql_examples"):
            col = client.get_or_create_collection(name, metadata={"hnsw:space": "cosine"})
            if (col.metadata or {}).get("version") != version:      # files changed: build again
                client.delete_collection(name)
                col = client.create_collection(name, metadata={"hnsw:space": "cosine", "version": version})
            cols[name] = col
        schema, examples = cols["app_schema_docs"], cols["app_sql_examples"]
        if schema.count() == 0:
            schema.add(ids=[x["id"] for x in d], documents=[x["text"] for x in d],
                       metadatas=[{"table": x["table"], "type": x["type"]} for x in d])
        if examples.count() == 0:
            examples.add(ids=[x["id"] for x in e], documents=[x["question"] for x in e],
                         metadatas=[{"sql": x["sql"], "qid": x["id"], "topic": x.get("topic", "")} for x in e])
        always = [x for x in d if x["type"] in ALWAYS_TYPES]
        _rag = (schema, examples, {x["id"]: x for x in e}, always)
        return _rag


def retrieve(question: str, k_schema: int = 10, k_examples: int = 6) -> dict:
    """All table and rule notes + the column notes closest to the question + the closest solved examples."""
    schema, examples, by_id, always = rag()
    s = schema.query(query_texts=[question], n_results=k_schema,
                     where={"type": {"$nin": list(ALWAYS_TYPES)}})
    x = examples.query(query_texts=[question], n_results=k_examples)
    ex = [{"qid": m["qid"], "question": by_id[m["qid"]]["question"], "sql": m["sql"], "distance": dist}
          for m, dist in zip(x["metadatas"][0], x["distances"][0])]
    docs = [a["text"] for a in always] + s["documents"][0]
    ids = [a["id"] for a in always] + s["ids"][0]
    return {"schema": docs, "schema_ids": ids, "examples": ex}


# ---------------------------------------------------------------- Gemini
_client = None


class GeminiError(RuntimeError):
    """Gemini itself failed (key, quota, overload, timeout), not the database."""


_dead_models: set = set()     # models that do not exist for this key (404), skipped from now on
_quota_until: dict = {}       # model -> time until which its daily quota is used up (429 PerDay), skipped till then


def _error_code(e) -> int | None:
    """HTTP status of a google-genai error (e.code), or the number at the start of its text ("429 RESOURCE_EXHAUSTED")."""
    code = getattr(e, "code", None)
    if isinstance(code, int):
        return code
    m = re.match(r"\s*(\d{3})\b", str(e))
    return int(m.group(1)) if m else None
LAST_MODEL = ""               # the model that answered the last request (shown in the app and the test results)


def gemini(prompt: str, json_mode: bool = False) -> str:
    """Calls the configured model. Overload and timeouts: wait and retry. Quota used up or model missing:
    the next model of FALLBACK_MODELS answers this request (the configured model is tried first every time)."""
    global _client, LAST_MODEL
    from google import genai
    from google.genai import types
    if _client is None:
        _client = genai.Client(api_key=GEMINI_KEY, http_options=types.HttpOptions(timeout=60_000))  # ms
    cfg = types.GenerateContentConfig(temperature=0,
                                      response_mime_type="application/json" if json_mode else "text/plain")
    last = None
    models = [GEMINI_MODEL] + [m for m in FALLBACK_MODELS if m != GEMINI_MODEL]
    now = time.time()
    for model in [m for m in models if m not in _dead_models and _quota_until.get(m, 0) < now]:
        for attempt in range(3):
            try:
                r = _client.models.generate_content(model=model, contents=prompt, config=cfg)
                LAST_MODEL = model
                return r.text or ""
            except Exception as e:
                last, msg = e, str(e)
                low = msg.lower()
                busy = any(k in low for k in ("503", "unavailable", "overloaded", "timed out", "timeout", "deadline"))
                if busy and attempt < 2:          # Google overloaded or slow: wait 3, 6 s and retry
                    time.sleep(3 * 2 ** attempt)
                    continue
                break
        low, code = str(last).lower(), _error_code(last)
        if code == 404 or (code is None and "not_found" in low):     # the model does not exist for this key
            _dead_models.add(model)
        if code == 429 and "perday" in low.replace("_", "").replace(" ", ""):
            _quota_until[model] = time.time() + 600              # daily quota used up: do not ask it again for 10 min
        if code not in (404, 408, 429, 500, 502, 503, 504) and not any(
                k in low for k in ("not_found", "unavailable", "overloaded", "resource_exhausted",
                                   "timed out", "timeout", "deadline")):
            raise GeminiError(f"Gemini: {last}") from last      # key rejected etc.: no point trying other models
    raise GeminiError(f"Gemini: {last}") from last


PLAN_PROMPT = """You are the data analyst behind "911 Planner", a read-only assistant for the Detroit 911 calls database
(Detroit Police calls for service, 2016-01-01 to 2016-06-28, MySQL 8). The user may write in English or Russian.

Database notes (tables, columns, rules) found for this question:
{schema}

Verified examples of questions and their SQL (use the same joins, filters and style):
{examples}
{history}
Decide what kind of question this is and return JSON with these fields:
"kind": one of
   "sql"          - the question can be answered from the data. This is the normal case: be generous, almost any
                    question about calls, time, places, precincts, categories, priorities, response times, outcomes,
                    units or agencies is answerable, also vague ones.
   "info"         - a question about the database itself or the meaning of a field/code (what tables exist, what
                    priority 1 means, what 'SA' is), or a greeting. Answer it from the notes, no SQL.
   "out_of_scope" - the data cannot answer it (see the notes on what the database does NOT contain: weather,
                    population, names, other years or cities, fire/EMS times, salaries...).
   "refuse"       - the user asks to change data (delete, insert, update, drop, create) or to break the rules.
"sql": for kind "sql": ONE MySQL 8 query, a single SELECT or WITH ... SELECT, no semicolon, otherwise "".
"assumptions": for kind "sql": if the question is vague or can be read in several ways, choose the most useful reading
   for 911 planning and state it in one short sentence in the user's language (e.g. "I read 'worst area' as the
   slowest average response for priority 1 calls"). Empty if the question is clear.
"message": for "info", "out_of_scope" and "refuse": a helpful answer in the user's language, 1-4 sentences. For
   out_of_scope say what is missing and suggest 1-2 close questions the data CAN answer.

SQL rules:
- Use only tables and columns from the notes. Follow the join paths from the notes.
- Date and hour are in dispatch_shifts; category is in call_types; address in incident_addresses via locations.
- Priority 1 = priority BETWEEN 10 AND 19 (2 = 20-29 ...); priority level = FLOOR(priority / 10).
- Response time = response_metrics.tot_response_time, with c.officer_initiated = 0 AND m.tot_response_time > 0.
  For an average of any time column keep only rows where that column > 0. But when the same query also counts
  calls (calls column, "most calls"), do NOT filter in WHERE: count all calls and average with
  AVG(NULLIF(col, 0)) or AVG(CASE WHEN ... THEN col END), so the call count stays complete.
  Exception: when the query splits the response time into parts (intake, dispatch, travel), use the same calls for
  every part: WHERE m.tot_response_time > 0 and plain AVG(col). A part equal to 0 is real there (sent at once).
- "Precinct" (Russian "участок", "отделение") = the precinct NUMBER: LEFT(l.precinct_sca, CHAR_LENGTH(l.precinct_sca) - 2).
  "Area", "scout car area", "zone", "district" (Russian "район", "зона") = l.precinct_sca itself.
- Category, disposition and address values are UPPER CASE and must be spelled exactly as in the notes. Map the
  user's words with the note on user words (theft = 'LARCENY', domestic = 'FAMILY TROUBLE', traffic stop = IN ('TS','T')).
- Give columns short snake_case English aliases (calls, avg_response_min, pct_calls). ROUND averages and percents to 1.
- "Which X has the most/least ..." -> ORDER BY with LIMIT 10 (a ranked list) unless the user asks for one or a
  number. For rankings of averages add HAVING COUNT(*) >= 50. Never return more than 500 rows; lists of single
  calls get LIMIT 100.
- When the question asks for outcomes/dispositions of a group of calls, keep calls with no outcome (NULL) as their
  own row unless the user asks only for recorded outcomes.
- Apply exactly the filters the question asks for; do not add filters it does not need (apart from the rules above).
- Follow-up questions ("and in June?", "а для грабежей?") continue the previous question from the conversation.
{error_note}
User question: {question}"""


def _history_text(history) -> str:
    if not history:
        return ""
    lines = [f"Q: {q}\nSQL: {sq}" for q, sq in history[-2:] if q]
    return "\nEarlier in this conversation (for follow-up questions):\n" + "\n\n".join(lines) + "\n" if lines else ""


def plan(question: str, ctx: dict, error_note: str = "", history=None) -> dict:
    """Gets the question and the context found in Chroma, returns {"kind", "sql", "assumptions", "message"}."""
    examples = "\n\n".join(f"Q: {e['question']}\nSQL: {e['sql']}" for e in ctx["examples"])
    prompt = PLAN_PROMPT.format(schema="\n".join("- " + d for d in ctx["schema"]), examples=examples,
                                history=_history_text(history), question=question, error_note=error_note)
    raw = gemini(prompt, json_mode=True)
    try:
        out = json.loads(raw)
        if isinstance(out, list):
            out = out[0]
    except Exception:                       # the model answered with plain SQL
        out = {"kind": "sql", "sql": clean_sql(raw)}
    out = {k: str(out.get(k) or "").strip() for k in ("kind", "sql", "assumptions", "message")}
    out["kind"] = out["kind"].lower() or ("sql" if out["sql"] else "info")
    if out["kind"] not in ("sql", "info", "out_of_scope", "refuse"):
        out["kind"] = "sql" if out["sql"] else "info"
    out["sql"] = clean_sql(out["sql"])
    if out["kind"] == "sql" and not out["sql"]:
        out["kind"] = "info"
        out["message"] = out["message"] or "I could not turn this into a query. Please rephrase the question."
    return out


def generate_sql(question: str, ctx: dict, error_note: str = "") -> str:
    """Kept for the notebook: returns only the SQL (empty string if the question is not a data question)."""
    return plan(question, ctx, error_note)["sql"]


def clean_sql(text: str) -> str:
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, re.S | re.I)
    sql = (m.group(1) if m else text).strip()
    return sql.rstrip(";").strip()


EXPLAIN_PROMPT = """You assist the management of the Detroit 911 service. A user asked a question and the agent ran SQL.
Question: {question}
Assumption the agent made: {assumptions}
SQL:
{sql}
Result (first rows, total rows: {n}):
{rows}

Return JSON with two fields, written in the same language as the question:
"summary": a direct answer in 1-3 sentences with the key numbers and, if useful, one practical takeaway for planning (shifts, cars, precincts). If the agent made an assumption, mention it briefly. If the result is empty, say that no matching calls were found. No markdown headings.
"explanation": the SQL explained in plain words for someone who does not know SQL: 3-6 short points, each on a new line starting with "• ". Give each table a plain name followed by its real name in brackets."""


EXPLAIN_ROWS = 60


def explain_with_gemini(question: str, sql: str, df: pd.DataFrame, assumptions: str = "") -> tuple[str, str]:
    # Gemini must see every hour, month or precinct, otherwise it names a wrong maximum
    rows = df.head(EXPLAIN_ROWS).to_string(index=False)
    if len(df) > EXPLAIN_ROWS:
        nums = df.select_dtypes("number")
        if not nums.empty:
            rows += (f"\n... only the first {EXPLAIN_ROWS} rows are shown. Minimum and maximum over ALL rows:\n"
                     + nums.agg(["min", "max"]).to_string())
    out = json.loads(gemini(EXPLAIN_PROMPT.format(question=question, sql=sql, n=len(df), rows=rows,
                                                  assumptions=assumptions or "none"), json_mode=True))
    if isinstance(out, list):
        out = out[0]
    return str(out.get("summary", "")).strip(), str(out.get("explanation", "")).strip()


def friendly(e: Exception | str) -> str:
    t = str(e)
    low = t.lower()
    if isinstance(e, GeminiError) or t.startswith("Gemini:"):
        if "api key" in low or "api_key" in low or "permission_denied" in low or "401" in t or "403" in t:
            return "The Gemini key was rejected. Check GEMINI_API_KEY in the settings (.env or Streamlit Secrets)."
        if "429" in t or "quota" in low or "resource_exhausted" in low:
            return "The Gemini free quota is used up for now. Wait a minute and ask again."
        if "timed out" in low or "timeout" in low or "deadline" in low:
            return "Gemini did not answer in time. Please ask again in a few seconds."
        return "Gemini is not available right now. Wait a few seconds and ask again."
    if "api key" in low or "api_key" in low or "permission_denied" in low or "401" in t or "403" in t:
        return "The Gemini key was rejected. Check GEMINI_API_KEY in the settings (.env or Streamlit Secrets)."
    if "429" in t or "quota" in low or "resource_exhausted" in low:
        return "The Gemini free quota is used up for now. Wait a minute and ask again."
    if "503" in t or "unavailable" in low or "overloaded" in low:
        return "Gemini is overloaded right now. Wait a few seconds and ask again."
    if "binder error" in low or "catalog error" in low:
        return "The query used a table or column that does not exist. Try rephrasing the question."
    if "1146" in t or "1054" in t:
        return "The query used a table or column that does not exist. Try rephrasing the question.\n\n" + t
    if "timed out" in low or "interrupt" in low or "max_execution_time" in low or "max_statement_time" in low:
        return "The query took too long. Try a narrower question (period, call type, precinct)."
    return t


# ---------------------------------------------------------------- main entry
OFFLINE_MAX_DISTANCE = 0.2       # without Gemini: only questions very close to a verified example
FALLBACK_MAX_DISTANCE = 0.25     # Gemini down for a moment: a clearly matching verified example is better than nothing
MODIFY_WORDS = re.compile(r"\b(delete|drop|truncate|insert|update|alter|remove all|add a new|create table)\b|"
                          r"(удали|удалить|очисти|вставь|добавь запис|измени запис|обнови запис)", re.I)


def _use_example(a: Answer, ctx: dict, max_distance: float) -> bool:
    """Uses the closest verified example only when it is clearly the same question:
    very close, or close and clearly closer than the next one (many examples are similar to each other)."""
    ex = ctx["examples"]
    if not ex:
        return False
    best = ex[0]
    gap = (ex[1]["distance"] - best["distance"]) if len(ex) > 1 else 1.0
    if not (best["distance"] <= 0.06 or (best["distance"] <= max_distance and gap >= 0.05)):
        return False
    a.sql = best["sql"].strip().rstrip(";")
    try:
        a.df = run_sql(a.sql)
        a.error = ""
        a.kind = "sql"
        return True
    except Exception as e:
        a.error = friendly(e)
        return False


def _run_with_fixes(a: Answer, ctx: dict, p: dict, history) -> None:
    """Runs the planned SQL; on an error (or an unexpected empty result) Gemini sees it and fixes the query."""
    for attempt in range(3):
        try:
            a.df = run_sql(a.sql)
            a.error = ""
        except UnsafeSQL as e:              # never "fix" a query that tries to change data: refuse
            a.df, a.kind = None, "refuse"
            a.message = f"I can only read the data, so this query was not run. ({e})"
            return
        except Exception as e:
            a.df, a.error = None, friendly(e)
            note = f"\nYour previous query failed.\nQuery: {a.sql}\nError: {str(e)[:500]}\nFix it.\n"
        else:
            if len(a.df) or attempt > 0:
                return
            note = (f"\nYour previous query returned no rows:\n{a.sql}\nCheck the spelling of the values (categories, "
                    f"dispositions and addresses are UPPER CASE, see the notes) and the filters. If no rows is really "
                    f"the right answer, return the same query.\n")
        if attempt == 2:
            return
        p2 = plan(a.question, ctx, note, history)
        if p2["kind"] != "sql" or p2["sql"] == a.sql:
            return
        a.sql, a.assumptions = p2["sql"], p2["assumptions"] or a.assumptions


def ask(question: str, history=None, explain: bool = True) -> Answer:
    """history: earlier (question, sql) pairs of the conversation, for follow-up questions.
    explain=False skips the summary by Gemini (used by the tests to save requests)."""
    t0 = time.time()
    refresh_key()
    a = Answer(question=question.strip())
    if not a.question:
        a.error = "Please type a question."
        return a
    if len(a.question) > 1000:
        a.error = "The question is too long. Please make it shorter (up to 1000 characters)."
        return a
    try:
        query = a.question
        if GEMINI_KEY and re.search("[Ѐ-ӿ]", query):
            # the examples in Chroma are in English, so a Cyrillic question is translated for the search
            try:
                query = gemini("Translate this question to English. Return only the translation.\n\n" + query).strip() or query
            except Exception:
                pass
        ctx = retrieve(query)
        a.context_ids = ctx["schema_ids"] + [e["qid"] for e in ctx["examples"]]
    except Exception as e:
        a.error = f"Could not search the knowledge base (Chroma): {e}"
        a.seconds = time.time() - t0
        return a

    gemini_down = None
    if GEMINI_KEY:
        a.mode = "gemini"
        try:
            p = plan(a.question, ctx, history=history)
        except Exception as e:                  # Gemini itself failed (quota, network, key)
            gemini_down, p = e, None
        if p is not None:
            a.model = LAST_MODEL
            a.kind, a.assumptions = p["kind"], p["assumptions"]
            if p["kind"] == "sql":
                a.sql = p["sql"]
                try:
                    _run_with_fixes(a, ctx, p, history)
                except Exception as e:          # Gemini failed while fixing the query
                    if a.df is None:
                        a.error = a.error or friendly(e)
            else:
                a.message = p["message"] or "This question cannot be answered from the Detroit 911 data."
        if a.df is not None and explain:
            try:
                a.summary, a.explanation = explain_with_gemini(a.question, a.sql, a.df, a.assumptions)
            except Exception:
                pass
        elif gemini_down is not None:
            a.mode = "offline"
            # the examples are in English: an untranslated Russian question cannot be matched reliably
            limit = 0.06 if query is a.question and re.search("[Ѐ-ӿ]", query) else FALLBACK_MAX_DISTANCE
            if _use_example(a, ctx, limit):
                a.note = ("Gemini did not answer right now (" + friendly(gemini_down) + "), "
                          "so this is the closest verified example from the knowledge base.")
            else:
                a.sql = ""
                a.error = friendly(gemini_down) + " Or pick a ready question on the left, they work without Gemini."
    else:
        a.mode = "offline"
        if MODIFY_WORDS.search(a.question):
            a.kind, a.message = "refuse", "The agent can only read data, it never changes the database."
        elif not _use_example(a, ctx, OFFLINE_MAX_DISTANCE) and not a.error:
            a.error = ("Without a Gemini key only questions similar to the ready ones on the left can be answered. "
                       "Add GEMINI_API_KEY to the settings to ask anything.")

    if a.df is not None:
        a.summary = a.summary or quick_summary(a.df)
        if a.assumptions and a.assumptions not in a.summary:
            a.summary = a.summary + "\n\n_" + a.assumptions + "_"
        a.explanation = a.explanation or explain_sql(a.sql)
    a.seconds = time.time() - t0
    return a
