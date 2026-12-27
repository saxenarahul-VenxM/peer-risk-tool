"""Download daily adjusted closing prices from Yahoo and keep them up to date."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import yfinance as yf

from src import store
from src.indices import INDICES

IST = timezone(timedelta(hours=5, minutes=30))
# The dashboard's default range is five years, but the 2020 stress window needs older prices.
FIRST_DATE = "2019-01-01"
BATCH = 100


def yahoo_symbol(symbol):
    return symbol if symbol in INDICES else f"{symbol}.NS"


def last_finished_day(now=None):
    """Before 4 pm IST today's price is still moving, so the last usable day is yesterday."""
    now = now or datetime.now(IST)
    return (now if now.hour >= 16 else now - timedelta(days=1)).date().isoformat()


def download(symbols, start):
    """Return ({symbol: price series}, symbols with a split). Symbols with no data are left out."""
    tickers = [yahoo_symbol(symbol) for symbol in symbols]
    table = yf.download(tickers, start=start, auto_adjust=True, actions=True, progress=False, threads=8)
    prices, with_split = {}, set()
    if table is None or table.empty:
        return prices, with_split
    for symbol, ticker in zip(symbols, tickers):
        if ticker not in table["Close"]:
            continue
        close = table["Close"][ticker].dropna()
        close = close[close > 0]
        if close.empty:  # Yahoo failed for this stock, and then its other columns can be absent too
            continue
        if symbol not in INDICES:  # an index has no volume or splits of its own
            splits = table["Stock Splits"][ticker]
            if (splits > 0).any():
                with_split.add(symbol)
            close = tidy(close, table["Volume"][ticker], splits)
        close.index = close.index.strftime("%Y-%m-%d")
        close = close[close.index <= last_finished_day()]
        if len(close):
            prices[symbol] = close
    return prices, with_split


def tidy(close, volume, splits):
    """Correct two known faults in Yahoo's data. Everything else is left as it is."""
    # 1. While a stock is suspended, Yahoo repeats its last price with zero volume.
    previous = close.shift()
    repeated = (volume.reindex(close.index) == 0) & ((close == previous) | previous.isna())
    close = close[~repeated].copy()
    # 2. A split can be recorded but not applied to the older prices, which looks like a crash.
    for day, factor in splits[splits > 0].items():
        year_before = close.loc[day - timedelta(days=366):day]
        fall = year_before.shift() / year_before
        missed = fall[(fall / factor - 1).abs() < 0.10]
        if abs(factor - 1) > 0.35 and len(missed):
            close.loc[close.index < missed.index[-1]] /= factor
    return close


def covers(series, first_date, rows):
    """Is a reloaded history as complete as the saved one? If not, replacing it would lose prices."""
    a_week_later = (pd.Timestamp(first_date) + timedelta(days=7)).strftime("%Y-%m-%d")
    return series.index[0] <= a_week_later and len(series) >= 0.9 * rows


def save(symbol, series, replace, path=None):
    with store.closing(store.connect(path)) as db, db:
        if replace:
            db.execute("DELETE FROM prices WHERE symbol = ?", (symbol,))
        db.executemany("INSERT OR REPLACE INTO prices VALUES (?, ?, ?)",
                       [(symbol, date, float(price)) for date, price in series.items()])


def was_readjusted(saved, fresh):
    """Yahoo rewrites old prices after a dividend or split. Appending would then fake a jump."""
    both = pd.concat([saved, fresh], axis=1, join="inner")
    if both.empty:
        return True
    return bool(((both.iloc[:, 0] / both.iloc[:, 1] - 1).abs() > 0.0005).any())


def update_prices(symbols, path=None):
    """Fetch only new dates where possible. Returns the symbols that could not be updated."""
    symbols = list(dict.fromkeys([store.NIFTY, *symbols]))
    held = store.read_table("SELECT symbol, MIN(date) AS first, MAX(date) AS last, COUNT(*) AS n "
                            "FROM prices GROUP BY symbol", path=path).set_index("symbol")
    last_dates = held["last"].to_dict()
    overlap_start = None
    if store.NIFTY in last_dates:
        overlap_start = (pd.Timestamp(last_dates[store.NIFTY]) - timedelta(days=10)).strftime("%Y-%m-%d")
    recent = [s for s in symbols if overlap_start and last_dates.get(s, "") >= overlap_start]
    full = [s for s in symbols if s not in recent]

    missing = []
    # Step 1: stocks we already have need only the newest dates.
    for batch in batches(recent):
        fresh, with_split = download(batch, overlap_start)
        saved = store.load_prices(batch, path).loc[overlap_start:]
        saved.index = saved.index.strftime("%Y-%m-%d")
        for symbol, series in fresh.items():
            if symbol in with_split or was_readjusted(saved[symbol].dropna(), series):
                full.append(symbol)
            else:
                save(symbol, series, replace=False, path=path)
        missing += [symbol for symbol in batch if symbol not in fresh]
        print(f"updated {len(fresh)}/{len(batch)}", flush=True)

    # Step 2: new, long-stale or re-adjusted stocks get their whole history again.
    for batch in batches(full):
        fresh, _ = download(batch, FIRST_DATE)
        for symbol, series in fresh.items():
            if symbol in held.index and not covers(series, held["first"][symbol], held["n"][symbol]):
                missing.append(symbol)  # keep the longer history we already have
                continue
            save(symbol, series, replace=True, path=path)
        missing += [symbol for symbol in batch if symbol not in fresh]
        print(f"full history {len(fresh)}/{len(batch)}", flush=True)
    return missing


def batches(symbols):
    return [symbols[i:i + BATCH] for i in range(0, len(symbols), BATCH)]
