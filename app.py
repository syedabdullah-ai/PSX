import os
from utils.feed import DEMO, SNAPSHOT, synthetic, read_saved, stale, export_csv, now_pkt
from pathlib import Path
import pandas as pd
import streamlit as st
from utils.art import sparkline
from utils.charts import chart
from utils.chat_ui import clear_chat, render_chat

from utils.data_processor import STOCKS, FIELDS, changes, prepare, window, range_stats

TITLE = "Equity Atlas | Session explorer"
st.set_page_config(page_title=TITLE, page_icon="📈", layout="wide")
st.html(Path("assets/style.css"))
private = os.getenv("EQUITY_PRIVATE") == "1"
if private and st.get_option("server.address") not in ("127.0.0.1", "::1", "localhost"):
    clear_chat()
    st.error("Private history is only available on an explicitly loopback-bound local server. Start Streamlit with --server.address=127.0.0.1.")
    st.stop()
online = private and os.getenv("EQUITY_NETWORK") == "1"
if online:
    from utils.data_fetcher import cached
stocks = STOCKS if private else DEMO
label = "Private PSX history" if private else "Synthetic demo | Fictional companies and prices"
with st.sidebar:
    st.html('<div class="brand"><i>↗</i> Equity <b>Atlas</b></div><div class="tag">Market workspace</div>')
    symbol = st.selectbox("Stock symbol", stocks.keys())
    custom = st.toggle("Custom date range")
    period = st.radio("Chart period", ["1D","1W","1M","3M","6M","1Y"],index=4,horizontal=True,disabled=custom)
    dates = st.date_input("Daily sessions", value=[], min_value=None if private else pd.Timestamp("2023-01-02").date(), max_value=None if private else pd.Timestamp("2025-12-31").date(),key="range_"+symbol) if custom else ()
    st.divider()
    auto = st.toggle("Auto-refresh") if online else False
    interval = st.selectbox("Refresh every (seconds)", [60,120,300,600], disabled=not auto) if online else None
    show_sma = st.checkbox("Show moving averages", value=True)
    if st.button("Refresh Data" if online else "Reload local file" if private else "Reload simulation", icon=":material/refresh:",type="primary",width="stretch"):
        if online:
            cached.clear(symbol)
    st.divider()
    if private:
        st.caption("PSX Data Portal  ·  PKR  ·  Pakistan time")
    st.caption("Remote requests enabled. Quotes may be delayed." if online else "Offline session | No market requests")
    st.caption("Unadjusted closes. All times in Pakistan time." if private else "Fixed simulated weekdays, 2023-2025. PKR units for illustration only.")

def fmt(value, spec=",.2f"):
    return "N/A" if pd.isna(value) else format(value,spec)


