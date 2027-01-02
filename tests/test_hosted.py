"""The small Nifty 500 copy that goes online, and its daily update."""
import os
import threading

import pytest

from src import demergers, fallback_peers, fetch_actions, fetch_candles, fetch_prices, hosted, store, universe
from src.indices import INDICES
from src.store import NIFTY


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A full database: BIG is in the Nifty 500, PEER is its peer, OTHER is neither."""
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "peer_risk.db")
    monkeypatch.setattr(hosted, "FOLDER", tmp_path / "online")
    monkeypatch.setattr(hosted, "UNPACKED", tmp_path / "online.db")
    monkeypatch.setattr(demergers, "FILE", tmp_path / "online" / "actions.csv")
    monkeypatch.setattr(fetch_actions, "update", lambda: False)
    monkeypatch.setattr(universe, "refresh_index_members", lambda: [])
    monkeypatch.setattr(fallback_peers, "refresh_industry_tags", lambda: (0, []))
    store.write_rows("INSERT INTO universe (symbol, name) VALUES (?, ?)", [(s, s) for s in ("BIG", "PEER", "OTHER")])
    store.write_rows("INSERT INTO index_members VALUES (?)", [("BIG",), ("NOTLISTED",)])
    store.write_rows("INSERT INTO prices VALUES (?, ?, 10.5)",
                     [(s, day) for s in ("BIG", "PEER", "OTHER", NIFTY) for day in ("2024-01-01", "2024-01-02")
                      if (s, day) != ("PEER", "2024-01-01")])
    store.write_rows("INSERT INTO peers (company, rank, peer_key, peer_name, symbol) VALUES (?, 1, ?, ?, ?)",
                     [("BIG", "500001", "PEER", "PEER"), ("BIG", "500002", "Unlisted", None),
                      ("OTHER", "PEER", "PEER", "PEER")])
    store.write_rows("INSERT INTO skipped_peers VALUES (?, 'X', 'why')", [("BIG",), ("OTHER",)])
    for company in ("BIG", "PEER", "OTHER"):
        store.save_group(company, {"peers": ["PEER"] if company == "BIG" else []})
    store.set_meta("last_update", "first")
    store.set_meta("last_price_date", "2024-01-02")
    hosted.pack()
    return tmp_path


def names(table, column):
    return sorted(store.read_table(f"SELECT DISTINCT {column} AS c FROM {table}")["c"])


def answer_with(monkeypatch, new_prices, missing=()):
    """Stand in for Yahoo: save these (symbol, date, price) rows and report these symbols as missing."""
    def update_prices(symbols, path=None):
        assert symbols == ["BIG", "PEER", *INDICES]
        store.write_rows("INSERT OR REPLACE INTO prices VALUES (?, ?, ?)", new_prices)
        return list(missing)
    monkeypatch.setattr(fetch_prices, "update_prices", update_prices)
    monkeypatch.setattr(fetch_candles, "update_candles", lambda companies: [] if companies == ["BIG"] else companies)


def test_small_copy_keeps_index_companies_and_their_peers(folder):
    os.remove(folder / "peer_risk.db")
    hosted.use_packed_copy()
    assert names("index_members", "symbol") == ["BIG"]
    assert names("universe", "symbol") == ["BIG", "PEER"]
    assert names("prices", "symbol") == ["BIG", "PEER", NIFTY]
    assert names("peers", "company") == names("skipped_peers", "company") == ["BIG"]
    assert names("peers", "peer_key") == ["500001", "500002"]
    assert store.read_table("SELECT * FROM peers WHERE symbol IS NULL")["peer_name"].tolist() == ["Unlisted"]
    assert len(store.read_table("SELECT * FROM prices WHERE symbol = 'PEER'")) == 1  # the gap stays a gap
    assert store.load_prices(["BIG"])["BIG"].tolist() == [10.5, 10.5]
    assert store.get_meta("last_update") == "first"


def test_the_full_database_is_used_when_it_exists(folder):
    hosted.use_packed_copy()
    assert store.DB_PATH == folder / "peer_risk.db" and len(names("universe", "symbol")) == 3


def test_daily_update_adds_the_new_day_and_the_open_app_sees_it(folder, monkeypatch):
    answer_with(monkeypatch, [(s, "2024-01-03", 11) for s in ("BIG", NIFTY)])
    os.remove(folder / "peer_risk.db")
    hosted.use_packed_copy()  # the app is already open on the old copy
    hosted.refresh()
    os.utime(hosted.FOLDER / "meta.csv", (2_000_000_000, 2_000_000_000))
    hosted.use_packed_copy()
    assert store.get_meta("last_price_date") == "2024-01-03" and store.get_meta("last_update") != "first"
    assert store.load_prices(["BIG"])["BIG"].tolist() == [10.5, 10.5, 11]


def test_daily_update_brings_new_sizes_and_new_index_companies(folder, monkeypatch):
    answer_with(monkeypatch, [(NIFTY, "2024-01-03", 11)])
    monkeypatch.setattr(fetch_candles, "update_candles", lambda companies: [])
    monkeypatch.setattr(universe, "refresh_index_members", lambda: store.write_rows("INSERT INTO index_members VALUES (?)", [("PEER",)]) or ["PEER"])
    monkeypatch.setattr(fallback_peers, "refresh_industry_tags",
                        lambda: store.write_rows("UPDATE universe SET market_cap_cr = ?", [(1234.56,)]) or (2, []))
    hosted.refresh()
    os.remove(folder / "peer_risk.db")
    hosted.use_packed_copy()
    assert names("index_members", "symbol") == ["BIG", "PEER"] and names("universe", "market_cap_cr") == [1234.6]


def test_a_new_demerger_alone_makes_the_open_app_read_again(folder, monkeypatch):
    answer_with(monkeypatch, [])
    monkeypatch.setattr(fetch_actions, "update", lambda: True)  # prices came at 5 pm, NSE's list at 8 pm
    hosted.refresh()
    assert "first" not in (hosted.FOLDER / "meta.csv").read_text(encoding="utf-8")


def test_daily_update_never_touches_the_full_database(folder, monkeypatch):
    before = (folder / "peer_risk.db").read_bytes()
    answer_with(monkeypatch, [(NIFTY, "2024-01-03", 11)])
    hosted.refresh()
    assert (folder / "peer_risk.db").read_bytes() == before


@pytest.mark.parametrize("missing", [[], [NIFTY]])
def test_files_stay_as_they_are_on_a_holiday_or_when_yahoo_refuses(folder, monkeypatch, missing):
    before = {file.name: file.read_bytes() for file in hosted.FOLDER.iterdir()}
    answer_with(monkeypatch, [("BIG", "2024-01-03", 11)] if missing else [], missing)
    if missing:
        with pytest.raises(SystemExit):
            hosted.refresh()
    else:
        hosted.refresh()
    assert {file.name: file.read_bytes() for file in hosted.FOLDER.iterdir()} == before


def test_an_empty_database_does_not_hide_the_online_copy(folder):
    os.remove(folder / "peer_risk.db")
    assert store.get_meta("last_update") is None  # only asking creates an empty file
    assert (folder / "peer_risk.db").exists()
    hosted.use_packed_copy()
    assert store.get_meta("last_update") == "first"


def test_visitors_arriving_together_build_the_database_once(folder, monkeypatch):
    built, replace = [], os.replace
    monkeypatch.setattr(os, "replace", lambda *files: (built.append(files), replace(*files)))
    visitors = [threading.Thread(target=hosted.unpack) for _ in range(4)]
    for visitor in visitors:
        visitor.start()
    for visitor in visitors:
        visitor.join()
    assert len(built) == 1


def test_peers_left_out_for_their_size_can_still_be_added_online(folder):
    store.save_group("BIG", {"peers": []})  # PEER is saved as a peer, but was not suggested
    hosted.pack()
    os.remove(folder / "peer_risk.db")
    hosted.use_packed_copy()
    assert names("universe", "symbol") == ["BIG", "PEER"]
