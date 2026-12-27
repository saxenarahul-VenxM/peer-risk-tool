"""Do the stocks move together more in a crisis? Compare a calm window with a stress window."""
import numpy as np
import pandas as pd

from src.clean import clean_prices
from src.metrics import TRADING_DAYS, average_correlation, big_moves, daily_returns
from src.store import NIFTY

CALM = ("2019-02-01", "2020-01-31")
STRESS = ("2020-02-01", "2020-04-30")
MIN_DAYS = 20  # fewer daily returns than this say very little


def compare(raw, company, peers, calm=CALM, stress=STRESS):
    """Correlation matrix in each window, using only stocks that have prices in both."""
    if not peers:
        return {"error": "Switch on “Compare with peers” above the price chart and add at least one peer to compare the two windows."}
    windows, skipped = {}, {}
    for name, (start, end) in {"calm": calm, "stress": stress}.items():
        prices, left_out, _ = clean_prices(raw, company, peers, start, end)
        if len(prices) <= MIN_DAYS:
            return {"error": f"{company} has too few prices between {start} and {end}; at least {MIN_DAYS + 1} "
                             "are needed. Either it may not have been listed yet, or the window is too short."}
        if prices[company].nunique() < 2:
            return {"error": f"The price of {company} never moves between {start} and {end}. Pick other dates."}
        windows[name] = daily_returns(prices)
        skipped.update({peer: f"{name} window: {reason}" for peer, reason in left_out.items()})
    members = [s for s in windows["calm"] if s in windows["stress"] and s != NIFTY]
    if len(members) < 2:
        return {"error": "None of the chosen peers has prices in both windows. Pick other dates."}
    result = {"members": members, "skipped": skipped,
              "big_moves": [move for returns in windows.values() for move in big_moves(returns[members])]}
    for name, returns in windows.items():
        matrix = returns[members].corr()
        result[name] = {"matrix": matrix.round(4).values.tolist(),
                        "average": average_correlation(matrix),
                        "start": str(returns.index[0].date()), "end": str(returns.index[-1].date()),
                        "days": len(returns)}
    return result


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
