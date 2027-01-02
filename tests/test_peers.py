import json

import pandas as pd
import pytest

from src import fallback_peers, fetch_peers, store, universe

UNIVERSE = pd.DataFrame({
    "symbol": ["BIG", "NEAR", "FAR", "OTHER", "NOTAG"], "name": list("abcde"),
    "industry": ["Cables", "Cables", "Cables", "Banks", None],
    "market_cap_cr": [100.0, 90, 5, 100, 50]})

ANSWER = """Companies: "POLYCAB" → Polycab India Ltd (companyKey 26603, POLYCAB).

## Peers — Cables Power (by market cap)

| Company | Key | Mcap (₹ Cr) | D/E | Ret 1Y |
|---|---|---|---|---|
| Bigger Ltd | 1 | 200,000 | — | — |
| **Polycab India Ltd** | 26603 | 106,778 | 0.01 | -7.2% |
| KEI Industries Ltd | 4679 | 33,690 | 0.04 | -20.1% |
| Peer median | — | 3,389 | 0.41 | 13.0% |
"""


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "test.db"
    universe.save_universe(pd.DataFrame([
        ["AAA", "Twin Limited", "", "", ""], ["AAB", "Twin Ltd.", "", "", ""],
        ["KEI", "KEI Industries Limited", "", "", ""], ["POLYCAB", "Polycab India Limited", "", "", ""],
        ["ZED", "Zed & Sons Limited", "", "", ""]],
        columns=["symbol", "name", "isin", "series", "listed_on"]), path)
    return path


def test_add_and_remove_without_duplicates():
    peers = fallback_peers.add_peer("BIG", ["NEAR"], "FAR")
    assert peers == ["NEAR", "FAR"]
    assert fallback_peers.add_peer("BIG", peers, "NEAR") == peers
    assert fallback_peers.add_peer("BIG", peers, "BIG") == peers  # never a peer of itself
    assert fallback_peers.remove_peer(peers, "NEAR") == ["FAR"]
    assert fallback_peers.remove_peer(peers, "MISSING") == peers


def suggest(company, saved, universe):
    """saved: {company: its StockScans peers}. Their StockScans size is always 100."""
    def saved_peers_of(asked):
        return pd.DataFrame({"symbol": saved.get(asked, []), "market_cap_cr": 100.0})
    return fallback_peers.suggest_peers(company, saved_peers_of, universe)


def sized(**sizes):
    return pd.DataFrame({"symbol": list(sizes), "industry": None, "market_cap_cr": sizes.values()})


def test_fallback_only_when_nothing_is_saved():
    assert suggest("BIG", {"BIG": ["OTHER", None, "OTHER"]}, UNIVERSE) == (["OTHER"], "StockScans")
    assert suggest("BIG", {}, UNIVERSE) == (["NEAR", "FAR"], "industry-based")
    assert suggest("BIG", {"BIG": [None, None]}, UNIVERSE) == (["NEAR", "FAR"], "industry-based")  # BSE-only peers


def test_peers_within_10_percent_and_the_market_leader():
    universe = sized(CO=100.0, UP=110, SAME=101, DOWN=90, OVER=111, UNDER=89, SECOND=500, LEADER=900)
    peers = ["LEADER", "SECOND", "OVER", "UP", "SAME", "DOWN", "UNDER"]
    assert suggest("CO", {"CO": peers}, universe)[0] == ["SAME", "UP", "DOWN", "LEADER"]
    assert suggest("LEADER", {"LEADER": ["SECOND", "OVER", "UP", "SAME"]}, universe)[0] == ["SECOND", "OVER", "UP"]


def test_the_nearest_in_size_fill_up_to_three():
    universe = sized(CO=100.0, NEAR=105, DOUBLE=200, HALF=45, TINY=1, LEADER=5000)
    assert suggest("CO", {"CO": ["LEADER", "DOUBLE", "NEAR", "HALF", "TINY"]}, universe)[0] == ["NEAR", "DOUBLE", "HALF", "LEADER"]


