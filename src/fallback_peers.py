"""Suggested peers: from StockScans when saved, otherwise from the same industry."""
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from src import store

STOCKSCANS = "StockScans"
INDUSTRY_BASED = "industry-based"
SIZE_LIMIT = 0.10  # a suggested peer is at most 10% bigger or smaller
MIN_PEERS = 3  # with fewer than this, the next nearest in size are suggested too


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
        "UPDATE universe SET sector = ?, industry = ?, market_cap_cr = COALESCE(?, market_cap_cr) WHERE symbol = ?", rows, path)
    return len(rows), failed


def fetch_industry(sector, industry):
    import yfinance as yf
    from yfinance import EquityQuery

    query = EquityQuery("and", [EquityQuery("eq", ["region", "in"]),
                                EquityQuery("is-in", ["exchange", "NSI", "BSE"]),
                                EquityQuery("eq", ["industry", industry])])
    quotes, offset = {}, 0
    while True:
        page = yf.screen(query, size=250, offset=offset, sortField="intradaymarketcap", sortAsc=False)
        quotes.update((quote["symbol"], quote) for quote in page["quotes"])
        offset += 250
        if offset >= page["total"] or not page["quotes"]:
            break
    return [(sector, industry, market_cap_cr(quote, quotes.get(symbol.removesuffix(".NS") + ".BO", {})), symbol.removesuffix(".NS"))
            for symbol, quote in quotes.items() if symbol.endswith(".NS")]


def market_cap_cr(nse, bse):
    """The market cap in crore. Yahoo's NSE entry can lack it, or miss a bonus issue (LIC's of May 2026) that the BSE entry has."""
    cap, price = nse.get("marketCap"), nse.get("regularMarketPrice")
    # The same ticker can be another company on BSE, so the prices must agree too.
    same_company = price and abs((bse.get("regularMarketPrice") or 0) / price - 1) < 0.05
    if same_company and (not cap or (bse.get("sharesOutstanding") or 0) > (nse.get("sharesOutstanding") or 0)):
        cap = bse.get("marketCap") or cap
    return cap / 1e7 if cap else None  # 1 crore = 10 million rupees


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


def relative_sizes(company, peers, saved_peers, universe):
    """Each peer's market cap divided by the company's, nearest in size first. Empty if the company's is unknown."""
    sizes = universe.set_index("symbol")["market_cap_cr"]
    saved_sizes = saved_peers.dropna(subset=["symbol"]).drop_duplicates("symbol").set_index("symbol")["market_cap_cr"]
    ratios = sizes.reindex(peers).fillna(saved_sizes) / sizes.get(company, np.nan)
    ratios = ratios[ratios > 0]
    # Compare sizes as ratios: half as big and twice as big are equally "near".
    return ratios.loc[np.log(ratios).abs().sort_values(kind="stable").index]


def nearest_first(company, saved_peers, universe):
    """Every NSE-listed StockScans peer, nearest in size first; those of unknown size come last."""
    listed = tidy_selection(company, saved_peers["symbol"].dropna())  # BSE-only peers have no symbol
    return tidy_selection(company, [*relative_sizes(company, listed, saved_peers, universe).index, *listed])


def market_leader(company, saved_peers_of, universe):
    """The biggest company in the industry, or the company itself.

    StockScans lists only the companies nearest in size. So go to the biggest peer, then to the biggest
    on that one's list, and so on, until nobody is bigger.
    """
    while True:
        saved_peers = saved_peers_of(company)
        listed = nearest_first(company, saved_peers, universe)
        ratios = relative_sizes(company, listed, saved_peers, universe)
        if ratios.empty or ratios.max() <= 1:
            return company
        company = ratios.idxmax()


def suggest_peers(company, saved_peers_of, universe):
    """Return (symbols, source): the peers within 10% of the company's size, then the market leader.

    saved_peers_of(symbol) gives the saved StockScans peers of one company. The industry is used only when
    StockScans gave no peer that trades on the NSE.
    """
    saved_peers = saved_peers_of(company)
    listed, source = nearest_first(company, saved_peers, universe), STOCKSCANS
    if listed:
        leader = market_leader(company, saved_peers_of, universe)
    else:
        listed, source = industry_peers(company, universe, limit=None), INDUSTRY_BASED
    ratios = relative_sizes(company, listed, saved_peers, universe)
    if ratios.empty:  # its own size is unknown, so nothing can be left out
        return listed, source
    if source == INDUSTRY_BASED:
        leader = ratios.idxmax() if ratios.max() > 1 else company
    near = ratios[(ratios - 1).abs().round(9) <= SIZE_LIMIT]
    if len(near) < MIN_PEERS:
        near = ratios[:MIN_PEERS]
    return tidy_selection(company, [*near.index, leader]), source


def tidy_selection(company, chosen):
    """Remove duplicates and the company itself, keeping the order."""
    return [symbol for symbol in dict.fromkeys(chosen) if symbol != company]


def add_peer(company, peers, symbol):
    return tidy_selection(company, [*peers, symbol])


def remove_peer(peers, symbol):
    return [peer for peer in peers if peer != symbol]
