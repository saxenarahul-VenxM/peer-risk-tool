"""The small Nifty 500 copy that goes online."""
import os

import pytest

from src import hosted, store
from src.store import NIFTY


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A full database: BIG is in the Nifty 500, PEER is its peer, OTHER is neither."""
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "peer_risk.db")
    monkeypatch.setattr(hosted, "PACKED", tmp_path / "nifty500.db.gz")
    store.write_rows("INSERT INTO universe (symbol, name) VALUES (?, ?)", [(s, s) for s in ("BIG", "PEER", "OTHER")])
    store.write_rows("INSERT INTO index_members VALUES (?)", [("BIG",), ("NOTLISTED",)])
    store.write_rows("INSERT INTO prices VALUES (?, '2024-01-01', 10)", [(s,) for s in ("BIG", "PEER", "OTHER", NIFTY)])
    store.write_rows("INSERT INTO peers (company, rank, peer_key, peer_name, symbol) VALUES (?, 1, ?, ?, ?)",
                     [("BIG", "PEER", "PEER", "PEER"), ("OTHER", "PEER", "PEER", "PEER")])
    store.write_rows("INSERT INTO skipped_peers VALUES (?, 'X', 'why')", [("BIG",), ("OTHER",)])
    for company in ("BIG", "PEER", "OTHER"):
        store.save_group(company, {"peers": ["PEER"] if company == "BIG" else []})
    store.set_meta("last_update", "first")
    return tmp_path


def names(table, column):
    return sorted(store.read_table(f"SELECT {column} AS c FROM {table}")["c"])


def test_small_copy_keeps_index_companies_and_their_peers(folder):
    hosted.pack()
    os.remove(folder / "peer_risk.db")
    hosted.use_packed_copy()
    assert names("group_metrics", "company") == ["BIG"]
    assert names("universe", "symbol") == ["BIG", "PEER"]
    assert names("prices", "symbol") == ["BIG", "PEER", NIFTY]
    assert names("peers", "company") == names("skipped_peers", "company") == ["BIG"]
    assert store.get_meta("last_update") == "first"


def test_the_full_database_is_used_when_it_exists(folder):
    hosted.pack()
    hosted.use_packed_copy()
    assert store.DB_PATH == folder / "peer_risk.db" and len(names("universe", "symbol")) == 3


def test_a_newer_upload_replaces_the_unpacked_copy(folder):
    hosted.pack()
    full = (folder / "peer_risk.db").read_bytes()
    os.remove(folder / "peer_risk.db")
    hosted.use_packed_copy()
    (folder / "peer_risk.db").write_bytes(full)
    store.DB_PATH = folder / "peer_risk.db"
    store.set_meta("last_update", "second")
    hosted.pack()
    os.utime(hosted.PACKED, (2_000_000_000, 2_000_000_000))
    os.remove(folder / "peer_risk.db")
    hosted.use_packed_copy()
    assert store.get_meta("last_update") == "second"
