"""Candle files, comparison lines and the peers line."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src import candles, compare, explain, fetch_candles, fetch_prices
from src.store import NIFTY

DAYS = pd.bdate_range("2024-01-01", periods=30)


def table(first=0, last=30, scale=1.0, split_day=None):
    """What Yahoo returns for one stock."""
    close = np.arange(100.0, 130.0) * scale
    data = pd.DataFrame({"Open": close - 1, "High": close + 2, "Low": close - 2, "Close": close,
                         "Volume": 10.0, "Stock Splits": 0.0}, index=DAYS)
    if split_day is not None:
        data.loc[DAYS[split_day], "Stock Splits"] = 2.0
    return data.iloc[first:last]


@pytest.fixture
def yahoo(tmp_path, monkeypatch):
    """Yahoo's answers by symbol: 'recent' for the newest days, 'max' for the whole history."""
    monkeypatch.setattr(candles, "FOLDER", tmp_path / "candles")
    answers = {"max": {"AAA": table(), "BBB": table()}, "recent": {}}

    def download(tickers, period=None, start=None, **options):
        found = {t: answers["max" if period == "max" else "recent"].get(t.removesuffix(".NS")) for t in tickers}
        found = {t: data if data is not None else table() * np.nan for t, data in found.items()}
        return pd.concat(found, axis=1).swaplevel(axis=1)
    monkeypatch.setattr(fetch_candles.yf, "download", download)
    return answers


def test_new_days_are_added_to_the_saved_candles(yahoo):
    yahoo["max"]["AAA"] = table(last=25)
    assert fetch_candles.update_candles(["AAA"]) == []
    yahoo["recent"]["AAA"] = table(first=20)
    yahoo["max"] = {}  # the whole history must not be needed again
    assert fetch_candles.update_candles(["AAA"]) == []
    pd.testing.assert_frame_equal(candles.load_candles("AAA"), table()[candles.COLUMNS],
                                  check_names=False, check_freq=False, check_index_type=False, check_dtype=False)


def test_a_split_reloads_the_whole_history(yahoo):
    yahoo["max"]["AAA"] = table(last=25)
    fetch_candles.update_candles(["AAA"])
    yahoo["recent"]["AAA"] = table(first=20, scale=0.5, split_day=26)
    yahoo["max"]["AAA"] = table(scale=0.5)
    fetch_candles.update_candles(["AAA"])
    assert candles.load_candles("AAA")["Close"].iloc[0] == 50


def test_a_failed_or_short_answer_keeps_the_saved_candles(yahoo):
    fetch_candles.update_candles(["AAA", "BBB"])
    yahoo["recent"] = {"BBB": table(first=20, scale=0.5)}  # AAA fails; BBB looks readjusted...
    yahoo["max"] = {"BBB": table(first=25, scale=0.5)}  # ...but its reload has only five days
    assert sorted(fetch_candles.update_candles(["AAA", "BBB"])) == ["AAA", "BBB"]
    assert len(candles.load_candles("AAA")) == len(candles.load_candles("BBB")) == 30


def test_a_company_without_candles_gives_nothing(yahoo):
    assert candles.load_candles("NONE") is None


def test_weekly_candles():
    week = candles.weekly(table()[candles.COLUMNS]).iloc[0]
    assert week.tolist() == [99, 106, 98, 104]  # first open, highest high, lowest low, last close
    assert candles.weekly(table()[candles.COLUMNS]).index[-1] == DAYS[-1]


def test_indices_keep_their_own_yahoo_name():
    assert fetch_prices.yahoo_symbol("NIFTY_FIN_SERVICE.NS") == "NIFTY_FIN_SERVICE.NS"
    assert fetch_prices.yahoo_symbol("^NSEBANK") == "^NSEBANK"
    assert fetch_prices.yahoo_symbol("POLYCAB") == "POLYCAB.NS"


