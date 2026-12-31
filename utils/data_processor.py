import pandas as pd

ZONE = "Asia/Karachi"
FIELDS = ["Open", "High", "Low", "Close", "Volume"]
STOCKS = dict(OGDC="Oil & Gas Development Company", HBL="Habib Bank Limited",
              MEBL="Meezan Bank Limited", LUCK="Lucky Cement Limited",
              PPL="Pakistan Petroleum Limited", HUBC="The Hub Power Company", MARI="Mari Energies Limited")


def clean(frame):
    frame = frame.copy()
    frame["Date"] = pd.to_datetime(frame.Date, errors="coerce", format="mixed")
    for col in FIELDS:
        if col in frame:
            frame[col] = pd.to_numeric(frame[col].astype(str).str.replace(",", ""), errors="coerce")
    frame = frame.dropna(subset=["Date","Close"]).drop_duplicates("Date").sort_values("Date").set_index("Date")
    return frame[[c for c in FIELDS if c in frame]]


def prepare(frame):
    frame = frame.copy()
    for n in (20, 50):
        frame[f"SMA {n}"] = frame.Close.rolling(n).mean()
    return frame


def window(frame, period):
    end = frame.index.max()
    if period == "1D":
        return frame.loc[end.normalize():]
    unit = dict(W="weeks", M="months", Y="years")[period[-1]]
    return frame.loc[end - pd.DateOffset(**{unit:int(period[:-1])}):]


def changes(frame):
    if len(frame) < 2:
        return None, None, None
    prev, last = frame.Close.iloc[-2:]
    diff = last - prev
    return prev, diff, diff / prev * 100 if prev else None


def range_stats(frame):
    """Selected close-to-close change, largest peak-to-later-close fall, mean shares."""
    prices = frame.Close
    change = drawdown = None
    if len(prices) >= 2:
        change = (prices.iloc[-1] / prices.iloc[0] - 1) * 100
        drawdown = (prices / prices.cummax() - 1).min() * 100
    return change, drawdown, frame.Volume.mean() if "Volume" in frame else None