def test_the_leader_is_found_beyond_the_saved_list():
    # StockScans gives only the companies nearest in size, so the leader may be on the list of a bigger peer.
    universe = sized(CO=100.0, A=101, B=99, C=100, MID=300, TOP=900)
    saved = {"CO": ["MID", "A", "B", "C"], "MID": ["TOP", "CO"], "TOP": ["MID"]}
    assert suggest("CO", saved, universe)[0] == ["C", "A", "B", "TOP"]


def test_sizes_come_from_stockscans_when_yahoo_has_none():
    universe = sized(CO=100.0, A=None, B=50, C=60, D=70)
    assert suggest("CO", {"CO": ["B", "C", "D", "A"]}, universe)[0] == ["A", "D", "C"]
    universe = sized(CO=None, A=1.0, B=50)  # its own size is unknown, so nothing can be left out
    assert suggest("CO", {"CO": ["B", "A"]}, universe)[0] == ["B", "A"]


def test_no_industry_tag_means_no_suggestions():
    assert suggest("NOTAG", {}, UNIVERSE)[0] == [] and suggest("UNKNOWN", {}, UNIVERSE)[0] == []


def test_peers_to_add_by_hand_come_nearest_first():
    universe = sized(CO=100.0, FAR=900, NEAR=90, MID=300)
    saved = pd.DataFrame({"symbol": ["FAR", "MID", None, "NEAR"], "market_cap_cr": 1.0})
    assert fallback_peers.nearest_first("CO", saved, universe) == ["NEAR", "MID", "FAR"]


def test_parse_answer():
    company, peers = fetch_peers.parse_peers(ANSWER)
    assert company == "POLYCAB"
    assert [peer["peer_name"] for peer in peers] == ["Bigger Ltd", "KEI Industries Ltd"]
    assert peers[0]["debt_to_equity"] is None
    assert peers[1]["market_cap_cr"] == 33690 and peers[1]["return_1y_pct"] == -20.1


def test_symbols_line_up_with_names_even_when_names_repeat(db):
    # Regression: two companies with the same name once shifted every symbol after them.
    fetch_peers.save_peers("POLYCAB", fetch_peers.parse_peers(ANSWER)[1], path=db)
    fetch_peers.resolve_symbols(db)
    saved = store.read_table("SELECT peer_name, symbol FROM peers", path=db)
    assert dict(zip(saved["peer_name"], saved["symbol"]))["KEI Industries Ltd"] == "KEI"
    assert fetch_peers.unresolved(db)["peer_name"].tolist() == ["Bigger Ltd"]


def log_line(kind, **block):
    return json.dumps({"timestamp": "2026-12-27T06:00:00Z", "message": {"content": [{"type": kind, **block}]}})


def write_log(tmp_path, asked, answer):
    log = tmp_path / "log.jsonl"
    log.write_text("\n".join([
        log_line("tool_use", id="1", name="x__getPeers", input={"companyKey": asked}),
        log_line("tool_result", tool_use_id="1", content=answer)]), encoding="utf-8")
    return log


def test_job_resumes_and_checks_the_match(db, tmp_path):
    assert fetch_peers.ingest(write_log(tmp_path, "POLYCAB", ANSWER), db) == ["POLYCAB"]
    assert "POLYCAB" not in fetch_peers.next_batch(path=db)
    # StockScans answered about Polycab when asked about ZED: nothing may be saved for ZED.
    assert fetch_peers.ingest(write_log(tmp_path, "ZED", ANSWER), db) == []
    status = store.read_table("SELECT status FROM peer_coverage WHERE company = 'ZED'", path=db)
    assert "matched POLYCAB instead" in status["status"][0]


def test_quota_message_stops_the_job_for_that_day_only(db, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_peers, "today", lambda: "2026-12-27")
    fetch_peers.ingest(write_log(tmp_path, "KEI", "Daily quota exhausted. Try tomorrow."), db)
    assert fetch_peers.next_batch(path=db) == []
    monkeypatch.setattr(fetch_peers, "today", lambda: "2026-12-28")
    assert "KEI" in fetch_peers.next_batch(path=db)


