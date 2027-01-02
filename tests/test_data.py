"""Cleaning, price updates, the full analysis and storage."""
import numpy as np
import pandas as pd
import pytest

from src import fetch_prices, precompute, regimes, store, universe, update
from src.clean import clean_prices
from src.store import NIFTY


@pytest.fixture
def raw():
    dates = pd.bdate_range("2019-01-01", "2024-12-31")
    moves = np.random.default_rng(2).normal(0.0005, 0.01, (len(dates), 4))
    moves[:, :3] += moves[:, [3]]  # every stock also follows the market
    prices = pd.DataFrame(100 * np.exp(moves.cumsum(axis=0)), index=dates, columns=["CO", "P1", "P2", NIFTY])
    return prices


def test_short_gaps_are_filled_and_logged(raw):
    gap = raw.index[100:103]
    raw.loc[gap, "P1"] = np.nan
    prices, skipped, fills = clean_prices(raw, "CO", ["P1"], raw.index[0], raw.index[-1])
    assert not skipped and len(prices) == len(raw)
    assert (prices.loc[gap, "P1"] == raw["P1"].iloc[99]).all()
    assert fills == {"P1": [str(day.date()) for day in gap]}


def test_unusable_peers_are_skipped_with_a_reason(raw):
    raw.loc[raw.index[100:104], "P1"] = np.nan
    raw.loc[raw.index[:900], "P2"] = np.nan
    prices, skipped, _ = clean_prices(raw, "CO", ["P1", "P2", "NOPE"], raw.index[0], raw.index[-1])
    assert list(prices) == ["CO", NIFTY]
    assert "gap" in skipped["P1"] and "start only on" in skipped["P2"] and "no price" in skipped["NOPE"]


def test_dates_missing_for_company_or_nifty_are_dropped(raw):
    raw.iloc[5, 0] = np.nan
    raw.iloc[7, 3] = np.nan
    prices, _, _ = clean_prices(raw, "CO", ["P1"], raw.index[0], raw.index[-1])
    assert len(prices) == len(raw) - 2 and not prices.isna().any().any()


def test_analysis_agrees_with_itself(raw):
    result = precompute.analyse(raw, "CO", ["P1", "P2"], "2020-01-01", "2024-12-31")
    assert result["members"] == ["CO", "P1", "P2"]
    assert len(result["dates"]) == len(result["sector"]["index"]) == len(result["curves"]["nifty"])
    assert {curve[0] for curve in result["curves"].values()} == {100_000}
    assert result["stocks"]["CO"]["std"] ** 2 == pytest.approx(result["covariance"][0][0])


def test_company_without_peers_still_works(raw):
    result = precompute.analyse(raw, "CO", [], "2020-01-01", "2024-12-31")
    assert result["sector"] is None and result["rolling"]["values"] == []
    assert "error" in precompute.analyse(raw, "GONE", [], "2020-01-01", "2024-12-31")


def test_calm_versus_stress(raw):
    result = regimes.compare(raw, "CO", ["P1", "P2"])
    assert result["members"] == ["CO", "P1", "P2"]
    assert result["stress"]["start"] >= "2020-02-01" and result["calm"]["end"] <= "2020-01-31"
    assert all(window["start"] <= day <= window["end"] for window in (result["calm"], result["stress"])
               for days in window["fall_dates"].values() for day in days)
    raw.loc[:"2021-01-01", "CO"] = np.nan
    assert "not have been listed" in regimes.compare(raw, "CO", ["P1"])["error"]


def test_falls_in_the_stress_window(raw):
    days = raw.loc["2020-02-01":"2020-04-30"].index
    path = np.interp(range(len(days)), [0, 10, 30, len(days) - 1], [100, 120, 60, 90])
    raw.loc[days, "CO"] = path  # from 120 to 60: half is lost
    raw.loc[days, "P1"] = 2 * path
    raw.loc[days, NIFTY] = np.linspace(100, 80, len(days))
    stress = regimes.compare(raw, "CO", ["P1"])["stress"]
    assert stress["falls"] == pytest.approx({"company": -0.5, "mix": -0.5, "nifty": -0.2})
    # The Nifty falls over the whole window, in which both stocks went from 100 to 90.
    assert stress["with_nifty"] == pytest.approx({"company": -0.1, "mix": -0.1, "nifty": -0.2})
    assert stress["removed"] == pytest.approx(0, abs=1e-9)  # in perfect step, mixing removes nothing
    raw.loc[days, "P1"] = 100 + np.arange(len(days)) % 2  # almost still, so half the money is safe
    stress = regimes.compare(raw, "CO", ["P1"])["stress"]
    assert -0.3 < stress["falls"]["mix"] < -0.25 and stress["removed"] > 0


