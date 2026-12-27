"""Local SQLite storage. Every other module reads and writes data through here."""
import json
import sqlite3
import zlib
from contextlib import closing
from pathlib import Path

import pandas as pd

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "peer_risk.db"
NIFTY = "^NSEI"

SCHEMA = """
CREATE TABLE IF NOT EXISTS universe (
    symbol TEXT PRIMARY KEY, name TEXT, isin TEXT, series TEXT, listed_on TEXT,
    sector TEXT, industry TEXT, market_cap_cr REAL);
CREATE TABLE IF NOT EXISTS peers (
    company TEXT, rank INTEGER, peer_key TEXT, peer_name TEXT, symbol TEXT,
    market_cap_cr REAL, debt_to_equity REAL, return_1y_pct REAL,
    PRIMARY KEY (company, peer_key));
CREATE TABLE IF NOT EXISTS peer_symbols (peer_key TEXT PRIMARY KEY, symbol TEXT);
CREATE TABLE IF NOT EXISTS stockscans_companies (
    peer_key TEXT PRIMARY KEY, name TEXT, industry TEXT, market_cap_cr REAL,
    debt_to_equity REAL, return_1y_pct REAL, symbol TEXT, date_fetched TEXT);
CREATE TABLE IF NOT EXISTS peer_coverage (
    company TEXT PRIMARY KEY, date_fetched TEXT, peer_count INTEGER, status TEXT);
CREATE TABLE IF NOT EXISTS index_members (symbol TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS prices (
    symbol TEXT, date TEXT, close REAL, PRIMARY KEY (symbol, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS skipped_peers (
    company TEXT, peer TEXT, reason TEXT, PRIMARY KEY (company, peer));
CREATE TABLE IF NOT EXISTS fill_log (
    symbol TEXT, date TEXT, PRIMARY KEY (symbol, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS group_metrics (company TEXT PRIMARY KEY, result BLOB);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def connect(path=None):
    """Open the database, creating the tables on first use."""
    path = Path(path or DB_PATH)
    path.parent.mkdir(exist_ok=True)
    connection = sqlite3.connect(path, timeout=60)
    connection.executescript(SCHEMA)
    return connection


def read_table(sql, params=(), path=None):
    with closing(connect(path)) as db:
        return pd.read_sql_query(sql, db, params=list(params))


def write_rows(sql, rows, path=None):
    """Run one INSERT/UPDATE/DELETE for many rows, all or nothing."""
    with closing(connect(path)) as db, db:
        db.executemany(sql, rows)


def set_meta(key, value, path=None):
    write_rows("INSERT OR REPLACE INTO meta VALUES (?, ?)", [(key, str(value))], path)


def get_meta(key, path=None):
    found = read_table("SELECT value FROM meta WHERE key = ?", [key], path)
    return None if found.empty else found["value"][0]


def load_prices(symbols, path=None):
    """Prices as a table: one row per date, one column per symbol. Reads only these symbols."""
    marks = ",".join("?" * len(symbols))
    rows = read_table(f"SELECT * FROM prices WHERE symbol IN ({marks})", symbols, path)
    return to_wide(rows)


def load_all_prices(path=None):
    return to_wide(read_table("SELECT * FROM prices", path=path))


def to_wide(rows):
    wide = rows.pivot(index="date", columns="symbol", values="close")
    wide.index = pd.to_datetime(wide.index)
    return wide.sort_index()


def save_group(company, result, path=None):
    """Store one company's precomputed results as compressed JSON (about 20 KB each)."""
    blob = zlib.compress(json.dumps(result).encode())
    write_rows("INSERT OR REPLACE INTO group_metrics VALUES (?, ?)", [(company, blob)], path)


def load_group(company, path=None):
    found = read_table("SELECT result FROM group_metrics WHERE company = ?", [company], path)
    return None if found.empty else json.loads(zlib.decompress(found["result"][0]))
