"""Deterministic, local Q&A limited to Equity Atlas's selected daily observations.

The assistant has no external model, network client, tools or arbitrary code
execution. Only these allow-listed complete questions are recognised; unknown
or compound requests fail closed rather than guessing or echoing instructions.
"""
import hashlib
import re
from dataclasses import dataclass

import pandas as pd

from .data_processor import changes, range_stats

MAX_QUESTION = 220
MAX_HISTORY = 6
OUT_OF_SCOPE = (
    "I only answer questions about the selected daily observations and basic market concepts. "
    "Try 'range change', 'daily return', 'volume', 'SMA', or 'why did price move?'. "
    "I cannot check news or live market status, predict prices, give buy/sell advice, "
    "or answer unrelated requests."
)
NO_DATA = "Select a valid date range with daily observations first. No earlier selection is used."

# Complete, narrowly bounded forms. Do not add generic keyword/substring fallback.
INTENTS = {
    "summary": (
        r"(?:data |range |selected )?summary",
        r"(?:summarize|summarise|explain) (?:this|the|selected) (?:data|range|chart|dashboard)",
        r"what happened (?:in|during) (?:this|the|selected) range",
        r"(?:data |range |selected )?summary (?:batao|dikhao)",
        r"(?:yeh|ye|is) (?:data|chart|range) (?:samjhao|samjha do)",
    ),
    "close": (
        r"(?:latest |last |selected )?(?:close|closing price|close price)",
        r"(?:what is|what was|how much is) (?:the )?(?:latest |last |selected )?(?:close|closing price|close price)",
        r"(?:close|closing price|last price|qeemat) (?:kya hai|kitni hai|kitna hai|batao)",
    ),
    "range": (
        r"(?:selected |total )?(?:range change|range return|price change|return)",
        r"(?:what is|what was|how much is) (?:the )?(?:selected |total )?(?:range change|range return|price change)",
        r"how much did (?:the )?(?:price|close) change(?: (?:in|over) (?:this|the|selected) range)?",
        r"compare (?:the )?first and last (?:close|price|prices|closing prices)",
        r"(?:range change|range return|total return|price change) (?:kya hai|kitna hai|kitni hai|batao)",
        r"(?:price|qeemat) (?:kitni|kitna) (?:badli|badla|barhi|ghati)",
    ),
    "daily": (
        r"(?:latest |last )?(?:daily change|daily return|daily price change|daily percentage change)",
        r"(?:what is|what was) (?:the )?(?:latest |last )?(?:daily change|daily return|daily price change)",
        r"what is (?:the )?difference between daily (?:change|return) and range (?:change|return)",
        r"(?:daily change|daily return) (?:kya hai|kitna hai|kitni hai|batao)",
    ),
    "why": (
        r"why (?:did|does|is|was|has) (?:the )?(?:selected |this )?(?:price|close|chart|trend|stock) (?:move|moving|rise|rising|fall|falling|drop|dropping|increase|increasing|decrease|decreasing|go up|go down|up|down|look like this|changed|change|go higher|go lower|increased|decreased)(?: (?:in|over) (?:this|the|selected) range)?",
        r"why (?:the )?(?:price|close|chart|trend) (?:up|down|rise|fall|changed)",
        r"(?:what caused|what made) (?:the )?(?:selected )?(?:price|close|chart|stock) (?:to )?(?:move|rise|fall|drop|change|go up|go down)",
        r"(?:price|qeemat|chart|stock) (?:kyun|kyon) (?:barhi|bari|ghati|giri|badli|neeche|upar|gir raha hai|barh raha hai|upar gaya|neeche gaya)",
        r"(?:price|qeemat) (?:upar|neeche) (?:kyun|kyon) (?:gayi|gaya|hai)",
    ),
    "volume": (
        r"(?:latest |last |average |trading |daily )?volume",
        r"(?:what is|what was|how much is) (?:the )?(?:latest |last |average |trading |daily )?volume",
        r"(?:what does|what do) (?:the )?volume (?:mean|bars mean)",
        r"(?:volume|average volume) (?:kya hai|kitni hai|kitna hai|batao)",
        r"why (?:did|does|is) (?:the )?volume (?:increase|increasing|decrease|decreasing|rise|fall|go up|go down|high|low)",
    ),
    "sma": (
        r"(?:sma(?: ?(?:20|50))?|(?:simple )?moving averages?)",
        r"(?:what is|what are|explain) (?:the )?(?:sma(?: ?(?:20|50))?|(?:simple )?moving averages?)",
        r"(?:what do|what does) (?:the )?(?:sma(?: ?(?:20|50))?|moving average lines?) mean",
        r"(?:sma(?: ?(?:20|50))?|moving averages?) (?:kya hai|kya hain|batao|samjhao)",
    ),
    "drawdown": (
        r"(?:maximum |max )?drawdown",
        r"(?:what is|what was|explain) (?:the )?(?:maximum |max )?drawdown",
        r"(?:drawdown|maximum drawdown) (?:kya hai|kitna hai|batao|samjhao)",
    ),
    "candle": (
        r"(?:candles?|candlesticks?|ohlc|open high low close|(?:open|high|low) price)",
        r"(?:what is|what was) (?:the )?(?:latest |last |selected )?(?:open|high|low)(?: price)?",
        r"(?:what is|what are|explain) (?:a |the )?(?:candles?|candlesticks?|ohlc|open high low close)",
        r"what do (?:the )?(?:candles|candlesticks) mean",
        r"(?:candles?|candlesticks?|ohlc) (?:kya hai|kya hain|batao|samjhao)",
    ),
    "source": (
        r"(?:data source|source|provenance|data provenance|data date|last data date)",
        r"where (?:does|did) (?:this|the|your) data come from",
        r"(?:what is|what was) (?:the )?(?:data source|source|data date|last data date)",
        r"is (?:this|the) data (?:real|synthetic|fictional|live)",
        r"is this (?:real|live) (?:market )?data",
        r"(?:data|source) (?:kahan se hai|kahan se aya|kahan se aaya|kya hai|real hai|asli hai)",
    ),
    "market": (r"(?:what (?:is|are)|explain) (?:the )?(?:stock market|share market|psx|pakistan stock exchange)",
               r"(?:stock market|share market|psx) (?:kya hai|samjhao)"),
    "shares": (r"(?:what (?:is|are)|explain) (?:a |the )?(?:shares?|stocks?)",
               r"(?:shares?|stocks?) (?:kya hai|kya hain|samjhao)"),
    "marketcap": (r"(?:what is|explain) (?:the )?(?:market cap|market capitalization)",
                  r"(?:market cap|market capitalization) (?:kya hai|samjhao)"),
    "pe": (r"(?:what is|explain) (?:a |the )?(?:p/e(?: ratio)?|pe(?: ratio)?|price to earnings(?: ratio)?)",
           r"(?:p/e|pe)(?: ratio)? (?:kya hai|samjhao)"),
    "volatility": (r"(?:what is|explain) (?:price |market )?volatility",
                   r"volatility (?:kya hai|samjhao)"),
    "liquidity": (r"(?:what is|explain) (?:market )?liquidity",
                  r"liquidity (?:kya hai|samjhao)"),
    "dividend": (r"(?:what is|what are|explain) (?:a )?dividends?",
                 r"dividends? (?:kya hai|kya hain|samjhao)"),
    "trend": (r"(?:what is|explain) (?:a |the )?(?:market |price )?trend",
              r"(?:market |price )?trend (?:kya hai|samjhao)"),
}

