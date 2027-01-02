"""The small copy that goes online: the Nifty 500 companies and the peers they use, as text files.

    python -m src.hosted           make the copy from the full database
    python -m src.hosted update    add the newest prices, market caps and Nifty 500 companies to the copy (GitHub runs this every trading day)

Text, because Git stores only what changed in a text file. A database file would be stored whole every day.
The dashboard turns the files into a database when the full one is not there.
"""
import os
import sys
import tempfile
import threading
from datetime import datetime
from io import StringIO

import pandas as pd

from src import store
from src.indices import INDICES

FOLDER = store.DB_PATH.with_name("online")
UNPACKED = store.DB_PATH.with_name("online.db")
TABLES = ["universe", "index_members", "peers", "skipped_peers", "meta"]
ONE_AT_A_TIME = threading.Lock()  # visitors share one build; four at once would each take ten times as long


def pack():
    """Write the Nifty 500 companies and their peers from the full database as text files."""
    listed = set(store.read_table("SELECT symbol FROM universe")["symbol"])
    companies = listed & set(store.read_table("SELECT symbol FROM index_members")["symbol"])
    needed = {*companies, *INDICES}
    for company in companies:
        needed.update(store.load_group(company)["peers"])
    # Peers left out for their size can still be added by hand, so their prices are needed too.
    peers = store.read_table("SELECT company, symbol FROM peers WHERE symbol IS NOT NULL")
    needed.update(peers.loc[peers["company"].isin(companies), "symbol"])
    FOLDER.mkdir(exist_ok=True)
    for table in TABLES:
        rows = store.read_table(f"SELECT * FROM {table}")
        if table == "universe":
            rows = rows[rows["symbol"].isin(needed)].round({"market_cap_cr": 1})
        elif table == "index_members":
            rows = rows[rows["symbol"].isin(companies)]
        elif table != "meta":
            rows = rows[rows["company"].isin(companies)]
        write(table, rows.to_csv(index=False, lineterminator="\n"))
    write("prices", prices_as_text(sorted(needed)))
    return len(companies), len(needed) - len(INDICES)


def write(table, text):
    (FOLDER / f"{table}.csv").write_text(text, encoding="utf-8", newline="\n")


def prices_as_text(symbols):
    """One line per stock and one column per date, so a new day adds a few characters to each line."""
    prices = store.load_prices(symbols).T
    prices.columns = prices.columns.strftime("%Y-%m-%d")
    return prices.to_csv(float_format="%.6g", lineterminator="\n")


def unpack():
    """Turn the text files into a database, and read from that."""
    with ONE_AT_A_TIME:
        build_if_old()
    store.DB_PATH = UNPACKED


def build_if_old():
    written = max(file.stat().st_mtime for file in FOLDER.glob("*.csv"))
    if not UNPACKED.exists() or UNPACKED.stat().st_mtime != written:  # first visit or a new day
        handle, building = tempfile.mkstemp(dir=UNPACKED.parent, suffix=".tmp")
        os.close(handle)
        with store.closing(store.connect(building)) as db, db:
            for table in TABLES:
                rows = pd.read_csv(FOLDER / f"{table}.csv", dtype=str, keep_default_na=False)
                db.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(rows.columns))})",
                               ([value or None for value in row] for row in rows.itertuples(index=False)))
            prices = pd.read_csv(FOLDER / "prices.csv", index_col=0, keep_default_na=False, na_values=[""])
            for symbol, row in zip(prices.index, prices.to_numpy()):
                db.executemany("INSERT INTO prices VALUES (?, ?, ?)",
                               ((symbol, day, float(price)) for day, price in zip(prices.columns, row) if price > 0))
        os.utime(building, (written, written))
        os.replace(building, UNPACKED)  # in one step, so no visitor ever reads half a file


def use_packed_copy():
    """Online there is no full database, so read the small copy. Runs on every page load."""
    # Not "does the file exist": SQLite creates an empty file as soon as anything looks for the database.
    has_full_database = store.DB_PATH != UNPACKED and store.get_meta("last_update")
    if FOLDER.exists() and not has_full_database:
        unpack()


def refresh():
    """Add the newest prices, market caps and Nifty 500 companies to the text files. The full database is not used or changed."""
    # imported here so the dashboard never loads yfinance
    from src import fallback_peers, fetch_actions, fetch_candles, fetch_prices, universe, update

    unpack()
    print("New in the Nifty 500:", " ".join(universe.refresh_index_members()) or "none")
    symbols = store.read_table("SELECT symbol FROM universe")["symbol"].tolist()
    missing = fetch_prices.update_prices([*symbols, *INDICES])
    print(f"Not updated by Yahoo {len(missing)}:", " ".join(missing))
    update.stop_if_incomplete(symbols, missing)
    members = store.read_table("SELECT symbol FROM index_members")["symbol"].tolist()
    print("Candles not updated:", " ".join(fetch_candles.update_candles(members)) or "none")
    new_actions = fetch_actions.update()
    tagged, failed = fallback_peers.refresh_industry_tags()  # after the prices, which matter more if Yahoo refuses
    print(f"Market caps read: {tagged}. Industries that failed: {len(failed)}", *failed[:1])
    prices = prices_as_text([*symbols, *INDICES])
    if not new_actions and prices == (FOLDER / "prices.csv").read_text(encoding="utf-8"):
        print("No new prices, so nothing was changed.")
        return
    last_day = pd.read_csv(StringIO(prices), index_col=0, nrows=0).columns[-1]
    store.set_meta("last_price_date", last_day)
    store.set_meta("last_update", datetime.now(fetch_prices.IST).strftime("%Y-%m-%d %H:%M"))
    write("prices", prices)
    for table in ("universe", "index_members", "meta"):
        write(table, store.read_table(f"SELECT * FROM {table}").round({"market_cap_cr": 1}).to_csv(index=False, lineterminator="\n"))
    print("Prices now end on", last_day)


if __name__ == "__main__":
    if sys.argv[1:] == ["update"]:
        refresh()
    else:
        kept, stocks = pack()
        size = sum(file.stat().st_size for file in FOLDER.glob("*.csv"))
        print(f"{kept} companies, {stocks} stocks with prices, {size / 1e6:.0f} MB in {FOLDER.name}/")
