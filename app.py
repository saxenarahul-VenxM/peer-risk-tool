"""Peer Risk Tool dashboard. It only reads the local database; it never fetches live data."""
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import backtest, explain, hosted, regimes, store
from src.fallback_peers import ADDED, suggest_peers, tidy_selection
from src.metrics import TRADING_DAYS, average_correlation
from src.portfolio import portfolio_risk
from src.precompute import analyse, default_range

# These steps are readable on both the light and the dark page.
BLUE, ORANGE, AQUA, GREY = "#257de0", "#e76624", "#00a888", "#8a94a3"
# Correlation colours: blue = move together, grey = unrelated, red = move in opposite directions.
CORRELATION_COLOURS = [[0, "#ec4647"], [0.5, "#efefef"], [0.75, "#6aabf1"], [1, "#0e3d7e"]]
DASHES = ["solid", "dash", "dot"]  # so lines differ by pattern too, not only by colour
DEFAULT_RISK_FREE = 6.5
STRATEGIES = {"rebalanced": "Equal weight, rebalanced monthly",
              "buy_and_hold": "Equal weight, buy and hold", "nifty": "Nifty 50"}
DISCLAIMER = "For education only. Past risk does not predict future returns. This is not investment advice."

st.set_page_config(page_title="Peer Risk Tool", page_icon=":material/monitoring:", layout="wide")


# ---------- Reading from storage. "version" is the last update time, so an update clears the cache.

@st.cache_data
def load_universe(version):
    return store.read_table("SELECT * FROM universe ORDER BY symbol")


@st.cache_data
def load_companies(version):
    """Companies with stored results. The online copy stores none, and lists its Nifty 500 companies instead."""
    stored = store.read_table("SELECT company FROM group_metrics ORDER BY company")["company"].tolist()
    return stored or store.read_table("SELECT symbol FROM index_members ORDER BY symbol")["symbol"].tolist()


@st.cache_data
def load_saved_peers(company, version):
    return store.read_table("SELECT * FROM peers WHERE company = ? ORDER BY rank", [company])


@st.cache_data
def load_skipped(company, version):
    return store.read_table("SELECT peer, reason FROM skipped_peers WHERE company = ?", [company])


@st.cache_data(max_entries=200)
def load_group(company, version):
    return store.load_group(company)


@st.cache_data(max_entries=50)
def load_prices(symbols, version):
    return store.load_prices([*symbols, store.NIFTY])


@st.cache_data(max_entries=50)
def analyse_choice(company, peers, start, end, version):
    return analyse(load_prices((company, *peers), version), company, peers, start, end)


@st.cache_data(max_entries=50)
def compare_choice(company, peers, calm, stress, version):
    return regimes.compare(load_prices((company, *peers), version), company, peers, calm, stress)


# ---------- Small building blocks

def number(place, label, value, meaning):
    """A card with one number and its one-line explanation."""
    with place.container(border=True, height="stretch", gap="xsmall"):
        st.markdown(label)  # unlike a metric's own label, this wraps instead of being cut off
        st.metric(label, value, label_visibility="collapsed")
        st.caption(meaning)


def cards(count):
    """A row of equal cards that wraps onto more rows on a small screen."""
    return st.grid(count, min_column_width=150)


def show(figure, height, alt):
    figure.update_layout(height=height, margin=dict(l=0, r=0, t=30, b=0), xaxis_title=None,
                         legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))
    st.plotly_chart(figure, config={"displayModeBar": False}, alt=alt)


def line_chart(dates, lines, height=340, value_format=",.0f", unit="", alt=""):
    figure = go.Figure()
    for (name, (values, colour)), dash in zip(lines.items(), DASHES):
        figure.add_scatter(x=dates, y=values, name=name, mode="lines", line=dict(color=colour, width=2, dash=dash),
                           hovertemplate="%{y:" + value_format + "}" + unit)
    figure.update_layout(hovermode="x unified", showlegend=len(lines) > 1)
    figure.update_xaxes(hoverformat="%d %b %Y")
    figure.update_yaxes(ticksuffix=unit)
    show(figure, height, alt)