ROMAN = re.compile(r"\b(?:kya|kitna|kitni|batao|kyun|kyon|samjhao|samjha|hai|hain|gaya|gayi|badli|ghati|barhi)\b")
CONCEPTS = {
    "market": ("A stock market is a venue where shares in listed companies are exchanged. PSX means Pakistan Stock Exchange.",
               "Stock market woh jagah hai jahan listed companies ke shares exchange hote hain. PSX ka matlab Pakistan Stock Exchange hai."),
    "shares": ("A share represents a small ownership interest in a company. The price can fluctuate; this does not guarantee a return.",
               "Share company ki ownership ka chhota hissa hai. Price badal sakti hai; return guaranteed nahi."),
    "marketcap": ("Market capitalization is share price multiplied by shares outstanding. This dashboard has no shares-outstanding field, so I cannot calculate it here.",
                  "Market cap = share price × total outstanding shares. Is data mein outstanding shares nahi hain, isliye calculate nahi kar sakta."),
    "pe": ("P/E compares share price with earnings per share. Earnings are not in this dataset, so I cannot calculate a P/E here.",
           "P/E share price ko earnings per share se divide karta hai. Is dataset mein earnings nahi hain; P/E calculate nahi kar sakta."),
    "volatility": ("Volatility describes how much prices or returns fluctuate. It does not by itself tell us why prices moved or what happens next.",
                   "Volatility batati hai price ya return kitna upar neeche hota hai. Is se move ki wajah ya future ka pata nahi chalta."),
    "liquidity": ("Liquidity is how readily an asset can be exchanged without greatly affecting its price. Daily volume is only one indicator; order-book data is not supplied.",
                  "Liquidity ka matlab hai asset ko kitni asani se exchange kiya ja sakta hai bina price par bara asar dale. Sirf volume kaafi nahi; order book data nahi hai."),
    "dividend": ("A dividend is a distribution a company may pay to shareholders. These closes are unadjusted and no dividend records are supplied.",
                 "Dividend company ki shareholders ko mumkin payment hai. Yahan closes unadjusted hain aur dividend records nahi hain."),
    "trend": ("A trend is the overall direction of a price series over a chosen period, not a guarantee of future direction.",
              "Trend selected duration mein price series ki overall direction hai; future direction ki guarantee nahi."),
}


