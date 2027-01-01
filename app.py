"""911 Planner: a web app that helps Detroit 911 management plan staff and cars.
Run: streamlit run app.py
"""
import html
import json
import re
from pathlib import Path

import pandas as pd
import streamlit as st

import agent
from charts import make_chart
from explain import col_label, fmt

BASE = Path(__file__).resolve().parent
st.set_page_config(page_title="911 Planner", page_icon=":material/monitoring:", layout="wide")

# ------------------------------------------------------------------ style
st.markdown("""
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
html, body, [class*="css"], .stMarkdown, button, input, textarea { font-family: 'Inter', 'Segoe UI', sans-serif !important; }
#MainMenu, footer, [data-testid="stToolbar"] { visibility: hidden; }
header[data-testid="stHeader"] { background: transparent; height: 0; }
.block-container { padding-top: 2.2rem; max-width: 1200px; }
.hero { background: #13396b; border-radius: 6px; padding: 30px 34px; color: #fff; margin-bottom: 18px; }
.hero h1 { font-size: 2.05rem; font-weight: 800; margin: 6px 0 6px; color: #fff; letter-spacing: -.02em; }
.hero p { font-size: 1.02rem; opacity: .88; margin: 0; max-width: 760px; }
.badge { display: inline-block; font-size: .74rem; font-weight: 600; letter-spacing: .06em; text-transform: uppercase;
        background: rgba(255,255,255,.14); border: 1px solid rgba(255,255,255,.25); padding: 4px 10px; border-radius: 4px; }
.kpi { background: #fff; border-radius: 6px; padding: 16px 18px; border: 1px solid #d5deea; height: 100%; }
.kpi .v { white-space: nowrap; }
@media (max-width: 1150px) { [data-testid="stColumn"]:has(.kpi) { min-width: calc(50% - 1rem); } }   /* narrow window: two rows of cards */
.kpi .l { color: #666; font-size: .82rem; font-weight: 500; }
.kpi .v { font-size: 1.65rem; font-weight: 800; color: #0b1f3a; margin-top: 2px; letter-spacing: -.02em; }
.kpi .s { color: #5d6778; font-size: .78rem; margin-top: 2px; }
.answer { background: #fff; border: 1px solid #d5deea; border-radius: 6px; padding: 16px 20px;
          font-size: 1.06rem; line-height: 1.55; margin: 4px 0 12px; }
.answer.err { border-color: #ec4647; }
.qbubble { font-weight: 700; font-size: 1.08rem; color: #0b1f3a; }
.meta { color: #5d6778; font-size: .8rem; }
.explain { background: #f3f7fd; border-radius: 6px; padding: 14px 18px; line-height: 1.7; }
.pill { display: inline-block; padding: 3px 10px; border-radius: 4px; font-size: .8rem; font-weight: 600; margin: 2px 0; }
.ok { background: #e3f6ec; color: #0a7a2a; } .warn { background: #fff4dc; color: #8a5a00; } .bad { background: #fde8e8; color: #b42318; }
section[data-testid="stSidebar"] { background: #0b1f3a; }
section[data-testid="stSidebar"] * { color: #e8eef7; }
section[data-testid="stSidebar"] .pill.ok { color: #0a7a2a; } section[data-testid="stSidebar"] .pill.warn { color: #8a5a00; }
section[data-testid="stSidebar"] .pill.bad { color: #b42318; }
section[data-testid="stSidebar"] [data-testid="stExpander"] summary { background: transparent !important; }
section[data-testid="stSidebar"] [data-testid="stExpander"] summary:hover p { color: #84b9f3; }
section[data-testid="stSidebar"] .stButton button { background: rgba(255,255,255,.06); border: 1px solid rgba(255,255,255,.12);
        color: #e8eef7; text-align: left; justify-content: flex-start; font-size: .86rem; border-radius: 4px; width: 100%; }
section[data-testid="stSidebar"] .stButton button:hover { background: rgba(37,125,224,.35); border-color: #257de0; }
section[data-testid="stSidebar"] [data-testid="stExpander"] { background: rgba(255,255,255,.03); border: 1px solid rgba(255,255,255,.1); border-radius: 6px; }
.stTabs [data-baseweb="tab"] { font-weight: 600; }
div[data-testid="stChatInput"] textarea { font-size: 1rem; }
.st-key-chips .stButton button { border-radius: 4px; border: 1px solid #d5deea; background: #fff; font-size: .9rem; }
.st-key-chips .stButton button:hover { border-color: #257de0; color: #257de0; }
</style>
""", unsafe_allow_html=True)


