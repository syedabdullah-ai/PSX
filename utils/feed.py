"""Local data contracts. Demo observations never come from a market feed."""
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

from .data_processor import FIELDS, STOCKS, ZONE, clean

DEMO = {"AUR": "Aurora Ceramics", "TID": "Tidal Textiles", "GLN": "Glen Solar"}
SNAPSHOT = Path(__file__).resolve().parents[1] / "data" / "stock_data.csv"


def now_pkt():
    """Pakistan-time clock kept separate for deterministic UI tests."""
    return pd.Timestamp.now(tz=ZONE)


def synthetic(symbol):
    rng = np.random.default_rng(70 + list(DEMO).index(symbol))
    dates = pd.bdate_range("2023-01-02", "2025-12-31", name="Date")
    n = len(dates)
    close = 120 * np.exp(rng.normal(.0002, .014, n).cumsum())
    opening = np.r_[120, close[:-1]] * rng.uniform(.996, 1.004, n)
    return pd.DataFrame(dict(Open=opening, High=np.maximum(opening, close)*rng.uniform(1,1.02,n),
                             Low=np.minimum(opening, close)*rng.uniform(.98,1,n), Close=close,
                             Volume=rng.integers(150000, 4800000, n)), index=dates).round(2)


def validate(frame, full=False):
    required = FIELDS if full else ["Close"]
    if frame.empty or not set(required).issubset(frame):
        raise ValueError("Missing observations or fields")
    if frame.index.has_duplicates or frame.index.hasnans or not frame.index.is_monotonic_increasing:
        raise ValueError("Invalid dates")
    for name in frame:
        col = frame[name]
        if not np.isfinite(col).all() or (col < 0 if name=="Volume" else col <= 0).any():
            raise ValueError("Invalid values")
    if set(FIELDS[:4]).issubset(frame):
        if (frame.High < frame[["Open","Close"]].max(axis=1)).any() or (frame.Low > frame[["Open","Close"]].min(axis=1)).any():
            raise ValueError("Inconsistent price range")
    return frame


def read_saved(path, symbol):
    raw = pd.read_csv(path)
    rows = raw.loc[raw.Symbol == symbol]
    df = validate(clean(rows))
    if df.index.tz is not None or not df.index.equals(df.index.normalize()) or rows.Fetched.nunique(dropna=False) != 1:
        raise ValueError("Inconsistent daily dates or retrieval times")
    stamp = pd.Timestamp(rows.Fetched.iloc[0])
    if len(df) != len(rows) or pd.isna(stamp) or stamp.tzinfo is None:
        raise ValueError("Invalid saved dates")
    stamp = stamp.tz_convert(ZONE)
    if stamp.date() < df.index[-1].date() or stamp > pd.Timestamp.now(tz=ZONE):
        raise ValueError("Retrieval timestamp inconsistent with history")
    return df, stamp


def publish_snapshot(raw, path):
    """Validate all symbols and round-trip the candidate before atomic replacement."""
    path = Path(path)
    if set(raw.Symbol) != set(STOCKS) or raw.isna().any().any():
        raise ValueError("Incomplete batch")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        candidate = Path(temp.name)
    try:
        raw.to_csv(candidate, index=False)
        for symbol in STOCKS:
            new, stamp = read_saved(candidate, symbol)
            validate(new, full=True)
            if len(new)<2 or new.index.max().date() > stamp.date():
                raise ValueError("Insufficient or future history")
            if path.exists():
                old, prior = read_saved(path, symbol)
                if stamp < prior or not old.index.isin(new.index).all():
                    raise ValueError("Refusing older or truncated snapshot")
        if path.exists():
            backup_path = path.with_suffix(".backup.csv")
            if backup_path.exists():
                backup_path = candidate.with_suffix(".backup.csv")
            with backup_path.open("xb") as backup:
                backup.write(path.read_bytes())
        os.replace(candidate, path)
    finally:
        candidate.unlink(missing_ok=True)


def export_csv(frame, symbol, origin, fetched=None):
    return frame.reset_index().assign(Symbol=symbol, Origin=origin, RetrievedPKT=fetched.isoformat() if fetched is not None else "Simulated", Currency="PKR").to_csv(index=False).encode()


def stale(observed, now, hours):
    return now.tz_localize(None) - observed > pd.Timedelta(hours=hours)