def normalize(question):
    if not isinstance(question, str) or not question.strip() or len(question) > MAX_QUESTION:
        return None
    # Reject multiline or structured prompt/control input rather than parsing it.
    if any(c in question for c in "\n\r\t<>{}[]`"):
        return None
    q = re.sub(r" +", " ", question.casefold().strip()).rstrip("?.!").strip()
    q = re.sub(r"^please ", "", q)
    q = re.sub(r" please$", "", q)
    return q


def classify(question):
    q = normalize(question)
    if not q:
        return None, False
    roman = bool(ROMAN.search(q))
    return next((intent for intent, forms in INTENTS.items()
                 if any(re.fullmatch(form, q) for form in forms)), None), roman


def number(value, spec=",.2f"):
    return "N/A" if value is None or pd.isna(value) else format(value, spec)


def percent(value):
    return "N/A" if value is None or pd.isna(value) else f"{value:+.2f}%"


def signature(symbol, frame, origin, fetched=None, selection=None):
    """Hash both selected dates and values, not just the selection's name."""
    if frame is None or frame.empty:
        return None
    digest = hashlib.sha256()
    digest.update(f"{symbol}|{origin}|{fetched}|{selection}|{list(frame.columns)}".encode())
    digest.update(pd.util.hash_pandas_object(frame, index=True).values.tobytes())
    return digest.hexdigest()[:20]


@dataclass(frozen=True)
class Context:
    symbol: str
    daily: pd.DataFrame
    origin: str
    fetched: object = None

    @property
    def available(self):
        return (self.daily is not None and not self.daily.empty and "Close" in self.daily
                and self.daily.Close.notna().all() and (self.daily.Close > 0).all())


