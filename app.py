"""Peer Risk Tool dashboard. It only reads the local database; it never fetches live data."""
from datetime import date
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import backtest, candles, compare, explain, hosted, regimes, store
from src.clean import last_long_gap, late_starts
from src.fallback_peers import suggest_peers, tidy_selection
from src.indices import INDICES
from src.metrics import TRADING_DAYS, average_correlation
from src.portfolio import portfolio_risk
from src.precompute import MIN_DAYS, analyse, default_range

# These steps are readable on both the light and the dark page.
BLUE, ORANGE, AQUA, GREY = "#257de0", "#e76624", "#00a888", "#8a94a3"
# Correlation colours: blue = move together, grey = unrelated, red = move in opposite directions.
CORRELATION_COLOURS = [[0, "#ec4647"], [0.5, "#efefef"], [0.75, "#6aabf1"], [1, "#0e3d7e"]]
LINE_COLOURS = [BLUE, ORANGE, AQUA, "#d28e05", "#9887ef"]
DASHES = ["solid", "dash", "dot", "dashdot", "longdash"]  # so lines differ by pattern too, not only by colour
DEFAULT_RISK_FREE = 6.5
FIRST_DAY = date(2019, 1, 1)  # the first day with saved prices
# 1D looks back ten days, to be sure of two trading days, and then keeps the last two.
PERIODS = {"1D": {"days": 10}, "3M": {"months": 3}, "6M": {"months": 6}, "1Y": {"years": 1}, "3Y": {"years": 3},
           "5Y": {"years": 5}, "Max": {"years": 100}}
STRATEGIES = {"rebalanced": "Equal weight, rebalanced monthly",
              "buy_and_hold": "Equal weight, buy and hold", "nifty": "Nifty 50"}
DISCLAIMER = "For education only. Past risk does not predict future returns. This is not investment advice."

st.set_page_config(page_title="Peer Risk Tool", page_icon=":material/monitoring:", layout="wide",
                   initial_sidebar_state="collapsed")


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


@st.cache_data(max_entries=50)
def load_candles(symbol, version):
    return candles.load_candles(symbol)


@st.cache_data
def load_about():
    """A short overview of each Nifty 500 company."""
    rows = pd.read_csv(Path(__file__).parent / "src" / "about.csv", keep_default_na=False)
    return dict(zip(rows["symbol"], rows["about"]))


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


def day_ticks(dates):
    """With only two days on the chart, label those days; otherwise the axis would show hours."""
    return dict(tickvals=list(dates), tickformat="%d %b %Y") if len(dates) == 2 else {}


def line_chart(dates, lines, height=340, value_format=",.0f", unit="", alt=""):
    figure = go.Figure()
    for (name, (values, colour)), dash in zip(lines.items(), DASHES):
        figure.add_scatter(x=dates, y=values, name=name, mode="lines", line=dict(color=colour, width=2, dash=dash),
                           hovertemplate="%{y:" + value_format + "}" + unit)
    figure.update_layout(hovermode="x unified", showlegend=len(lines) > 1)
    figure.update_xaxes(hoverformat="%d %b %Y", **day_ticks(dates))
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


def remember(key, default):
    """Keep an input's value when it moves between the landing page and the sidebar."""
    st.session_state[key] = st.session_state.get(key, default)
    return key


def pick_window(label, key, value, first, last, help_text):
    """A date range input. Streamlit returns one date while the user is still choosing the second."""
    chosen = st.date_input(label, min_value=first, max_value=last, help=help_text, key=remember(key, as_dates(value)))
    if len(chosen) != 2:
        st.info(f"Pick an end date for: {label}")
        st.stop()
    return str(chosen[0]), str(chosen[1])


def as_dates(window):
    return tuple(date.fromisoformat(day) for day in window)


def set_dates(start, end):
    st.session_state["dates"] = as_dates((start, end))


def open_page(results):
    st.session_state["opened"] = results


# ---------- Data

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
default_dates = default_range(last_price)


def label(symbol):
    return INDICES.get(symbol) or f"{symbol} · {names.get(symbol, symbol)}"


# ---------- Inputs: the same ones on the landing page and in the sidebar of the results page

