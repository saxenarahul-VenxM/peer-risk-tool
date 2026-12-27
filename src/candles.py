"""Open, high, low and close for each company since it was listed: one text file per company.

These are the prices that were traded, corrected for splits. Dividends are not added back, so they differ
slightly from the prices used for the risk numbers. The page reads only the file of the chosen company.
"""
import pandas as pd

from src import demergers, store

FOLDER = store.DB_PATH.with_name("online") / "candles"
COLUMNS = ["Open", "High", "Low", "Close"]


def load_candles(symbol):
    path = FOLDER / f"{symbol}.csv"
    if not path.exists():
        return None
    table = pd.read_csv(path, index_col=0, parse_dates=True)
    close = demergers.apply_splits(table["Close"], symbol, demergers.load_actions())
    return table.mul(close / table["Close"], axis=0)


def price_errors(candles):
    """Mark days when the price jumps over 40% and is back the next day: Yahoo's mistakes, not trades."""
    close, before, after = candles["Close"], candles["Close"].shift(), candles["Close"].shift(-1)
    back_again = (after / before).between(0.8, 1.25)
    up = (close > before * 1.4) & (close > after * 1.4)
    down = (close * 1.4 < before) & (close * 1.4 < after)
    return back_again & (up | down)


def save(symbol, candles):
    FOLDER.mkdir(parents=True, exist_ok=True)
    text = candles.to_csv(float_format="%.6g", date_format="%Y-%m-%d", index_label="Date", lineterminator="\n")
    (FOLDER / f"{symbol}.csv").write_text(text, encoding="utf-8", newline="\n")


def weekly(candles):
    """One candle a week, dated on the week's last trading day."""
    dated = candles.assign(Date=candles.index)
    return dated.groupby(candles.index.to_period("W")).agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Date": "last"}).set_index("Date")
