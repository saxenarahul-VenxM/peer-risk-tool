"""Price jumps that are not a gain or a loss, corrected when prices are read. The saved prices stay as Yahoo sends them.

Demerger: a company hands a part of its business to its shareholders as shares in a new company. The price drops
because the business left, not because shareholders lost that money, so that day's change is left out.
Missed split: Yahoo applied a split or bonus only to a part of the older prices, which looks like a crash.
The list of both comes from NSE; src/fetch_actions.py adds the new ones every day.
"""
import pandas as pd

from src import store

FILE = store.DB_PATH.with_name("online") / "actions.csv"
COLUMNS = ["symbol", "date", "factor"]


def load_actions():
    """One row per event. factor: how many shares one share became; empty for a demerger."""
    if not FILE.exists():
        return pd.DataFrame(columns=COLUMNS).astype({"factor": float})
    return pd.read_csv(FILE, keep_default_na=False, na_values={"factor": [""]}).astype({"factor": float})


def save_actions(actions):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    text = actions[COLUMNS].sort_values(["date", "symbol"]).to_csv(index=False, float_format="%.6g", lineterminator="\n")
    FILE.write_text(text, encoding="utf-8", newline="\n")


def adjust(prices):
    """Correct every listed split and demerger. prices: one column per company, by date."""
    prices = prices.copy()
    actions = load_actions()
    actions = actions[actions["symbol"].isin(prices.columns)]
    for symbol in actions.loc[actions["factor"].notna(), "symbol"].unique():
        prices[symbol] = apply_splits(prices[symbol], symbol, actions)
    for event in actions[actions["factor"].isna()].itertuples():
        prices[event.symbol] = leave_out(prices[event.symbol], event.date)
    return prices


def leave_out(prices, day):
    """Scale the prices before a demerger so that the day itself shows no change. Later prices stay as they are."""
    before = prices.index < day
    old, new = prices[before].dropna(), prices[~before].dropna()
    return prices.where(~before, prices * new.iloc[0] / old.iloc[-1]) if len(old) and len(new) else prices


def apply_splits(prices, symbol, actions):
    """Find the falls that are really a split, and correct the prices before them."""
    for split in actions[(actions["symbol"] == symbol) & actions["factor"].notna()].itertuples():
        if 1 / 1.15 < split.factor < 1.15:
            continue  # shortcut: too small to tell from an ordinary day's move; so a mistake of up to 13% can stay
        known, day = prices.dropna(), pd.Timestamp(split.date)
        fall = known.shift() / known
        if 1 / 1.35 < split.factor < 1.35:
            # A real fall can be this big. Yahoo's half-applied small bonuses start on the first trading day of a year.
            fall = fall[known.index.year != known.index.to_series().shift().dt.year]
        year_before = fall.loc[day - pd.Timedelta(days=366):day]
        missed = year_before[(year_before / split.factor - 1).abs() < 0.05]
        if len(missed):
            prices = prices.where(prices.index >= missed.index[-1], prices / split.factor)
    return prices


def between(symbols, start, end):
    """[(symbol, day)] for demergers whose day lies inside these dates."""
    actions = load_actions()
    found = actions[actions["factor"].isna() & (actions["date"] > start) & (actions["date"] <= end)]
    return [(symbol, day) for symbol in symbols for day in found.loc[found["symbol"] == symbol, "date"]]