def choose_company():
    return st.selectbox("Company", companies, index=None, format_func=label, filter_mode="contains",
                        key=remember("company", None), placeholder="Type a company name or symbol",
                        help=f"Type a name or symbol. {len(companies):,} NSE companies are here.")


def choose_peers(company):
    suggested, _ = suggest_peers(company, load_saved_peers(company, version), universe)
    chosen = st.multiselect(
        "Peers", [s for s in symbols if s != company], format_func=label, placeholder="Type to add a company",
        key=remember(f"peers_{company}", [s for s in suggested if s in names]),
        wrap=True, filter_mode="contains", select_all=False,  # so pressing Enter adds one company, not every match
        help="Suggested peers are already filled in. Type to search and click to add; press × to remove.")
    return tidy_selection(company, chosen)


def choose_dates():
    return pick_window("Date range", "dates", default_dates, FIRST_DAY, date.fromisoformat(last_price),
                       "Used for the risk numbers. The price chart and calm versus stress have their own dates.")


def choose_crisis():
    last_day = date.fromisoformat(last_price)
    stress = calm = None
    if st.toggle("Compare a calm and a crisis period", key=remember("crisis_on", False),
                 help="Adds a Crisis tab. Shows whether these stocks fall together when the market crashes."):
        stress = pick_window("Stress window", "stress", regimes.STRESS, FIRST_DAY, last_day,
                             "Default: the Covid crash of early 2020.")
        calm = pick_window("Calm window", "calm", regimes.CALM, FIRST_DAY, last_day,
                           "Default: the 12 months before the stress window.")
    risk_free = st.number_input("Risk-free rate (% a year)", 0.0, 20.0, step=0.25,
                                key=remember("risk_free", DEFAULT_RISK_FREE),
                                help="What a very safe investment pays. Used only in the Sharpe ratio.") / 100
    return stress, calm, risk_free


def choose_the_rest(company):
    peers = choose_peers(company)
    dates = choose_dates()
    with st.expander("Crisis comparison and risk-free rate", icon=":material/tune:"):
        return peers, dates, *choose_crisis()


# ---------- Page 1: the landing page

if not (st.session_state.get("opened") and st.session_state.get("company")):
    open_page(False)  # if the company was cleared on the results page, wait for Analyse again
    st.title("Peer Risk Tool")
    st.markdown("How risky is an Indian stock next to its peers, and how closely do they move together? "
                "Choose a company to see its price since listing, its risk, and how it compares.")
    with st.container(border=True):
        company = choose_company()
        if company:
            choose_the_rest(company)
        st.button(f"Analyse {company or ''}", type="primary", disabled=not company, icon=":material/monitoring:", width="stretch",
                  on_click=open_page, args=[True])
    st.caption(f"Latest price: {last_price}. {DISCLAIMER}")
    st.stop()

# ---------- Page 2: the results

with st.sidebar:
    st.button("Start page", icon=":material/arrow_back:", on_click=open_page, args=[False])
    st.header("Choose what to compare")
    company = choose_company()
    peers, dates, stress, calm, risk_free = choose_the_rest(company)
crisis_on = stress is not None
saved_peers = load_saved_peers(company, version)
facts = universe.set_index("symbol").loc[company].astype(object).fillna("")  # so a missing fact is left out

st.title("Peer Risk Tool")
st.header(names[company])
for line in explain.about(load_about().get(company), facts["industry"], facts["market_cap_cr"], facts["listed_on"]):
    st.markdown(line)


# ---------- Price since listing, and comparison with peers, indices or an own index

def price_chart(history, kind):
    """One company's own price, as candles or as a line."""
    if kind == "Candles":
        figure = go.Figure(go.Candlestick(
            x=history.index, open=history["Open"], high=history["High"], low=history["Low"], close=history["Close"],
            increasing=dict(line=dict(color=AQUA, width=1), fillcolor=AQUA),
            decreasing=dict(line=dict(color=ORANGE, width=1), fillcolor=ORANGE), name=company))
        figure.update_layout(xaxis_rangeslider_visible=False, showlegend=False, hovermode="x")
        figure.update_xaxes(**day_ticks(history.index))
        figure.update_yaxes(tickprefix="₹", tickformat=",")
        show(figure, 420, f"Candlestick chart of {company}, latest close ₹{history['Close'].iloc[-1]:,.2f}")
    else:
        line_chart(history.index, {company: (history["Close"], BLUE)}, 420, ",.2f", alt=f"Closing price of {company}")


