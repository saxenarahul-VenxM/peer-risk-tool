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


def headline(company, stocks):
    """The page's answer: how much it earned and how much it swung. stocks: the company and the peers used."""
    me, peers = stocks.loc[company], stocks.drop(company)
    bigger = int((peers["annual_std"] > me["annual_std"]).sum())
    size, count = ("smaller", bigger) if bigger * 2 >= len(peers) else ("bigger", len(peers) - bigger)
    who = ("its only peer" if len(peers) == 1 else f"all {count} of its peers" if count == len(peers)
           else f"{count} of its {len(peers)} peers")
    return (f"**{company} returned {pct(me['total_return'])}** in these dates, against a middle value of "
            f"{pct(peers['total_return'].median())} for the peers. It has **{size} swings than {who}**: "
            f"{pct(me['annual_std'])} a year, against a middle value of {pct(peers['annual_std'].median())}.")


def headline_without_peers(company, me, base_return, base_std, chosen, base="the Nifty 50"):
    """The same answer against one index. chosen: whether peers were chosen but could not be used."""
    why = "None of its peers has enough prices in these dates" if chosen else "No peers are chosen"
    return (f"**{company} returned {pct(me['total_return'])}** in these dates, against {pct(base_return)} for {base}. "
            f"Its swings are {pct(me['annual_std'])} a year, against {pct(base_std)}. "
            f"{why}, so it is compared with {base}.")


def sector_effect(average):
    return f"The average correlation is **{average:.2f}**: {togetherness(average)}."


def sector_vs_market(beta, correlation, base="the Nifty"):
    # Beta is only the reaction to the base. A group with a low beta can still swing more than the base does.
    way = "the same way" if beta >= 0 else "the opposite way"
    return (f"The peers have a beta of **{beta:.2f}**: when {base} moves 1%, they move {abs(beta):.2f}% {way} on average. "
            f"{base[0].upper()}{base[1:]} explains about **{pct(correlation ** 2, 0)}** of their daily moves.")


def alpha(company, fit):
    """Did it earn more than its beta alone would give, and could that be luck? fit: from metrics.regression."""
    value, low, high = fit.loc["alpha", ["estimate", "low", "high"]]
    luck = "That range includes zero, so it may be luck" if low <= 0 <= high else (
        "That range leaves out zero, so it is unlikely to be luck alone")
    return (f"**{company}** earned **{pct(abs(value))} a year {'more' if value >= 0 else 'less'}** than its beta alone would give "
            f"(alpha). The likely range is {pct(low)} to {pct(high)}. {luck}.")


def peers_add(before, after, slope, base="the market"):
    """What the peers explain on top of the base. before, after: R² without and with them."""
    if after - before < 0.02:
        return (f"Adding the peers explains almost nothing more of its daily moves (**{pct(before, 0)}** before, "
                f"**{pct(after, 0)}** after).")
    how = f"it also moves with its industry, not only with {base}" if slope > 0 else (
        f"on top of {base}, it tends to move opposite to its peers")
    return f"Adding the peers raises the share of its daily moves explained from **{pct(before, 0)}** to **{pct(after, 0)}**: {how}."


def diversification(risk):
    if risk["benefit"] < 0.00005:  # rounds to 0.00%: all the money is in one stock, or they move in step
        return "Mixing removes no risk here: that needs money in at least two stocks that move differently."
    return f"Mixing these stocks removes about **{pct(risk['benefit'] / risk['average_std'], 0)}** of the risk."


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


def about(overview, industry, market_cap_cr, listed_on):
    """Two texts about a company: its overview, then its facts. Anything unknown is left out."""
    facts = [industry] if industry else []
    if market_cap_cr and market_cap_cr > 0:
        lakh = market_cap_cr >= 100_000  # 1 lakh crore = 100,000 crore
        facts.append(f"market cap ₹{market_cap_cr / 100_000:.2f} lakh crore" if lakh else f"market cap ₹{market_cap_cr:,.0f} crore")
    if listed_on:
        facts.append(f"on NSE since {long_date(datetime.strptime(listed_on, '%d-%b-%Y'))}")
    return ([overview] if overview else []) + ([" · ".join(facts)] if facts else [])


def long_date(day):
    return f"{day.day} {day:%B %Y}"


def comparison(table, company):
    """One sentence on who did better. table: one row per line, with its total return."""
    mine = table.loc[company, "total_return"]
    others = [f"{'less' if mine < value else 'more'} than {name} ({pct(value)})"
              for name, value in table["total_return"].drop(company).items()]
    return f"**{company}** returned {pct(mine)}: {', '.join(others)}."
