"""Price jumps that are not a gain or a loss, corrected when prices are read. The saved prices stay as Yahoo sends them.

Demerger: a company hands a part of its business to its shareholders as shares in a new company. The price drops
because the business left, not because shareholders lost that money, so that day's change is left out.
Missed split: Yahoo applied a split or bonus only to a part of the older prices, which looks like a crash.
"""

# The day the price jumped. Each one is confirmed by StockScans' corporate events or by news (27 December 2026).
# Every fall above 35% in one day was checked, but not every smaller one. A new demerger has to be added by hand.
DEMERGERS = {
    "AARTIIND": ["2022-10-19"], "ABFRL": ["2025-05-22"], "ABREL": ["2019-10-11"], "ALLCARGO": ["2025-11-12"], "BHAGYANGR": ["2026-10-08"],
    "CHEMBOND": ["2025-05-09"], "CPCAP": ["2025-05-09"], "DCMSRIND": ["2025-12-26"], "HEGAM": ["2026-09-07"],
    "HINDUNILVR": ["2025-12-05"], "IIFL": ["2019-05-30"], "INDIAGLYCO": ["2026-09-02"], "ITC": ["2025-01-06"],
    "KESORAMIND": ["2025-03-03"], "MIRZAINT": ["2023-03-29"], "MOTHERSON": ["2022-01-14"], "NIITLTD": ["2023-06-08"],
    "QUESS": ["2025-04-15"], "RAYMOND": ["2024-07-11", "2025-05-14"], "ROSSELLIND": ["2024-09-20"],
    "SANOFI": ["2024-06-13"], "SCI": ["2023-03-31"], "SEMAC": ["2024-05-03"], "SHANKARA": ["2025-09-24"], "SKFINDIA": ["2025-10-15"],
    "STAR": ["2024-12-06"], "STLTECH": ["2025-04-24"], "TMPV": ["2025-10-14"], "TRIVENI": ["2026-07-22"], "VEDL": ["2026-04-30"],
    "VERANDA": ["2026-10-06"]}

# symbol: (first day with the right price, how many times too high the prices before it are)
MISSED_SPLITS = {"CGCL": ("2024-01-01", 4), "CONCOR": ("2025-01-01", 1.25)}


def apply_missed_split(prices, symbol):
    """prices: one company's, by date. Nothing changes once Yahoo has corrected them."""
    day, factor = MISSED_SPLITS.get(symbol, ("", 1))
    old, new = prices[prices.index < day].dropna(), prices[prices.index >= day].dropna()
    if len(old) and len(new) and abs(old.iloc[-1] / new.iloc[0] / factor - 1) < 0.1:
        return prices.where(prices.index >= day, prices / factor)
    return prices


def adjust(prices):
    """Scale the prices before each demerger so that the day itself shows no change. Later prices stay as they are."""
    prices = prices.copy()
    for symbol in prices.columns.intersection(list(MISSED_SPLITS)):
        prices[symbol] = apply_missed_split(prices[symbol], symbol)
    for symbol in prices.columns.intersection(list(DEMERGERS)):
        for day in DEMERGERS[symbol]:
            before = prices.index < day
            old, new = prices.loc[before, symbol].dropna(), prices.loc[~before, symbol].dropna()
            if len(old) and len(new):
                prices.loc[before, symbol] *= new.iloc[0] / old.iloc[-1]
    return prices


def between(symbols, start, end):
    """[(symbol, day)] for demergers whose day lies inside these dates."""
    return [(symbol, day) for symbol in symbols for day in DEMERGERS.get(symbol, []) if start < day <= end]
