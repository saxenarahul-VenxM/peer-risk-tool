"""Put a company beside peers, indices or an index of your own. Every line starts at 100."""
import pandas as pd

from src.metrics import annualised_std, beta, daily_returns
from src.sector import sector_returns, to_index


def own_index(prices):
    """Equal weight in every company, every day. A company joins on the first day it has a return."""
    # A missing day repeats the last price, so the move over it is counted on the next day instead of lost.
    returns = sector_returns(daily_returns(prices.ffill())).fillna(0)
    return pd.concat([pd.Series([100.0], index=prices.index[:1]), to_index(returns)])


def from_100(prices):
    """Keep the days on which every line has a price, and start them all at 100."""
    shared = prices.dropna()
    return shared / shared.iloc[0] * 100 if len(shared) else shared


def comparison_table(lines, company):
    """For each line: total return, yearly swing, and how the company moves with it."""
    returns = daily_returns(lines)
    return pd.DataFrame({
        "total_return": lines.iloc[-1] / 100 - 1,
        "annual_std": annualised_std(returns),
        "beta": {name: beta(returns[company], returns[name]) for name in lines},
        "correlation": returns.corrwith(returns[company])})
