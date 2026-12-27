import pandas as pd
import pytest

from src import backtest

DATES = pd.to_datetime(["2024-01-30", "2024-01-31", "2024-02-01", "2024-02-29"])


def test_rebalancing_differs_from_holding():
    # A doubles in January and halves in February. B never moves.
    prices = pd.DataFrame({"A": [100.0, 200, 200, 100], "B": [50.0, 50, 50, 50]}, index=DATES)
    # Hold: ends where it began. Rebalance: 100 -> 150, then half of it falls 50% -> 112.5.
    assert backtest.buy_and_hold(prices, 100).tolist() == pytest.approx([100, 150, 150, 100])
    assert backtest.monthly_rebalanced(prices, 100).tolist() == pytest.approx([100, 150, 150, 112.5])


def test_one_stock_is_the_same_either_way():
    prices = pd.DataFrame({"A": [100.0, 120, 90, 95]}, index=DATES)
    assert backtest.monthly_rebalanced(prices).tolist() == pytest.approx(backtest.buy_and_hold(prices).tolist())


def test_max_drawdown():
    assert backtest.max_drawdown(pd.Series([100, 120, 60, 130])) == pytest.approx(-0.5)


def test_summary():
    curve = pd.Series([100.0, 110, 104.5, 115], pd.to_datetime(["2023-01-02", "2023-05-01", "2024-03-01", "2025-01-01"]))
    result = backtest.summarise(curve, 0)
    returns = pd.Series([0.1, -0.05, 115 / 104.5 - 1])
    assert result["total_return"] == pytest.approx(0.15)
    assert result["annual_return"] == pytest.approx(1.15 ** (1 / 2) - 1, abs=1e-4)  # two calendar years
    assert result["sharpe"] == pytest.approx(returns.mean() / returns.std() * 252**0.5)
    assert backtest.summarise(curve, 0.06)["sharpe"] < result["sharpe"]
