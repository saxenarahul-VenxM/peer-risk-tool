"""Plain-English sentences that say what the numbers on the dashboard mean."""
from datetime import datetime


def pct(value, digits=1):
    return f"{value * 100:.{digits}f}%"


def rupees(value, decimals=0):
    """₹12,34,567: after the last three digits, Indian numbers are grouped in twos. An invisible joiner keeps the minus on the ₹'s line."""
    digits, point, paise = f"{abs(value):.{decimals}f}".partition(".")
    head, tail = digits[:-3], digits[-3:]
    pairs = [head[max(0, end - 2):end] for end in range(len(head), 0, -2)][::-1]
    return f"{'-\u2060' if value < 0 else ''}₹{','.join([*pairs, tail])}{point}{paise}"


def risk_source(table):
    """Which holding brings the most risk. table: money and risk, as shares of 1, one row for each stock."""
    if len(table) == 1:
        return f"All your risk comes from **{table.index[0]}**: no other stock can soften its falls."
    top = table["risk"].idxmax()
    money, risk = table.loc[top, ["money", "risk"]]
    if risk - money < 0.05:
        return f"Your risk is spread about the same as your money. The most comes from **{top}**: **{pct(risk, 0)}** of the risk, with **{pct(money, 0)}** of the money."
    return f"**{top}** brings **{pct(risk, 0)}** of the risk with **{pct(money, 0)}** of the money."


def nearest_index(table):
    """Which index the portfolio moves with the most. table: from holdings.against, the portfolio first."""
    together = table["correlation"].iloc[1:]
    if len(together) < 2:
        return ""
    return f"Of these, your portfolio moves most like the **{together.idxmax()}** (correlation **{together.max():.2f}**)."


def change_effect(before, after):
    """What a change does to the yearly swing."""
    if abs(after - before) < 0.001:
        return f"The yearly swing stays about the same: **{pct(after)}**."
    return f"The yearly swing goes **{'up' if after > before else 'down'}** from **{pct(before)}** to **{pct(after)}**."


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
    who = ("its only peer" if len(peers) == 1 else f"{'both' if count == 2 else f'all {count}'} of its peers" if count == len(peers)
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


def short_dates(days):
    return " to ".join(f"{day.day} {day:%b %Y}" for day in map(datetime.fromisoformat, days))


def dated_fall(fall, days):
    """-18.7% (12 Feb 2026 to 30 Mar 2026), so that the reader can look it up on any price chart."""
    return f"{pct(fall)} ({short_dates(days)})" if fall < 0 else pct(fall)


def mixing_effect(alone, mixed):
    return "made little difference to" if abs(mixed - alone) < 0.01 else "softened" if mixed > alone else "deepened"


def crisis_loss(company, stress, mix="an equal mix with its peers"):
    """What was lost in the stress window, and whether mixing helped. stress: a window from regimes.compare."""
    alone, mixed, nifty = (stress["falls"][key] for key in ("company", "mix", "nifty"))
    effect = {"softened": "made the fall smaller", "deepened": "made the fall bigger"}.get(
        mixing_effect(alone, mixed), "made little difference to the fall")
    dates = " to ".join(long_date(datetime.fromisoformat(stress[end])) for end in ("start", "end"))
    peak, low = (long_date(datetime.fromisoformat(day)) for day in stress["fall_dates"]["company"])
    when = f", from its highest close on {peak} to its lowest after it on {low}" if alone < 0 else ""
    # Measured on the days of the Nifty's own fall, mixing can look the other way round. Then neither result is firm.
    with_company, with_mix = stress["with_nifty"]["company"], stress["with_nifty"]["mix"]
    warning = ""
    if nifty < 0 and {mixing_effect(alone, mixed), mixing_effect(with_company, with_mix)} == {"softened", "deepened"}:
        warning = (f" **But it was the other way round while the Nifty 50 fell** ({short_dates(stress['fall_dates']['nifty'])}): "
                   f"{company} changed by {with_company:+.1%} and {mix} by {with_mix:+.1%}. So do not count on mixing either way here.")
    return (f"**The fall.** In the stress window ({dates}) **{company}** fell **{pct(abs(alone))}**{when}. In the same window, {mix} fell "
            f"**{pct(abs(mixed))}**, and the Nifty 50 fell **{pct(abs(nifty))}**. So mixing **{effect}**.{warning}")


def calm_to_stress(calm, stress):
    """How much mixing evened out the single days. calm, stress: windows from regimes.compare."""
    before, after = calm["average"], stress["average"]
    change = after - before
    how = "barely changed" if abs(change) < 0.05 else "rose" if change > 0 else "fell"
    meaning = {"barely changed": "", "rose": ": the stocks moved together more in the stress window",
               "fell": ": the stocks moved more independently in the stress window"}[how]
    return (f"**The daily ups and downs.** Mixing removed **{pct(calm['removed'], 0)}** of them in the calm window and "
            f"**{pct(stress['removed'], 0)}** in the stress window. The average correlation {how}, from **{before:.2f}** to "
            f"**{after:.2f}**{meaning}. This is about single days; the loss over the whole crisis is the fall above.")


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
