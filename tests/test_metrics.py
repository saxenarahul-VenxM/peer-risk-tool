import numpy as np
import pandas as pd
import pytest

from src import explain, metrics, portfolio, regimes, sector


@pytest.fixture
def returns():
    values = np.random.default_rng(1).multivariate_normal(
        [0.0005, 0.0003, 0.0004], [[4e-4, 1e-4, 5e-5], [1e-4, 9e-4, 2e-4], [5e-5, 2e-4, 2e-4]], 600)
    return pd.DataFrame(values, columns=["A", "B", "C"], index=pd.bdate_range("2021-01-01", periods=600))


def two_stock_covariance(correlation):
    return [[0.02**2, correlation * 0.02 * 0.03], [correlation * 0.02 * 0.03, 0.03**2]]


# By hand: sqrt(0.6²·2² + 0.4²·3² + 2·0.6·0.4·corr·2·3) %
@pytest.mark.parametrize("correlation, expected", [(0.5, 0.0208), (1, 0.024), (0, 0.01697)])
def test_two_stock_portfolio(correlation, expected):
    risk = portfolio.portfolio_risk([60, 40], two_stock_covariance(correlation))
    assert risk["portfolio_std"] == pytest.approx(expected, abs=5e-5)
    assert risk["average_std"] == pytest.approx(0.024)
    assert risk["benefit"] == pytest.approx(0.024 - expected, abs=5e-5)


def test_formula_matches_actual_weighted_returns(returns):
    weights = np.array([0.5, 0.3, 0.2])
    assert portfolio.portfolio_std(weights, returns.cov()) == pytest.approx((returns @ weights).std())


def test_bad_weights_are_refused():
    for weights in ([0, 0], [-1, 2]):
        with pytest.raises(ValueError):
            portfolio.normalise(weights)


def test_market_beta_against_itself_is_one(returns):
    assert metrics.beta(returns["A"], returns["A"]) == pytest.approx(1)
    assert metrics.beta(returns["A"] * 2, returns["A"]) == pytest.approx(2)


def test_returns_and_annual_std():
    prices = pd.Series([100.0, 110, 99])
    assert metrics.daily_returns(prices).tolist() == pytest.approx([0.1, -0.1])
    assert metrics.annualised_std(pd.Series([0.1, -0.1])) == pytest.approx(0.141421 * 252**0.5, rel=1e-4)


def test_average_correlation_ignores_the_diagonal():
    assert metrics.average_correlation([[1, 0.2, 0.4], [0.2, 1, 0.6], [0.4, 0.6, 1]]) == pytest.approx(0.4)


def test_sector_is_the_simple_average_compounded():
    peers = pd.DataFrame({"A": [0.1, 0.0], "B": [0.0, 0.2]})
    line = sector.to_index(sector.sector_returns(peers))
    assert line.tolist() == pytest.approx([105, 115.5])


def test_rolling_correlation_matches_pandas(returns):
    rolling = regimes.rolling_correlation(returns)
    expected = metrics.average_correlation(returns.iloc[:252].corr())
    assert rolling.iloc[0] == pytest.approx(expected)
    assert rolling.index[0] == returns.index[251]


def test_a_price_that_never_moves_does_not_break_the_average(returns):
    returns["FLAT"] = 0.0
    expected = metrics.average_correlation(returns[["A", "B", "C"]].corr())
    assert metrics.average_correlation(returns.corr()) == pytest.approx(expected)
    assert regimes.rolling_correlation(returns).notna().all()


def test_headline_gives_the_return_and_the_swings():
    stocks = pd.DataFrame({"annual_std": [0.2, 0.3, 0.1, 0.4], "total_return": [0.05, 0.50, 0.30, 0.10]}, index=list("ABCD"))
    sentence = explain.headline("A", stocks)
    assert "A returned 5.0%" in sentence and "middle value of 30.0%" in sentence
    assert "smaller swings than 2 of its 3 peers" in sentence and "20.0%" in sentence
    assert "smaller swings than its only peer" in explain.headline("A", stocks.loc[["A", "B"]])
    assert "bigger swings than its only peer" in explain.headline("A", stocks.loc[["A", "C"]])
    assert "bigger swings than both of its peers" in explain.headline("D", stocks.loc[["A", "C", "D"]])


def test_total_return_is_in_the_stock_table():
    returns = pd.DataFrame({"A": [0.10, -0.50, 0.20]})
    assert metrics.stock_table(returns, pd.Series([0.01, -0.02, 0.01]))["total_return"]["A"] == pytest.approx(1.1 * 0.5 * 1.2 - 1)


def test_sentences_stay_true_for_unusual_numbers():
    assert "opposite" in explain.sector_effect(-0.4)
    crisis = explain.calm_to_stress({"average": 0.2, "removed": 0.34}, {"average": 0.5, "removed": 0.18})
    assert "**34%**" in crisis and "**18%**" in crisis and "moved together more" in crisis and "single days" in crisis
    one_stock = explain.diversification({"average_std": 0.02, "portfolio_std": 0.02, "benefit": 0.0})
    assert "no risk" in one_stock and "because" not in one_stock


