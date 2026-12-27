"""Suggested peers: StockScans when saved, otherwise the nearest companies in the same industry."""
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from src import store

STOCKSCANS = "StockScans"
INDUSTRY_BASED = "industry-based"
ADDED = "added by you"


def refresh_industry_tags(path=None):
    """Save Yahoo's sector, industry and market cap for every NSE company (build-time only)."""
    from yfinance import EquityQuery  # imported here so the dashboard never loads yfinance

    industries = EquityQuery("eq", ["region", "in"]).valid_values["industry"]
    jobs = [(sector, industry) for sector, names in industries.items() for industry in names]
    failed = []

    def fetch(job):
        try:
            return fetch_industry(*job)
        except Exception as error:
            failed.append(f"{job[1]}: {error}")
            return []

    with ThreadPoolExecutor(4) as pool:
        rows = [row for found in pool.map(fetch, jobs) for row in found]
    store.write_rows(
        "UPDATE universe SET sector = ?, industry = ?, market_cap_cr = ? WHERE symbol = ?", rows, path)
    return len(rows), failed


def fetch_industry(sector, industry):
    import yfinance as yf
    from yfinance import EquityQuery

    query = EquityQuery("and", [EquityQuery("eq", ["region", "in"]),
                                EquityQuery("eq", ["exchange", "NSI"]),
                                EquityQuery("eq", ["industry", industry])])
    rows, offset = [], 0
    while True:
        page = yf.screen(query, size=250, offset=offset, sortField="intradaymarketcap", sortAsc=False)
        for quote in page["quotes"]:
            market_cap = quote.get("marketCap")
            crore = market_cap / 1e7 if market_cap else None  # 1 crore = 10 million rupees
            rows.append((sector, industry, crore, quote["symbol"].removesuffix(".NS")))
        offset += 250
        if offset >= page["total"] or not page["quotes"]:
            return rows


def industry_peers(company, universe, limit=10):
    """The companies in the same industry whose size is closest to this one."""
    match = universe[universe["symbol"] == company]
    if match.empty or not match["industry"].iloc[0] or not match["market_cap_cr"].iloc[0] > 0:
        return []
    row = match.iloc[0]
    others = universe[(universe["industry"] == row["industry"]) & (universe["symbol"] != company)
                      & (universe["market_cap_cr"] > 0)]
    # Compare sizes as ratios: half as big and twice as big are equally "near".
    distance = np.log(others["market_cap_cr"] / row["market_cap_cr"]).abs()
    return others.loc[distance.sort_values().index[:limit], "symbol"].tolist()


def suggest_peers(company, saved_peers, universe):
    """Return (symbols, source). The fallback is used only when StockScans gave no peer that trades on the NSE."""
    listed = tidy_selection(company, saved_peers["symbol"].dropna())  # BSE-only peers have no symbol
    if listed:
        return listed, STOCKSCANS
    return industry_peers(company, universe), INDUSTRY_BASED


def tidy_selection(company, chosen):
    """Remove duplicates and the company itself, keeping the order."""
    return [symbol for symbol in dict.fromkeys(chosen) if symbol != company]


def add_peer(company, peers, symbol):
    return tidy_selection(company, [*peers, symbol])


def remove_peer(peers, symbol):
    return [peer for peer in peers if peer != symbol]
