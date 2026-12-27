"""Open, high, low and close for each company since it was listed: one text file per company.

These are the prices that were traded, corrected for splits. Dividends are not added back, so they differ
slightly from the prices used for the risk numbers. The page reads only the file of the chosen company.
"""
import pandas as pd

from src import store

FOLDER = store.DB_PATH.with_name("online") / "candles"
COLUMNS = ["Open", "High", "Low", "Close"]


def load_candles(symbol):
    path = FOLDER / f"{symbol}.csv"
    return pd.read_csv(path, index_col=0, parse_dates=True) if path.exists() else None


def save(symbol, candles):
    FOLDER.mkdir(parents=True, exist_ok=True)
    text = candles.to_csv(float_format="%.6g", date_format="%Y-%m-%d", index_label="Date", lineterminator="\n")
    (FOLDER / f"{symbol}.csv").write_text(text, encoding="utf-8", newline="\n")


def weekly(candles):
    """One candle a week, dated on the week's last trading day."""
    dated = candles.assign(Date=candles.index)
    return dated.groupby(candles.index.to_period("W")).agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Date": "last"}).set_index("Date")
