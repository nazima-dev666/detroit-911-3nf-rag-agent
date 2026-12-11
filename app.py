import re
import pandas as pd
import streamlit as st
import chromadb
from sqlalchemy import create_engine, text
from google import genai
from google.genai import types

st.set_page_config(page_title="Detroit 911 AI SQL Assistant", page_icon="🚓", layout="wide")

DB_USER = "root"
DB_PASSWORD = "YOUR_MYSQL_PASSWORD"
DB_HOST = "localhost"
DB_PORT = "3306"
DB_NAME = "detroit_911_db"

GEMINI_API_KEY = "GEMINI_API_KEYы"
MODEL_ID = "gemini-3.5-flash-lite"

@st.cache_resource
def init_connections():
    engine = create_engine(f"mysql+mysqlconnector://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}")
    client = genai.Client(api_key=GEMINI_API_KEY)
    chroma_client = chromadb.PersistentClient(path="./chroma_detroit_911_rag")
    collection = chroma_client.get_or_create_collection(name="detroit_911_schema_rag")
    return engine, client, collection

engine, client, collection = init_connections()

if "messages" not in st.session_state:
    st.session_state.messages = []

def retrieve_context(question, n_results=4):
    results = collection.query(query_texts=[question], n_results=n_results)
    return "\n\n".join(results["documents"][0])

def is_safe_sql(sql_query):
    cleaned = sql_query.strip().upper()
    if not (cleaned.startswith("SELECT") or cleaned.startswith("CALL")):
        return False
    forbidden = ["DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "TRUNCATE", "CREATE", "GRANT"]
    return not any(re.search(rf"\b{word}\b", cleaned) for word in forbidden)

def generate_sql(question, context):
    prompt = f"""You are a MySQL expert working with the Detroit 911 Calls database.
Use ONLY the schema and domain values provided below to write a valid MySQL query answering the user's question.
Rules:
- Return ONLY raw SQL without markdown formatting, code fences, or explanations.
- Only use SELECT or CALL statements.
- Always add LIMIT 20 if the query does not use aggregation (COUNT, AVG, SUM, GROUP BY).

Database Context:
{context}

User Question: {question}
SQL Query:"""

    response = client.models.generate_content(
        model=MODEL_ID,
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.0)
    )
    sql = response.text.strip()
    return re.sub(r"^```sql\s*|\s*```$", "", sql, flags=re.IGNORECASE).strip()

with st.sidebar:
    st.title("Detroit 911 Analytics")
    st.caption("Normalized MySQL (3NF) + Chroma RAG + Gemini")
    st.metric("Total Emergency Calls", "466,101")
    st.metric("Normalized Tables", "7 (3NF)")
    st.divider()
    st.subheader("Sample Questions")
    samples = [
        "Top 5 categories with longest average total response time at night",
        "Count of calls by shift period and weekend vs weekday",
        "Top 5 responding units by number of handled calls",
        "Top 5 street addresses with the most priority 1 calls"
    ]
    selected_sample = None
    for s in samples:
        if st.button(s, use_container_width=True):
            selected_sample = s

    st.divider()
    if st.button("Clear Chat History", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

st.title("🚓 Detroit 911 Text-to-SQL AI Agent")
st.write("Ask analytical questions in natural language (English or Russian) to query the MySQL database.")

for idx, msg in enumerate(st.session_state.messages):
    with st.chat_message(msg["role"]):
        if msg["role"] == "user":
            st.write(msg["content"])
        else:
            if msg.get("error"):
                st.error(msg["error"])
            else:
                st.write(msg["summary"])
                tab1, tab2, tab3 = st.tabs(["📊 Data & Chart", "💻 SQL Query", "🧠 RAG Context"])

                with tab1:
                    df = msg["df"]
                    col1, col2 = st.columns([1.2, 1])
                    with col1:
                        st.dataframe(df, use_container_width=True)
                        csv = df.to_csv(index=False).encode("utf-8")
                        st.download_button(
                            "📥 Download CSV",
                            data=csv,
                            file_name=f"detroit_911_result_{idx}.csv",
                            mime="text/csv",
                            key=f"dl_{idx}"
                        )
                    num_cols = df.select_dtypes(include="number").columns.tolist()
                    cat_cols = df.select_dtypes(exclude="number").columns.tolist()
                    if len(df) > 1 and len(num_cols) >= 1 and len(cat_cols) >= 1:
                        with col2:
                            chart_df = df.set_index(cat_cols[0])[num_cols[0]]
                            st.bar_chart(chart_df)

                with tab2:
                    st.code(msg["sql"], language="sql")

                with tab3:
                    st.text(msg["context"])

user_query = st.chat_input("Ask a question about Detroit 911 calls...")
question = selected_sample or user_query

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.write(question)

    with st.chat_message("assistant"):
        with st.spinner("Searching schema in ChromaDB & generating SQL..."):
            context = retrieve_context(question)
            sql_query = generate_sql(question, context)

        if not is_safe_sql(sql_query):
            err_msg = "Security Alert: Destructive or unauthorized SQL statement blocked."
            st.error(err_msg)
            st.session_state.messages.append({"role": "assistant", "error": err_msg})
        else:
            try:
                with engine.connect() as conn:
                    df_result = pd.read_sql(text(sql_query), conn)

                summary_prompt = f"""Based on the user's question and SQL result below, write a clear 2-3 sentence summary in the same language as the user's question.
Question: {question}
Result Data:
{df_result.head(10).to_string(index=False)}"""
                summary = client.models.generate_content(
                    model=MODEL_ID,
                    contents=summary_prompt,
                    config=types.GenerateContentConfig(temperature=0.2)
                )

                st.session_state.messages.append({
                    "role": "assistant",
                    "summary": summary.text.strip(),
                    "df": df_result,
                    "sql": sql_query,
                    "context": context
                })
                st.rerun()

            except Exception as e:
                err_msg = f"SQL Execution Error: {e}"
                st.error(err_msg)
                st.session_state.messages.append({"role": "assistant", "error": err_msg})