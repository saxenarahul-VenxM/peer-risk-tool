"""What the same starting money would have become under three simple strategies.

Trading costs and taxes are ignored.
"""
import numpy as np
import pandas as pd

from src.metrics import TRADING_DAYS, daily_returns

START_CAPITAL = 100_000


def buy_and_hold(prices, capital=START_CAPITAL):
    """Split the money equally on day one, then never trade."""
    return capital * (prices / prices.iloc[0]).mean(axis=1)


def monthly_rebalanced(prices, capital=START_CAPITAL):
    """Reset to equal weights at the last close of every month."""
    values = prices.to_numpy()
    months = prices.index.year * 12 + prices.index.month
    curve = np.empty(len(values))
    value, previous_close = capital, values[0]
    for month in months.unique():
        days = np.flatnonzero(months == month)
        curve[days] = value * (values[days] / previous_close).mean(axis=1)
        value, previous_close = curve[days[-1]], values[days[-1]]
    return pd.Series(curve, prices.index)


def max_drawdown(curve):
    """The worst fall from a peak to a later low, as a negative fraction."""
    return float((curve / curve.cummax() - 1).min())


def summarise(curve, risk_free):
    """curve is indexed by date. risk_free is a yearly rate, for example 0.065."""
    returns = daily_returns(curve)
    total = curve.iloc[-1] / curve.iloc[0] - 1
    years = (curve.index[-1] - curve.index[0]).days / 365.25  # real time, however many days were traded
    excess = returns - risk_free / TRADING_DAYS
    return {"total_return": float(total),
            "annual_return": float((1 + total) ** (1 / years) - 1),
            "max_drawdown": max_drawdown(curve),
            "sharpe": float(excess.mean() / returns.std() * np.sqrt(TRADING_DAYS))}
