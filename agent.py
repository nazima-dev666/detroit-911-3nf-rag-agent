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
        # No reading or writing of files or URLs, and nobody can change this setting later.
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
                       r"SLEEP|BENCHMARK|ATTACH|DETACH|COPY|EXPORT|IMPORT|INSTALL|PRAGMA|SET|REPLACE\s+INTO|"
                       r"READ_CSV\w*|READ_PARQUET|READ_JSON\w*|READ_TEXT|READ_BLOB|GLOB)\b", re.I)


def check_safe(sql: str) -> str:
    """Lets through exactly one read-only SELECT / WITH ... SELECT. Returns the cleaned query."""
    s = sql.strip().rstrip(";").strip()
    if ";" in s:
        raise ValueError("Only one statement is allowed.")
    if not re.match(r"^(SELECT|WITH|\()", s, re.I):
        raise ValueError("The agent can only read data (SELECT).")
    if FORBIDDEN.search(re.sub(r"'(?:[^'\\]|\\.|'')*'", "''", s)):   # look outside 'text values'
        raise ValueError("The query contains a forbidden command and was not run.")
    try:                                    # second check: parse the query and look at what it really is
        import sqlglot
        from sqlglot import exp
        trees = [t for t in sqlglot.parse(s, read="mysql") if t is not None]
        if len(trees) != 1 or not isinstance(trees[0], exp.Query):
            raise ValueError("The agent can only read data (SELECT).")
        if any(isinstance(n, (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command))
               for n in trees[0].walk()):
            raise ValueError("The query contains a forbidden command and was not run.")
    except ValueError:
        raise
    except Exception:
        raise ValueError("Could not read this SQL. Try rephrasing the question.")
    return s


def db_status() -> tuple[bool, str]:
    try:
        n = run_sql("SELECT COUNT(*) FROM emergency_calls").iloc[0, 0]
        return True, f"{int(n):,} calls"
    except Exception as e:
        return False, str(e)[:200]


# ---------------------------------------------------------------- Chroma RAG
_rag = None


def rag():
    """Builds the Chroma collections from the rag/ files (once)."""
    global _rag
    if _rag is not None:
        return _rag
    import chromadb
    client = chromadb.PersistentClient(path=str(BASE / "chroma_detroit_911_rag"))   # same folder as notebook 02, own collections
    schema = client.get_or_create_collection("app_schema_docs", metadata={"hnsw:space": "cosine"})
    examples = client.get_or_create_collection("app_sql_examples", metadata={"hnsw:space": "cosine"})
    d = json.load(open(BASE / "rag/schema_descriptions.json", encoding="utf-8"))
    d = [x for x in d if x["id"] != "obj_procedures"]       # the app runs SELECT/WITH only, no CALL
    e = json.load(open(BASE / "rag/sql_examples.json", encoding="utf-8"))
    if schema.count() != len(d):
        schema.upsert(ids=[x["id"] for x in d], documents=[x["text"] for x in d],
                      metadatas=[{"table": x["table"], "type": x["type"]} for x in d])
    if examples.count() != len(e):
        examples.upsert(ids=[x["id"] for x in e], documents=[x["question"] for x in e],
                        metadatas=[{"sql": x["sql"], "qid": x["id"]} for x in e])
    _rag = (schema, examples, {x["id"]: x for x in e})
    return _rag


def retrieve(question: str, k_schema: int = 10, k_examples: int = 4) -> dict:
    schema, examples, by_id = rag()
    s = schema.query(query_texts=[question], n_results=k_schema)
    x = examples.query(query_texts=[question], n_results=k_examples * 2)
    seen, ex = set(), []
    for meta, dist in zip(x["metadatas"][0], x["distances"][0]):
        if meta["qid"] in seen:
            continue
        seen.add(meta["qid"])
        ex.append({"qid": meta["qid"], "question": by_id[meta["qid"]]["question"],
                   "sql": meta["sql"], "distance": dist})
    return {"schema": s["documents"][0], "schema_ids": s["ids"][0], "examples": ex[:k_examples]}


# ---------------------------------------------------------------- Gemini
_client = None


def gemini(prompt: str, json_mode: bool = False) -> str:
    global _client, GEMINI_MODEL
    from google import genai
    from google.genai import types
    if _client is None:
        _client = genai.Client(api_key=GEMINI_KEY, http_options=types.HttpOptions(timeout=40_000))  # ms
    cfg = types.GenerateContentConfig(temperature=0,
                                      response_mime_type="application/json" if json_mode else "text/plain")
    last = None
    for model in [GEMINI_MODEL] + [m for m in FALLBACK_MODELS if m != GEMINI_MODEL]:
        for attempt in range(3):
            try:
                r = _client.models.generate_content(model=model, contents=prompt, config=cfg)
                GEMINI_MODEL = model
                return r.text or ""
            except Exception as e:
                last, msg = e, str(e)
                busy = any(k in msg for k in ("503", "UNAVAILABLE", "overloaded"))   # quota (429): next model at once
                if busy and attempt < 2:          # Google overloaded: wait 3, 6 s and retry
                    time.sleep(3 * 2 ** attempt)
                    continue
                break
        low = str(last).lower()
        if not any(k in low for k in ("not found", "404", "503", "unavailable", "overloaded", "429", "resource_exhausted")):
            raise last                            # any error except "model not found" goes up
    raise last