def answer(question, context):
    intent, roman = classify(question)
    if intent is None:
        return OUT_OF_SCOPE if not roman else (
            "Main sirf selected daily data aur basic market concepts samjhata hoon. "
            "Misal: 'range change batao', 'daily return kya hai', 'SMA kya hai'. "
            "News, live market status, price prediction, buy/sell advice ya unrelated sawalon ka jawab nahi de sakta."
        )
    if context is None or not context.available:
        return NO_DATA
    if intent in CONCEPTS:
        return CONCEPTS[intent][int(roman)]
    df = context.daily
    start, end = df.index[0], df.index[-1]
    span = f"{context.symbol} | {start:%d %b %Y} – {end:%d %b %Y} | {len(df):,} sessions"
    synthetic = context.origin == "Synthetic demo"
    provenance = ("Fictional generated data; no market feed." if synthetic else
                  f"{context.origin}. Not verified live market status.")
    if context.fetched is not None and not synthetic:
        provenance += f" Retrieved {context.fetched:%d %b %Y %H:%M:%S} PKT."
    first, last = df.Close.iloc[0], df.Close.iloc[-1]
    movement, trough, average = range_stats(df)
    prev, delta, daily_return = changes(df)  # preceding SELECTED observation only
    latest = df.iloc[-1]
    direction = ("rose" if movement and movement > 0 else
                 "fell" if movement and movement < 0 else "was unchanged")
    if not roman:
        range_line = (f"First close {number(first)} PKR; last close {number(last)} PKR. "
                      f"Selected range change: {percent(movement)} (unadjusted first-to-last return).")
        daily_line = (f"Last selected session: {number(last)} PKR versus {number(prev)} PKR on the previous selected session; "
                      f"daily change {number(delta, '+,.2f')} PKR, daily return {percent(daily_return)}."
                      if prev is not None else
                      "Daily change is unavailable from this one-session selection; the dashboard may use a preceding session outside the range.")
        single = " At least two selected sessions are needed." if movement is None else ""
        responses = {
            "summary": range_line + " " + daily_line + single,
            "close": f"The last selected daily close is {number(last)} PKR on {end:%d %b %Y}; this is not a current/live quote.",
            "range": range_line + single,
            "daily": daily_line + " Daily return compares two sessions; range return compares the first and last selected closes.",
            "why": (f"The observed price {direction} over the selected range. {range_line} "
                    if movement is not None else "A one-session selection cannot establish a range trend. ") +
                   ("These are seeded fictional fluctuations, not real company events. " if synthetic else "") +
                   "The chart shows observations, not verified causes. I cannot infer news, demand, investor behaviour or what will happen next.",
            "volume": f"Volume is the number of shares recorded in a session. Last selected volume: {number(latest.get('Volume'), ',.0f')} shares; selected-session mean: {number(average, ',.0f')} shares. It does not establish the cause of a price move.",
            "sma": f"A simple moving average (SMA) is the mean close over a rolling number of sessions. At the selected end, SMA 20: {number(latest.get('SMA 20'))} PKR; SMA 50: {number(latest.get('SMA 50'))} PKR. These chart overlays can use earlier sessions before your selected range.",
            "drawdown": f"Maximum drawdown is the largest close-to-close drop from a prior peak inside the selected range. Here: {percent(trough)}." + single,
            "candle": f"A candlestick shows open, high, low and close for a session. Last selected session: Open {number(latest.get('Open'))}, High {number(latest.get('High'))}, Low {number(latest.get('Low'))}, Close {number(last)} PKR. Missing fields are N/A.",
            "source": f"The assistant uses only daily observations for the currently selected instrument and range. {provenance} The latest selected date is {end:%d %b %Y}. Intraday and real-time quotes are not used.",
        }
    else:
        range_line = (f"Pehla close {number(first)} PKR, aakhri close {number(last)} PKR. "
                      f"Selected range change: {percent(movement)} (pehle se aakhri close ka unadjusted return).")
        daily_line = (f"Aakhri selected close {number(last)} PKR, pichla selected close {number(prev)} PKR; "
                      f"daily change {number(delta, '+,.2f')} PKR, daily return {percent(daily_return)}."
                      if prev is not None else
                      "Is selection mein sirf aik session hai, daily change yahan nahi nikal sakta. Dashboard range se pehle ki session use kar sakta hai.")
        single = " Kam az kam do selected sessions chahiye." if movement is None else ""
        responses = {
            "summary": range_line + " " + daily_line + single,
            "close": f"{end:%d %b %Y} ka aakhri selected close {number(last)} PKR hai. Yeh live quote nahi.",
            "range": range_line + single,
            "daily": daily_line + " Daily return do sessions ka hai; range return pehle aur aakhri selected close ka.",
            "why": range_line + single + (" Yeh fictional generated prices hain." if synthetic else "") +
                   " Chart sirf observations dikhata hai; news ya asal wajah is data se prove nahi hoti. Future prediction nahi kar sakta.",
            "volume": f"Volume session mein recorded shares ki tadaad hai. Aakhri volume {number(latest.get('Volume'), ',.0f')} shares; selected mean {number(average, ',.0f')} shares. Volume se price move ki wajah prove nahi hoti.",
            "sma": f"SMA closing prices ki rolling average hai. Selected end par SMA 20: {number(latest.get('SMA 20'))} PKR; SMA 50: {number(latest.get('SMA 50'))} PKR. Chart overlay range se pehle ke sessions use kar sakti hai.",
            "drawdown": f"Maximum drawdown selected range ke andar peak se sabse bari percentage girawat hai. Yahan: {percent(trough)}." + single,
            "candle": f"Candlestick aik session ka open, high, low, close dikhati hai. Aakhri selected session: Open {number(latest.get('Open'))}, High {number(latest.get('High'))}, Low {number(latest.get('Low'))}, Close {number(last)} PKR. Missing fields N/A hain.",
            "source": f"Main sirf selected instrument aur range ke daily observations use karta hoon. {provenance} Aakhri selected date {end:%d %b %Y} hai.",
        }
    return f"{span}. {responses[intent]} " + ("" if intent == "source" else provenance)