def one_day_caption(closes):
    """What the last trading day did. Only one price a day is saved, so there is nothing within the day to show."""
    st.caption(f"{explain.long_date(closes.index[-1])}: closed at ₹{closes.iloc[-1]:,.2f}, "
               f"{explain.pct(closes.iloc[-1] / closes.iloc[-2] - 1, 2)} from the trading day before. "
               "Only one price a day is saved, so moves within a day are not shown.")


def compare_chart(others, own, start):
    """The company and the chosen lines, all starting at 100."""
    prices = load_prices(tuple(s for s in dict.fromkeys([company, *others, *own]) if s != store.NIFTY), version)
    gap = last_long_gap(prices, company, start, last_price)
    prices = prices.loc[gap[1] if gap else start:]
    lines = pd.DataFrame({company: prices.get(company)})
    for symbol in others:
        lines[INDICES.get(symbol, symbol)] = prices.get(symbol)
    if own:
        lines[f"My index ({len(own)} companies)"] = compare.own_index(prices[[s for s in own if s in prices]])
    lines = lines.astype(float).dropna()
    one_day = period == "1D"
    lines = compare.from_100(lines.tail(2) if one_day else lines)
    if len(lines) < (2 if one_day else 20):
        st.info("These have fewer than 20 days of prices in common. Remove one, or choose a longer period.",
                icon=":material/info:")
        return
    line_chart(lines.index, {name: (lines[name], colour) for name, colour in zip(lines, LINE_COLOURS)}, 420, ",.1f",
               alt=f"{', '.join(lines)} from a common start of 100")
    if one_day:  # one day's move cannot show risk, so only the return is shown
        table = pd.DataFrame({"total_return": lines.iloc[-1] / 100 - 1})
        st.markdown(explain.comparison(table, company))
        st.table(pd.DataFrame({"Return in one day": table["total_return"].map(explain.pct)}))
        st.caption(f"From the close on {explain.long_date(lines.index[0])} to the close on "
                   f"{explain.long_date(lines.index[1])}. Only one price a day is saved, so moves within a day are not shown.")
        return
    table = compare.comparison_table(lines, company)
    st.markdown(explain.comparison(table, company))
    st.table(pd.DataFrame({
        "Total return": table["total_return"].map(explain.pct), "Yearly swing": table["annual_std"].map(explain.pct),
        f"Beta of {company} to it": table["beta"].map("{:.2f}".format),
        f"Correlation with {company}": table["correlation"].map("{:.2f}".format)}))
    st.caption(f"All lines start at 100 on {explain.long_date(lines.index[0])}, the first day in this period on which "
               "all of them have a price. Saved prices for comparisons begin in 2019. Stocks include dividends and "
               "indices do not, which favours the stocks slightly. "
               "Beta: how far the company tends to move when that line moves 1%.")


st.header("Price")
industry = universe[(universe["industry"] == facts["industry"]) & universe["industry"].notna()]
industry = industry.sort_values("market_cap_cr", ascending=False)["symbol"]
row = st.columns(2)
others = row[0].multiselect(
    "Compare with an index or a peer", [*INDICES, *peers], format_func=label, max_selections=3, key=f"compare_{company}",
    default=[store.NIFTY],
    placeholder="Nifty 50, Nifty Bank, a peer…", select_all=False, filter_mode="contains",
    help="Up to three. Peers are the ones chosen in the sidebar.")
own = row[1].multiselect(
    "Build my own index", tidy_selection(company, [*peers, *industry]), format_func=label,
    default=peers, key=f"own_{company}_{'_'.join(peers)}",  # a new choice of peers fills it again
    placeholder="Companies from the same industry", select_all=False, filter_mode="contains",
    help="Starts with the peers you chose. Equal weight in each company, every day. A company joins on the first day it has a price.")
row = st.columns(2)
period = row[0].segmented_control("Period", list(PERIODS), default="1Y", required=True, key="period")
start = str((pd.Timestamp(last_price) - pd.DateOffset(**PERIODS[period])).date())
kind = row[1].segmented_control("Show as", ["Compare", "Candles", "Line"], default="Compare", required=True, key="kind")
if kind == "Compare" and (others or own):
    compare_chart(others, own, start)