SQL_PROMPT = """You are an expert MySQL 8 analyst for the Detroit 911 calls database (Jan-Jun 2016).
Write ONE MySQL SELECT query that answers the user's question. The question may be in Russian.

Relevant schema descriptions:
{schema}

Similar solved examples:
{examples}

Rules:
- Use only tables and columns from the schema descriptions.
- Read-only: a single SELECT (or WITH ... SELECT), no semicolons inside.
- Give columns short snake_case English aliases (e.g. calls, avg_response_min, pct_calls).
- Round averages and percentages with ROUND(..., 1).
- For "top"/"most" questions add ORDER BY and LIMIT (10 by default). Never return more than 500 rows.
- Apply the filters the question asks for. Do not add extra filters the question does not need.
- For averages of a time column (intake_time, dispatch_time, travel_time, tot_response_time, time_on_scene) keep only rows where that column > 0.
- For response time questions (tot_response_time) also exclude officer_initiated = 1 calls, like the examples do.
- Priority is a two-digit code: priority 1 = priority BETWEEN 10 AND 19, priority 2 = BETWEEN 20 AND 29, and so on; priority level = FLOOR(priority / 10).
- Weekend = DAYOFWEEK(call_date) IN (1, 7). Day names: DAYNAME(call_date). Month: DATE_FORMAT(call_date, '%Y-%m').
- Text values in the data are UPPER CASE (category, disposition, address).
- If the question cannot be answered from this database, return: SELECT 'This question cannot be answered from the Detroit 911 data' AS answer
{error_note}
User question: {question}

Return only the SQL, no explanation, no markdown."""


def generate_sql(question: str, ctx: dict, error_note: str = "") -> str:
    """Gets the question and the context found in Chroma, returns one SQL string."""
    examples = "\n\n".join(f"Q: {e['question']}\nSQL: {e['sql']}" for e in ctx["examples"])
    prompt = SQL_PROMPT.format(schema="\n".join("- " + d for d in ctx["schema"]),
                               examples=examples, question=question, error_note=error_note)
    return clean_sql(gemini(prompt))


def clean_sql(text: str) -> str:
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, re.S | re.I)
    sql = (m.group(1) if m else text).strip()
    return sql.rstrip(";").strip()


EXPLAIN_PROMPT = """You assist the management of the Detroit 911 service. A user asked a question and the agent ran SQL.
Question: {question}
SQL:
{sql}
Result (first rows, total rows: {n}):
{rows}

Return JSON with two fields, written in the same language as the question:
"summary": a direct answer in 1-3 sentences with the key numbers and, if useful, one practical takeaway for planning (shifts, cars, precincts). No markdown headings.
"explanation": the SQL explained in plain words for someone who does not know SQL: 3-6 short points, each on a new line starting with "• ". Give each table a plain name followed by its real name in brackets."""


def explain_with_gemini(question: str, sql: str, df: pd.DataFrame) -> tuple[str, str]:
    rows = df.head(15).to_string(index=False)
    out = json.loads(gemini(EXPLAIN_PROMPT.format(question=question, sql=sql, n=len(df), rows=rows), json_mode=True))
    return out.get("summary", "").strip(), out.get("explanation", "").strip()


def friendly(e: Exception | str) -> str:
    t = str(e)
    low = t.lower()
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
FALLBACK_MAX_DISTANCE = 0.35     # Gemini down for a moment: a close verified example is better than nothing


def _use_example(a: Answer, ctx: dict, max_distance: float) -> bool:
    best = ctx["examples"][0] if ctx["examples"] else None
    if best is None or best["distance"] > max_distance:
        return False
    a.sql = best["sql"].strip().rstrip(";")
    try:
        a.df = run_sql(a.sql)
        a.error = ""
        return True
    except Exception as e:
        a.error = friendly(e)
        return False


def ask(question: str) -> Answer:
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
        note = ""
        for attempt in range(3):  # next tries: Gemini sees the database error and fixes the query
            try:
                a.sql = generate_sql(a.question, ctx, note)
            except Exception as e:          # Gemini itself failed (quota, network, key)
                gemini_down = e
                break
            try:
                a.df = run_sql(a.sql)
                a.error = ""
                break
            except Exception as e:
                a.df = None
                a.error = friendly(e)
                note = f"\nYour previous query failed.\nQuery: {a.sql}\nError: {str(e)[:500]}\nFix it.\n"
        if a.df is not None:
            try:
                a.summary, a.explanation = explain_with_gemini(a.question, a.sql, a.df)
            except Exception:
                pass
        elif gemini_down is not None:
            a.mode = "offline"
            if _use_example(a, ctx, FALLBACK_MAX_DISTANCE):
                a.note = ("Gemini did not answer right now (" + friendly(gemini_down) + "), "
                          "so this is the closest verified example from the knowledge base.")
            else:
                a.sql = ""
                a.error = friendly(gemini_down) + " Or pick a ready question on the left, they work without Gemini."
    else:
        a.mode = "offline"
        if not _use_example(a, ctx, OFFLINE_MAX_DISTANCE) and not a.error:
            a.error = ("The Gemini key is not set, so only questions close to the ready ones on the left can be answered. "
                       "Owner of the app: Streamlit → Manage app → ⋮ → Settings → Secrets, add the line "
                       "GEMINI_API_KEY = \"your key\" and press Save.")

    if a.df is not None:
        a.summary = a.summary or quick_summary(a.df)
        a.explanation = a.explanation or explain_sql(a.sql)
    a.seconds = time.time() - t0
    return a
