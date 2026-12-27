"""Demergers and missed splits: price jumps that are not a gain or a loss, found in NSE's daily files."""
import io
import zipfile

import pandas as pd
import pytest

from src import candles, demergers, fetch_actions

DAYS = pd.to_datetime(["2025-10-10", "2025-10-13", "2025-10-14", "2025-10-15"])


@pytest.fixture(autouse=True)
def nse_list(tmp_path, monkeypatch):
    """The saved list. factor: how many shares one share became; empty for a demerger."""
    monkeypatch.setattr(demergers, "FILE", tmp_path / "online" / "actions.csv")

    def save(*rows):
        demergers.save_actions(pd.DataFrame(rows, columns=["symbol", "date", "factor"]))
    save(("TMPV", "2025-10-14", None), ("RAYMOND", "2024-07-11", None), ("RAYMOND", "2025-05-14", None))
    return save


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


def test_a_split_missed_by_yahoo_is_applied_to_the_older_prices_once(nse_list):
    nse_list(("CO", "2025-10-24", 4))  # Yahoo's jump can come before the real day
    raw = pd.DataFrame({"CO": [760, 770, 194, 195.0], "OTHER": [760, 770, 194, 195.0]}, index=DAYS)
    fixed = demergers.adjust(raw)
    assert fixed["CO"].tolist() == pytest.approx([190, 192.5, 194, 195])  # that day keeps its real move
    assert fixed["OTHER"].tolist() == raw["OTHER"].tolist()
    pd.testing.assert_frame_equal(demergers.adjust(fixed), fixed)  # also when Yahoo has corrected it by then
    assert demergers.adjust(raw.iloc[2:])["CO"].tolist() == [194, 195]
    assert demergers.between(["CO"], "2025-01-01", "2025-12-31") == []  # a split is not a demerger


def test_a_small_bonus_is_corrected_only_where_yahoo_makes_that_mistake(nse_list):
    # A real fall of 20% happens; Yahoo's half-applied bonuses all start on the first trading day of a year.
    nse_list(("CO", "2025-07-04", 1.25))
    new_year = pd.DataFrame({"CO": [760, 750, 600.0]}, index=pd.to_datetime(["2024-12-30", "2024-12-31", "2025-01-01"]))
    assert demergers.adjust(new_year)["CO"].tolist() == [608, 600, 600]
    crash = new_year.set_axis(pd.to_datetime(["2025-02-03", "2025-02-04", "2025-02-05"]))
    assert demergers.adjust(crash)["CO"].tolist() == [760, 750, 600]
    nse_list(("CO", "2025-03-26", 1.05))  # too small to tell from an ordinary day
    assert demergers.adjust(new_year.replace(600, 720))["CO"].tolist() == [760, 750, 720]


def test_candles_get_the_split_that_yahoo_missed(nse_list, tmp_path, monkeypatch):
    monkeypatch.setattr(candles, "FOLDER", tmp_path / "candles")
    nse_list(("CO", "2025-10-24", 4))
    candles.save("CO", pd.DataFrame({"Open": [760, 190.0], "High": 800.0, "Low": 180.0, "Close": [768, 192.0]}, index=DAYS[1:3]))
    assert candles.load_candles("CO").iloc[0].tolist() == [190, 200, 45, 192]
    assert candles.load_candles("CO").iloc[1].tolist() == [190, 800, 180, 192]


@pytest.mark.parametrize("purpose, factor", [
    ("DEMERGER", None), ("DE-MERGER", None), ("Merger/Demerger", None), ("BONUS 2:1", 3), ("BONUS 1:4", 1.25),
    ("BONUS 1:2 /DIV-RS 5", 1.5), ("FVSPLT FRM RS 10 TO RS 2", 5), ("FV SPLT FRM RS 2 TO RE 1", 2),
    ("FVSPLTFRM10TO5", 2), ("BONUS1:1/FVSPLIT10TO5", 4)])
def test_the_wording_of_nse_is_understood(purpose, factor):
    found, value = fetch_actions.read_purpose(purpose)
    assert found and value == factor


@pytest.mark.parametrize("purpose", [
    "SPLDIV - RS 5 PER SH", "INTDIV-RS 10 SPLDIV-RS 5", "INTEREST PAYMENT", "MERGER", "SCH AGMT-BONUS NCRPS 4:1",
    "FV SPLT FRM RS 10 TO", "RGHTS 1:2 @PRM RE 1.50/-"])
def test_other_events_are_ignored(purpose):
    assert not fetch_actions.read_purpose(purpose)[0]


def daily_file(*rows):
    """A zip as NSE makes it: one line per series, so the same event is repeated."""
    lines = ["SERIES,SYMBOL,SECURITY,RECORD_DT,BC_STRT_DT,BC_END_DT,EX_DT,ND_STRT_DT,ND_END_DT,PURPOSE"]
    lines += [f"{series},{symbol} ,Name,,,,{day},,,{purpose}" for symbol, day, purpose in rows for series in ("EQ", "BE")]
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("an.txt", "x")
        archive.writestr("bc01012026.csv", "\n".join(lines))
    return content.getvalue()


