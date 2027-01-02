"""The risk of a user's own portfolio: any stocks, with the number of shares of each.

Everything uses today's split of the money on past prices: what would this portfolio have gone through?
Using the number of shares instead would make a stock that has grown a lot look small in the past, and hide today's risk.
"""
import pandas as pd

from src.backtest import buy_and_hold, fall_dates, max_drawdown, monthly_rebalanced
from src.clean import MAX_FILL_DAYS, clean_prices
from src.metrics import TRADING_DAYS, average_correlation, beta, big_moves, daily_returns
from src.portfolio import normalise, portfolio_risk
from src.precompute import MIN_DAYS
from src.regimes import MIN_DAYS as MIN_CRASH_DAYS, STRESS
from src.store import NIFTY

BAD_DAY = 0.05  # the worst 1 day in 20


def usable_prices(raw, symbols, start, end):
    """(prices, skipped), lined up on the days of the Nifty, so that no single holding decides the dates."""
    prices, skipped, _ = clean_prices(raw, NIFTY, symbols, start, end)
    return prices.loc[:, ~prices.columns.duplicated()], skipped


def risk_shares(weights, covariance):
    """The part of the portfolio's risk that each stock brings. They add up to 1; below 0 means it softens the rest."""
    weights = normalise(weights)
    pull = weights * (covariance.to_numpy() @ weights)
    return pd.Series(pull / pull.sum(), covariance.index)


def bad_days(returns):
    """(the loss passed on 1 day in 20, the average loss on those days), counted from the real days."""
    limit = returns.quantile(BAD_DAY)
    return float(limit), float(returns[returns <= limit].mean())


def falls(curve, nifty):
    """The biggest fall of both, and what the portfolio did from the Nifty's peak to its low."""
    peak, low = fall_dates(nifty)
    return {"fall": max_drawdown(curve), "dates": fall_dates(curve), "nifty": max_drawdown(nifty), "nifty_dates": (peak, low),
            "with_nifty": float(curve[low] / curve[peak] - 1)}


def today(raw, shares):
    """What each holding is worth at its latest closing price. shares: {symbol: number}."""
    return pd.Series({symbol: count * raw[symbol].dropna().iloc[-1] for symbol, count in shares.items()
                      if symbol in raw and raw[symbol].notna().any()}, dtype=float)


def read_list(file, known):
    """({symbol: shares}, [names that were not used]) from a CSV file: the app's own, or one with the usual headings."""
    try:
        rows = pd.read_csv(file, dtype=str, encoding="utf-8-sig", skipinitialspace=True)
    except (ValueError, pd.errors.ParserError):  # not text, empty, or not a table
        raise ValueError("This file could not be read. It must be a CSV file.") from None
    headings = {str(name).strip().lower().rstrip("."): name for name in rows.columns}
    symbol, count = (next((headings[name] for name in names if name in headings), None) for names in
                     [("symbol", "instrument", "tradingsymbol", "trading symbol"), ("shares", "quantity", "qty")])
    if symbol is None or count is None:
        raise ValueError("This file needs a column named symbol and a column named shares.")
    shares, unused = {}, []
    numbers = pd.to_numeric(rows[count].str.replace(",", ""), errors="coerce")
    for name, number in zip(rows[symbol].fillna("").str.strip().str.upper(), numbers):
        stock = name.removesuffix(".NS").removesuffix("-EQ")
        if stock in known and 0 < number < 1e12 and number % 1 == 0:
            shares[stock] = shares.get(stock, 0) + int(number)  # the same stock twice: two purchases
        elif name:
            unused.append(name)
    return shares, unused


def analyse(raw, values, start, end):
    """All risk numbers. values: the money in each stock today, from today()."""
    prices, skipped = usable_prices(raw, list(values.index), start, end)
    members = [symbol for symbol in values.index if symbol in prices]
    if not members or len(prices) <= MIN_DAYS:
        return {"error": f"None of these stocks has enough prices in these dates; at least {MIN_DAYS + 1} days are needed.",
                "skipped": skipped, "dates": [str(day.date()) for day in prices.index]}
    returns, split = daily_returns(prices), normalise(values[members])
    stocks, market = returns[members], returns[NIFTY]
    daily = stocks @ split
    curve, nifty = monthly_rebalanced(prices[members], 100, split), buy_and_hold(prices[[NIFTY]], 100)
    return {
        "members": members, "skipped": skipped, "covered": float(values[members].sum()),
        "dates": [str(day.date()) for day in prices.index], "days": len(returns), "big_moves": big_moves(stocks),
        "table": pd.DataFrame({"money": split, "risk": risk_shares(split, stocks.cov()),
                               "swing": stocks.std() * TRADING_DAYS ** 0.5,
                               "beta": [beta(stocks[symbol], market) for symbol in members]}, index=members),
        "risk": portfolio_risk(split, stocks.cov()),
        "swing": float(daily.std() * TRADING_DAYS ** 0.5), "nifty_swing": float(market.std() * TRADING_DAYS ** 0.5),
        "beta": float(beta(daily, market)), "bad_day": bad_days(daily), "nifty_bad_day": bad_days(market),
        "correlation": stocks.corr(), "average": average_correlation(stocks.corr()),
        "daily": daily, "curve": curve, "falls": falls(curve, nifty)}


def against(raw, result, crash, names):
    """(table, curves, missing): the portfolio (first row) and each index on the same days. names: {symbol: name}."""
    daily, curve = result["daily"], result["curve"]
    rows, curves, missing = [(daily, curve, crash and crash["fall"], None, None)], {}, []
    for symbol, name in names.items():
        prices = raw[symbol].ffill(limit=MAX_FILL_DAYS) if symbol in raw else pd.Series(dtype=float)
        line = prices.reindex(curve.index)
        if line.isna().any():
            missing.append(name)
            continue
        moves = line.pct_change().iloc[1:]
        then = prices.reindex(crash["days"]) if crash else None
        curves[name] = line / line.iloc[0] * 100
        rows.append((moves, curves[name], max_drawdown(then) if crash and then.notna().all() else None, float(beta(daily, moves)),
                     float(daily.corr(moves))))
    return pd.DataFrame([{
        "total_return": float(line.iloc[-1] / line.iloc[0] - 1), "swing": float(moves.std() * TRADING_DAYS ** 0.5),
        "bad_day": bad_days(moves)[0], "fall": max_drawdown(line), "crash": in_crash, "beta": slope, "correlation": together,
    } for moves, line, in_crash, slope, together in rows], index=["Your portfolio", *curves], dtype=float), curves, missing


def before_and_after(raw, now, then, start, end):
    """(before, after, skipped): both on the same days, so that only the change makes the difference."""
    prices, skipped = usable_prices(raw, list(now.index.union(then.index, sort=False)), start, end)
    if prices.empty:
        return None, None, skipped
    days = prices.index[0].date(), prices.index[-1].date()
    return *(analyse(prices, values[values.index.isin(prices.columns)], *days) for values in (now, then)), skipped


def crash(raw, values, window=STRESS):
    """The falls in the Covid crash, for the stocks that had prices then. None if there were too few."""
    prices, _ = usable_prices(raw, list(values.index), *window)
    members = [symbol for symbol in values.index if symbol in prices]
    if not members or len(prices) <= MIN_CRASH_DAYS:
        return None
    return {**falls(buy_and_hold(prices[members], 100, values[members]), buy_and_hold(prices[[NIFTY]], 100)),
            "members": members, "covered": float(values[members].sum() / values.sum()), "days": prices.index}