def heatmap(matrix, names, alt, colour_bar=True):
    small = len(names) <= 11
    figure = go.Figure(go.Heatmap(
        z=matrix, x=names, y=names, zmin=-1, zmax=1, colorscale=CORRELATION_COLOURS, xgap=2, ygap=2,
        texttemplate="%{z:.2f}" if small else None, showscale=colour_bar, colorbar=dict(title="Correlation", thickness=12),
        hovertemplate="%{y} and %{x}: %{z:.2f}<extra></extra>"))
    figure.update_yaxes(autorange="reversed")
    figure.update_xaxes(tickangle=-45)
    show(figure, 160 + 26 * max(len(names), 8), alt)


def warn_about(moves):
    for symbol, day, move in moves:
        st.warning(f"{symbol} jumps {explain.pct(move, 0)} from one price to the next on {day}. This may be a demerger "
                   "or a data error at Yahoo, not a real gain or loss, and it affects the numbers here.",
                   icon=":material/warning:")


def pick_window(label, value, first, last, help_text):
    """A date range input. Streamlit returns one date while the user is still choosing the second."""
    chosen = st.date_input(label, value=value, min_value=first, max_value=last, help=help_text)
    if len(chosen) != 2:
        st.info(f"Pick an end date for: {label}")
        st.stop()
    return str(chosen[0]), str(chosen[1])


def as_dates(window):
    return tuple(date.fromisoformat(day) for day in window)


# ---------- Inputs

with st.spinner("Loading the latest prices…"):
    hosted.use_packed_copy()
version = store.get_meta("last_update")
if not version:
    st.error("No data yet. Run `python -m src.update` first, then reload this page.")
    st.stop()
last_price = store.get_meta("last_price_date")
universe = load_universe(version)
names = dict(zip(universe["symbol"], universe["name"]))
symbols = list(names)
companies = load_companies(version)


def label(symbol):
    return f"{symbol} · {names.get(symbol, symbol)}"


with st.sidebar:
    st.header("Choose what to compare")
    company = st.selectbox("Company", companies, index=companies.index("POLYCAB") if "POLYCAB" in companies else 0,
                           format_func=label, filter_mode="contains", help=f"Type a name or symbol. {len(companies):,} NSE companies are here.")
    saved_peers = load_saved_peers(company, version)
    suggested, source = suggest_peers(company, saved_peers, universe)
    chosen = st.multiselect(
        "Peers", [s for s in symbols if s != company], default=[s for s in suggested if s in names],
        format_func=label, key=f"peers_{company}", placeholder="Type to add a company",
        filter_mode="contains", select_all=False,  # so pressing Enter adds one company, not every match
        help="Suggested peers are already filled in. Type to search and click to add; press × to remove.")
    peers = tidy_selection(company, chosen)
    first_day, last_day = date.fromisoformat("2019-01-01"), date.fromisoformat(last_price)
    default_dates = default_range(last_price)
    dates = pick_window("Date range", as_dates(default_dates), first_day, last_day,
                        "Used for every panel except calm versus stress.")
    with st.expander("Crisis windows and risk-free rate", icon=":material/tune:"):
        stress = pick_window("Stress window", as_dates(regimes.STRESS), first_day, last_day,
                             "Default: the Covid crash of early 2020.")
        calm = pick_window("Calm window", as_dates(regimes.CALM), first_day, last_day,
                           "Default: the 12 months before the stress window.")
        risk_free = st.number_input("Risk-free rate (% a year)", 0.0, 20.0, DEFAULT_RISK_FREE, 0.25,
                                    help="What a very safe investment pays. Used only in the Sharpe ratio.") / 100

# ---------- Results: stored ones for the suggested peers, a small recalculation for anything else

with st.spinner("Loading results…"):
    stored = load_group(company, version)
    is_default = stored is not None and set(peers) == set(stored["peers"])
    if is_default and dates == default_dates:
        result = stored
    else:
        result = analyse_choice(company, tuple(peers), *dates, version)
    if is_default and (calm, stress) == (regimes.CALM, regimes.STRESS):
        windows = stored["regimes"]
    else:
        windows = compare_choice(company, tuple(peers), calm, stress, version)

st.title("Peer Risk Tool")
st.markdown(f"How risky is **{names[company]}** next to its peers, and how closely do they move together?")

if "error" in result:
    st.error(result["error"], icon=":material/error:")
    st.caption(f"Data last updated {version}. Latest price: {last_price}.")
    st.caption(DISCLAIMER)
    st.stop()

