"""Streamlit demo: pick a demo customer, chat, and see which agents and tools ran.

    streamlit run demo/streamlit_app.py
Runs the agents in-process against Bedrock (needs AWS credentials).
"""

import sys
import uuid
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.service import SupportDesk  # noqa: E402

st.set_page_config(page_title="Northwind support desk", page_icon="🛒")


@st.cache_resource
def desk():
    return SupportDesk()


d = desk()
customers = [f"C{1000 + i}" for i in range(1, 41)]
with st.sidebar:
    cid = st.selectbox("Signed-in customer", customers, index=2)
    c = d.db.customer(cid)
    st.caption(f"{c['name']} · {c['city']} · {c['tier']} member")
    st.dataframe(d.db.orders_for(cid, 10), hide_index=True)
    if st.button("New conversation"):
        st.session_state.pop("chat", None)

if st.session_state.get("cid") != cid:
    st.session_state.update(cid=cid, chat=[], session=uuid.uuid4().hex)
st.session_state.setdefault("chat", [])
st.session_state.setdefault("session", uuid.uuid4().hex)

st.title("Northwind Home & Tech · support")
for role, text, meta in st.session_state.chat:
    with st.chat_message(role):
        st.markdown(text)
        if meta:
            with st.expander("agents and tools"):
                st.json(meta)

if prompt := st.chat_input("Ask about an order, a product, a return..."):
    st.session_state.chat.append(("user", prompt, None))
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"), st.spinner("Working..."):
        r = d.handle(cid, prompt, st.session_state.session)
        st.markdown(r.text)
        meta = {"calls": [{k: v for k, v in c.items() if k != "output"} for c in r.calls],
                "latency_s": r.latency_s, "tokens": {"in": r.input_tokens, "out": r.output_tokens},
                "flags": r.flags}
        with st.expander("agents and tools"):
            st.json(meta)
    st.session_state.chat.append(("assistant", r.text, meta))
