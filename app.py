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
from charts import calls_by_hour, make_chart
from explain import col_label, fmt

BASE = Path(__file__).resolve().parent
st.set_page_config(page_title="911 Planner", page_icon=":material/monitoring:", layout="wide")

# ------------------------------------------------------------------ style
# Colours, fonts and corners are set in .streamlit/config.toml. Here is only what the theme cannot do.
st.markdown("""
<style>
#MainMenu, footer, [data-testid="stToolbarActions"], [data-testid="stAppDeployButton"] { display: none; }
.block-container { padding-top: 3rem; max-width: 1120px; }
.head { margin-bottom: 14px; }
.head h1 { font-size: 1.9rem; line-height: 1.2; padding: 0; margin: 0 0 6px; }
.head p { color: #55606e; margin: 0; max-width: 70ch; }
.kpis { display: grid; grid-template-columns: repeat(4, 1fr); border-top: 1px solid #d9dde3; border-bottom: 1px solid #d9dde3; margin-bottom: 14px; }
.kpis > div { padding: 14px 20px 18px; border-left: 1px solid #d9dde3; }
.kpis > div:first-child { padding-left: 0; border-left: 0; }
.kpis .l, .kpis .s { color: #55606e; font-size: .875rem; }
.kpis .v { font-size: 1.75rem; line-height: 1.3; font-weight: 600; font-variant-numeric: tabular-nums; }
.kpis.auto { grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); }
[data-testid="stChatMessage"] { gap: 14px; }
.question { font-weight: 600; font-size: 1.125rem; line-height: 1.45; padding-top: 3px; }
.answer { font-size: 1.0625rem; line-height: 1.6; max-width: 75ch; margin-bottom: 8px; }
.explain { line-height: 1.65; max-width: 75ch; margin-bottom: 12px; }
.meta { color: #55606e; font-size: .875rem; }
.state { font-size: .875rem; line-height: 1.7; color: #55606e; }
.state b { color: #1c2530; font-weight: 500; }
/* ready questions are a plain list, not a stack of pills */
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton button,
.st-key-starters .stButton button { justify-content: flex-start; text-align: left; height: auto; white-space: normal; }
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton button { padding: 6px 0; min-height: 0; }
section[data-testid="stSidebar"] [data-testid="stExpanderDetails"] [data-testid="stVerticalBlock"] { gap: .35rem; }
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton button p { font-size: .875rem; line-height: 1.45; }
section[data-testid="stSidebar"] [data-testid="stExpander"] details { border: 0; border-top: 1px solid #d9dde3; border-radius: 0; }
section[data-testid="stSidebar"] [data-testid="stExpander"] summary { padding-left: 0; padding-right: 0; }
section[data-testid="stSidebar"] [data-testid="stExpanderDetails"] { padding-left: 0; padding-right: 0; }
.st-key-starters .stButton button { padding: 10px 14px; }
.st-key-starters .stButton button p { white-space: normal; line-height: 1.45; }
@media (max-width: 700px) {
  .kpis { grid-template-columns: repeat(2, 1fr); }
  .kpis > div:nth-child(odd) { padding-left: 0; border-left: 0; }
}
</style>
""", unsafe_allow_html=True)


def md_html(text: str) -> str:
    """Safely turns **bold** and line breaks into HTML."""
    t = html.escape(text or "")
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return t.replace("\n", "<br>")


# ------------------------------------------------------------------ data
EXAMPLES = json.load(open(BASE / "rag/app_questions.json", encoding="utf-8"))
GROUPS = {"staff": "Shifts and workload", "slow": "Where help is slowest",
          "types": "Call types and outcomes", "places": "Repeat-call addresses", "units": "Units and agencies",
          "violent": "Violent crime and domestic calls", "traffic": "Traffic safety",
          "precincts": "Precincts compared", "trends": "Trends over time"}
STARTERS = ["q01", "q05", "q09", "e210"]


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


@st.cache_data(ttl=3600, show_spinner=False)
def hourly():
    return agent.run_sql("""SELECT s.call_hour, COUNT(*) AS calls FROM emergency_calls c
                            JOIN dispatch_shifts s ON s.shift_id=c.shift_id
                            GROUP BY s.call_hour ORDER BY s.call_hour""")


@st.cache_data(ttl=60, show_spinner=False)
def status():
    return agent.db_status()


# ------------------------------------------------------------------ state
if "history" not in st.session_state:
    st.session_state.history = []
if "pending" not in st.session_state:
    st.session_state.pending = None


