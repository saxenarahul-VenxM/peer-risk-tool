"""Do the stocks move together more in a crisis? Compare a calm window with a stress window."""
import numpy as np
import pandas as pd

from src.backtest import buy_and_hold, fall_dates, max_drawdown
from src.clean import clean_prices
from src.metrics import TRADING_DAYS, average_correlation, big_moves, daily_returns
from src.portfolio import portfolio_risk
from src.store import NIFTY

CALM = ("2019-02-01", "2020-01-31")
STRESS = ("2020-02-01", "2020-04-30")
MIN_DAYS = 20  # fewer daily returns than this say very little
MIN_CALM = 60  # trading days before a later fall, so that there is something to compare it with
MIN_FALL = 0.05  # a smaller fall of the Nifty is not a crisis


def compare(raw, company, peers, calm=CALM, stress=STRESS, weights=None):
    """Correlations and losses in each window, using only stocks that have prices in both.

    weights: {symbol: share of the money} for the mix. Without it, every stock gets the same.
    """
    if not peers:
        return {"error": "Switch on “Compare with peers” above the price chart and add at least one peer to compare the two windows."}
    windows, closes, skipped = {}, {}, {}
    for name, (start, end) in {"calm": calm, "stress": stress}.items():
        prices, left_out, _ = clean_prices(raw, company, peers, start, end)
        if len(prices) <= MIN_DAYS:
            return {"error": f"{company} has too few prices between {start} and {end}; at least {MIN_DAYS + 1} "
                             "are needed. Either it may not have been listed yet, or the window is too short."}
        if prices[company].nunique() < 2:
            return {"error": f"The price of {company} never moves between {start} and {end}. Pick other dates."}
        windows[name], closes[name] = daily_returns(prices), prices
        skipped.update({peer: f"{name} window: {reason}" for peer, reason in left_out.items()})
    members = [s for s in windows["calm"] if s in windows["stress"] and s != NIFTY]
    if len(members) < 2:
        return {"error": "None of the chosen peers has prices in both windows. Pick other dates."}
    split = [weights.get(symbol, 0) for symbol in members] if weights else [1] * len(members)
    if not sum(split):
        return {"error": "None of the stocks you gave a weight has prices in both windows. Change the weights or pick other dates."}
    result = {"members": members, "skipped": skipped,
              "big_moves": [move for returns in windows.values() for move in big_moves(returns[members])]}
    for name, returns in windows.items():
        matrix = returns[members].corr()
        risk = portfolio_risk(split, returns[members].cov())
        curves = {"company": closes[name][company], "mix": buy_and_hold(closes[name][members], weights=split),
                  "nifty": closes[name][NIFTY]}
        peak, low = fall_dates(curves["nifty"])
        result[name] = {"matrix": matrix.round(4).values.tolist(),
                        "average": average_correlation(matrix),
                        "falls": {key: max_drawdown(curve) for key, curve in curves.items()},
                        "fall_dates": {key: fall_dates(curve) for key, curve in curves.items()},
                        # the same days for all: how each one did while the Nifty went from its peak to its low
                        "with_nifty": {key: float(curve[low] / curve[peak] - 1) for key, curve in curves.items()},
                        "removed": risk["benefit"] / risk["average_std"],  # the share of the swings that mixing removes
                        "start": str(closes[name].index[0].date()), "end": str(closes[name].index[-1].date()),
                        "days": len(returns)}
    return result


def later_fall(raw, company, peers):
    """(calm, stress, fall) around the Nifty's biggest fall that has enough earlier prices of the company and a peer, or None.

    For companies that were not listed yet in the usual windows.
    """
    if company not in raw:
        return None
    first_days = sorted({raw[peer].first_valid_index() for peer in peers if peer in raw and raw[peer].notna().any()})
    for first in first_days:  # the longest shared history comes first
        nifty = raw.loc[first:, [company, NIFTY]].dropna()[NIFTY]
        falls = (nifty.iloc[MIN_CALM:] / nifty.iloc[MIN_CALM:].cummax() - 1)
        if falls.empty or falls.min() > -MIN_FALL:
            continue
        bottom = nifty.index.get_loc(falls.idxmin())
        peak = nifty.index.get_loc(nifty.iloc[MIN_CALM:bottom + 1].idxmax())
        last = min(max(bottom, peak + MIN_DAYS + 5), len(nifty) - 1)  # a very short fall still needs enough days
        day = [str(each.date()) for each in nifty.index]
        calm, stress = (day[max(0, peak - TRADING_DAYS)], day[peak - 1]), (day[peak], day[last])
        if "error" not in compare(raw, company, peers, calm, stress):
            return calm, stress, float(falls.min())
    return None


def rolling_correlation(returns, window=TRADING_DAYS, step=5):
    """Average pairwise correlation over the past year, measured every fifth trading day."""
    if returns.shape[1] < 2:
        return pd.Series(dtype=float)
    ends = range(window, len(returns) + 1, step)
    values = returns.values
    with np.errstate(invalid="ignore", divide="ignore"):  # a price that never moved gives 0/0
        points = {returns.index[end - 1]: average_correlation(np.corrcoef(values[end - window:end].T))
                  for end in ends}
    return pd.Series(points, dtype=float).dropna()