@st.fragment(run_every=interval if auto else None)
def dashboard():
    fetched = None
    if private:
        st.caption(label)
    df, ticks = pd.DataFrame(), pd.DataFrame()
    now = now_pkt()
    origin = "Synthetic demo"
    if not private:
        df = synthetic(symbol)

    else:
        if online:
            with st.spinner("Checking the data portal..."):
                df, ticks, _, attempt, notes = cached(symbol)
            now = now_pkt()
            state_key = "accepted_portal:" + symbol
            origin = "PSX portal | May be delayed"
            for message in notes:
                st.warning(message)
            if not df.empty:
                valid = (df.index[-1].date() <= now.date()
                         and attempt <= now
                         and df.index[-1].date() <= attempt.date())
                if state_key in st.session_state:
                    previous, _, previous_fetch = st.session_state[state_key]
                    valid = valid and df.index[-1] >= previous.index[-1] and attempt >= previous_fetch
                if not valid:
                    st.warning("Portal timestamps were inconsistent or older than the retained data. Ignoring the returned data.")
                    df = pd.DataFrame()
            if not df.empty:
                fetched = attempt
                st.session_state[state_key] = (df.copy(), ticks.copy(), fetched)
            elif state_key in st.session_state:
                df, ticks, fetched = st.session_state[state_key]
                origin = "Previous successful portal data | May be delayed"
                st.warning("The latest refresh did not return valid daily history. Keeping the previous successful observations.")
                st.caption(f"Last portal attempt | {attempt:%d %b %Y %H:%M:%S} PKT | Failed")
            else:
                st.caption(f"Last portal attempt | {attempt:%d %b %Y %H:%M:%S} PKT | Failed")
        if df.empty:
            ticks = pd.DataFrame()
            try:
                df, fetched = read_saved(SNAPSHOT, symbol)
            except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError, IndexError):
                st.error("No usable local history for this symbol. Check the private CSV and its dates or retry later.")
                clear_chat()
                return
            origin = "Saved daily snapshot"
        st.caption(f"{origin} | Retrieved {fetched:%d %b %Y %H:%M:%S} PKT")
        if df.index[-1].date() > now.date() or fetched > now:
            st.error("Future timestamp detected. Check the data and system clock.")
            clear_chat()
            return
        if stale(df.index[-1], now.normalize(), 72):
            st.warning("Last daily observation is over 3 calendar days old. Closures may explain the gap.")
    df = prepare(df)
    day = df.index[-1]
    intraday = not ticks.empty and day <= ticks.index[-1] <= now.tz_localize(None)
    if intraday:
        stamp = ticks.index[-1]
        st.info(f"Separate intraday observation | PKR {ticks.Close.iloc[-1]:,.2f} at {stamp:%d %b %Y %H:%M:%S} PKT | May be delayed")
        if stale(stamp, now, 1):
            st.warning("Intraday observation is over an hour old.")
    elif not ticks.empty:
        st.warning("Intraday timestamps inconsistent with daily history or clock. Showing daily data.")
    if private or custom:
        st.caption(f"Latest available daily session | {day:%d %b %Y} | {origin}")
    if custom and len(dates)!=2:
        st.caption(label)
        st.caption(f"Available dates | {df.index[0]:%d %b %Y} to {day:%d %b %Y}")
        st.info("Select a start and end date in the sidebar.")
        clear_chat()
        return
    if custom and dates[0] > dates[1]:
        st.error("Start date must not be after the end date.")
        clear_chat()
        return
    daily = df.loc[str(dates[0]):str(dates[1])] if custom else window(df,period)
    if daily.empty:
        st.info(f"{label} | No daily sessions in this range. Choose weekdays between {df.index[0]:%d %b %Y} and {day:%d %b %Y}.")
        clear_chat()
        return
    st.html(f"""<div class="hero">{sparkline(daily.Close)}<div class="tag">{label}</div>
<h1 class="headline">{stocks[symbol]}</h1><div class="muted"><b class="mint">{symbol}</b>
 &nbsp; / &nbsp; {"Pakistan Stock Exchange" if private else "Simulated series"} &nbsp; · &nbsp; PKR &nbsp; / &nbsp; {len(daily):,} sessions</div></div>""")
    last = daily.iloc[-1]
    prior, change, pct = changes(df.loc[:daily.index[-1]])
    st.subheader(f"Session summary | {daily.index[-1]:%d %b %Y}")
    items = [
        ("Close", fmt(last.Close), "PKR"),
        ("Previous close", fmt(prior), "PKR"),
        ("Daily change", fmt(change, "+,.2f"), "PKR"),
        ("Daily return", fmt(pct, "+.2f")+"%" if pct is not None else "N/A", "Close to close"),
        ("Open", fmt(last.get("Open")), "PKR"),
        ("High", fmt(last.get("High")), "PKR"),
        ("Low", fmt(last.get("Low")), "PKR"),
        ("Volume", fmt(last.get("Volume"), ",.0f"), "Shares")]
    cards = ""
    for i, (title, value, detail) in enumerate(items):
        tone = ("up" if change > 0 else "down") if change and i in (2,3) else ""
        cards += f'<div class="tile">{title}<strong class="{tone}">{value}</strong><small>{detail}</small></div>'
    st.html(f'<div class="tiles">{cards}</div>')
    movement, drawdown, average = range_stats(daily)
    if movement is not None:
        st.caption(f"Selected range change | {movement:+.2f}% | Unadjusted first-to-last close")
    else:
        st.caption("Selected range change | N/A (one session)")
    with st.expander("Range statistics and methodology"):
        st.write(f"**{daily.index[0]:%d %b %Y} to {daily.index[-1]:%d %b %Y}**")
        if movement is None:
            st.caption("Select at least two sessions for change and drawdown.")
        else:
            st.write(f"First to last close **{movement:+.2f}%**  |  Maximum drawdown **{drawdown:.2f}%**")
        st.write(f"Average daily shares **{fmt(average, ',.0f')}**")
        st.caption("Drawdown uses the largest percentage drop from a prior closing peak within this range. Daily change uses the preceding session, even outside the range.")
        st.caption("Unadjusted history. Corporate actions may affect comparisons." if private else "Generated locally from a fixed seed. Weekdays include some holidays. The header line follows selected closes.")
    render_chat(symbol, daily, origin, fetched, ("custom", dates) if custom else ("period", period))
    use_ticks = period=="1D" and intraday and not custom
    with st.container(key="panel"):
        st.html(f'<div class="tag">{symbol} &nbsp; / &nbsp; Market analysis</div>')
        mode = st.radio("Chart",["Price","Candles","Volume"],horizontal=True,label_visibility="visible")
        is_tick = use_ticks and mode=="Price"
        view = window(ticks,"1D") if is_tick else daily
        required = {"Price":["Close"],"Candles":FIELDS[:4],"Volume":["Volume","Close"]}[mode]
        unit = "Shares" if mode=="Volume" else "PKR"
        kind = "Intraday · May be delayed" if is_tick else "End of day"
        st.caption(f"{origin}   /   {kind}   /   {view.index[0]:%d %b %Y} – {view.index[-1]:%d %b %Y}   /   {unit}")
        if any(c not in view or view[c].isna().all() for c in required):
            st.info(f"Missing fields for {mode}.")
        else:
            cols = required + ([c for c in view if c.startswith("SMA")] if mode=="Price" and show_sma else [])
            st.plotly_chart(chart(view[cols],mode,is_tick),width="stretch",config={"displaylogo":False,"scrollZoom":False})
        if mode == "Price" and show_sma and not is_tick and len(view)>1:
            st.caption("When enough history exists, dashed and dotted lines show 20- and 50-session simple moving averages. Values use prior sessions outside the selected range.")
        if is_tick:
            with st.expander("Intraday values"):
                st.dataframe(view[["Close"]])
    st.subheader("Session history")
    st.caption(f"{origin} | {symbol}  ·  End of day  ·  PKR  ·  {len(daily):,} sessions | Newest first")
    table = daily[[c for c in FIELDS if c in daily]].iloc[::-1].reset_index()
    table.Date = table.Date.dt.strftime("%Y-%m-%d")
    st.download_button("Download CSV",export_csv(daily[[c for c in FIELDS if c in daily]].iloc[::-1], symbol, origin, fetched),f"{symbol if private else 'synthetic-'+symbol}-{table.Date.iloc[0]}.csv","text/csv",icon=":material/download:")
    st.dataframe(table,hide_index=True,width="stretch")


dashboard()

