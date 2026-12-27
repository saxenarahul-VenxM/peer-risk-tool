"""The guide in the sidebar and in the PDF: what every number means, how to read it, and how it is calculated."""

# One entry per part of the page, in the order of the page.
GUIDE = {
    "Price chart": """
**Lines from 100.** Every line starts at 100, so you compare growth, not prices. A line at 130 is up 30%.

**Total return.** The gain or loss over the period shown.

**Correlation with the company.** How often the two move on the same days: 1 is always, 0 is no link.

**Peers (average of …).** One line for all the chosen peers, with equal money in each.
""",
    "The four main numbers": """
**Yearly swing (standard deviation).** How bumpy the ride is. At 30%, a normal year ends within about 30 points above or
below the average year. Higher means riskier.

**Biggest fall (maximum drawdown).** The loss of someone who bought at the peak and sold at the lowest point after it.
A fall of 50% needs a gain of 100% to get back.

**Distance from the peak.** How far the latest price is below its highest one. 0% means it is at its peak now.

**Beta to the Nifty 50.** The usual move when the Nifty moves 1%. At 1.30 it moves about 1.3%; below 1 it moves less than
the market.

**What the Nifty explains.** At 35%, about a third of the daily moves come with the market. The rest is the company's own
news. When this is low, beta says little about any one day.
""",
    "Risk": """
**Market cap.** The company's size: the value of all its shares, in ₹ crore. Small companies usually swing more.

**Beta, Biggest fall, From peak.** The same numbers as above, for each peer.

**Rank.** 1 is the biggest swings.

**Middle value of the peers.** Half the peers are above it and half are below. One extreme peer cannot distort it.

**Skipped.** Peers with too few prices in these dates. They are not in any number.
""",
    "Correlation": """
**Each square.** How two stocks move together. 1: always the same way. 0: no link. Below 0: opposite ways.

**Average correlation.** One number for the whole group. Above 0.6, holding several of them protects you little,
because they fall together.

**Average correlation over time.** Each point looks at the year before it. When it rises, mixing helps less.

**The peers as one sector line.** All peers with equal money in each, next to the Nifty 50. It shows whether the whole
group did well or badly.
""",
    "Regression": """
**Each dot.** One day: the Nifty's move across, the stock's move up. The line through the dots has beta as its slope.

**Move for each 1% in the Nifty 50, or in the peers.** With both in, each number is the move that goes with that one
while the other stays still.

**Alpha, a year.** What the stock earned beyond what its beta gives. Above zero is good, but see the range.

**The range in brackets.** The true number is probably in it (95%). If the range of alpha includes zero, it may be luck.

**Share of moves explained (R²).** 0% is nothing, 100% is everything. If it rises when the peers are added, the stock
also moves with its industry.
""",
    "Portfolio": """
**Weight.** The share of your money in each stock.

**Portfolio risk (daily).** The normal swing of the mix in one day.

**Average of separate risks.** What that swing would be if all the stocks always moved together.

**Diversification benefit.** The gap between the two: the risk that goes away because they do not fall on the same days.
Bigger is better.
""",
    "Backtest": """
**The lines.** What ₹1 lakh would have become. *Rebalanced monthly* goes back to equal money in each stock every month.
*Buy and hold* never trades.

**Annualised return.** The steady yearly rate that gives the same total return.

**Maximum drawdown.** The worst fall on the way.

**Sharpe ratio.** The reward for each unit of risk, above the risk-free rate. Below 0: a safe deposit did better.
Around 1 is good. Use it to compare the lines with each other.
""",
    "Crisis (off until you switch it on)": """
**Calm and Stress: average correlation.** The same group in a quiet period and in a crash. If the stress number is higher,
the stocks fell together, and mixing them helped least when it was needed most.
""",
}

# "Method and notes": how the numbers are calculated, and their limits.
METHOD = """
- **Yearly swing:** the standard deviation of daily returns, × √252 trading days.
- **Beta:** the covariance of the stock with the Nifty 50, divided by the variance of the Nifty. R² is the correlation squared.
- **Regression:** least squares on daily returns above the risk-free rate. The peers count as one line, the average of
  their returns each day. The ranges allow for wilder days (White's standard errors).
- **Biggest fall and distance from the peak:** the peak is the highest price in the chosen dates, not of all time, and
  dividends count as part of the price.
- **Portfolio risk:** √(wᵀΣw), where w is the weights and Σ the covariance matrix. The benefit is the weighted average of
  the separate risks minus this.
- **Sharpe ratio:** the average daily return above the risk-free rate, divided by the standard deviation, × √252.
- **Peers line in the price chart:** the average daily return of the chosen peers. A company joins on the first day it has a price.
- **Backtest:** costs and taxes are ignored. Companies that failed along the way are missing.
- **Prices:** stock returns include dividends and the indices do not, which favours the stocks slightly. Candles are
  corrected for splits only. Saved prices for comparisons begin in 2019.
"""
