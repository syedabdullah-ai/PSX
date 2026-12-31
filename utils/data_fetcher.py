import io
import re
from .feed import validate

import pandas as pd
import requests
import streamlit as st
from .data_processor import ZONE, STOCKS, clean


ROOT = "https://dps.psx.com.pk"


def series(response, daily=False):
    rows = response.json()["data"]
    raw = pd.DataFrame(rows)
    dates = pd.to_datetime(raw[0], unit="s", utc=True).dt.tz_convert(ZONE).dt.tz_localize(None)
    frame = pd.DataFrame(dict(Date=dates.dt.normalize() if daily else dates, Close=raw[1]))
    if daily and 2 in raw:
        frame["Volume"] = raw[2]
    if daily and 3 in raw:
        frame["Open"] = raw[3]
    return validate(clean(frame))


def fetch(symbol):
    if symbol not in STOCKS:
        raise ValueError("Unknown symbol")
    history, ticks, notes = pd.DataFrame(), pd.DataFrame(), []
    source = "/historical"
    with requests.Session() as session:
        session.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
        def request(path, **kwargs):
            res = session.request("POST" if kwargs else "GET", ROOT+path, timeout=(6,20), **kwargs)
            res.raise_for_status()
            return res
        try:
            page = request("/historical")
            token = re.search(r'"_k":"(.*?)"', page.text)
            session.headers.update({"X-Req-Id": token[1] if token else "", "X-Requested-With":"XMLHttpRequest",
                                    "Referer":page.url, "Origin":ROOT})
            response = request(source, data={"symbol":symbol})
            try:
                table = pd.read_html(io.StringIO(response.text), flavor="lxml")[0]
                table.columns = [str(c).strip().title() for c in table]
                history = validate(clean(table))
            except (ValueError, KeyError, AttributeError, ImportError, IndexError):
                notes.append("PSX historical table unavailable.")
            if history.empty:
                source = "/timeseries/eod/"+symbol
                history = series(request(source), True)
            ticks = series(request("/timeseries/int/"+symbol))
        except requests.HTTPError as exc:
            notes.append(f"PSX returned HTTP {exc.response.status_code}.")
        except requests.exceptions.JSONDecodeError:
            notes.append("Unreadable response from PSX.")
        except requests.RequestException:
            notes.append("Could not reach PSX. Check your connection.")
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError):
            notes.append("PSX returned empty or unreadable data.")
    return history, ticks, source, pd.Timestamp.now(tz=ZONE), notes


cached = st.cache_data(ttl=60,show_spinner=False)(fetch)
