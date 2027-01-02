# Risk Tool

**Live app: [peer-risk-tool.streamlit.app](https://peer-risk-tool.streamlit.app/)** (if it is asleep, press the wake-up button and wait a little)

How risky is an Indian listed stock next to its peers, and do they all fall together in a crisis?

Pick any company on the NSE. Switch on "Compare with peers" and the dashboard suggests its peers, which you can add to or remove. With peers on, it shows up to eight panels; without them, only the company's own risk, the regression and the backtest have numbers:

1. **Peer table:** size, beta, the biggest fall and the distance from the peak
2. **Standard deviation:** who swings the most
3. **Correlation heatmap:** who moves with whom
4. **Sector line:** the peers as one index, against the Nifty 50
5. **Regression:** whether the stock follows the market or its industry, and whether its alpha could be luck
6. **Portfolio:** how much risk disappears when you hold them together
7. **Backtest:** what ₹1,00,000 would have become
8. **Calm versus stress** (off until you switch it on): the biggest falls and the same correlations before and during the Covid crash

**My portfolio.** On the start page you can also put in your own stocks and the number of shares of each. You then see how much the whole portfolio swings, what a bad day costs in rupees, which stock brings the most risk, how much money is in each sector and industry, whether the stocks fall together, and the biggest fall, also in the Covid crash. It uses today's split of the money on past prices, so it is not your real profit or loss. You can put it next to up to four of the 16 NSE indices (Nifty 50, Nifty 500, Nifty Bank and so on). You can also try a change (buy, sell or add one or more stocks at once) and see the risk before and after. The list is never stored by the app, but you can save it as a CSV file (columns `symbol` and `shares`) and open it again later.

*For education only. Past risk does not predict future returns. This is not investment advice.*

## Run it

Built and tested on Python 3.14. Run these from this folder, in PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m src.update
.venv\Scripts\python -m streamlit run app.py
```

The first update downloads prices since 2019 for every NSE company, so it is much slower than later ones. To skip it, run only the last command: the app then opens with the included Nifty 500 copy. The full database is not included. One built from scratch has no StockScans peers, so every company gets industry-based ones (see "Where the peers come from").

Run the tests with:

```powershell
.venv\Scripts\python -m pytest tests -v
```

## The two pages

1. **Start page.** Choose a company. A switch for its peers (off at first), the dates, the optional crisis comparison and the risk-free rate then appear; change them if you like and press Analyse. On the next page the dates and the peers are around the price chart, and changing them there changes the whole page. Beside the dates is the list of skipped peers, with the reasons. The list to choose from starts with the suggested peers and the same industry; type a name to find any other company. The other inputs are in the sidebar, which starts closed: open it with the arrows at the top left.
2. **Results.** What the company does, then its price beside the Nifty 50, the Nifty 500 and its peers (or on its own, as candles or a line), then the risk panels. The sidebar has a guide to what each number means, with an interpretation for new readers, and "Method and notes" on how it is calculated. "Download PDF" at the top right shows the whole research as a PDF, with the guide at the end, and lets you save it.

**The price chart** follows the date range. The buttons (1D to Max) show another stretch, up to the last day of the range. "Max" starts on the first day Yahoo has, which can be later than the listing date for old companies. Prices are corrected for splits, not dividends. Beyond about a year, each candle is one week.

**Compare** the company with up to three indices or peers, and with the average of its peers. It opens with the Nifty 50, the Nifty 500 and the peers. All lines then start at 100 on the first day they all have a price, 2019 at the earliest. The buttons beside "Risk comparison" (they stay at the top while you scroll, and so do the tabs) then choose one of these: the cards, beta, the correlation with it, the regression, the sector line, the backtest and the PDF all measure against that one. The Portfolio and Crisis tabs are only about the peers, so they do not change.

**The peers line** holds an equal weight in each peer, reset every day. A company joins on the first day it has a return.

## The method in plain English

**Daily return.** Today's price divided by yesterday's, minus 1. Prices are adjusted for splits and dividends.

**Standard deviation.** The size of a normal daily swing. Multiplied by √252 (the trading days in a year), it becomes a yearly figure. A higher number means a bumpier ride.

**Beta.** How far a stock moves on average when the Nifty 50 moves 1%. It is not the size of its swings: a stock with a low beta can still swing a lot. It is the covariance of the stock with the Nifty, divided by the variance of the Nifty. **R²**, the correlation squared, says how much of the stock's daily movement the Nifty explains; when it is low, beta says little about any one day.

**Regression.** Each day is a dot: the Nifty's move across, the stock's move up. The straight line that fits the dots best has beta as its slope. **Alpha** is the return above the risk-free rate that beta does not explain: the average day × 252, not compounded. A second regression adds the average return of the peers, which shows whether the stock follows its industry on top of the market. Each number comes with a 95% range (White's standard errors, which allow for wilder days). If the range of alpha includes zero, it may be luck.

**Biggest fall and distance from the peak.** The worst fall from a high to a later low, and how far the latest price is below the highest one. Both use only the chosen dates, with dividends added back.

**Correlation.** How closely two stocks move together: 1 is in step, 0 is no link, −1 is opposite.

**Covariance.** Correlation with the size of the swings included. The portfolio formula needs it.

**Sector line.** The plain average of the peers' returns each day, without the chosen company.

**Portfolio risk.** √(wᵀΣw), where w is the list of weights and Σ is the covariance matrix. The **diversification benefit** is the weighted average of the separate risks minus this number. It exists because the stocks do not all have their bad days together.

**Calm versus stress.** Calm is February 2019 to January 2020. Stress is February to April 2020. If correlation rises in the stress window, diversification helps less just when it is needed most. The tab also shows the biggest fall of the company, of an equal mix with its peers and of the Nifty 50, and how much of the daily swings mixing removed in each window. If the company was not listed yet, a button offers the Nifty's biggest later fall with at least 60 earlier trading days to compare with. It is off by default: switch it on on the start page, or later in the sidebar under "Crisis comparison and risk-free rate". Each fall is shown with the dates of its peak and its low, so you can check it on any chart. A second column shows how each one did on the same dates, while the Nifty 50 fell; if the two disagree about whether mixing helped, the text says so. Both windows can be changed.

**Backtest.** Three ways to hold ₹1,00,000: equal weights reset at the end of every month, equal weights never touched, and the Nifty 50. If you change the weights in the Portfolio tab, the Backtest and Crisis tabs use yours.

- **Annualised return** is the steady yearly rate that gives the same total return over the same calendar time.
- **Maximum drawdown** is the worst fall from a peak.
- **Sharpe ratio** is the return above the risk-free rate for each unit of risk.
- The **risk-free rate** starts at 6.5% a year. That is my assumption, roughly what a safe Indian government investment pays, not a live figure. You can change it in the sidebar.

## Where the data comes from

| Data | Source |
|---|---|
| List of companies | NSE's public equity list |
| Demergers, splits, bonuses | NSE's public daily files |
| Daily prices, Nifty 50, industry, market cap | Yahoo Finance, through `yfinance`. The market cap comes from its BSE entry when the NSE entry lacks it or misses a bonus issue |
| Peers | StockScans |

Everything is stored in one SQLite file, `data/peer_risk.db`. **The dashboard only reads this file.** It never contacts Yahoo, NSE or StockScans. Results for the suggested peers are worked out in advance, so a page opens quickly. Changing the peers or dates recalculates just those few stocks.

### Where the peers come from

- **StockScans:** the 20 companies nearest in size within the same StockScans industry. Peers that are not on NSE's main list (BSE-only or small-company listings) are left out, because this tool has no prices for them.
- **Industry-based:** used only when StockScans gives no NSE-listed peer. These are the ten companies closest in size within the same Yahoo industry.
- **Added by you:** anything you pick yourself.

From these lists, two kinds are suggested: companies within 10% of the market cap, and the market leader (the biggest in the industry). For most large companies fewer than three are within 10%; then the three nearest in size are suggested. The other peers come next in the list, so you can add them yourself.

A few companies start with no suggestions because neither source has an NSE peer for them. IndiGo is one: no other airline is on NSE's main list. Add peers yourself.

### How the prices are cleaned

- Dates missing for the chosen company or the Nifty are dropped.
- If the company has no prices for more than 20 trading days, usually a suspension, only the dates after that gap are used, and the page says so. Otherwise years of price change would count as one day's move.
- A peer's short gap is filled with its last known price, for up to 3 trading days. Every fill is logged and shown.
- A peer is skipped, with the reason shown, if it has a longer gap, if its prices start after the first 10% of the period, or if its price never moves.
- When Yahoo repeats an old price with zero volume during a suspension, that price is dropped.
- When Yahoo records a split but forgets to apply it to older prices, it is applied. When Yahoo applies one only to part of the older prices, as with CGCL and CONCOR, NSE's list of splits and bonuses shows it, and the rest is corrected too. Bonuses under 15% are too small to check this way.

## Limitations

- **Demerger days are left out.** Yahoo does not adjust for them, or gets it wrong. The daily update reads new demergers from NSE's public daily files into `data/online/actions.csv`; that day's change counts as zero, so the part of the business that left is not counted as a loss, and what the market did that day is lost too. The list goes back to 2019. NSE files a few under other names, such as IIFL's in 2019 (added by hand), so one can still be missing. Candles still show the jump.
- **Some price jumps are data errors.** The dashboard warns about any other move above 35% from one price to the next, in the main dates and in the crisis windows, but does not correct it. A few are real, such as Yes Bank in March 2020.
- **The Nifty line leaves out dividends,** while the stocks include them. This favours the stocks slightly.
- **Nine sector indices are missing.** Yahoo has almost no history for Nifty Media, Private Bank, Healthcare, Consumer Durables, Oil & Gas, Commodities, Services, Midcap 100 and Smallcap 100. Sixteen others are included.
- **Clear price mistakes are left out of the price chart:** days when the price jumps over 40% and is back the next day. The page says how many.
- **Candles cover the Nifty 500 only.** Other companies get a line of closing prices since 2019.
- **The peers line also uses hindsight,** because the peers are chosen knowing how they did.
- **The company overviews were written once,** in December 2026 and in our own words from Yahoo's company profiles, for the Nifty 500 (`src/about.csv`). They do not update themselves, so figures such as plant capacity get old.
- **The backtest uses hindsight.** Today's peers are the companies that survived. Those that failed or were delisted are missing, so the results look better than a real investor's would have.
- **Costs and taxes are ignored.**
- **Most StockScans lists were rebuilt, not copied.** The same rule (the 20 nearest in size in the industry) was applied to its screener data of 2 January 2027. StockScans' own peer answer was fetched for 7 companies that day, and all 7 were identical. In an earlier test on 93 companies, 89 were identical and 4 differed by one or two peers at the edge, because the two StockScans tools quote slightly different market caps.
- **Three Nifty 500 members are not covered:** BAGMANE, BIRET and EMBASSY are not on NSE's equity list, so the search does not find them.
- **Some peers may be missing.** The screener filter hides about 100 companies with no debt figure. Those above about ₹300 crore were added separately; the smaller ones can shift a list of small companies by a place or so.
- **A recently listed company shortens the period** for its whole group. The dates actually used are shown at the top.
- **Standard deviation treats gains and losses alike,** and understates rare crashes.
- **Correlation and beta change over time.** One number for five years hides that, which is why the rolling chart is there.

## Updating the data

```powershell
.venv\Scripts\python -m src.update
```

This refreshes the company list, industry tags, prices, indices and candles, then works out every result again. It also adds new demergers, splits and bonuses from NSE; if NSE refuses, the saved list is used and the next update tries again. It downloads only the newest dates, and reloads a stock's full history when a split or dividend has changed its old prices. If Yahoo refuses the Nifty or more than a fifth of the stocks, it stops and keeps the old results; run it again later. Before 4 pm IST it ignores the current day, because the price is still moving.

**Every night.** In Windows Task Scheduler, create a daily task for 7 pm:

- Program: the full path to `.venv\Scripts\python.exe`
- Arguments: `-m src.update`
- Start in: the full path to this folder

**Peers.** StockScans can only be reached through its signed-in Claude connector, so this step runs in a Claude chat, not on a schedule:

1. Ask Claude to list every company with the StockScans screener, in market cap bands of under 200 companies each, with the filter `Debt To Equity > -1000000` so the answers show debt. Companies with no debt figure are then missing: compare the match counts with and without that filter to find the large ones. This takes about 80 calls. Stay under 60 calls a minute, and stop for the day at any quota message.
2. `python -m src.fetch_peers ingest FILE` saves the answers from the chat log. It can be repeated safely.
3. Ask for a few companies' own peers (getPeers) too. `python -m src.fetch_peers check` compares the rebuilt lists with StockScans' own answers. Look into any difference before going on.
4. `python -m src.fetch_peers build` saves the lists, and `python -m src.precompute` works out the results again.

`python -m src.fetch_peers status` shows the coverage. `next 25` lists companies with no peers saved yet.

## Putting it online

The full database is about 196 MB, and GitHub refuses files over 100 MB. So the online app uses a small copy in `data/online/` (about 90 MB of text files): the Nifty 500 companies, prices for every peer they use, the indices, and one candle file per company in `candles/`. Companies outside the Nifty 500 can be added as peers if they are in the copy, but not opened on their own. The app turns the files into a database by itself when `data/peer_risk.db` is not there, which takes some seconds on the first visit after an update.

**The online copy updates itself.** `.github/workflows/daily-update.yml` runs on GitHub at about 4:47 pm and 8:17 pm IST, Monday to Friday, after NSE closes at 3:30 pm. It downloads the new closing prices from Yahoo and pushes them, and Streamlit then refreshes the app. GitHub can start a job late. The second run repeats the work in case Yahoo was late or refused the first one. On a holiday nothing changes. If too many prices are missing, the job fails, keeps the old data, and GitHub emails you. To run it by hand, open the repository's Actions tab, choose "Daily price update" and press "Run workflow".

The files are text because Git stores only the changes in a text file, so each update adds about 0.6 MB.

The daily job updates prices, indices, candles, market caps and industries, and adds companies that join the Nifty 500 (their peers then come from the same industry; companies that leave it stay). Market caps change only together with new prices. The StockScans peer lists stay as they were when the copy was made. To refresh those, get the latest files, make a new copy from an updated full database, and upload it:

```powershell
git pull
```

```powershell
.venv\Scripts\python -m src.update
```

```powershell
.venv\Scripts\python -m src.hosted
```

On Streamlit Community Cloud, choose this repository and `app.py`.

- **The data is not mine.** The copy contains StockScans peer lists and Yahoo prices, which belong to them. Check their terms before you reuse it.
- **Free Streamlit apps go to sleep** when nobody visits. Open the link a few minutes before you show it to anyone, and press the wake-up button if it appears.
- **Record a one-minute video** of the dashboard as a backup, in case the app is asleep or the internet fails.

## The code

| File | Job |
|---|---|
| `app.py` | The dashboard |
| `src/guide.py` | The guide in the sidebar and the PDF: what each number means and how it is calculated |
| `src/report.py` | Turns the results page into a PDF |
| `src/metrics.py` | Returns, standard deviation, beta, correlation |
| `src/sector.py` | The peers as one line |
| `src/compare.py` | The company beside its peers and indices |
| `src/indices.py` | The list of Nifty indices |
| `src/candles.py`, `src/fetch_candles.py` | Read and download the candles |
| `src/portfolio.py` | Portfolio risk and diversification |
| `src/holdings.py` | The risk of your own portfolio |
| `src/regimes.py` | Calm versus stress, rolling correlation |
| `src/backtest.py` | The three strategies |
| `src/demergers.py`, `src/fetch_actions.py` | Correct demergers and missed splits; read new ones from NSE |
| `src/clean.py` | Lines up dates, fills short gaps, skips unusable peers |
| `src/explain.py` | The sentences that explain the numbers |
| `src/precompute.py` | Works out and stores every result |
| `src/universe.py`, `src/fetch_prices.py`, `src/fetch_peers.py`, `src/fallback_peers.py` | Fetch the data |
| `src/store.py` | Reads and writes the SQLite file |
| `src/update.py` | Runs the whole update |
| `src/hosted.py` | Makes, updates and unpacks the small online copy |
