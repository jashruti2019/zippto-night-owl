"""Zippto Night Owl on Streamlit: the dashboard (docs/index.html) and an ask-the-data chat."""

from pathlib import Path
import streamlit as st

try:
    import streamlit.components.v1 as components
except ImportError:
    components = None
from ask_data import SCHEMA, ask, connect
from ask_view import CSS, EXAMPLES, card, hero

ROOT = Path(__file__).parent
st.set_page_config(page_title="Zippto Night Owl", layout="wide")


@st.cache_data
def dashboard_html():
    return (ROOT / "docs/index.html").read_text(encoding="utf-8")


@st.cache_resource(show_spinner="Loading 316,981 clean orders…")
def database():
    return connect(ROOT / "data/orders_clean.csv.gz", ROOT / "data/users.csv.gz")


def secret(name):
    try:
        return st.secrets[name]
    except Exception:
        return None


def answer(q):
    try:
        return ask(database(), q, secret("LLM_API_KEY"), secret("LLM_BASE_URL"), secret("LLM_MODEL"))
    except Exception:
        note = "Try naming a number and a breakdown, such as “AOV by city”."
        return dict(sql=None, table=None, note=note)


st.markdown(CSS, unsafe_allow_html=True)
tab1, tab2 = st.tabs(["Dashboard", "Ask the data"])
with tab1:
    if hasattr(st, "iframe"):
        st.iframe(dashboard_html(), height=3000)  # Streamlit 1.56+
    else:
        components.html(dashboard_html(), height=3000, scrolling=True)

with tab2:
    st.markdown(hero(), unsafe_allow_html=True)
    with st.container(key="ask"):
        typed = st.chat_input("Ask about orders, margin, repeat rate, refunds, on-time % or the experiment")
        picked = None
        for col, example in zip(st.columns(len(EXAMPLES)), EXAMPLES):
            with col:
                if st.button(example, key=example, width="stretch"):
                    picked = example
        if "chat" not in st.session_state:  # open on a worked example, not a blank page
            st.session_state.chat = [(EXAMPLES[0], answer(EXAMPLES[0]))]
        question = typed or picked
        if question:
            older = [c for c in st.session_state.chat if c[0] != question]  # asking again moves it to the top
            st.session_state.chat = [(question, answer(question))] + older
        for q, r in st.session_state.chat:
            html, charted = card(q, r)
            st.markdown(html, unsafe_allow_html=True)
            if r["table"] is not None and not charted:
                st.dataframe(r["table"], hide_index=True)
            if r["sql"]:
                with st.expander("Show the SQL and table"):
                    st.code(r["sql"], language="sql")
                    st.dataframe(r["table"], hide_index=True)
        with st.expander("What the tables contain"):
            st.text(SCHEMA)