def test_own_weights_in_the_crisis(raw):
    stress = regimes.compare(raw, "CO", ["P1"], weights={"CO": 1.0, "P1": 0.0})["stress"]
    assert stress["falls"]["mix"] == pytest.approx(stress["falls"]["company"]) and stress["removed"] == pytest.approx(0)
    assert "gave a weight" in regimes.compare(raw, "CO", ["P1"], weights={"GONE": 1.0})["error"]


def test_a_company_listed_later_gets_a_later_fall(raw):
    assert regimes.later_fall(raw, "CO", []) is None
    raw.loc[:"2021-12-31", "CO"] = np.nan
    raw[NIFTY] = 100 + 0.01 * np.arange(len(raw))  # never falls
    assert "error" in regimes.compare(raw, "CO", ["P1"]) and regimes.later_fall(raw, "CO", ["P1"]) is None
    fall = raw.loc["2023-03-01":"2023-04-28"].index
    raw.loc[fall, NIFTY] = np.linspace(raw.loc["2023-02-28", NIFTY], 90, len(fall))
    calm, stress, size = regimes.later_fall(raw, "CO", ["P1"])
    assert calm[1] < stress[0] and stress[0] in ("2023-02-28", "2023-03-01") and stress[1] == "2023-04-28"
    assert calm[0] >= "2022-01-01" and size == pytest.approx(90 / raw.loc["2023-02-28", NIFTY] - 1)
    assert "error" not in regimes.compare(raw, "CO", ["P1"], calm, stress)


