"""Line up prices on common dates before any calculation, and record what was left out."""
import numpy as np

from src.store import NIFTY

MAX_FILL_DAYS = 3
LONG_GAP_DAYS = 20  # about a month without prices: usually a suspension
MAX_LATE_START = 0.10  # a peer may miss at most the first 10% of the dates
LATE = "prices start only on "


def last_long_gap(raw, company, start, end):
    """(last date before, first date after) the company's latest long gap in prices, or None.

    The change in price across such a gap took months or years, so it must not count as one day's move.
    """
    window = raw.loc[str(start):str(end)]
    if company not in window or NIFTY not in window:
        return None
    traded = window[company][window[NIFTY].notna()]
    positions = np.flatnonzero(traded.notna())
    long_gaps = np.flatnonzero(np.diff(positions) > LONG_GAP_DAYS + 1)
    if not len(long_gaps):
        return None
    before = long_gaps[-1]
    return tuple(str(traded.index[positions[i]].date()) for i in (before, before + 1))


def late_starts(skipped):
    """{peer: first date with a price} for the peers skipped only because they start too late."""
    return {peer: why.removeprefix(LATE)[:10] for peer, why in skipped.items() if why.startswith(LATE)}


def clean_prices(raw, company, peers, start, end):
    """Return (prices, skipped, fills).

    prices  : no gaps; columns are the company, the usable peers and the Nifty
    skipped : {peer: reason}
    fills   : {symbol: [dates where the last known price was carried forward]}
    """
    window = raw.loc[str(start):str(end)]
    if company not in window or NIFTY not in window:
        return window.iloc[0:0], {}, {}
    if gap := last_long_gap(raw, company, start, end):
        window = window.loc[gap[1]:]
    # The company and the Nifty are never filled: dates missing for either are dropped.
    window = window.dropna(subset=[company, NIFTY])
    keep, skipped, fills = [company], {}, {}
    filled = window.copy()
    for peer in peers:
        if peer not in window or window[peer].isna().all():
            skipped[peer] = "no price history in these dates"
            continue
        # Carry the last price forward for short gaps (a trading halt, a missing data point).
        series = window[peer].ffill(limit=MAX_FILL_DAYS)
        first = series.first_valid_index()
        if window.index.get_loc(first) > MAX_LATE_START * len(window):
            skipped[peer] = f"{LATE}{first.date()}, too late for this date range"
        elif series.loc[first:].isna().any():
            skipped[peer] = f"a gap of more than {MAX_FILL_DAYS} trading days in its prices"
        else:
            filled[peer] = series
            keep.append(peer)
            dates = window.index[window[peer].isna() & series.notna()]
            if len(dates):
                fills[peer] = [str(date.date()) for date in dates]
    # What is still missing is only the late start of a peer, so this trims the beginning.
    prices = filled[[*keep, NIFTY]].dropna()
    for peer in keep[1:]:
        if prices[peer].nunique() < 2:  # no moves means no risk and no correlation to measure
            skipped[peer] = "its price never moves in these dates"
            prices = prices.drop(columns=peer)
    return prices, skipped, fills
