"""Make the small database that goes online:  python -m src.hosted

GitHub refuses files over 100 MB, so the online copy holds the Nifty 500 companies and the peers they
use, compressed. The dashboard unpacks it when the full database is not there.
"""
import gzip
import os
import shutil
import tempfile

from src import store

PACKED = store.DB_PATH.with_name("nifty500.db.gz")


def pack():
    """Copy the Nifty 500 companies and their peers from the full database into PACKED."""
    listed = set(store.read_table("SELECT symbol FROM universe")["symbol"])
    companies = sorted(listed & set(store.read_table("SELECT symbol FROM index_members")["symbol"]))
    needed = {*companies, store.NIFTY}
    for company in companies:
        needed.update(store.load_group(company)["peers"])
    with tempfile.TemporaryDirectory() as folder:
        small = os.path.join(folder, "small.db")
        with store.closing(store.connect(small)) as db:
            db.execute("ATTACH ? AS full", (str(store.DB_PATH),))
            db.execute("CREATE TEMP TABLE companies (symbol TEXT)")
            db.execute("CREATE TEMP TABLE needed (symbol TEXT)")
            db.executemany("INSERT INTO companies VALUES (?)", [(symbol,) for symbol in companies])
            db.executemany("INSERT INTO needed VALUES (?)", [(symbol,) for symbol in needed])
            db.execute("INSERT INTO meta SELECT * FROM full.meta")
            for table in ("universe", "prices"):
                db.execute(f"INSERT INTO {table} SELECT * FROM full.{table} WHERE symbol IN (SELECT symbol FROM needed)")
            for table in ("peers", "skipped_peers", "group_metrics"):
                db.execute(f"INSERT INTO {table} SELECT * FROM full.{table} "
                           "WHERE company IN (SELECT symbol FROM companies)")
            db.commit()
        with open(small, "rb") as source, gzip.open(PACKED, "wb") as target:
            shutil.copyfileobj(source, target)
    return len(companies), len(needed) - 1


def use_packed_copy():
    """Online there is no full database, so unpack the small one and read that. Runs on every page load."""
    unpacked = PACKED.with_suffix("")
    if (store.DB_PATH.exists() and store.DB_PATH != unpacked) or not PACKED.exists():
        return
    if not unpacked.exists() or unpacked.stat().st_mtime < PACKED.stat().st_mtime:  # first visit or a new upload
        with tempfile.NamedTemporaryFile(dir=PACKED.parent, delete=False) as target, gzip.open(PACKED) as source:
            shutil.copyfileobj(source, target)
        os.utime(target.name, (PACKED.stat().st_mtime,) * 2)
        os.replace(target.name, unpacked)  # in one step, so no visitor ever reads half a file
    store.DB_PATH = unpacked


if __name__ == "__main__":
    kept, stocks = pack()
    print(f"{PACKED.name}: {kept} companies, {stocks} stocks with prices, {PACKED.stat().st_size / 1e6:.0f} MB")
