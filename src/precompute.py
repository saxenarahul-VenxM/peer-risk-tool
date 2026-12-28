"""Work out everything the dashboard shows for a company, and store it.

The dashboard reads the stored result for a company's suggested peers. When the user changes the
peers or dates, it calls the same analyse() on just those few stocks.
"""
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

import pandas as pd

from src import backtest, demergers, regimes, store
from src.clean import clean_prices, last_long_gap
from src.fallback_peers import suggest_peers
from src.metrics import beta, big_moves, daily_returns, stock_table
from src.sector import sector_returns, to_index
from src.store import NIFTY

MIN_DAYS = 60  # below this the numbers are mostly noise


def default_range(last_date):
    """Five years ending on the last date we have prices for."""
    last = pd.Timestamp(last_date)
    return str((last - pd.DateOffset(years=5)).date()), str(last.date())


def with_base(peers, base):
    """The symbols to clean together. The Nifty 50 is always there; any other base joins like a peer."""
    return [*peers, *([base] if base not in (NIFTY, *peers) else [])]


def analyse(raw, company, peers, start, end, base=NIFTY):
    """All results for one company and its peers, as plain lists and numbers.

    base: the index or peer that beta is measured against. Without enough prices for it, the Nifty 50 is used.
    """
    prices, skipped, fills = clean_prices(raw, company, with_base(peers, base), start, end)
    base = base if base in prices else NIFTY
    gap = last_long_gap(raw, company, start, end)
    if len(prices) <= MIN_DAYS:
        why = f" It has no prices between {gap[0]} and {gap[1]}, so only later dates count." if gap else ""
        return {"error": f"{company} has only {len(prices)} usable prices in these dates; "
                         f"at least {MIN_DAYS + 1} are needed.{why}"}
    if prices[company].nunique() < 2:
        return {"error": f"The price of {company} never moves in these dates, so there is no risk to measure."}
    members = [symbol for symbol in prices if symbol == company or symbol in peers]
    returns = daily_returns(prices)
    stocks, market = returns[members], returns[base]
    result = {
        "base": base,
        "members": members, "skipped": skipped, "fills": fills,
        "start": str(prices.index[0].date()), "end": str(prices.index[-1].date()),
        "days": len(returns),
        "suspended": list(gap) if gap else None,
        "big_moves": big_moves(stocks),
        "stocks": stock_table(stocks, market).to_dict("index"),
        "correlation": stocks.corr().values.tolist(),
        "covariance": stocks.cov().values.tolist(),
        "market_std": float(market.std()),
        "dates": [str(date.date()) for date in prices.index],
        "curves": {
            "rebalanced": rounded(backtest.monthly_rebalanced(prices[members])),
            "buy_and_hold": rounded(backtest.buy_and_hold(prices[members])),
            "nifty": rounded(backtest.buy_and_hold(prices[[base]]))},  # the base; stored results have the Nifty 50
        "sector": None,
    }
    if mix := [peer for peer in members[1:] if peer != base]:  # the base must not be compared with itself
        sector = sector_returns(stocks[mix])
        result["sector"] = {"index": [100.0, *rounded(to_index(sector))],
                            "beta": float(beta(sector, market)),
                            "correlation": float(sector.corr(market))}
    rolling = regimes.rolling_correlation(stocks)
    result["rolling"] = {"dates": [str(date.date()) for date in rolling.index],
                         "values": [round(value, 4) for value in rolling]}
    return result


def rounded(series):
    return [round(float(value), 2) for value in series]


def analyse_default(job):
    """One company with its suggested peers. Runs in a worker process."""
    company, peers, source, start, end, raw = job
    result = analyse(raw, company, peers, start, end)
    result["regimes"] = regimes.compare(raw, company, peers)
    return company, {**result, "peers": peers, "source": source}


def jobs(path=None):
    universe = store.read_table("SELECT * FROM universe", path=path)
    saved = store.read_table("SELECT * FROM peers ORDER BY company, rank", path=path)
    saved_by_company = dict(list(saved.groupby("company")))
    prices = demergers.adjust(store.load_all_prices(path))
    start, end = default_range(prices[NIFTY].last_valid_index())
    for company in universe["symbol"]:
        peers, source = suggest_peers(company, lambda symbol: saved_by_company.get(symbol, saved.iloc[:0]), universe)
        columns = [s for s in [company, *peers, NIFTY] if s in prices]
        yield company, peers, source, start, end, prices[columns]


def precompute_all(path=None):
    """Rebuild every stored result. Returns how many companies have results."""
    skipped, fills, done = [], set(), 0
    with ProcessPoolExecutor() as pool:
        for company, result in pool.map(analyse_default, jobs(path), chunksize=20):
            store.save_group(company, result, path)
            skipped += [(company, peer, why) for peer, why in result.get("skipped", {}).items()]
            fills |= {(symbol, day) for symbol, days in result.get("fills", {}).items() for day in days}
            done += "error" not in result
    not_listed = store.read_table("SELECT company, peer_name FROM peers WHERE symbol IS NULL", path=path)
    skipped += [(company, name, "not on NSE's main equity list")
                for company, name in not_listed.itertuples(index=False)]
    with store.closing(store.connect(path)) as db, db:
        db.execute("DELETE FROM skipped_peers")
        db.execute("DELETE FROM fill_log")
        db.executemany("INSERT OR REPLACE INTO skipped_peers VALUES (?, ?, ?)", skipped)
        db.executemany("INSERT INTO fill_log VALUES (?, ?)", sorted(fills))
        db.execute("DELETE FROM group_metrics WHERE company NOT IN (SELECT symbol FROM universe)")
    last_price = store.read_table("SELECT MAX(date) AS d FROM prices WHERE symbol = ?", [NIFTY], path)["d"][0]
    store.set_meta("last_price_date", last_price, path)
    store.set_meta("last_update", datetime.now().strftime("%Y-%m-%d %H:%M"), path)
    return done


if __name__ == "__main__":
    print("Companies with results:", precompute_all())
