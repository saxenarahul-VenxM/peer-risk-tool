"""Demergers: on that day a company hands a part of its business to its shareholders as shares in a new company.

The price drops because the business left, not because shareholders lost that money. Yahoo does not correct for
it, so that day's change is left out here.
"""

# The day the price fell. Each one is confirmed by a demerger in StockScans' corporate events (27 December 2026).
# Only falls above 35% in one day were checked. A new demerger has to be added by hand.
DEMERGERS = {
    "ABFRL": ["2025-05-22"], "ABREL": ["2019-10-11"], "ALLCARGO": ["2025-11-12"], "BHAGYANGR": ["2026-10-08"],
    "CHEMBOND": ["2025-05-09"], "CPCAP": ["2025-05-09"], "DCMSRIND": ["2025-12-26"], "HEGAM": ["2026-09-07"],
    "INDIAGLYCO": ["2026-09-02"], "KESORAMIND": ["2025-03-03"], "MIRZAINT": ["2023-03-29"], "NIITLTD": ["2023-06-08"],
    "QUESS": ["2025-04-15"], "RAYMOND": ["2024-07-11", "2025-05-14"], "ROSSELLIND": ["2024-09-20"],
    "SANOFI": ["2024-06-13"], "SEMAC": ["2024-05-03"], "SHANKARA": ["2025-09-24"], "SKFINDIA": ["2025-10-15"],
    "STAR": ["2024-12-06"], "TMPV": ["2025-10-14"], "TRIVENI": ["2026-07-22"], "VEDL": ["2026-04-30"],
    "VERANDA": ["2026-10-06"]}


def adjust(prices):
    """Scale the prices before each demerger so that the day itself shows no change. Later prices stay as they are."""
    prices = prices.copy()
    for symbol in prices.columns.intersection(list(DEMERGERS)):
        for day in DEMERGERS[symbol]:
            before = prices.index < day
            old, new = prices.loc[before, symbol].dropna(), prices.loc[~before, symbol].dropna()
            if len(old) and len(new):
                prices.loc[before, symbol] *= new.iloc[0] / old.iloc[-1]
    return prices


def between(symbols, start, end):
    """[(symbol, day)] for demergers whose fall lies inside these dates."""
    return [(symbol, day) for symbol in symbols for day in DEMERGERS.get(symbol, []) if start < day <= end]