members = result["members"]
stocks = pd.DataFrame(result["stocks"]).T.loc[members]
has_peers = len(members) > 1
average = average_correlation(result["correlation"]) if has_peers else None
me = stocks.loc[company]
st.caption(f"Dates actually used: **{result['start']} to {result['end']}** ({result['days']:,} daily returns). "
           f"Data last updated {version}. Latest price: {last_price}.")

if has_peers:
    st.info(explain.headline(company, stocks["annual_std"], average), icon=":material/lightbulb:")
row = cards(4)
number(row, "Annualised standard deviation", explain.pct(me["annual_std"]),
       f"The daily swing scaled to a year (× √{TRADING_DAYS}).")
number(row, "Beta to the Nifty 50", f"{me['beta']:.2f}",
       f"When the Nifty moves 1%, {company} has tended to move about {me['beta']:.2f}%.")
number(row, "Daily standard deviation", explain.pct(me["std"], 2), "The size of a normal daily swing, up or down.")
number(row, "Average daily return", explain.pct(me["mean"], 3), "The typical gain or loss on one day.")

if result["suspended"]:
    st.warning(f"{company} has no prices between {result['suspended'][0]} and {result['suspended'][1]}, probably because "
               "trading was suspended. Everything except the Crisis tab uses only the dates after that.",
               icon=":material/warning:")
warn_about(result["big_moves"])

risk_tab, correlation_tab, portfolio_tab, crisis_tab, backtest_tab = st.tabs(
    ["Risk", "Correlation", "Portfolio", "Crisis", "Backtest"])


def need_a_peer():
    st.info("Add at least one peer in the sidebar to see this. It needs a peer with prices for these dates.",
            icon=":material/info:")


# ---------- 1. Peer table

with risk_tab:
    st.header("1. The peers")
    skipped = dict(result["skipped"])
    unlisted = load_skipped(company, version)  # StockScans peers without an NSE listing
    unlisted = unlisted[unlisted["reason"].str.startswith("not on NSE")]
    skipped.update(dict(zip(unlisted["peer"], unlisted["reason"])))
    by_symbol = saved_peers.dropna(subset=["symbol"]).drop_duplicates("symbol").set_index("symbol")
    yahoo_cap = universe.set_index("symbol")["market_cap_cr"]

    if source == "industry-based" and suggested:
        st.info("StockScans gives no NSE-listed peers for this company, so these suggestions are **industry-based**: "
                "the companies closest in size within the same Yahoo industry.", icon=":material/info:")
    if not peers:
        st.info("No peers chosen. Add companies in the sidebar to compare.", icon=":material/info:")

    rows = []
    for item in [company, *peers]:
        details = by_symbol.loc[item] if item in by_symbol.index else None
        rows.append({
            "Symbol": item, "Status": "Skipped" if item in skipped else "Used",
            "Annualised std dev": stocks["annual_std"].get(item, float("nan")) * 100,
            "Beta": stocks["beta"].get(item),
            "Market cap (₹ crore)": details["market_cap_cr"] if details is not None else yahoo_cap.get(item),
            "Debt to equity": details["debt_to_equity"] if details is not None else None,
            "Source": "the company" if item == company else source if item in suggested else ADDED,
            "Name": names[item]})
    table = pd.DataFrame(rows).astype({"Market cap (₹ crore)": float}).round({"Market cap (₹ crore)": 0})
    st.dataframe(table, hide_index=True, height="content", placeholder="–", column_config={
        "Symbol": st.column_config.TextColumn(pinned=True),
        "Annualised std dev": st.column_config.NumberColumn("Std dev (yearly)", format="%.1f%%",
                                                            help="Size of normal swings over a year."),
        "Beta": st.column_config.NumberColumn(format="%.2f", help="Move for each 1% move in the Nifty 50."),
        "Market cap (₹ crore)": st.column_config.NumberColumn(format="localized",
                                                              help="Company size. 1 crore = 10 million."),
        "Debt to equity": st.column_config.NumberColumn(format="%.2f",
                                                        help="Borrowed money for each rupee of owners' money.")})
    st.caption("A higher standard deviation means bigger swings. A beta above 1 means bigger moves than the market. "
               "Market cap is company size. Debt to equity is borrowed money per rupee of owners' money "
               "(StockScans peers only).")
    if skipped:
        with st.expander(f"{len(skipped)} skipped, and why", icon=":material/block:"):
            st.dataframe(pd.DataFrame({"Company": [names.get(item, item) for item in skipped],
                                       "Why it was skipped": list(skipped.values())}), hide_index=True)
            st.caption("Skipped peers are not in any number on this page.")
    if result["fills"]:
        with st.expander("Short price gaps that were filled", icon=":material/edit_calendar:"):
            for symbol, days in result["fills"].items():
                st.write(f"**{symbol}:** last known price carried forward on {', '.join(days)}")

    # ---------- 2. Standard deviation

    st.header("2. Who swings the most?")
    ranked = stocks["annual_std"].sort_values()
    position = int((stocks["annual_std"] > me["annual_std"]).sum()) + 1
    st.markdown(f"**{company}** (blue) ranks **{position} of {len(ranked)}**, where 1 is the biggest swings. "
                f"Its yearly swing is {explain.pct(me['annual_std'])}; the group's middle value is "
                f"{explain.pct(stocks['annual_std'].median())}.")
    figure = go.Figure(go.Bar(
        x=ranked * 100, y=ranked.index, orientation="h", text=[explain.pct(value) for value in ranked],
        marker=dict(color=[BLUE if symbol == company else GREY for symbol in ranked.index], cornerradius=4),
        textposition="outside", cliponaxis=False, hovertemplate="%{y}: %{x:.1f}% a year<extra></extra>"))
    figure.update_xaxes(showgrid=False, showticklabels=False, range=[0, ranked.max() * 115])  # room for the labels
    show(figure, 90 + 28 * len(ranked), f"{company} ranks {position} of {len(ranked)} by annualised standard deviation")
    st.caption("Annualised standard deviation: the size of normal swings over a year.")

