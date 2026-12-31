"""Compact per-session assistant UI. No persistence or question logging."""
import streamlit as st
from .assistant import Context, MAX_HISTORY, MAX_QUESTION, answer, signature

CHAT_KEY = "equity_atlas_current_chat"


def clear_chat():
    st.session_state.pop(CHAT_KEY, None)


def render_chat(symbol, daily, origin, fetched, selection):
    current = signature(symbol, daily, origin, fetched, selection)
    if current is None:
        clear_chat()
        return
    previous, history = st.session_state.get(CHAT_KEY, (None, []))
    if previous != current:
        history = []
        st.session_state[CHAT_KEY] = (current, history)
    context = Context(symbol, daily, origin, fetched)
    with st.expander("Ask Equity Atlas · Data assistant", expanded=False):
        st.caption(f"Local Q&A for {symbol} · {daily.index[0]:%d %b %Y} – {daily.index[-1]:%d %b %Y} · Selected daily data only.")
        st.caption("Try: Range change, daily return, volume, SMA kya hai, why did price move? No news, forecasts or trading advice. No external AI.")
        messages = st.container(height=260 if history else "content", border=False)
        question = st.chat_input("Ask about the selected data", key=f"atlas_chat_input:{current}", max_chars=MAX_QUESTION)
        if question:
            reply = answer(question, context)
            # Keep only a small window in the current browser session. Render user
            # input literally so Markdown links/images cannot trigger requests.
            shown = question[:MAX_QUESTION]
            history = [*history, (shown, reply)][-MAX_HISTORY:]
            st.session_state[CHAT_KEY] = (current, history)
        with messages:
            for shown, reply in history:
                with st.chat_message("user"):
                    st.text(shown)
                with st.chat_message("assistant"):
                    st.write(reply)