def test_search(db):
    assert universe.search("polycab", db)["symbol"].tolist() == ["POLYCAB"]
    assert universe.search("industries", db)["symbol"].tolist() == ["KEI"]
    assert universe.search("&", db)["symbol"].tolist() == ["ZED"]


@pytest.fixture
def db_with_index(db):
    # KEI is small but in the Nifty 500; POLYCAB is large but, in this test, outside it.
    store.write_rows("UPDATE universe SET market_cap_cr = ? WHERE symbol = ?", [(10, "KEI"), (900, "POLYCAB")], db)
    fetch_peers.save_index_members(["KEI"], db)
    return db


def test_nifty_500_comes_first(db_with_index):
    assert fetch_peers.next_batch(1, db_with_index) == ["KEI"]


def test_rest_follows_when_index_is_covered(db_with_index):
    fetch_peers.save_peers("KEI", [], path=db_with_index)
    assert fetch_peers.next_batch(1, db_with_index) == ["POLYCAB"]


def test_a_mistyped_symbol_leaves_no_trace(db, tmp_path):
    fetch_peers.ingest(write_log(tmp_path, "TYPO", '"TYPO" is not a clear match.'), db)
    assert store.read_table("SELECT * FROM peer_coverage", path=db).empty


def screen(rows):
    head = "| companyKey | Name | Industry | Market Capitalization | Returns 1Y | Debt To Equity | Link |\n|---|---|---|---|---|---|---|\n"
    return "## Stock screen\n\n**9 stocks match**\n\n" + head + "\n".join(
        f"| {key} | {name} | {industry} | {cap} | — | 0.5 | https://www.stockscans.in/company/{link} |"
        for key, name, industry, cap, link in rows)


def write_screen_log(tmp_path, rows):
    log = tmp_path / "screen.jsonl"
    log.write_text("\n".join([
        log_line("tool_use", id="9", name="x__screenStocks", input={"limit": 200}),
        log_line("tool_result", tool_use_id="9", content=screen(rows))]), encoding="utf-8")
    return log


def test_screener_rows_become_peer_lists(db, tmp_path):
    rows = [(1, "Big BSE Ltd", "Cables", 900, "BSE:ZED"), (2, "KEI Industries Ltd", "Cables", 500, "NSE:KEI"),
            (3, "Renamed Ltd", "Cables", 400, "NSE:POLYCAB"), (4, "Zed & Sons Ltd", "Paints", 450, "NSE:ZED")]
    fetch_peers.ingest(write_screen_log(tmp_path, rows), db)
    assert fetch_peers.build_from_screener(db) == ["KEI", "POLYCAB", "ZED"]
    saved = store.read_table("SELECT * FROM peers WHERE company = 'KEI' ORDER BY rank", path=db)
    # A BSE-only ticker never counts as an NSE symbol; an NSE link does, even after a change of name.
    assert saved["symbol"].fillna("").tolist() == ["", "POLYCAB"] and saved["debt_to_equity"].tolist() == [0.5, 0.5]
    status = store.read_table("SELECT * FROM peer_coverage", path=db).set_index("company")["status"]
    assert status["KEI"] == "done (screener)" and status["ZED"] == "no peers"  # alone in its industry


def test_screener_never_replaces_a_getpeers_answer(db, tmp_path):
    fetch_peers.ingest(write_log(tmp_path, "POLYCAB", ANSWER), db)
    fetch_peers.ingest(write_screen_log(tmp_path, [(26603, "Polycab India Ltd", "Cables", 9, "NSE:POLYCAB")]), db)
    assert "POLYCAB" not in fetch_peers.build_from_screener(db)


def test_a_newer_screen_replaces_an_old_getpeers_answer(db, tmp_path):
    fetch_peers.ingest(write_log(tmp_path, "POLYCAB", ANSWER), db)
    log = write_screen_log(tmp_path, [(26603, "Polycab India Ltd", "Cables", 9, "NSE:POLYCAB"), (4679, "KEI Industries Ltd", "Cables", 8, "NSE:KEI")])
    log.write_text(log.read_text(encoding="utf-8").replace("2026-12-27", "2027-01-02"), encoding="utf-8")
    fetch_peers.ingest(log, db)
    assert "POLYCAB" in fetch_peers.build_from_screener(db)