def md_html(text: str) -> str:
    """Safely turns **bold**, _notes_ and line breaks into HTML."""
    t = html.escape(text or "")
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?m)^_(.+)_$", r'<span class="meta">\1</span>', t)      # the agent's note on how it read the question
    return t.replace("\n", "<br>")


# ------------------------------------------------------------------ data
EXAMPLES = json.load(open(BASE / "rag/app_questions.json", encoding="utf-8"))
# one group per business problem (BP1-BP8 in docs/business_problems.md)
GROUPS = {"slow": "Where help is slowest", "staff": "Shifts and workload",
          "types": "Call types and outcomes", "places": "Repeat-call addresses", "units": "Units and agencies",
          "violent": "Violent crime", "family": "Domestic violence", "traffic": "Traffic safety"}
STARTERS = ["q04", "q01", "q05", "q09"]


@st.cache_data(ttl=3600, show_spinner=False)
def overview():
    q = {
        "total": "SELECT COUNT(*) FROM emergency_calls",
        "p1": """SELECT ROUND(AVG(m.tot_response_time),1) FROM emergency_calls c JOIN response_metrics m ON m.call_no=c.call_no
                 WHERE c.priority BETWEEN 10 AND 19 AND c.officer_initiated=0 AND m.tot_response_time>0""",
        "peak": """SELECT s.call_hour FROM emergency_calls c JOIN dispatch_shifts s ON s.shift_id=c.shift_id
                   GROUP BY s.call_hour ORDER BY COUNT(*) DESC LIMIT 1""",
        "night": """SELECT ROUND(100*SUM(s.call_hour>=22 OR s.call_hour<6)/COUNT(*),1) FROM emergency_calls c
                    JOIN dispatch_shifts s ON s.shift_id=c.shift_id""",
    }
    return {k: agent.run_sql(v).iloc[0, 0] for k, v in q.items()}


@st.cache_data(ttl=60, show_spinner=False)
def status():
    return agent.db_status()


# ------------------------------------------------------------------ state
if "history" not in st.session_state:
    st.session_state.history = []
if "pending" not in st.session_state:
    st.session_state.pending = None


def ask_later(q: str):
    st.session_state.pending = q


# ------------------------------------------------------------------ sidebar
db_ok, db_msg = status()
with st.sidebar:
    st.markdown("## 911 Planner")
    st.caption("AI assistant for Detroit 911 management and analysts")
    st.markdown(f'<span class="pill {"ok" if db_ok else "bad"}">{("● MySQL: " if agent.DB_BACKEND == "mysql" else "● Database: ") + db_msg if db_ok else "● Database not connected"}</span>',
                unsafe_allow_html=True)
    if agent.refresh_key():
        st.markdown(f'<span class="pill ok">● Gemini: {html.escape(agent.GEMINI_MODEL)}</span>', unsafe_allow_html=True)
    else:
        st.markdown('<span class="pill warn">● Offline mode (no Gemini)</span>', unsafe_allow_html=True)
    st.markdown("#### Ready questions")
    for g, title in GROUPS.items():
        with st.expander(title, expanded=(g == "slow")):
            for ex in [e for e in EXAMPLES if e["group"] == g]:
                st.button(ex["question"], key="sb_" + ex["id"], on_click=ask_later, args=(ex["question"],))
    st.divider()
    if st.button("Clear history", key="clear"):
        st.session_state.history = []
        st.rerun()

# ------------------------------------------------------------------ header
st.markdown("""
<div class="hero">
  <span class="badge">AI · SQL · RAG — Detroit, Jan–Jun 2016</span>
  <h1>911 Planner</h1>
  <p>Ask in plain words: where help takes longest to arrive, which hours need extra shifts,
  which call types are growing. The agent writes the SQL, gets the data and shows the answer, a table and a chart.</p>
</div>""", unsafe_allow_html=True)

if not db_ok:
    if agent.DB_BACKEND == "mysql":
        st.error(f"Could not connect to MySQL. Check the .env file (MYSQL_HOST, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DATABASE) and that the MySQL service is running.\n\n{db_msg}")
    else:
        st.error(f"Could not open the database file data/detroit_911.duckdb.xz.\n\n{db_msg}")
    st.stop()