def answer_with(monkeypatch, files, renamed=""):
    """Stand in for NSE. files: {day: zip}. Any other day is a holiday."""
    asked = []

    def get(address):
        asked.append(address)
        if "symbolchange" in address:
            return ("NAME,OLD,NEW,DATE\n" + renamed).encode()
        for day, content in files.items():
            if pd.Timestamp(day).strftime("PR%d%m%y") in address:
                if isinstance(content, Exception):
                    raise content
                return content
        return None
    monkeypatch.setattr(fetch_actions, "get", get)
    return asked


def saved():
    return [tuple(row) for row in demergers.load_actions().fillna(0).values.tolist()]


def test_new_events_are_added_and_a_moved_date_replaces_the_old_one(nse_list, monkeypatch):
    nse_list(("OLD", "2024-01-01", None), ("MOVED", "2026-01-08", None))
    asked = answer_with(monkeypatch, {
        "2026-01-06": daily_file(("MOVED", "2026-01-08", "DEMERGER"), ("BOTH", "2026-01-07", "BONUS 1:1"),
                                 ("BOTH", "2026-01-07", "FVSPLT FRM RS 10 TO RS 5"), ("PAST", "2026-01-02", "DEMERGER")),
        "2026-01-07": daily_file(("MOVED", "2026-01-20", "DEMERGER"), ("BOTH", "2026-01-07", "BONUS 1:1"),
                                 ("BOTH", "2026-01-07", "FVSPLT FRM RS 10 TO RS 5"))})
    assert fetch_actions.update("2026-01-07") is True
    assert saved() == [("OLD", "2024-01-01", 0), ("BOTH", "2026-01-07", 4), ("MOVED", "2026-01-20", 0)]
    assert not any("PR030126" in address or "PR040126" in address for address in asked)  # a weekend
    assert fetch_actions.update("2026-01-07") is False  # nothing new the second time


def test_an_event_missing_from_the_file_of_its_own_day_is_kept(nse_list, monkeypatch):
    nse_list(("OLD", "2026-01-05", None))  # NSE often drops an event on the day itself, as with SCI in March 2023
    answer_with(monkeypatch, {"2026-01-06": daily_file(("SCI", "2026-01-07", "DEMERGER")), "2026-01-07": daily_file()})
    fetch_actions.update("2026-01-07")
    assert saved() == [("OLD", "2026-01-05", 0), ("SCI", "2026-01-07", 0)]


def test_a_renamed_company_keeps_its_demerger(nse_list, monkeypatch):
    nse_list(("OLDNAME", "2026-01-05", None), ("OLDNAME", "2026-03-05", None))  # the second belongs to a new company
    answer_with(monkeypatch, {"2026-03-06": daily_file()}, "New Limited,OLDNAME,NEWNAME,01-FEB-2026")
    fetch_actions.update("2026-03-06")
    assert saved() == [("NEWNAME", "2026-01-05", 0), ("OLDNAME", "2026-03-05", 0)]


def test_the_saved_list_stays_when_nse_refuses(nse_list, monkeypatch, capsys):
    nse_list(("KNOWN", "2026-01-05", None), ("SOON", "2026-01-20", None))
    before = saved()
    refused = {f"{day:%Y-%m-%d}": OSError("refused") for day in pd.bdate_range("2025-12-24", "2026-01-07")}
    # One old file still answers, and it does not know the later events yet.
    asked = answer_with(monkeypatch, {"2025-12-23": daily_file(), **refused})
    assert fetch_actions.update("2026-01-07") is False
    assert saved() == before and "refused" in capsys.readouterr().out
    assert len([address for address in asked if "/PR" in address and address[-8:-6] in ("12", "01")]) < 8  # it soon gives up


def test_one_bad_file_does_not_stop_the_others(nse_list, monkeypatch):
    nse_list(("KNOWN", "2026-01-05", None))
    answer_with(monkeypatch, {"2026-01-06": OSError("refused"), "2026-01-07": daily_file(("NEW", "2026-01-09", "DEMERGER"))})
    fetch_actions.update("2026-01-07")
    assert saved() == [("KNOWN", "2026-01-05", 0), ("NEW", "2026-01-09", 0)]


def test_events_of_days_when_nse_did_not_answer_are_found_later(nse_list, monkeypatch):
    # AHEAD was known early. The days before it could not be read, and MISSED was announced in them.
    nse_list(("KNOWN", "2026-01-05", None), ("AHEAD", "2026-01-16", None))
    answer_with(monkeypatch, {"2026-01-09": daily_file(("MISSED", "2026-01-13", "DEMERGER"), ("AHEAD", "2026-01-16", "DEMERGER")),
                              "2026-01-19": daily_file()})
    fetch_actions.update("2026-01-19")
    assert ("MISSED", "2026-01-13", 0) in saved()


def test_the_real_list_holds_the_known_cases(monkeypatch):
    monkeypatch.undo()
    known = demergers.load_actions()
    split_off = set(known.loc[known["factor"].isna(), "symbol"])
    assert {"MOTHERSON", "SCI", "STLTECH", "AARTIIND", "HINDUNILVR", "ITC", "TMPV", "VEDL", "IIFL", "ABREL", "HEGAM"} <= split_off
    assert not {"YESBANK", "IDEA", "POLICYBZR"} & split_off  # these were real crashes
    assert known.loc[(known["symbol"] == "CGCL") & (known["date"] == "2024-03-05"), "factor"].tolist() == [4]
