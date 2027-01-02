"""The guide in the sidebar and in the PDF: what every number means, how to read it, and how it is calculated."""

# One entry per part of the page, in the order of the page. Each starts with an interpretation for a new reader.
# "Usual" sizes: Nifty 500 companies with five years of prices up to December 2026.
GUIDE = {
    "Price chart": """
**Interpretation.** This answers: did the company do better than the market and than companies like it?

- **Its line ends on top:** it earned more than the others in this period.
- **All lines fall together:** the whole market was weak, so it is not only this company's problem.
- **Only its line falls:** the reason is probably in the company itself.
- **Change the period.** A stock can win over 1 year and lose over 5.

*Example:* ₹100 in a stock at 130 became ₹130. If the Nifty 50 is at 110, the stock earned ₹20 more.

**Lines from 100.** Every line starts at 100, so you compare growth, not prices. A line at 130 is up 30%.

**Total return.** The gain or loss over the period shown.

**Correlation with the company.** How closely the two move together: 1 is in step, 0 is no link, below 0 is
opposite ways.

**Peers (average of …).** One line for all the chosen peers, with equal money in each.
""",
    "The four main numbers": """
**Interpretation.** Risk here means: how much can the price move, and how much could you have lost? These four numbers
say how rough the ride was. They do not say whether the company is good or bad.

- **Yearly swing:** 25% or less is calm for an Indian stock, about 35% is usual, above 45% is wild. The Nifty 50 is near 14%.
- **Biggest fall:** ask yourself if you could have held on through it. About half of the Nifty 500 companies fell by more than 45%
  at some point in the past five years.
- **Distance from the peak:** a big distance is not "cheap", and 0% is not "expensive". It only says where the price is.
- **Beta:** above 1.2 it reacts strongly to the market, below 0.8 weakly. A low beta does not mean small swings: the stock
  can still move a lot for its own reasons.

*Example:* with a beta of 1.5, a stock falls about 3% on average when the Nifty falls 2%. One single day can be very different.

**Yearly swing (standard deviation).** How bumpy the ride is. At 30%, about two years in three end within 30 points above or
below the average year. Higher means riskier.

**Biggest fall (maximum drawdown).** The loss of someone who bought at the peak and sold at the lowest point after it.
A fall of 50% needs a gain of 100% to get back.

**Distance from the peak.** How far the latest price is below its highest one. 0% means it is at its peak now.

**What it is compared with.** The buttons beside "Risk comparison" show what you chose in "Compare with an index or a
peer". Beta, the regression and the lines then use that one. This guide says Nifty 50, which is the usual choice.

**Beta to the Nifty 50.** The average move when the Nifty moves 1%. At 1.30 that is 1.3%, at 0.70 it is 0.7%. It measures only
the reaction to the market; the yearly swing measures all the moves.

**What the Nifty explains.** At 35%, about a third of the daily moves come with the market. The rest is the company's own
news. When this is low, beta says little about any one day.
""",
    "Risk": """
**Interpretation.** A number means little alone. Next to similar companies you see whether the risk comes from the
industry or from this company.

- **Its swings are far above the middle value:** the company is riskier than its industry.
- **All of them swing a lot:** the industry itself is risky.
- **A deep Biggest fall (dark red on the page):** that company once lost a large part of its value.
- **More risk is only worth it for more return.** Compare the returns too.

*Example:* a swing of 40% looks high. If the peers are at 42%, it is normal for that industry.

**Market cap.** The company's size: the value of all its shares, in ₹ crore. Small companies usually swing more.

**Beta, Biggest fall, From peak.** The same numbers as above, for each peer.

**Rank.** 1 is the biggest swings.

**Middle value of the peers.** Half the peers are above it and half are below. One extreme peer cannot distort it.

**Skipped.** Peers with too few prices in these dates. They are not in any number.
""",
    "Correlation": """
**Interpretation.** Correlation says how closely two stocks go up and down together. It matters because stocks that
fall together do not protect each other.

- **Above 0.6:** they are almost the same bet. Holding both adds little safety.
- **0.35 to 0.6:** they often move together, but not always.
- **Below 0.35:** they mostly go their own way. Holding both spreads the risk.
- **It says nothing about profit.** Two stocks can move together while one earns far more.

*Example:* two private banks often fall on the same news. A bank and a medicine maker do so less often.

**Each square.** How two stocks move together. 1: in step. 0: no link. Below 0: opposite ways. It is
not a count of days: at 0.35, two stocks go the same way on only about 6 days in 10.

**Average correlation.** One number for the whole group. Above 0.6, holding several of them protects you little,
because they fall together.

**Average correlation over time.** Each point looks at the year before it. When it rises, mixing helps less.

**The peers as one sector line.** All peers with equal money in each, next to the Nifty 50. It shows whether the whole
group did well or badly.
""",
    "Regression": """
**Interpretation.** Regression splits the stock's moves into parts: what came with the market, what came with the
industry, and what is the company's own.

- **Slope (beta):** how strongly it follows the market. At 1, it moves 1% on average
  when the Nifty moves 1%.
- **R² (share explained):** how much of the story the market tells. For one Indian stock 10% to 20% is usual, and
  more for the largest companies, so a low number is not a mistake.
- **Alpha:** what is left after the market's part. If its range includes zero, do not rely on it.
- **R² rises clearly when the peers are added:** news about the industry moves this stock too.

*Example:* an alpha of 8% with a range of -5% to 21% includes zero. The stock may only have been lucky.

**Each dot.** One day: the Nifty's move across, the stock's move up. The line through the dots has beta as its slope.

**Move for each 1% in the Nifty 50, or in the peers.** With both in, each number is the move that goes with that one
while the other stays still. The Nifty's number usually falls when the peers are added, because the peers already carry
part of the market's moves. It can even drop below zero, which does not mean that the stock moves against the market.

**Alpha, a year.** What the stock earned beyond what its beta gives; in the second column, beyond what the Nifty and the
peers together give. It is an average day × 252, not the return you would have earned: a stock can have an alpha above
zero and still end below the Nifty. Dividends lift it by about 1% a year, because the Nifty here leaves them out.

**The range in brackets.** The true number is probably in it (95%). If the range of alpha includes zero, it may be luck.

**Share of moves explained (R²).** 0% is nothing, 100% is everything. If it rises when the peers are added, the stock
also moves with its industry. A rise of less than 2 points means little: adding any line lifts it a bit.
""",
    "Portfolio": """
**Interpretation.** This shows why people do not put all their money in one stock. On a day when one falls, another may
rise, so the mix moves less than its parts.

- **A large benefit:** the stocks move differently, and mixing them helps.
- **A small benefit:** they move together, so it is almost like holding one stock.
- **Try it:** give one stock most of the weight and watch the benefit shrink.
- **Mixing cannot remove everything.** If the whole market falls, nearly all stocks fall.

*Example:* separate risks of 2.0% and a mix of 1.4% mean that 30% of the daily swing went away.

**Weight.** The share of your money in each stock.

**Portfolio risk (daily).** The normal swing of the mix in one day.

**Average of separate risks.** What that swing would be if all the stocks always moved together.

**Diversification benefit.** The gap between the two: the risk that goes away because they do not fall on the same days.
Bigger is better.
""",
    "Backtest": """
**Interpretation.** A backtest asks: what if I had done this in the past? It is a lesson from history, not a promise.

- **Look at the return and the fall together.** A higher return with a much deeper fall is hard to live through.
- **Sharpe ratio:** the higher one paid better for the same amount of risk.
- **The lines beat the Nifty 50 easily:** be careful. The peers were chosen today, when their success is already known.

*Example:* a line at 1.8 lakh means that ₹1 lakh grew to ₹1.8 lakh, a total return of 80%.

**The lines.** What ₹1 lakh would have become. *Rebalanced monthly* goes back to the first split every month.
*Buy and hold* never trades. The split is equal money in each stock, or your weights if you changed them in the Portfolio tab.

**Annualised return.** The steady yearly rate that gives the same total return.

**Maximum drawdown.** The worst fall on the way.

**Sharpe ratio.** The reward for each unit of risk, above the risk-free rate. Below 0: a safe deposit did better.
Around 1 is good. Use it to compare the lines with each other.
""",
    "Crisis (off until you switch it on)": """
**Interpretation.** In a crash people sell everything at once, so stocks that normally differ can fall together. This
checks whether that happened here.

- **Stress is clearly higher than calm:** the protection from mixing became weaker when it was needed.
- **Both are about the same:** mixing helped about as well in the crash.
- **The mix fell more than the company:** these peers added to the loss instead of softening it.

*Example:* a rise from 0.30 to 0.65 means the stocks went from mostly separate to almost one bet.

**Biggest fall.** The worst loss inside the stress window, from the highest price to the lowest one after it, for the company, for
the mix (equal money in it and its peers, or your weights from the Portfolio tab), and for the Nifty 50. Each one has its own dates.

**While the Nifty 50 fell.** How each one did on the same dates, from the Nifty's peak to its low. Use it to compare them with
each other and with the market. If the two columns disagree about mixing, do not count on it.

**Calm and Stress: average correlation.** The same group in a quiet period and in a crash. If the stress number is higher,
the stocks moved together more, so mixing evened out the single days less. The fall can still be smaller: that depends on
how much each stock lost in total.
""",
}