try:
    ov = overview()
    cards = [
        ("Total calls", fmt(int(ov["total"])), "January – June 2016"),
        ("Urgent call response", f"{ov['p1']} min", "priority 1, average"),
        ("Peak hour", f"{int(ov['peak'])}:00", "most calls"),
        ("Night calls", f"{ov['night']}%", "22:00 to 06:00"),
    ]
    for col, (l, v, s) in zip(st.columns(4), cards):
        col.markdown(f'<div class="kpi"><div class="l">{l}</div><div class="v">{v}</div><div class="s">{s}</div></div>',
                     unsafe_allow_html=True)
except Exception as e:
    st.warning(f"Could not compute the overview: {e}")

st.write("")


# ------------------------------------------------------------------ one answer
def render(a: agent.Answer, idx: int):
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(f'<div class="qbubble">{html.escape(a.question)}</div>', unsafe_allow_html=True)
    with st.chat_message("assistant", avatar=":material/monitoring:"):
        if a.kind in ("info", "out_of_scope", "refuse") and a.df is None:
            st.markdown(f'<div class="answer">{md_html(a.message)}</div>', unsafe_allow_html=True)
            if a.sql:
                with st.expander("Query that was not run"):
                    st.code(a.sql, language="sql")
            return
        if a.error and a.df is None:
            st.markdown(f'<div class="answer err">{md_html(a.error)}</div>', unsafe_allow_html=True)
            if a.sql:
                with st.expander("Query that failed"):
                    st.code(a.sql, language="sql")
            return
        if getattr(a, "note", ""):
            st.caption(a.note)
        st.markdown(f'<div class="answer">{md_html(a.summary)}</div>', unsafe_allow_html=True)
        df = a.df
        kind, fig = make_chart(df, a.sql)
        t_chart, t_table, t_how = st.tabs(["Chart", "Table", "How we got this"])
        with t_chart:
            if kind == "kpi":
                cols = st.columns(min(len(df.columns), 4))
                for c, col in zip(df.columns, cols):
                    col.markdown(f'<div class="kpi"><div class="l">{col_label(c)}</div><div class="v">{fmt(df[c].iloc[0].item())}</div></div>',
                                 unsafe_allow_html=True)
            elif fig is not None:
                st.plotly_chart(fig, width="stretch", key=f"fig_{idx}",
                                config={"displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "select2d"]})
            else:
                st.info("No chart needed for this answer, see the table.")
        with t_table:
            show = df.rename(columns={c: col_label(c) for c in df.columns})
            st.dataframe(show, width="stretch", hide_index=True)
            st.download_button("Download CSV", df.to_csv(index=False).encode("utf-8-sig"),
                               file_name="answer_911.csv", mime="text/csv", key=f"dl_{idx}")
        with t_how:
            st.markdown("**What the query does, in plain words**")
            st.markdown(f'<div class="explain">{md_html(a.explanation)}</div>', unsafe_allow_html=True)
            st.markdown("**SQL written by the agent**")
            st.code(a.sql, language="sql")
            mode = "Gemini + RAG" if a.mode == "gemini" else "offline mode: verified example from the knowledge base"
            n_schema = len([c for c in a.context_ids if not re.match(r"^[qe]\d+$", c)])
            ex_ids = [c for c in a.context_ids if re.match(r"^[qe]\d+$", c)]
            st.markdown(f'<div class="meta">Mode: {mode} · rows: {len(df)} · time: {a.seconds:.1f} s · '
                        f'from Chroma: {n_schema} schema notes and examples {", ".join(ex_ids)}</div>',
                        unsafe_allow_html=True)


# ------------------------------------------------------------------ feed
typed = st.chat_input("Ask, for example: which hours have the most calls?")
if typed:
    st.session_state.pending = typed
if not st.session_state.history and not st.session_state.pending:
    st.markdown("##### Where to start")
    cols = st.container(key="chips").columns(2)
    by_id = {e["id"]: e for e in EXAMPLES}
    for i, qid in enumerate(STARTERS):
        cols[i % 2].button(by_id[qid]["question"], key="st_" + qid, on_click=ask_later,
                           args=(by_id[qid]["question"],), width="stretch")

for i, a in enumerate(st.session_state.history):
    render(a, i)

q = st.session_state.pending
if q:
    st.session_state.pending = None
    with st.spinner("Finding similar examples, writing SQL and counting…"):
        try:
            past = [(h.question, h.sql) for h in st.session_state.history if h.sql][-2:]
            ans = agent.ask(q, history=past)
        except Exception as e:          # never show a raw traceback to the user
            ans = agent.Answer(question=q, error=agent.friendly(e))
    st.session_state.history.append(ans)
    render(ans, len(st.session_state.history) - 1)
