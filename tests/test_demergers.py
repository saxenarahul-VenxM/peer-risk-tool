"""Demergers: the price falls because a business left the company, not because holders lost that money."""
import pandas as pd
import pytest

from src import demergers

DAYS = pd.to_datetime(["2025-10-10", "2025-10-13", "2025-10-14", "2025-10-15"])


def test_a_demerger_day_counts_as_no_change_and_other_days_stay_the_same():
    raw = pd.DataFrame({"TMPV": [100, 110, 66, 33.0], "OTHER": [100, 50, 50, 50.0]}, index=DAYS)
    fixed = demergers.adjust(raw)
    assert fixed["TMPV"].pct_change().iloc[1:].tolist() == pytest.approx([0.10, 0, -0.50])
    assert fixed["TMPV"].iloc[-1] == 33  # today's price is the real one
    assert fixed["OTHER"].tolist() == raw["OTHER"].tolist()  # a real crash is never touched
    assert raw["TMPV"].iloc[0] == 100  # the saved prices are not changed
    pd.testing.assert_frame_equal(demergers.adjust(fixed), fixed)


def test_missing_prices_around_a_demerger():
    raw = pd.DataFrame({"TMPV": [100, None, 60, 60.0]}, index=DAYS)
    assert demergers.adjust(raw)["TMPV"].dropna().tolist() == pytest.approx([60, 60, 60])
    later = raw.iloc[2:]  # nothing before the demerger
    pd.testing.assert_frame_equal(demergers.adjust(later), later)
    gone = pd.DataFrame({"TMPV": [100, 100, None, 60.0]}, index=DAYS)  # no price that day: the next one counts
    assert demergers.adjust(gone)["TMPV"].dropna().tolist() == pytest.approx([60, 60, 60])


def test_only_demergers_inside_the_dates_are_mentioned():
    assert demergers.between(["TMPV", "KEI"], "2025-01-01", "2025-12-31") == [("TMPV", "2025-10-14")]
    assert demergers.between(["TMPV"], "2025-10-14", "2025-12-31") == []  # the fall came before the first date
    assert len(demergers.between(["RAYMOND"], "2024-01-01", "2025-12-31")) == 2


def test_real_crashes_are_not_on_the_list():
    assert not {"YESBANK", "IDEA", "POLICYBZR"} & set(demergers.DEMERGERS)


def test_a_split_missed_by_yahoo_is_applied_to_the_older_prices_once():
    days = pd.to_datetime(["2023-12-28", "2023-12-29", "2024-01-01", "2024-01-02"])
    raw = pd.DataFrame({"CGCL": [760, 770, 194, 195.0], "OTHER": [760, 770, 194, 195.0]}, index=days)
    fixed = demergers.adjust(raw)
    assert fixed["CGCL"].tolist() == pytest.approx([190, 192.5, 194, 195])  # that day keeps its real move
    assert fixed["OTHER"].tolist() == raw["OTHER"].tolist()
    pd.testing.assert_frame_equal(demergers.adjust(fixed), fixed)  # also when Yahoo has corrected it by then
    assert demergers.adjust(raw.iloc[2:])["CGCL"].tolist() == [194, 195]


def test_smaller_demergers_are_on_the_list():
    assert {"MOTHERSON", "SCI", "STLTECH", "AARTIIND", "HINDUNILVR", "ITC"} <= set(demergers.DEMERGERS)