# "Method and notes": how the numbers are calculated, and their limits.
METHOD = """
- **Yearly swing:** the standard deviation of daily returns, × √252 trading days.
- **Beta:** the covariance of the stock with the Nifty 50, divided by the variance of the Nifty, or of the index or peer you chose instead. R² is the correlation squared.
- **Regression:** least squares on daily returns above the risk-free rate. The peers count as one line, the average of
  their returns each day. The ranges allow for wilder days (White's standard errors). Alpha is the
  daily figure × 252.
- **Biggest fall and distance from the peak:** the peak is the highest price in the chosen dates, not of all time, and
  dividends count as part of the price.
- **Portfolio risk:** √(wᵀΣw), where w is the weights and Σ the covariance matrix. The benefit is the weighted average of
  the separate risks minus this.
- **Sharpe ratio:** the average daily return above the risk-free rate, divided by the standard deviation, × √252.
- **Peers line in the price chart:** the average daily return of the chosen peers. A company joins on the first day it has a price.
- **Backtest:** costs and taxes are ignored. Companies that failed along the way are missing.
- **Prices:** stock returns include dividends and the indices do not, which favours the stocks slightly. The price
  jump on the day of a known demerger is left out. Candles are corrected for splits only. Saved prices for comparisons begin in 2019.
"""

