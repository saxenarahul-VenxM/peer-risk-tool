"""Add new demergers, splits and bonuses from NSE's daily files to the saved list:  python -m src.fetch_actions"""
import io
import re
import time
import zipfile
from datetime import datetime

import pandas as pd
import requests

from src import demergers
from src.fetch_prices import IST

ARCHIVE = "https://nsearchives.nseindia.com/"
NUMBER = r"(\d+(?:\.\d+)?)"


def get(address):
    """The file, or None when NSE has no file for that day (a holiday)."""
    time.sleep(1)  # NSE refuses visitors who ask for too much at once
    response = requests.get(ARCHIVE + address, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return response.content


def read_purpose(purpose):
    """(is it a demerger, split or bonus?, how many shares one share becomes; None for a demerger)"""
    text = purpose.upper()
    if re.search("DE-?MERGE", text):
        return True, None
    factor = 1
    if bonus := re.search(rf"BON(?:US)?[ -]*{NUMBER} ?: ?{NUMBER}", text):  # 1:4 is one free share for every four
        factor *= 1 + float(bonus[1]) / float(bonus[2])
    if split := re.search(rf"FV ?SPL\D*{NUMBER}\D+{NUMBER}", text):  # the face value goes from 10 to 2: five shares
        factor *= float(split[1]) / float(split[2])
    return factor != 1, factor


def read_events(table, day):
    """The events that take effect on this day or later. table: the "bc" file inside NSE's daily zip."""
    table = table.rename(columns=str.strip)
    events = {}
    for symbol, date, purpose in table[["SYMBOL", "EX_DT", "PURPOSE"]].dropna().drop_duplicates().values:
        date = pd.to_datetime(date.strip(), format="%d/%m/%Y" if "/" in date else "%Y-%m-%d", errors="coerce")
        wanted, factor = read_purpose(purpose)
        if wanted and date >= pd.Timestamp(day):
            key = (symbol.strip(), f"{date:%Y-%m-%d}", factor is None)
            events[key] = events.get(key, 1) * factor if factor else None  # a split and a bonus can share a day
    return pd.DataFrame([(symbol, date, factor) for (symbol, date, _), factor in events.items()], columns=demergers.COLUMNS)


def merge(known, fresh, day):
    """A day's file replaces everything saved for later days, so an event whose date was moved is not kept twice.
    Events of the day itself stay, because NSE's file of that day often leaves them out."""
    return without_repeats([*known[known["date"] <= day].values.tolist(), *fresh.values.tolist()])


def without_repeats(rows):
    """One row per event; the last one counts."""
    table = pd.DataFrame(rows, columns=demergers.COLUMNS)
    return table[~table.assign(demerger=table["factor"].isna()).duplicated(["symbol", "date", "demerger"], keep="last")]


def rename(actions, changes):
    """Give events the company's present symbol. changes: NSE's lines "name,old symbol,new symbol,date"."""
    rows = [line.rsplit(",", 3)[1:] for line in changes.strip().splitlines()[1:]]
    rows = sorted((datetime.strptime(date.strip(), "%d-%b-%Y").strftime("%Y-%m-%d"), old.strip(), new.strip())
                  for old, new, date in rows)
    for date, old, new in rows:
        # Later events belong to another company that took over the old symbol.
        actions.loc[(actions["symbol"] == old) & (actions["date"] < date), "symbol"] = new
    return actions


def update(today=None):
    """Read the newest daily files. If NSE refuses, the saved list stays. Returns whether the list changed."""
    today = today or f"{datetime.now(IST):%Y-%m-%d}"
    before = actions = demergers.load_actions()
    past = before.loc[before["date"] <= today, "date"]
    # Events are announced up to 15 days ahead, so going back that far also covers days when NSE did not answer.
    start = pd.Timestamp(past.max() if len(past) else today) - pd.Timedelta(days=15)
    failed = []
    for day in pd.bdate_range(start, today).strftime("%Y-%m-%d"):
        try:
            content = get(pd.Timestamp(day).strftime("archives/equities/bhavcopy/pr/PR%d%m%y.zip"))
            if content:
                actions = merge(actions, read_events(read_zip(content), day), day)
        except (OSError, ValueError, KeyError, StopIteration, zipfile.BadZipFile) as error:
            failed.append(f"{day}: {error}")
            if len(failed) == 3:
                break
    if failed:  # the files that did answer may be too old to know the latest events
        actions = without_repeats([*before.values.tolist(), *actions.values.tolist()])
    try:
        actions = rename(actions, get("content/equities/symbolchange.csv").decode("latin1"))
    except (OSError, ValueError, AttributeError) as error:
        failed.append(f"list of renamed companies: {error}")
    if failed:
        print("NSE did not answer everything; the next update tries again:", *failed, sep="\n  ")
    actions = actions.astype({"factor": float}).sort_values(["date", "symbol"], ignore_index=True)
    new = set(map(tuple, actions.fillna(0).values)) - set(map(tuple, before.fillna(0).values))
    for symbol, date, factor in sorted(new):
        print("New from NSE:", symbol, date, f"1 share became {factor:g}" if factor else "demerger")
    demergers.save_actions(actions)
    return not actions.equals(before)


def read_zip(content):
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        name = next(name for name in archive.namelist() if name.lower().startswith("bc"))
        return pd.read_csv(archive.open(name), dtype=str, encoding="latin1")


if __name__ == "__main__":
    print("The list changed." if update() else "Nothing new.")