def test_update_appends_new_days_and_reloads_after_a_split(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    days = [str(day.date()) for day in pd.bdate_range("2024-01-01", periods=8)]
    market = {s: pd.Series([100.0] * 7, days[:7]) for s in (NIFTY, "SAME", "SPLIT")}
    calls = []

    def fake_download(symbols, start):
        calls.append((tuple(symbols), start))
        return {s: market[s][market[s].index >= start] for s in symbols if s in market}, set()

    monkeypatch.setattr(fetch_prices, "download", fake_download)
    assert fetch_prices.update_prices(["SAME", "SPLIT", "GONE"], path) == ["GONE"]
    market = {s: pd.Series([100.0] * 8, days) for s in (NIFTY, "SAME")}
    market["SPLIT"] = pd.Series([50.0] * 8, days)  # a 1:2 split halves every old price
    calls.clear()
    fetch_prices.update_prices(["SAME", "SPLIT"], path)
    prices = store.load_prices(["SAME", "SPLIT"], path)
    assert len(prices) == 8 and (prices["SPLIT"] == 50).all() and (prices["SAME"] == 100).all()
    assert calls[-1] == (("SPLIT",), fetch_prices.FIRST_DATE)


def test_todays_unfinished_price_is_not_used():
    noon = pd.Timestamp("2026-12-24 12:00", tz=fetch_prices.IST)
    assert fetch_prices.last_finished_day(noon) == "2026-12-23"
    assert fetch_prices.last_finished_day(noon.replace(hour=17)) == "2026-12-24"


def test_group_round_trip(tmp_path):
    store.save_group("CO", {"a": [1.5, None]}, tmp_path / "test.db")
    assert store.load_group("CO", tmp_path / "test.db") == {"a": [1.5, None]}
    assert store.load_group("NONE", tmp_path / "test.db") is None


def test_sector_line_leaves_the_company_out(raw):
    result = precompute.analyse(raw, "CO", ["P1"], "2020-01-01", "2024-12-31")
    peer = raw.loc[result["start"]:result["end"], "P1"]
    assert result["sector"]["index"][-1] == pytest.approx(100 * peer.iloc[-1] / peer.iloc[0], abs=0.01)


def series(values, start="2024-01-01"):
    return pd.Series(values, pd.bdate_range(start, periods=len(values)), dtype=float)


def test_repeated_prices_of_a_suspended_stock_are_dropped():
    # Yahoo repeats the last price with zero volume while a stock is suspended (seen in ARIHANT).
    close = series([10, 11, 11, 11, 50])
    volume = series([900, 900, 0, 0, 900])
    kept = fetch_prices.tidy(close, volume, series([0] * 5))
    assert kept.tolist() == [10, 11, 50]


def test_a_new_price_with_missing_volume_is_kept():
    kept = fetch_prices.tidy(series([10, 11, 12]), series([900, 0, 900]), series([0] * 3))
    assert kept.tolist() == [10, 11, 12]


def test_recorded_split_that_prices_ignored_is_applied():
    # Seen in BANSALWIRE: prices fell to a fifth, but the 1:5 split is dated some days later.
    close, volume = series([100, 102, 20.6, 21, 21]), series([900] * 5)
    kept = fetch_prices.tidy(close, volume, series([0, 0, 0, 0, 5]))
    assert kept.tolist() == pytest.approx([20, 20.4, 20.6, 21, 21])


def test_falls_without_a_matching_split_are_left_alone():
    volume = series([900] * 4)
    demerger = series([100, 100, 34, 35])
    assert fetch_prices.tidy(demerger, volume, series([0] * 4)).tolist() == demerger.tolist()
    assert fetch_prices.tidy(demerger, volume, series([0, 0, 0, 10])).tolist() == demerger.tolist()
    # A split Yahoo already applied leaves no jump, so nothing may change.
    applied = series([20, 20.4, 20.6, 21])
    assert fetch_prices.tidy(applied, volume, series([0, 0, 5, 0])).tolist() == applied.tolist()


def test_a_newly_recorded_split_reloads_the_whole_history(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    days = [str(day.date()) for day in pd.bdate_range("2024-01-01", periods=8)]
    full, calls = pd.Series(100.0, days), []

    def fake_download(symbols, start):
        calls.append((tuple(symbols), start))
        return {s: full for s in symbols}, {"CO"} if len(calls) > 1 else set()

    monkeypatch.setattr(fetch_prices, "download", fake_download)
    fetch_prices.update_prices(["CO"], path)
    fetch_prices.update_prices(["CO"], path)
    assert calls[-1] == (("CO",), fetch_prices.FIRST_DATE)


def test_a_window_that_is_too_short_says_so(raw):
    error = regimes.compare(raw, "CO", ["P1"], stress=("2020-02-10", "2020-03-01"))["error"]
    assert "window is too short" in error and "at least 21" in error


def test_a_long_suspension_starts_the_dates_afterwards(raw):
    raw.iloc[700:800, 0] = np.nan
    result = precompute.analyse(raw, "CO", ["P1"], raw.index[0], raw.index[-1])
    assert result["start"] == str(raw.index[800].date())
    assert result["suspended"] == [str(raw.index[699].date()), str(raw.index[800].date())]
    assert precompute.analyse(raw, "P2", ["P1"], raw.index[0], raw.index[-1])["suspended"] is None


def test_big_moves_in_the_crisis_windows_are_reported(raw):
    raw.loc["2019-10-28", "P1"] *= 3
    moves = regimes.compare(raw, "CO", ["P1", "P2"])["big_moves"]
    assert [(symbol, day) for symbol, day, _ in moves] == [("P1", "2019-10-28"), ("P1", "2019-10-29")]


def test_a_price_that_never_moves_gives_a_reason_not_a_crash(raw):
    raw["P1"] = 50.0
    assert "never moves" in precompute.analyse(raw, "CO", ["P1", "P2"], raw.index[0], raw.index[-1])["skipped"]["P1"]
    assert "never moves" in precompute.analyse(raw, "P1", ["P2"], raw.index[0], raw.index[-1])["error"]
    assert "never moves" in regimes.compare(raw, "P1", ["P2"])["error"]
    assert "error" in regimes.compare(raw, "CO", ["P1"])


def test_crisis_message_when_no_peer_is_chosen(raw):
    assert "add at least one peer" in regimes.compare(raw, "CO", [])["error"]


def test_refused_downloads_are_reported(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    series = pd.Series(100.0, [str(day.date()) for day in pd.bdate_range("2024-01-01", periods=8)])
    monkeypatch.setattr(fetch_prices, "download", lambda symbols, start: ({s: series for s in symbols}, set()))
    fetch_prices.update_prices(["A", "B"], path)
    monkeypatch.setattr(fetch_prices, "download", lambda symbols, start: ({}, set()))
    assert fetch_prices.update_prices(["A", "B"], path) == [NIFTY, "A", "B"]


def test_update_stops_when_too_much_is_missing():
    symbols = [f"S{i}" for i in range(100)]
    update.stop_if_incomplete(symbols, symbols[:5])
    for missing in ([NIFTY], symbols[:30]):
        with pytest.raises(SystemExit, match="Run the update again"):
            update.stop_if_incomplete(symbols, missing)


def test_a_short_reload_does_not_erase_saved_prices(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    days = [str(day.date()) for day in pd.bdate_range("2024-01-01", periods=60)]
    full = pd.Series(100.0, days)
    monkeypatch.setattr(fetch_prices, "download", lambda symbols, start: ({s: full for s in symbols}, set()))
    fetch_prices.update_prices(["CO"], path)
    short = {NIFTY: full, "CO": full[-3:] / 2}  # looks like a split, but the reload brings only three days
    monkeypatch.setattr(fetch_prices, "download", lambda symbols, start: ({s: short[s] for s in symbols}, set()))
    assert fetch_prices.update_prices(["CO"], path) == ["CO"]
    assert (store.load_prices(["CO"], path)["CO"] == 100).sum() == 60


def test_one_stock_failing_at_yahoo_does_not_stop_the_others(monkeypatch):
    days = pd.to_datetime(["2024-01-01", "2024-01-02"])
    good = pd.DataFrame({"Close": [10.0, 11.0], "Volume": [5, 5], "Stock Splits": [0.0, 0.0]}, index=days)
    failed = pd.DataFrame({"Close": [None, None], "Volume": [None, None]}, index=days, dtype=float)  # has no splits
    table = pd.concat({"GOOD.NS": good, "BAD.NS": failed}, axis=1).swaplevel(axis=1)
    monkeypatch.setattr(fetch_prices.yf, "download", lambda *args, **options: table)
    prices, _ = fetch_prices.download(["GOOD", "BAD"], "2024-01-01")
    assert list(prices) == ["GOOD"] and prices["GOOD"].tolist() == [10, 11]


def test_late_starts_reads_only_the_late_peers():
    from src.clean import late_starts
    skipped = {"NEW": "prices start only on 2025-02-19, too late for this date range",
               "GAP": "a gap of more than 3 trading days in its prices"}
    assert late_starts(skipped) == {"NEW": "2025-02-19"}


def test_new_index_companies_are_added_and_none_is_lost(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    store.write_rows("INSERT INTO universe (symbol, name) VALUES (?, 'Old')", [("LEFT",), ("PEER",)], path)
    store.write_rows("INSERT INTO index_members VALUES (?)", [("LEFT",)], path)
    lists = {universe.NIFTY_500_URL: "Company Name,Symbol\nA,PEER\nB,NEW\nC,TRUST\n",
             universe.URL: "SYMBOL,NAME OF COMPANY, SERIES, DATE OF LISTING, ISIN NUMBER\nPEER,Peer,EQ,01-JAN-2020,I1\nNEW,New,EQ,01-JAN-2026,I2\n"}
    monkeypatch.setattr(universe, "download", lists.get)
    assert universe.refresh_index_members(path) == ["PEER", "NEW"]
    assert universe.refresh_index_members(path) == []
    assert set(store.read_table("SELECT symbol FROM index_members", path=path)["symbol"]) == {"LEFT", "PEER", "NEW"}
    assert store.read_table("SELECT name FROM universe ORDER BY symbol", path=path)["name"].tolist() == ["Old", "New", "Old"]
    monkeypatch.setattr(universe, "download", lambda address: "<html>Access denied</html>")
    assert universe.refresh_index_members(path) == []  # a refusal changes nothing
