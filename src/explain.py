"""Plain-English sentences that say what the numbers on the dashboard mean."""
from datetime import datetime


def pct(value, digits=1):
    return f"{value * 100:.{digits}f}%"


def togetherness(correlation):
    if correlation >= 0.6:
        return "they usually rise and fall on the same days"
    if correlation >= 0.35:
        return "they often move on the same days, but not always"
    if correlation >= 0.15:
        return "they share some moves, but mostly go their own way"
    if correlation > -0.15:
        return "they move almost independently"
    return "they tend to move in opposite directions"


def headline(company, swings, average):
    """The page's one-line answer. swings: annualised std dev of the company and the peers used."""
    peers = swings.drop(company)
    bigger = int((peers > swings[company]).sum())
    size, count = ("smaller", bigger) if bigger * 2 >= len(peers) else ("bigger", len(peers) - bigger)
    who = ("its only peer" if len(peers) == 1 else f"all {count} of its peers" if count == len(peers)
           else f"{count} of its {len(peers)} peers")
    return (f"**{company} has {size} swings than {who}**: {pct(swings[company])} a year, against a middle value of "
            f"{pct(peers.median())} for the peers. As a group, {togetherness(average)}.")


def sector_effect(average):
    return (f"Across all pairs the average correlation is **{average:.2f}**: {togetherness(average)}. "
            "The higher this is, the more one piece of sector or market news moves the whole group at once.")


def sector_vs_market(beta, correlation):
    size = "more than" if beta > 1.05 else "less than" if beta < 0.95 else "about as much as"
    return (f"A beta of **{beta:.2f}** means that on a day the Nifty moves 1%, these peers have tended to move "
            f"about {beta:.2f}%, which is {size} the market. The Nifty's moves account for about "
            f"**{pct(correlation ** 2, 0)}** of the peers' day-to-day movement; the rest comes from the "
            "sector and the companies themselves.")


def diversification(risk):
    if risk["benefit"] < 0.00005:  # rounds to 0.00%: all the money is in one stock, or they move in step
        return (f"This mix swings {pct(risk['portfolio_std'], 2)} on a typical day, the same as the average of its "
                "parts. Mixing removes no risk here: that needs money in at least two stocks that move differently.")
    share = risk["benefit"] / risk["average_std"] if risk["average_std"] else 0
    return (f"Held separately, these stocks swing {pct(risk['average_std'], 2)} on a typical day on average. "
            f"Held together, the mix swings {pct(risk['portfolio_std'], 2)}, because their bad days do not all "
            f"fall on the same date. Mixing them removes about **{pct(share, 0)}** of the risk.")


def calm_to_stress(calm, stress):
    change = stress - calm
    if abs(change) < 0.05:
        return (f"The average correlation barely changed ({calm:.2f} calm, {stress:.2f} stress), so "
                "mixing these stocks protected about as well in both periods.")
    if change > 0:
        return (f"The average correlation rose from **{calm:.2f}** to **{stress:.2f}**. The stocks moved "
                "together more in the stress window, so diversification helped less there.")
    return (f"The average correlation fell from **{calm:.2f}** to **{stress:.2f}**. The stocks moved more "
            "independently in the stress window, so diversification helped more there.")


def backtest_lines(table, capital):
    """One sentence per metric. The table has one row per strategy."""
    def ends(column):
        return table[column].idxmax(), table[column].max(), table[column].idxmin(), table[column].min()

    top, high, low, least = ends("total_return")
    lines = [f"**Total return:** ₹{capital:,.0f} became ₹{capital * (1 + high):,.0f} with {top}, "
             f"and ₹{capital * (1 + least):,.0f} with {low}."]
    top, high, low, least = ends("annual_return")
    lines.append(f"**Annualised return:** the same result as a steady yearly rate, from {pct(least)} ({low}) "
                 f"to {pct(high)} ({top}).")
    top, high, low, least = ends("max_drawdown")
    lines.append(f"**Maximum drawdown:** the worst fall from a peak was {pct(-least)} for {low}, "
                 f"and {pct(-high)} for {top}.")
    top, high, low, least = ends("sharpe")
    lines.append(f"**Sharpe ratio:** return above the risk-free rate for each unit of risk. It was highest for {top} "
                 f"({high:.2f}) and lowest for {low} ({least:.2f}); below zero means the risk-free rate did better.")
    return lines


def about(name, business, industry, market_cap_cr, listed_on):
    """Two lines about a company: what it does, then its facts. Anything unknown is left out."""
    facts = [industry] if industry else []
    if market_cap_cr and market_cap_cr > 0:
        lakh = market_cap_cr >= 100_000  # 1 lakh crore = 100,000 crore
        facts.append(f"market cap ₹{market_cap_cr / 100_000:.2f} lakh crore" if lakh else f"market cap ₹{market_cap_cr:,.0f} crore")
    if listed_on:
        facts.append(f"on NSE since {long_date(datetime.strptime(listed_on, '%d-%b-%Y'))}")
    return ([f"**{name}** {business}."] if business else []) + ([" · ".join(facts)] if facts else [])


def long_date(day):
    return f"{day.day} {day:%B %Y}"


def comparison(table, company):
    """One sentence on who did better. table: one row per line, with its total return."""
    mine = table.loc[company, "total_return"]
    others = [f"{'less' if mine < value else 'more'} than {name} ({pct(value)})"
              for name, value in table["total_return"].drop(company).items()]
    return f"**{company}** returned {pct(mine)}: {', '.join(others)}."