# For the page of a user's own portfolio.
OWN_GUIDE = """
**Interpretation.** This answers: if I had held today's portfolio in the past, how rough would it have been?

- **Share of risk far above share of money:** that stock decides how your portfolio feels. Look there first.
- **Most money in one sector or industry:** one piece of bad news can hit much of it at once.
- **High correlation:** many stocks, but they act almost like one.
- **It fell more than the Nifty 50:** it took more risk than the market. That only pays if it also earned more.

*Example:* a stock with 30% of the money and 50% of the risk causes half of your ups and downs on its own.

**Yearly swing.** The size of normal ups and downs over a year. Most years end within one swing of the average.

**A bad day (1 day in 20).** Sort all days from worst to best: on the worst 5% of them it lost this much or more. That is about once a
month. It is not the worst case: the worst days were much worse.

**Biggest fall.** The worst loss from a peak to a later low.

**Beta.** 1 moves like the Nifty 50, above 1 moves more, below 1 less.

**Correlation.** 1 is in step, 0 is no link, below 0 is opposite.
"""

OWN_METHOD = """
- **Worth today:** shares × the latest closing price.
- **Split:** today's shares of the money are used on every past day, and the line goes back to them at the end of each month. So a stock that has
  grown a lot counts as much in the past as it does today. It is not your real profit or loss.
- **Share of risk:** the weight of a stock × its covariance with the whole portfolio, divided by the variance of the portfolio. The parts add
  up to 100%.
- **Bad day:** the 5% point of the real daily returns, without assuming a bell curve.
- **Yearly swing:** the standard deviation of daily returns, × √252 trading days. **Beta:** the covariance with the Nifty 50, divided by its variance.
- **Covid crash:** bought on the first day of February 2020 with today's split, and never traded.
- **New stocks:** a stock that misses more than the first 10% of the dates, or more than three trading days in a row, is left out, and
  the page says how much of your money that is.
- **Prices:** dividends count for stocks and not for the Nifty 50. Costs and taxes are ignored.
- **What if you change it:** the same numbers again with the new number of shares, on the same days. If you sell for more than you buy, the rest leaves the
  portfolio; if you buy for more, the rest is new money.
- **Next to the indices:** every index is measured on the same days as your portfolio. Your beta to it: how much your portfolio moves, in %, when
  that index moves 1%.
- **Your list** is kept only while the page is open. It is not stored. "Save my list" puts it in a file on your own device.
"""
