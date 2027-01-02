"""A user's own portfolio."""
import io

import numpy as np
import pandas as pd
import pytest

from src import explain, holdings
from src.store import NIFTY

DATES = pd.bdate_range("2019-01-01", "2024-12-31")


@pytest.fixture
def raw():
    moves = np.random.default_rng(5).normal(0.0004, 0.01, (len(DATES), 4))
    moves[:, 1] *= 3  # B swings three times as much
    return pd.DataFrame(100 * np.exp(moves.cumsum(axis=0)), index=DATES, columns=["A", "B", "C", NIFTY])


def test_risk_shares_by_hand():
    # Independent, equal money, B twice as wild: 1 part of the variance from A, 4 from B.
    covariance = pd.DataFrame([[1.0, 0], [0, 4]], ["A", "B"], ["A", "B"])
    assert holdings.risk_shares([50, 50], covariance).tolist() == pytest.approx([0.2, 0.8])
    hedge = pd.DataFrame([[4.0, -1], [-1, 1]], ["A", "B"], ["A", "B"])  # B moves against A
    shares = holdings.risk_shares([75, 25], hedge)
    assert shares["B"] < 0 and shares.sum() == pytest.approx(1)


def test_bad_days_are_counted_from_the_real_days():
    returns = pd.Series(np.arange(-20, 81) / 1000)  # 101 days; the 5% point is the sixth smallest
    limit, average = holdings.bad_days(returns)
    assert limit == pytest.approx(-0.015) and average == pytest.approx(-0.0175)


def test_analysis_uses_the_value_of_the_shares_today(raw):
    raw.iloc[-1, raw.columns.get_loc("C")] = np.nan  # no price on the last day: the one before counts
    values = holdings.today(raw, {"A": 10, "B": 5, "C": 1, "GONE": 3})
    assert values.to_dict() == pytest.approx({"A": 10 * raw["A"].iloc[-1], "B": 5 * raw["B"].iloc[-1], "C": raw["C"].iloc[-2]})
    result = holdings.analyse(raw, values, "2020-01-01", "2024-12-31")
    assert result["members"] == ["A", "B", "C"] and result["table"]["money"].tolist() == pytest.approx((values / values.sum()).tolist())
    assert result["table"][["money", "risk"]].sum().tolist() == pytest.approx([1, 1])
    assert result["swing"] == pytest.approx(result["risk"]["portfolio_std"] * 252 ** 0.5)
    assert result["falls"]["fall"] < 0 and result["bad_day"][1] <= result["bad_day"][0] < 0


def test_one_stock_is_its_own_risk(raw):
    result = holdings.analyse(raw, pd.Series({"A": 500.0}), "2020-01-01", "2024-12-31")
    assert result["table"].loc["A", ["money", "risk"]].tolist() == [1, 1] and result["average"] is None
    nifty = holdings.falls(raw[NIFTY], raw[NIFTY])
    assert nifty["fall"] == nifty["nifty"] == pytest.approx(nifty["with_nifty"])


def test_a_new_stock_is_left_out_and_the_rest_is_measured(raw):
    raw.loc[:"2023-12-31", "B"] = np.nan
    values = pd.Series({"A": 300.0, "B": 100.0})
    result = holdings.analyse(raw, values, "2020-01-01", "2024-12-31")
    assert result["members"] == ["A"] and "B" in result["skipped"] and result["covered"] == 300
    crash = holdings.crash(raw, values)
    assert crash["members"] == ["A"] and crash["covered"] == 0.75
    only_new = values[["B"]]
    assert "error" in holdings.analyse(raw, only_new, "2020-01-01", "2024-12-31") and holdings.crash(raw, only_new) is None


def test_a_change_is_measured_on_the_same_days(raw):
    raw.loc[:"2020-03-31", "C"] = np.nan  # new, but not too late: it shortens the dates of both columns
    now = pd.Series({"A": 300.0, "B": 100.0})
    before, after, skipped = holdings.before_and_after(raw, now, pd.Series({"A": 300.0, "C": 100.0}), "2020-01-01", "2024-12-31")
    assert before["dates"] == after["dates"] and before["dates"][0] == "2020-04-01" and not skipped
    assert before["members"] == ["A", "B"] and after["members"] == ["A", "C"] and after["swing"] < before["swing"]
    alone = holdings.before_and_after(raw, now, now[[]], "2020-01-01", "2024-12-31")
    assert "error" in alone[1]  # everything sold