def test_a_screen_without_debt_does_not_blank_it(db, tmp_path):
    log = write_screen_log(tmp_path, [(4679, "KEI Industries Ltd", "Cables", 8, "NSE:KEI")])
    lines = log.read_text(encoding="utf-8")
    log.write_text(lines + "\n" + lines.replace("Debt To Equity", "Other"), encoding="utf-8")
    fetch_peers.ingest(log, db)
    assert store.read_table("SELECT debt_to_equity FROM stockscans_companies", path=db)["debt_to_equity"][0] == 0.5


def test_the_bse_entry_corrects_a_missed_bonus_but_not_another_company():
    nse = {"marketCap": 100e7, "sharesOutstanding": 10, "regularMarketPrice": 50}
    bse = {"marketCap": 200e7, "sharesOutstanding": 20, "regularMarketPrice": 50.5}
    assert fallback_peers.market_cap_cr(nse, bse) == 200
    assert fallback_peers.market_cap_cr({"regularMarketPrice": 50}, bse) == 200  # no size on NSE
    assert fallback_peers.market_cap_cr(nse, {**bse, "regularMarketPrice": 300}) == 100  # another company
    assert fallback_peers.market_cap_cr(nse, {}) == 100 and fallback_peers.market_cap_cr({}, {}) is None


def test_window_is_the_21_companies_around_the_company():
    ranked = list(range(30))
    assert fetch_peers.nearest(ranked, 15) == [n for n in range(5, 26) if n != 15]
    assert fetch_peers.nearest(ranked, 0) == list(range(1, 21))  # the largest: only smaller peers
    assert fetch_peers.nearest(ranked, 29) == list(range(9, 29))  # the smallest: only larger peers
    assert fetch_peers.nearest([7, 8, 9], 1) == [7, 9]


def test_nse_companies_with_a_bse_link_are_recognised(db, tmp_path):
    # StockScans links some NSE companies to their BSE page. The name, or a getPeers answer, identifies them.
    rows = [(1, "Zed & Sons Ltd", "Cables", 900, "BSE:ZED"), (26603, "Polycab (India) Cables", "Cables", 500, "BSE:POLYCAB"),
            (4679, "KEI Industries Ltd", "Cables", 400, "NSE:KEI")]
    fetch_peers.ingest(write_log(tmp_path, "POLYCAB", ANSWER), db)
    fetch_peers.ingest(write_screen_log(tmp_path, rows), db)
    assert fetch_peers.build_from_screener(db) == ["KEI", "ZED"]
    saved = store.read_table("SELECT symbol FROM peers WHERE company = 'KEI' ORDER BY rank", path=db)
    assert saved["symbol"].tolist() == ["ZED", "POLYCAB"]


def test_getpeers_answers_add_companies_the_screener_hides(db, tmp_path):
    # The screener filter hides companies without a debt figure; "Bigger Ltd" is one of them.
    fetch_peers.ingest(write_log(tmp_path, "POLYCAB", ANSWER), db)
    fetch_peers.ingest(write_screen_log(tmp_path, [(4679, "KEI Industries Ltd", "Cables Power", 9, "NSE:KEI")]), db)
    fetch_peers.build_from_screener(db)
    saved = store.read_table("SELECT peer_name FROM peers WHERE company = 'KEI' ORDER BY rank", path=db)
    assert saved["peer_name"].tolist() == ["Bigger Ltd", "Polycab India Ltd"]
    assert fetch_peers.check_screener(db) == (1, {})


def test_an_answer_about_an_unlisted_company_is_not_saved(db, tmp_path):
    unlisted = ANSWER.replace("POLYCAB", "UNLISTED")
    assert fetch_peers.ingest(write_log(tmp_path, "UNLISTED", unlisted), db) == []
    assert store.read_table("SELECT * FROM peer_coverage", path=db).empty