elif kind == "Compare":
    st.info("Choose an index or a company above to compare with, or show the price as candles or a line.", icon=":material/info:")
else:
    history = load_candles(company, version)
    if history is None:
        closes = load_prices((company,), version).get(company, pd.Series(dtype=float)).dropna().loc[start:]
        closes = closes.tail(2) if period == "1D" else closes
        line_chart(closes.index, {company: (closes, BLUE)}, 420, ",.2f", alt=f"Closing price of {company}")
        if period == "1D" and len(closes) == 2:
            one_day_caption(closes)
        st.caption("No candles are saved for this company, so this is its closing price since 2019, with dividends added back.")
    else:
        first = history.index[0]
        errors = candles.price_errors(history)
        history = history[~errors]
        history = history.loc[start:].tail(2) if period == "1D" else history.loc[start:]
        weekly = kind == "Candles" and len(history) > 260  # about a year; more daily candles are too thin to read
        price_chart(candles.weekly(history) if weekly else history, kind)
        if period == "1D" and len(history) == 2:
            one_day_caption(history["Close"])
        st.caption(f"Prices since {explain.long_date(first)}, the first day Yahoo has, corrected for splits but not for "
                   f"dividends.{' Each candle is one week; choose 1Y or less for daily candles.' if weekly else ''}"
                   f"{' Green: the price rose. Orange: it fell.' if kind == 'Candles' else ''}"
                   f"{f' Days left out because the price is clearly a mistake: {errors.sum()}.' if errors.any() else ''}")

# ---------- Results: stored ones for the suggested peers, a small recalculation for anything else

with st.spinner("Loading results…"):
    stored = load_group(company, version)
    is_default = stored is not None and set(peers) == set(stored["peers"])
    if is_default and dates == default_dates:
        result = stored
    else:
        result = analyse_choice(company, tuple(peers), *dates, version)
    if not crisis_on:
        windows = None
    elif is_default and (calm, stress) == (regimes.CALM, regimes.STRESS):
        windows = stored["regimes"]
    else:
        windows = compare_choice(company, tuple(peers), calm, stress, version)


def back_button():
    """At the right edge, and only when the dates were changed."""
    if dates != default_dates:
        with st.container(horizontal=True, horizontal_alignment="right"):
            st.button("Back to the last 5 years", icon=":material/undo:", on_click=set_dates, args=default_dates)


st.header("Risk next to the peers")
if "error" in result:
    st.error(result["error"], icon=":material/error:")
    back_button()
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
back_button()

if result["suspended"]:
    st.warning(f"{company} has no prices between {result['suspended'][0]} and {result['suspended'][1]}, probably because "
               f"trading was suspended. Everything {'except the Crisis tab ' if crisis_on else 'below '}uses only the dates after that.",
               icon=":material/warning:")
warn_about(result["big_moves"])

risk_tab, correlation_tab, portfolio_tab, backtest_tab, *crisis_tab = st.tabs(
    ["Risk", "Correlation", "Portfolio", "Backtest", *(["Crisis"] if crisis_on else [])])


def need_a_peer():
    st.info("Add at least one peer in the sidebar to see this. It needs a peer with prices for these dates.",
            icon=":material/info:")


# ---------- 1. Peer table

