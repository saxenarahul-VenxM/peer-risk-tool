"""The list of every company on NSE's main equity list, and a search over it."""
import io

import pandas as pd
import requests

from src import store

URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"


def parse_equity_list(csv_text):
    table = pd.read_csv(io.StringIO(csv_text))
    table.columns = table.columns.str.strip()
    table = table.rename(columns={
        "SYMBOL": "symbol", "NAME OF COMPANY": "name", "ISIN NUMBER": "isin",
        "SERIES": "series", "DATE OF LISTING": "listed_on"})
    table = table[["symbol", "name", "isin", "series", "listed_on"]]
    return table.apply(lambda column: column.astype(str).str.strip())


def refresh_universe(path=None):
    """Download the list. Industry tags already saved are kept."""
    response = requests.get(URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
    response.raise_for_status()
    table = parse_equity_list(response.text)
    # A half-downloaded file must not wipe out the saved list.
    if len(table) < 1500:
        raise ValueError(f"NSE list has only {len(table)} companies; keeping the saved list")
    save_universe(table, path)
    return len(table)


def save_universe(table, path=None):
    store.write_rows(
        """INSERT INTO universe (symbol, name, isin, series, listed_on) VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(symbol) DO UPDATE SET name = excluded.name, isin = excluded.isin,
           series = excluded.series, listed_on = excluded.listed_on""",
        table.values.tolist(), path)
    current = set(table["symbol"])
    saved = store.read_table("SELECT symbol FROM universe", path=path)["symbol"]
    gone = [(symbol,) for symbol in saved if symbol not in current]
    store.write_rows("DELETE FROM universe WHERE symbol = ?", gone, path)


def search(text, path=None, limit=20):
    """Find companies whose symbol or name contains the text. Exact symbols come first."""
    text = text.strip().upper()
    table = store.read_table("SELECT symbol, name FROM universe ORDER BY symbol", path=path)
    names = table["name"].str.upper()
    table["order"] = 3
    table.loc[names.str.startswith(text), "order"] = 2
    table.loc[table["symbol"].str.startswith(text), "order"] = 1
    table.loc[table["symbol"] == text, "order"] = 0
    hit = table["symbol"].str.contains(text, regex=False) | names.str.contains(text, regex=False)
    return table[hit].sort_values("order", kind="stable").head(limit)[["symbol", "name"]]