@pytest.mark.parametrize("mix, effect", [(-0.455, "fall bigger"), (-0.20, "fall smaller"), (-0.39, "little difference")])
def test_crisis_loss_says_whether_mixing_helped(mix, effect):
    sentence = explain.crisis_loss("CO", {"start": "2020-02-04", "end": "2020-04-30",
                                          "fall_dates": {"company": ("2020-02-12", "2020-03-24")}, "with_nifty": {"company": -0.3, "mix": -0.3},
                                          "falls": {"company": -0.385, "mix": mix, "nifty": -0.376}})
    assert effect in sentence and "**38.5%**" in sentence and "4 February 2020 to 30 April 2020" in sentence
    assert "highest close on 12 February 2020 to its lowest after it on 24 March 2020" in sentence
    assert explain.dated_fall(-0.385, ("2020-02-12", "2020-03-24")) == "-38.5% (12 Feb 2020 to 24 Mar 2020)"
    assert explain.dated_fall(0.0, ("2020-02-12", "2020-02-12")) == "0.0%"


@pytest.mark.parametrize("with_mix, warns", [(-0.20, True), (-0.305, False), (-0.45, False)])
def test_crisis_loss_warns_when_the_same_dates_say_the_opposite(with_mix, warns):
    days = ("2020-02-12", "2020-03-23")
    sentence = explain.crisis_loss("CO", {"start": "2020-02-04", "end": "2020-04-30", "fall_dates": {"company": days, "nifty": days},
                                          "falls": {"company": -0.385, "mix": -0.455, "nifty": -0.376},  # mixing made it bigger
                                          "with_nifty": {"company": -0.30, "mix": with_mix}})
    assert ("other way round" in sentence) is warns and ("-20.0%" in sentence) is warns


def test_falls_are_measured_from_the_highest_price_so_far():
    # A: 100, 120, 60, 90. The worst fall is 120 to 60; the last price is a quarter below 120.
    # B falls from its very first price and never comes back. C only rises.
    prices = pd.DataFrame({"A": [100, 120, 60, 90.0], "B": [100, 80, 90, 95.0], "C": [100, 101, 103, 104.0]})
    returns = metrics.daily_returns(prices)
    table = metrics.stock_table(returns, returns["A"])
    assert table["biggest_fall"].tolist() == pytest.approx([-0.5, -0.2, 0])
    assert table["from_peak"].tolist() == pytest.approx([-0.25, -0.05, 0])


def test_share_of_the_moves_that_the_market_explains():
    market = pd.Series([0.01, -0.01, 0.01, -0.01])
    unrelated = pd.Series([0.01, 0.01, -0.01, -0.01])
    returns = pd.DataFrame({"SAME": 2 * market, "HALF": market + unrelated, "NONE": unrelated})
    assert metrics.stock_table(returns, market)["r_squared"].tolist() == pytest.approx([1, 0.5, 0])


def test_regression_finds_the_line_and_agrees_with_beta(returns):
    factors = returns[["B", "C"]]
    exact, share = metrics.regression(0.0002 + 1.5 * returns["B"] - 0.5 * returns["C"], factors)
    assert exact["estimate"].tolist() == pytest.approx([0.0002 * 252, 1.5, -0.5]) and share == pytest.approx(1)
    fit, share = metrics.regression(returns["A"], returns[["B"]])
    assert fit.loc["B", "estimate"] == pytest.approx(metrics.beta(returns["A"], returns["B"]))
    assert share == pytest.approx(returns["A"].corr(returns["B"]) ** 2)


def test_regression_range_is_right_about_19_times_in_20():
    random, hits = np.random.default_rng(5), 0
    for _ in range(400):
        market = pd.Series(random.normal(0, 0.01, 250))
        # The noise is bigger on big market days, as in real prices.
        stock = 1.2 * market + random.normal(0, 1, 250) * (0.005 + market.abs())
        fit, _ = metrics.regression(stock, market.to_frame("Nifty"))
        hits += fit.loc["Nifty", "low"] < 1.2 < fit.loc["Nifty", "high"]
    assert 0.92 < hits / 400 < 0.98


def test_regression_with_a_factor_that_never_moves(returns):
    fit, _ = metrics.regression(returns["A"], returns[["B"]].assign(still=0.0))
    assert fit.loc["still", "estimate"] == 0 and fit.notna().all().all()


def test_regression_sentences():
    def fit(low, high):
        return pd.DataFrame({"estimate": [(low + high) / 2], "low": [low], "high": [high]}, index=["alpha"])
    assert "may be luck" in explain.alpha("KEI", fit(-0.1, 0.5)) and "20.0% a year more" in explain.alpha("KEI", fit(-0.1, 0.5))
    assert "unlikely to be luck" in explain.alpha("KEI", fit(-0.5, -0.1)) and "30.0% a year less" in explain.alpha("KEI", fit(-0.5, -0.1))
    assert "from **10%** to **21%**" in explain.peers_add(0.10, 0.21, 0.4) and "industry" in explain.peers_add(0.10, 0.21, 0.4)
    assert "opposite" in explain.peers_add(0.10, 0.21, -0.4)
    assert "almost nothing" in explain.peers_add(0.50, 0.505, 0.1)


def test_beta_is_not_described_as_the_size_of_the_swings():
    low, opposite = explain.sector_vs_market(0.47, 0.36), explain.sector_vs_market(-0.2, -0.1)
    assert "less than the market" not in low and "0.47%" in low and "same way" in low and "**13%**" in low
    assert "0.20%" in opposite and "opposite way" in opposite