def test_indices_are_measured_on_the_days_of_the_portfolio(raw):
    values = pd.Series({"A": 300.0, "B": 100.0})
    result, crash = holdings.analyse(raw, values, "2020-01-01", "2024-12-31"), holdings.crash(raw, values)
    raw["NEW"] = raw["C"].loc["2022-01-01":]
    raw.loc["2021-06-01", "C"] = np.nan  # one missing day is carried forward
    table, curves, missing = holdings.against(raw, result, crash, {NIFTY: "Nifty 50", "C": "Other", "NEW": "New", "GONE": "Gone"})
    assert table.index.tolist() == ["Your portfolio", "Nifty 50", "Other"] and missing == ["New", "Gone"]
    nifty, own = table.loc["Nifty 50"], table.loc["Your portfolio"]
    assert nifty["beta"] == pytest.approx(result["beta"]) and nifty["swing"] == pytest.approx(result["nifty_swing"])
    assert nifty["fall"] == pytest.approx(result["falls"]["nifty"]) and nifty["crash"] == pytest.approx(crash["nifty"])
    assert own["swing"] == pytest.approx(result["swing"]) and own["crash"] == crash["fall"] and np.isnan(own["beta"])
    assert "**Other**" in explain.nearest_index(table.assign(correlation=[np.nan, 0.1, 0.4])) and explain.nearest_index(table.iloc[:2]) == ""
    assert holdings.against(raw, result, None, {NIFTY: "Nifty 50"})[0]["crash"].isna().all()


def read(text, known=("TCS", "ITC", "M&M")):
    return holdings.read_list(io.BytesIO(text if isinstance(text, bytes) else text.encode()), set(known))


def test_a_saved_list_is_read_back():
    assert read("symbol,shares\nTCS,10\nM&M,5\n") == ({"TCS": 10, "M&M": 5}, [])
    # A byte order mark, other headings, a suffix, a comma in the number, the same stock twice.
    assert read('\ufeffInstrument,Qty.,LTP\ntcs-EQ,"1,000",5\nITC.NS,3.0,1\nITC,4,1\n') == ({"TCS": 1000, "ITC": 7}, [])
    assert read("symbol,shares\nGOLD,1\nTCS,-2\nITC,1.5\nM&M,abc\nTCS,\nITC,inf\n,\n") == ({}, ["GOLD", "TCS", "ITC", "M&M", "TCS", "ITC"])


@pytest.mark.parametrize("bad", ["", "a,b\n1,2\n", "symbol\nTCS\n", b"\xff\xfe\x00\x81", "symbol,shares\nTCS,1,2,3\nITC,1\nx,1,2,3,4,5\n"])
def test_a_wrong_file_gets_a_clear_message(bad):
    with pytest.raises(ValueError, match="This file"):
        read(bad)


def test_rupees_are_grouped_the_indian_way():
    assert [explain.rupees(value) for value in (0, 999, 1000, 123456, 12345678.6, -54321)] == [
        "₹0", "₹999", "₹1,000", "₹1,23,456", "₹1,23,45,679", "-\u2060₹54,321"]
    assert explain.rupees(1234.5, 2) == "₹1,234.50" and explain.rupees(0.999, 2) == "₹1.00"


def test_the_biggest_source_of_risk_is_named():
    table = pd.DataFrame({"money": [0.3, 0.7], "risk": [0.6, 0.4]}, ["A", "B"])
    assert "**A** brings **60%** of the risk with **30%** of the money" in explain.risk_source(table)
    table["risk"] = [0.28, 0.72]
    assert "about the same" in explain.risk_source(table) and "**B**" in explain.risk_source(table)
    assert "All your risk" in explain.risk_source(table.iloc[:1])