# ---------- 3. Correlation

with correlation_tab:
    if has_peers:
        st.header("3. Do they move together?")
        st.markdown(explain.sector_effect(average))
        heatmap(result["correlation"], members, f"Correlation heatmap; the average pair is {average:.2f}")
        st.caption("Each square is one pair: 1 means they always move together, 0 means no link, below 0 means opposite.")
        with st.expander("Covariance matrix", icon=":material/table_chart:"):
            covariance = pd.DataFrame(result["covariance"], members, members) * 10_000
            st.dataframe(covariance.style.format("{:.2f}"))
            st.caption("Covariance is correlation with the size of the swings included, here in squared percent per day. "
                       "The diagonal is each stock's own variance. The portfolio panel uses this table.")

        # ---------- 4. Sector and Nifty

        st.header("4. The peers as one sector line")
        sector = result["sector"]
        nifty = [value / backtest.START_CAPITAL * 100 for value in result["curves"]["nifty"]]
        st.markdown(explain.sector_vs_market(sector["beta"], sector["correlation"]))
        row = cards(3)
        number(row, "Sector beta", f"{sector['beta']:.2f}", "How far the peers move when the Nifty moves 1%.")
        number(row, "Correlation with the Nifty", f"{sector['correlation']:.2f}",
               "How closely the two lines move day by day; 1 is in step.")
        number(row, "Index at the end", f"{sector['index'][-1]:,.0f}",
               f"100 became this much; the Nifty reached {nifty[-1]:,.0f}.")
        line_chart(result["dates"], {"Peers (equal weight)": (sector["index"], ORANGE), "Nifty 50": (nifty, GREY)},
                   alt=f"Peer index ends at {sector['index'][-1]:.0f} and the Nifty at {nifty[-1]:.0f}, both from 100")
        st.caption(f"Both lines start at 100. The peer line is the average daily return of the {len(members) - 1} peers "
                   f"used, without {company} itself.")
    else:
        need_a_peer()

# ---------- 5. Portfolio