def kpi_row(cells, auto=False) -> str:
    """One row of figures. cells: (label, value, note)."""
    body = "".join(f'<div><div class="l">{html.escape(str(l))}</div><div class="v">{html.escape(str(v))}</div>'
                   f'<div class="s">{html.escape(str(s))}</div></div>' for l, v, s in cells)
    return f'<div class="kpis{" auto" if auto else ""}">{body}</div>'


def ask_later(q: str):
    st.session_state.pending = q


def question_box(key: str):
    st.chat_input("Which hours have the most calls?", key=key,
                  on_submit=lambda: ask_later(st.session_state[key]))


# ------------------------------------------------------------------ sidebar
db_ok, db_msg = status()
with st.sidebar:
    st.markdown("### Ready questions")
    for g, title in GROUPS.items():
        with st.expander(title, expanded=(g == "staff")):
            for ex in [e for e in EXAMPLES if e["group"] == g]:
                st.button(ex["question"], key="sb_" + ex["id"], type="tertiary", on_click=ask_later, args=(ex["question"],))
    st.write("")
    if st.session_state.history and st.button("Clear history", key="clear", icon=":material/delete:"):
        st.session_state.history = []
        st.rerun()
    source = "MySQL" if agent.DB_BACKEND == "mysql" else "Database"
    model = agent.GEMINI_MODEL if agent.refresh_key() else "not connected, ready questions only"
    st.markdown(f'<div class="state"><b>{source}:</b> {html.escape(db_msg) if db_ok else "not connected"}<br>'
                f'<b>Gemini:</b> {html.escape(model)}</div>', unsafe_allow_html=True)

# ------------------------------------------------------------------ header
st.markdown("""
<div class="head">
  <h1>911 Planner</h1>
  <p>Ask about Detroit 911 calls from January to June 2016 in plain words.
  You get a short answer, a chart, the table and the SQL behind it.</p>
</div>""", unsafe_allow_html=True)

if not db_ok:
    if agent.DB_BACKEND == "mysql":
        st.error(f"Could not connect to MySQL. Check the .env file (MYSQL_HOST, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DATABASE) and that the MySQL service is running.\n\n{db_msg}")
    else:
        st.error(f"Could not open the database file data/detroit_911.duckdb.xz.\n\n{db_msg}")
    st.stop()


def home():
    """Start screen: question box, key figures, calls by hour and a few questions to begin with."""
    with st.container():                # inside a container the box stays here, under the title
        question_box("ask_home")
    try:
        ov = overview()
        st.markdown(kpi_row([
            ("Total calls", fmt(int(ov["total"])), "January to June 2016"),
            ("Urgent call response", f"{ov['p1']} min", "priority 1, average"),
            ("Peak hour", f"{int(ov['peak'])}:00", "most calls"),
            ("Night calls", f"{ov['night']}%", "22:00 to 06:00"),
        ]), unsafe_allow_html=True)
        left, right = st.columns([3, 2], gap="large")
        with left:
            st.markdown("##### Calls by hour of day")
            st.plotly_chart(calls_by_hour(hourly()), width="stretch", key="home_hours", config={"displayModeBar": False})
    except Exception as e:
        st.warning(f"Could not compute the overview: {e}")
        right = st.container()
    by_id = {e["id"]: e for e in EXAMPLES}
    with right, st.container(key="starters"):
        st.markdown("##### Questions to start with")
        for qid in STARTERS:
            st.button(by_id[qid]["question"], key="st_" + qid, on_click=ask_later,
                      args=(by_id[qid]["question"],), width="stretch")


# ------------------------------------------------------------------ one answer
def render(a: agent.Answer, idx: int):
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(f'<div class="question">{html.escape(a.question)}</div>', unsafe_allow_html=True)
    with st.chat_message("assistant", avatar=":material/monitoring:"):
        if a.kind in ("info", "out_of_scope", "refuse") and a.df is None:
            st.markdown(f'<div class="answer">{md_html(a.message)}</div>', unsafe_allow_html=True)
            if a.sql:
                with st.expander("Query that was not run"):
                    st.code(a.sql, language="sql")
            return
        if a.error and a.df is None:
            st.warning(a.error, icon=":material/error:")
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
                st.markdown(kpi_row([(col_label(c), fmt(df[c].iloc[0].item()), "") for c in df.columns], auto=True),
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
                               file_name="answer_911.csv", mime="text/csv", icon=":material/download:", key=f"dl_{idx}")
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
if not st.session_state.history and not st.session_state.pending:
    home()
else:
    question_box("ask_chat")            # fixed at the bottom of the page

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