with risk_tab:
    st.header("1. The peers")
    skipped = result["skipped"]
    by_symbol = saved_peers.dropna(subset=["symbol"]).drop_duplicates("symbol").set_index("symbol")
    yahoo_cap = universe.set_index("symbol")["market_cap_cr"]

    if not peers:
        st.info("No peers chosen. Add companies in the sidebar to compare.", icon=":material/info:")

    rows = []
    for item in [company, *(peer for peer in peers if peer not in skipped)]:
        details = by_symbol.loc[item] if item in by_symbol.index else None
        rows.append({
            "Symbol": item, "Name": names[item],
            "Market cap (₹ crore)": details["market_cap_cr"] if details is not None else yahoo_cap.get(item),
            "Beta": stocks["beta"].get(item)})
    table = pd.DataFrame(rows).astype({"Market cap (₹ crore)": float}).round({"Market cap (₹ crore)": 0})
    st.dataframe(table, hide_index=True, height="content", placeholder="–", column_config={
        "Symbol": st.column_config.TextColumn(pinned=True, width=125),
        "Beta": st.column_config.NumberColumn(format="%.2f", help="Move for each 1% move in the Nifty 50."),
        "Market cap (₹ crore)": st.column_config.NumberColumn(format="localized",
                                                              help="Company size. 1 crore = 10 million.")})
    st.caption("A beta above 1 means bigger moves than the market. "
               "Market cap is company size.")
    if skipped:
        with st.expander(f":red-badge[:material/block: {len(skipped)} skipped, and why]"):
            st.dataframe(pd.DataFrame({"Company": [names.get(item, item) for item in skipped],
                                       "Why it was skipped": list(skipped.values())}), hide_index=True)
            st.caption("Skipped peers are not in any number on this page.")
            # One press goes to the newest company that still leaves enough days to measure risk.
            starts = late_starts(skipped)
            can_join = {peer: day for peer, day in starts.items()
                        if sum(used >= day for used in result["dates"]) > MIN_DAYS}
            too_new = [names[peer] for peer in starts if peer not in can_join]
            if can_join:
                newest = max(can_join.values())
                st.button(f"Start the dates from {explain.long_date(date.fromisoformat(newest))}", icon=":material/event_repeat:",
                          on_click=set_dates, args=[newest, dates[1]],
                          help="The newest company that can be compared starts here.")
                st.caption(f"This brings in {', '.join(names[peer] for peer in can_join)}. All numbers then cover only "
                           f"{sum(used >= newest for used in result['dates']):,} trading days instead of {len(result['dates']):,}.")
            if too_new:
                st.caption(f"Still too new to measure: {', '.join(too_new)}. At least {MIN_DAYS + 1} days of prices are needed.")
    if result["fills"]:
        with st.expander("Short price gaps that were filled", icon=":material/edit_calendar:"):
            for symbol, days in result["fills"].items():
                st.write(f"**{symbol}:** last known price carried forward on {', '.join(days)}")

    # ---------- 2. Standard deviation

    st.header("2. Who swings the most?")
    ranked = stocks["annual_std"].sort_values()
    middle = ranked.median()
    position = int((stocks["annual_std"] > me["annual_std"]).sum()) + 1
    st.markdown(f"**{company}** (blue) ranks **{position} of {len(ranked)}**, where 1 is the biggest swings. "
                f"Its yearly swing is {explain.pct(me['annual_std'])}; the group's middle value "
                f"{'(dashed line) ' if has_peers else ''}is {explain.pct(middle)}.")
    figure = go.Figure(go.Bar(
        x=ranked * 100, y=ranked.index, orientation="h", text=[explain.pct(value) for value in ranked],
        marker=dict(color=[BLUE if symbol == company else GREY for symbol in ranked.index], cornerradius=4),
        textposition="outside", cliponaxis=False, hovertemplate="%{y}: %{x:.1f}% a year<extra></extra>"))
    figure.update_xaxes(showgrid=False, showticklabels=False, range=[0, ranked.max() * 115])  # room for the labels
    if has_peers:
        figure.add_vline(x=middle * 100, line=dict(color=ORANGE, width=2, dash="dash"),
                         annotation=dict(text=f"Middle value {explain.pct(middle)}", font_color=ORANGE, yanchor="bottom"),
                         annotation_position="top")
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

        rolling = result["rolling"]
        if rolling["values"]:
            st.subheader("Average correlation over time")
            line_chart(rolling["dates"], {"Average pairwise correlation, past year": (rolling["values"], BLUE)}, 260, ".2f",
                       alt=f"Rolling correlation, latest {rolling['values'][-1]:.2f}")
            st.caption(f"Each point looks back one year. The latest is {rolling['values'][-1]:.2f}; the range has been "
                       f"{min(rolling['values']):.2f} to {max(rolling['values']):.2f}. When the line rises, mixing helps less.")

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

# ---------- 6. Backtest

with backtest_tab:
    st.header("6. What would have happened?")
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

# ---------- 7. Calm and stress, only if switched on

if crisis_on:
    with crisis_tab[0]:
        st.header("7. Does it hold in a crisis?")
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

st.caption(DISCLAIMER)