with portfolio_tab:
    if has_peers:
        st.header("5. What if you held them all?")
        st.caption("Edit the weights. They are scaled to add up to 100%.")
        left, right = st.columns([1, 2])
        with left:
            weights = st.data_editor(
                pd.DataFrame({"Symbol": members, "Weight": [round(100 / len(members), 2)] * len(members)}),
                key=f"weights_{'_'.join(members)}", hide_index=True, disabled=["Symbol"], height="content",
                column_config={"Weight": st.column_config.NumberColumn(min_value=0.0, max_value=1000.0, format="%.2f")})
        with right:
            values = weights["Weight"].fillna(0)
            if values.sum() <= 0:
                st.error("Give at least one stock a weight above zero.", icon=":material/error:")
            else:
                risk = portfolio_risk(values, result["covariance"])
                st.markdown(explain.diversification(risk))
                row = cards(3)
                number(row, "Portfolio risk (daily)", explain.pct(risk["portfolio_std"], 2),
                       f"Normal daily swing of the mix; {explain.pct(risk['portfolio_std'] * TRADING_DAYS ** 0.5)} a year.")
                number(row, "Average of separate risks", explain.pct(risk["average_std"], 2),
                       "What the swing would be if all moved in perfect step.")
                number(row, "Diversification benefit", explain.pct(risk["benefit"], 2),
                       "The gap between the two: risk removed by mixing.")
    else:
        need_a_peer()

# ---------- 6. Calm and stress

with crisis_tab:
    st.header("6. Does it hold in a crisis?")
    if "error" in windows:
        st.info(windows["error"], icon=":material/info:")
    else:
        warn_about(windows["big_moves"])
        st.markdown(explain.calm_to_stress(windows["calm"]["average"], windows["stress"]["average"]))
        pair = st.grid(2, min_column_width=320, gap="medium")
        for name, title in [("calm", "Calm"), ("stress", "Stress")]:
            window = windows[name]
            with pair.cell():
                number(st, f"{title}: average correlation", f"{window['average']:.2f}",
                       f"Average over all pairs, {window['start']} to {window['end']} ({window['days']} daily returns).")
                heatmap(window["matrix"], windows["members"],
                        f"{title} correlation heatmap, average {window['average']:.2f}", colour_bar=False)
        if windows["skipped"]:
            with st.expander(f"{len(windows['skipped'])} not included here, and why", icon=":material/block:"):
                st.dataframe(pd.DataFrame(windows["skipped"].items(), columns=["Company", "Why"]), hide_index=True)
    rolling = result["rolling"]
    if rolling["values"]:
        st.subheader("Average correlation over time")
        line_chart(rolling["dates"], {"Average pairwise correlation, past year": (rolling["values"], BLUE)}, 260, ".2f",
                   alt=f"Rolling correlation, latest {rolling['values'][-1]:.2f}")
        st.caption(f"Each point looks back one year. The latest is {rolling['values'][-1]:.2f}; the range has been "
                   f"{min(rolling['values']):.2f} to {max(rolling['values']):.2f}. When the line rises, mixing helps less.")

# ---------- 7. Backtest

with backtest_tab:
    st.header("7. What would have happened?")
    curves = {STRATEGIES[key]: values for key, values in result["curves"].items()}
    lakh = {name: ([value / 100_000 for value in values], colour)
            for (name, values), colour in zip(curves.items(), [BLUE, AQUA, GREY])}
    line_chart(result["dates"], lakh, value_format=".2f", unit=" lakh", alt="Growth of ₹1 lakh under three strategies")
    st.caption("Value of ₹1 lakh (₹100,000) invested on the first day.")
    days = pd.to_datetime(result["dates"])
    table = pd.DataFrame({name: backtest.summarise(pd.Series(values, days), risk_free) for name, values in curves.items()}).T
    st.table(pd.DataFrame({"Total return": table["total_return"].map(explain.pct),
                           "Annualised return": table["annual_return"].map(explain.pct),
                           "Maximum drawdown": table["max_drawdown"].map(explain.pct),
                           "Sharpe ratio": table["sharpe"].map("{:.2f}".format)}))
    for sentence in explain.backtest_lines(table, backtest.START_CAPITAL):
        st.markdown(f"- {sentence}")
    if (days[-1] - days[0]).days < 365:
        st.info("These dates cover less than a year, so the annualised return stretches a short run into a full year. "
                "Go by the total return instead.", icon=":material/info:")
    st.caption("Costs and taxes are ignored. The stocks include dividends but the Nifty 50 price index does not, which "
               "favours the stocks slightly. Today's peers were chosen with hindsight: companies that failed along "
               "the way are missing.")

st.caption(DISCLAIMER)
