"""Download candles from Yahoo and keep them up to date:  python -m src.fetch_candles"""
from datetime import timedelta

import yfinance as yf

from src import candles, store
from src.fetch_prices import batches, last_finished_day, tidy, was_readjusted, yahoo_symbol


def download(symbols, **dates):
    """Return ({symbol: candles}, symbols with a split)."""
    table = yf.download([yahoo_symbol(symbol) for symbol in symbols], auto_adjust=False, actions=True,
                        progress=False, threads=8, **dates)
    found, with_split = {}, set()
    if table is None or table.empty:
        return found, with_split
    for symbol in symbols:
        if yahoo_symbol(symbol) not in table["Close"]:
            continue
        stock = table.xs(yahoo_symbol(symbol), axis=1, level=1)
        days = stock[candles.COLUMNS].dropna()
        days = days[(days > 0).all(axis=1)].loc[:last_finished_day()]
        if days.empty:
            continue
        splits = stock["Stock Splits"].loc[days.index]
        if (splits > 0).any():
            with_split.add(symbol)
        close = tidy(days["Close"], stock["Volume"], splits)
        found[symbol] = days.loc[close.index].mul(close / days["Close"].loc[close.index], axis=0)
    return found, with_split


def update_candles(companies):
    """Add the newest days. Returns the companies that could not be updated; their saved candles stay."""
    saved = {symbol: candles.load_candles(symbol) for symbol in companies}
    saved = {symbol: old for symbol, old in saved.items() if old is not None}
    full, missing, recent = [symbol for symbol in companies if symbol not in saved], [], []
    if saved:
        start = max(old.index[-1] for old in saved.values()) - timedelta(days=10)
        recent = [symbol for symbol in saved if saved[symbol].index[-1] >= start]
        full += [symbol for symbol in saved if symbol not in recent]
    for batch in batches(recent):
        fresh, with_split = download(batch, start=start.strftime("%Y-%m-%d"))
        for symbol, new in fresh.items():
            if symbol in with_split or was_readjusted(saved[symbol]["Close"].loc[start:], new["Close"]):
                full.append(symbol)
            else:
                candles.save(symbol, new.combine_first(saved[symbol])[candles.COLUMNS])
        missing += [symbol for symbol in batch if symbol not in fresh]
    for batch in batches(full):
        fresh, _ = download(batch, period="max")
        for symbol in batch:
            if symbol not in fresh or len(fresh[symbol]) < 0.9 * len(saved.get(symbol, [])):
                missing.append(symbol)
            else:
                candles.save(symbol, fresh[symbol])
    return missing


if __name__ == "__main__":
    members = store.read_table("SELECT symbol FROM index_members WHERE symbol IN (SELECT symbol FROM universe)")
    failed = update_candles(members["symbol"].tolist())
    print(f"Candles for {len(members) - len(failed)} companies. Not updated: {' '.join(failed) or 'none'}")
