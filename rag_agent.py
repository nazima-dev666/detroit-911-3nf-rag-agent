"""Text-to-SQL agent for the Detroit 911 database: Chroma schema RAG + Gemini + MySQL.
Used by both 02_text_to_sql_rag_agent.ipynb and app.py, so the notebook and the app behave the same."""
import json
import os
import re
from pathlib import Path

import chromadb
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

DB_URL = (
    f"mysql+mysqlconnector://{os.getenv('MYSQL_USER', 'root')}:{os.getenv('MYSQL_PASSWORD', '')}"
    f"@{os.getenv('MYSQL_HOST', 'localhost')}:{os.getenv('MYSQL_PORT', '3306')}/{os.getenv('MYSQL_DATABASE', 'detroit_911_db')}"
)
MODEL_ID = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
CHROMA_PATH = str(ROOT / "chroma_detroit_911_rag")


def get_engine():
    return create_engine(DB_URL)


def run_query(sql, engine):
    """Run one read query and return a DataFrame.
    Works for SELECT, WITH ... SELECT and CALL (a procedure returns several result sets,
    which pandas.read_sql cannot handle: 'Commands out of sync')."""
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute(sql)
        cols = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchall() if cols else []
        try:                                    # drain the extra result sets of CALL
            while cur.nextset():
                if cur.description:
                    cur.fetchall()
        except Exception:
            pass
        cur.close()
        raw.rollback()                          # read-only: never commit anything
        return pd.DataFrame(rows, columns=cols)
    finally:
        raw.close()


def get_llm():
    from google import genai
    return genai.Client(api_key=os.getenv("GEMINI_API_KEY"))


# ---------- 1. Indexing (run once, re-run after changing the JSON files) ----------
def build_index(engine, rag_dir=ROOT / "rag"):
    """Load table/column descriptions and question->SQL examples into two Chroma collections."""
    client = chromadb.PersistentClient(path=CHROMA_PATH)
    schema = client.get_or_create_collection("detroit_911_schema_docs")
    examples = client.get_or_create_collection("detroit_911_sql_examples")

    docs = json.loads((Path(rag_dir) / "schema_descriptions.json").read_text(encoding="utf-8"))
    # Exact category and disposition values straight from the database, so the LLM spells them right
    with engine.connect() as conn:
        cats = [r[0] for r in conn.execute(text("SELECT DISTINCT category FROM call_types ORDER BY 1"))]
        disp = [r[0] for r in conn.execute(text(
            "SELECT DISTINCT disposition FROM call_dispositions WHERE disposition IS NOT NULL ORDER BY 1"))]
    docs.append({"id": "values_category", "table": "call_types", "type": "values",
                 "text": "All valid values of call_types.category: " + ", ".join(f"'{c}'" for c in cats)})
    docs.append({"id": "values_disposition", "table": "call_dispositions", "type": "values",
                 "text": "All valid values of call_dispositions.disposition: " + ", ".join(f"'{d}'" for d in disp)})
    schema.upsert(ids=[d["id"] for d in docs], documents=[d["text"] for d in docs],
                  metadatas=[{"table": d["table"], "type": d["type"]} for d in docs])

    ex = json.loads((Path(rag_dir) / "sql_examples.json").read_text(encoding="utf-8"))
    examples.upsert(ids=[e["id"] for e in ex], documents=[e["question"] for e in ex],
                    metadatas=[{"sql": e["sql"], "business_problem": e["business_problem"]} for e in ex])
    return schema.count(), examples.count()


# ---------- 2. Retrieval ----------
def retrieve_context(question, n_docs=8, n_examples=3):
    client = chromadb.PersistentClient(path=CHROMA_PATH)
    schema = client.get_collection("detroit_911_schema_docs")
    examples = client.get_collection("detroit_911_sql_examples")
    # Table-level notes are short, so every table is always given; column notes and value lists are retrieved
    tables = schema.get(where={"type": "table"})["documents"]
    d = schema.query(query_texts=[question], n_results=n_docs, where={"type": {"$ne": "table"}})
    e = examples.query(query_texts=[question], n_results=n_examples)
    schema_txt = "\n".join(f"- {t}" for t in tables + d["documents"][0])
    ex_txt = "\n\n".join(f"Question: {q}\nSQL:\n{m['sql']}" for q, m in zip(e["documents"][0], e["metadatas"][0]))
    return schema_txt, ex_txt


