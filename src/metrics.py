"""Basic risk measures. All of them start from simple daily returns."""
import numpy as np
import pandas as pd

TRADING_DAYS = 252  # trading days in a year
BIG_MOVE = 0.35  # NSE usually halts a stock at 20% a day, so more than this needs a second look


def daily_returns(prices):
    """Today's price divided by yesterday's, minus 1. A 2% rise is 0.02."""
    return prices.pct_change(fill_method=None).iloc[1:]


def annualised_std(returns):
    """Daily risk scaled to a year. Risk grows with the square root of time."""
    return returns.std() * np.sqrt(TRADING_DAYS)


def beta(returns, market):
    """How much a stock tends to move when the market moves 1%: covariance / market variance."""
    return returns.cov(market) / market.var()


def regression(returns, factors):
    """The best straight line (least squares): return = alpha + slope x each factor + what is left over.

    factors has one column per explanation, for example the Nifty and the peers. Returns a table with the
    estimate and its 95% range (alpha is scaled to a year), and R², the share of the moves explained.
    """
    x = np.column_stack([np.ones(len(factors)), factors])  # the column of ones gives alpha
    y = returns.to_numpy()
    inverse = np.linalg.pinv(x.T @ x)
    estimate = inverse @ x.T @ y
    left_over = y - x @ estimate
    # White's standard errors: they stay right when a stock is wilder on wild market days, as stocks are.
    weighted = x * left_over[:, None]
    error = np.sqrt(np.diag(inverse @ (weighted.T @ weighted) @ inverse))
    table = pd.DataFrame({"estimate": estimate, "low": estimate - 1.96 * error, "high": estimate + 1.96 * error},
                         index=["alpha", *factors.columns])
    table.loc["alpha"] *= TRADING_DAYS
    return table, float(1 - left_over.var() / y.var())


def average_correlation(matrix):
    """Average over all pairs, ignoring the diagonal (each stock's 1.0 with itself).

    A stock whose price never moved has no correlation with anything, so its pairs are left out.
    """
    values = np.asarray(matrix, dtype=float)
    pairs = values[np.triu_indices(len(values), k=1)]
    pairs = pairs[~np.isnan(pairs)]
    return float(pairs.mean()) if len(pairs) else None


def big_moves(returns):
    """[[symbol, date, move]] for moves so large that they may be data errors."""
    sizes = returns.abs().stack()
    return [[symbol, str(date.date()), float(returns.loc[date, symbol])]
            for date, symbol in sizes[sizes > BIG_MOVE].index]


def stock_table(returns, market):
    """One row of risk numbers per stock."""
    table = returns.agg(["mean", "std"]).T
    table["annual_std"] = annualised_std(returns)
    table["beta"] = [beta(returns[symbol], market) for symbol in returns]
    table["r_squared"] = returns.corrwith(market) ** 2  # the share of its moves that the market explains
    growth = (1 + returns).cumprod()  # what 1 rupee became, day by day
    falls = growth / growth.cummax().clip(lower=1) - 1  # the first day counts as a peak too
    table["total_return"] = growth.iloc[-1] - 1
    table["biggest_fall"], table["from_peak"] = falls.min(), falls.iloc[-1]
    return table