def test_peer_index_is_the_equal_weight_average():
    prices = pd.DataFrame({"A": [100, 110, 110], "B": [50, 50, 60.0]}, index=DAYS[:3])
    assert compare.peer_index(prices).tolist() == pytest.approx([100, 105, 105 * 1.1])


def test_a_company_joins_the_peer_index_when_it_has_prices():
    prices = pd.DataFrame({"A": [100, 110, 121], "NEW": [np.nan, 50, 60.0]}, index=DAYS[:3])
    assert compare.peer_index(prices).tolist() == pytest.approx([100, 110, 110 * 1.15])


def test_lines_start_at_100_on_the_first_shared_day():
    lines = compare.from_100(pd.DataFrame({"A": [90, 100, 120.0], "B": [np.nan, 20, 30]}, index=DAYS[:3]))
    assert lines.index[0] == DAYS[1] and lines.iloc[0].tolist() == [100, 100]
    assert lines.iloc[1].tolist() == pytest.approx([120, 150])


def test_comparison_numbers():
    move = np.tile([0.01, -0.01, 0.02], 30)
    index = 100 * np.cumprod(1 + move)
    company = 100 * np.cumprod(1 + 2 * move)
    lines = compare.from_100(pd.DataFrame({"CO": company, NIFTY: index}, index=pd.bdate_range("2024-01-01", periods=90)))
    result = compare.comparison_table(lines, "CO")
    assert result.loc[NIFTY, "correlation"] == pytest.approx(1)
    assert result.loc["CO", "total_return"] == pytest.approx(lines["CO"].iloc[-1] / 100 - 1)


def test_two_lines_about_a_company():
    lines = explain.about("The company makes wires.", "Electrical Equipment", 106768.4, "16-APR-2019")
    assert lines == ["The company makes wires.",
                     "Electrical Equipment · market cap ₹1.07 lakh crore · on NSE since 16 April 2019"]
    assert explain.about(None, None, float("nan"), "") == []
    assert "₹34,950 crore" in explain.about(None, "Autos", 34950, "01-JAN-2020")[0]


def test_every_overview_says_more_than_one_thing():
    rows = pd.read_csv(Path(__file__).parents[1] / "src" / "about.csv")
    assert rows["symbol"].is_unique and len(rows) == 497
    assert rows["about"].str.match(r"The company .+\. It .+ based in .+\.$").all()


def test_comparison_sentence():
    table = pd.DataFrame({"total_return": [0.5, 0.2, 0.9]}, index=["CO", "Nifty 50", "Peers"])
    assert explain.comparison(table, "CO") == "**CO** returned 50.0%: more than Nifty 50 (20.0%), less than Peers (90.0%)."


def test_peer_index_keeps_the_move_across_a_missing_day():
    days = pd.bdate_range("2025-03-17", periods=3)
    prices = pd.DataFrame({"A": [100, None, 110.0], "B": [50, None, 55.0]}, index=days)
    assert compare.peer_index(prices).iloc[-1] == pytest.approx(110)


def test_one_day_price_errors_are_found_but_real_jumps_are_not():
    def errors(*closes):
        days = pd.bdate_range("2005-07-25", periods=len(closes))
        return candles.price_errors(pd.DataFrame({"Close": closes}, index=days)).tolist()
    assert errors(49, 50, 218, 50, 51) == [False, False, True, False, False]  # Reliance, 28 July 2005
    assert errors(50, 11, 50) == [False, True, False]
    assert not any(errors(25, 37, 60, 52))  # Yes Bank, March 2020: a real jump that stayed
    assert not any(errors(100, 60, 55))  # a crash that stayed


def test_candles_get_the_split_that_yahoo_missed(yahoo):
    days = pd.to_datetime(["2023-12-29", "2024-01-01"])
    candles.save("CGCL", pd.DataFrame({name: [770, 194.0] for name in candles.COLUMNS}, index=days))
    assert candles.load_candles("CGCL").loc["2023-12-29"].tolist() == [192.5] * 4