# ---------- 3. SQL generation ----------
def _gemini(llm, prompt, temperature, retries=5):
    """Call Gemini, waiting and retrying when Google is temporarily overloaded (503) or rate-limited (429)."""
    import time
    from google.genai import types
    for attempt in range(retries + 1):
        try:
            return llm.models.generate_content(model=MODEL_ID, contents=prompt,
                                               config=types.GenerateContentConfig(temperature=temperature)).text
        except Exception as e:
            msg = str(e)
            temporary = any(k in msg for k in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "overloaded"))
            if not temporary or attempt == retries:
                raise
            wait = 10 * 2 ** attempt                 # 10, 20, 40, 80, 160 seconds
            print(f"Gemini busy ({msg[:60]}...), retry in {wait} s")
            time.sleep(wait)


PROMPT = """You are a MySQL 8 expert for the Detroit 911 Calls for Service database (Jan-Jun 2016).
Write ONE MySQL query that answers the question. Use only tables and columns from the schema notes.

Rules:
- Return only the SQL, no explanation, no markdown fences.
- Read-only: SELECT, WITH ... SELECT, or CALL of an existing procedure.
- Date and hour live in dispatch_shifts; category lives in call_types.
- Priority 1 means priority BETWEEN 10 AND 19 (see notes).
- For response times use citizen calls (officer_initiated = 0) and tot_response_time > 0.
- Add LIMIT 20 when the query returns individual rows rather than aggregates.

Schema notes:
{schema}

Similar solved examples:
{examples}

Question: {question}
SQL:"""


def clean_sql(raw):
    sql = raw.strip()
    sql = re.sub(r"^```(?:sql)?\s*|\s*```$", "", sql, flags=re.IGNORECASE).strip()
    return sql.rstrip(";").strip()


def generate_sql(llm, question, schema_txt, ex_txt, error_hint=""):
    prompt = PROMPT.format(schema=schema_txt, examples=ex_txt, question=question)
    if error_hint:
        prompt += f"\n\nYour previous query failed with this MySQL error, fix it:\n{error_hint}\nSQL:"
    return clean_sql(_gemini(llm, prompt, 0.0))


FORBIDDEN = ["DROP", "DELETE", "UPDATE", "INSERT", "REPLACE INTO", "ALTER", "TRUNCATE", "CREATE",
             "GRANT", "REVOKE", "RENAME", "INTO OUTFILE", "INTO DUMPFILE", "LOAD_FILE", "SLEEP", "BENCHMARK"]


def is_safe_sql(sql):
    s = sql.strip().upper()
    if not s.startswith(("SELECT", "WITH", "CALL")):
        return False
    if ";" in s:                      # one statement only
        return False
    return not any(re.search(rf"\b{w}\b", s) for w in FORBIDDEN)


# ---------- 4. Full pipeline ----------
def ask(question, engine, llm, generate=generate_sql, max_retries=1):
    """question -> Chroma context -> Gemini SQL -> MySQL -> DataFrame (+ summary)."""
    schema_txt, ex_txt = retrieve_context(question)
    out = {"question": question, "schema_context": schema_txt, "examples": ex_txt}
    error = ""
    for _ in range(max_retries + 1):
        sql = generate(llm, question, schema_txt, ex_txt, error)
        out["sql"] = sql
        if not is_safe_sql(sql):
            out["error"] = "Blocked: only read-only SELECT / WITH / CALL queries are allowed."
            return out
        try:
            out["df"] = run_query(sql, engine)
            out.pop("error", None)
            return out
        except Exception as e:  # give the error back to the model once
            error = str(e).splitlines()[0][:500]
            out["error"] = f"SQL error: {error}"
    return out


def summarize(llm, question, df):
    prompt = (f"Answer the question in 2-3 sentences, in the same language as the question, "
              f"using only this SQL result.\nQuestion: {question}\nResult:\n{df.head(15).to_string(index=False)}")
    return _gemini(llm, prompt, 0.2).strip()


# ---------- 5. Testing: compare the agent with hand-written gold SQL ----------
def _same_result(a, b):
    """Same numbers in the same shape, ignoring column names and row order."""
    if a.shape != b.shape:
        return False
    norm = lambda df: sorted(tuple(str(round(float(v), 1)) if _isnum(v) else str(v) for v in r)
                             for r in df.itertuples(index=False))
    return norm(a) == norm(b)


def _isnum(v):
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def evaluate(engine, llm, test_files=("rag/sql_examples.json", "testing/holdout_questions.json"), generate=generate_sql):
    rows = []
    for f in test_files:
        for t in json.loads((ROOT / f).read_text(encoding="utf-8")):
            gold = run_query(t["sql"], engine)
            r = ask(t["question"], engine, llm, generate=generate)
            ok = "df" in r and _same_result(r["df"], gold)
            rows.append({"set": Path(f).stem, "id": t["id"], "question": t["question"],
                         "correct": ok, "agent_sql": r.get("sql"), "error": r.get("error")})
    return pd.DataFrame(rows)
