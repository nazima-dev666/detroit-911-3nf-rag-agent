"""Streamlit chat for the Detroit 911 Text-to-SQL agent.
Run: streamlit run app.py   (MySQL must be running, .env filled in, notebook 02 run once to build Chroma)."""
import streamlit as st

import rag_agent as ra

st.set_page_config(page_title="Detroit 911 AI SQL Assistant", page_icon="🚓", layout="wide")


@st.cache_resource
def init_connections():
    return ra.get_engine(), ra.get_llm()


engine, llm = init_connections()

if "messages" not in st.session_state:
    st.session_state.messages = []

with st.sidebar:
    st.title("Detroit 911 Analytics")
    st.caption("MySQL (3NF, 8 tables) + Chroma schema RAG + Gemini")
    st.metric("Emergency calls", "466,101")
    st.metric("Tables", "8 (3NF)")
    st.divider()
    st.subheader("Sample questions")
    samples = [
        "Which 10 precinct areas have the slowest average response time for priority 1 calls?",
        "How many 911 calls are received in each hour of the day?",
        "Which call categories most often end with 'NO PROBLEM FOUND'?",
        "Which 5 addresses had the most priority 1 calls from citizens?",
        "Show the top 5 responding units and the most common disposition for calls they handled.",
        "Сколько звонков приоритета 1 было в каждом месяце?",
    ]
    selected_sample = None
    for s in samples:
        if st.button(s, width="stretch"):
            selected_sample = s
    st.divider()
    if st.button("Clear chat history", width="stretch"):
        st.session_state.messages = []
        st.rerun()

st.title("🚓 Detroit 911 Text-to-SQL AI Agent")
st.write("Ask analytical questions in natural language (English or Russian). Only read-only queries are run.")

for idx, msg in enumerate(st.session_state.messages):
    with st.chat_message(msg["role"]):
        if msg["role"] == "user":
            st.write(msg["content"])
            continue
        if msg.get("error"):
            st.error(msg["error"])
            if msg.get("sql"):
                st.code(msg["sql"], language="sql")
            continue
        st.write(msg["summary"])
        tab1, tab2, tab3 = st.tabs(["📊 Data & chart", "💻 SQL query", "🧠 RAG context"])
        with tab1:
            df = msg["df"]
            col1, col2 = st.columns([1.2, 1])
            with col1:
                st.dataframe(df, width="stretch")
                st.download_button("📥 Download CSV", data=df.to_csv(index=False).encode("utf-8"),
                                   file_name=f"detroit_911_result_{idx}.csv", mime="text/csv", key=f"dl_{idx}")
            num_cols = df.select_dtypes(include="number").columns.tolist()
            cat_cols = df.select_dtypes(exclude="number").columns.tolist()
            if len(df) > 1 and num_cols:
                with col2:
                    x = cat_cols[0] if cat_cols else df.columns[0]
                    y = [c for c in num_cols if c != x][:1] or num_cols[:1]
                    st.bar_chart(df.set_index(x)[y])
        with tab2:
            st.code(msg["sql"], language="sql")
        with tab3:
            st.text(msg["schema_context"])
            st.text(msg["examples"])

question = selected_sample or st.chat_input("Ask a question about Detroit 911 calls...")

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.spinner("Searching the schema in Chroma, generating SQL, querying MySQL..."):
        r = ra.ask(question, engine, llm)
        if "error" in r:
            st.session_state.messages.append({"role": "assistant", "error": r["error"], "sql": r.get("sql")})
        else:
            st.session_state.messages.append({
                "role": "assistant", "summary": ra.summarize(llm, question, r["df"]), "df": r["df"],
                "sql": r["sql"], "schema_context": r["schema_context"], "examples": r["examples"]})
    st.rerun()
