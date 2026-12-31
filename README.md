# PSX | Equity Atlas

[Open the full Streamlit dashboard](https://psx-equity-atlas.streamlit.app/) · [Static GitHub Pages preview](https://syedabdullah-ai.github.io/PSX/)

Both public links use generated fictional data (no market feed). The full Streamlit dashboard runs the actual Python application with custom dates and additional analysis; the static Pages preview uses bundled Plotly.js. Separately supplied private history remains a local-only option.


Local session explorer for fictional data or separately supplied private history.
Use PowerShell from the cloned PSX folder with the existing Python environment.

## Offline showcase

    $env:EQUITY_PRIVATE='0'
    $env:EQUITY_NETWORK='0'
    python -B -m streamlit run app.py --server.address=127.0.0.1 --server.port=8574

Open http://127.0.0.1:8574. Streamlit binds to loopback. Stop with Ctrl+C.
AUR, TID and GLN are fictional examples. A fixed seed generates weekday observations
from 2 January 2023 through 31 December 2025. Reloading reproduces the same series.
No market files or portal calls are used by this mode.

## Private history

Use a separate shell. Set EQUITY_PRIVATE to 1 and EQUITY_NETWORK to 0.
Run the same command with explicit loopback binding and a different port, such as 8575. Only use an authorized local
data/stock_data.csv in this folder. Do not share the file, backups or private exports.
No snapshot is included. The dashboard reads files and never replaces them.

The expected columns are Symbol, Date (YYYY-MM-DD), Close and Fetched (one ISO timestamp
with UTC offset per symbol). Open, High, Low and Volume enable additional displays.
Missing fields can disable individual plots. Reload local file rereads the CSV.
Only explicit private mode with EQUITY_NETWORK also set to 1 enables the legacy
portal adapter. It relies on the site's response structure, caches for 60 seconds
and may return delayed or unavailable observations. If a refresh fails, previously accepted portal history is retained in the current browser session; the failed attempt time is displayed separately from the data retrieval time. No retrieval rights are implied.

For a public Streamlit Cloud deployment, use app.py and leave EQUITY_PRIVATE and EQUITY_NETWORK unset (or 0). Public synthetic mode starts without a local CSV or a market connection. Private mode refuses to start unless the server address is explicitly loopback.

Dates use Pakistan time. Age warnings use calendar time, including holidays.
The daily summary follows the last selected session. Daily changes compare unadjusted
closes and can include a prior session outside the selection. One-day intraday
observations, when available, are separate from daily history and CSV exports.
Selected range change compares first and last observations inside the selected window, not the full history. The CSV follows the newest-first table order with data origin and retrieval metadata. Synthetic data is fictional. No forecast or accuracy guarantee.

## Local data assistant

Open **Ask Equity Atlas · Data assistant** below the range statistics. The small deterministic assistant answers supported questions about the selected daily series (range and daily return, volume, SMA, drawdown, candles and provenance) and simple market concepts. It supports a set of English and Roman Urdu phrasings, has no external AI service or API key, and does not access news, live status, predictions or trading advice. Chat history stays only in the current Streamlit session and resets whenever the selected symbol, range or observations change or become unavailable.

## Offline checks

    python -B -m unittest -v test_dashboard test_assistant

Tests use generated data, mocked requests and temporary snapshots. The internal
snapshot writer checks all seven symbols, retained dates and timestamps before
backing up and atomically replacing a file. It assumes a single writer. No refresh
script that writes a snapshot is bundled.
