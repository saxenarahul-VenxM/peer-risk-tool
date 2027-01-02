"""Risk Tool dashboard. It only reads the local database; it never fetches live data."""
from base64 import b64encode
from datetime import date
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import backtest, candles, compare, demergers, explain, holdings, hosted, regimes, store
from src.clean import clean_prices, last_long_gap, late_starts
from src.fallback_peers import industry_peers, nearest_first, suggest_peers, tidy_selection
from src.guide import GUIDE, METHOD, OWN_GUIDE, OWN_METHOD
from src.indices import INDICES
from src.metrics import TRADING_DAYS, average_correlation, daily_returns, regression
from src.portfolio import normalise, portfolio_risk
from src.precompute import MIN_DAYS, analyse, default_range, with_base
from src.report import make_pdf, page_images
from src.sector import sector_returns

# These steps are readable on both the light and the dark page.
TEAL, OCHRE, GREEN, GREY, PURPLE, RED = "#23788f", "#c07818", "#1f9d6b", "#8f8478", "#a37ab8", "#d0493b"
# Everywhere: teal = the chosen company, grey = indices, ochre = peers. Green and purple = all of them mixed.
INDEX_COLOURS = [GREY, "#6e635a", "#b9ae9f"]
PEER_COLOURS = ["#b5566a", "#d9a441", "#9c6b4f"]  # single peers; their average is OCHRE
PEER_BAR = "#dfb06c"  # paler, so the company stands out
DARK_GREY = "#85786c"
# Behind names in tables, light and dark. The same as in .streamlit/config.toml.
TEAL_BOX, OCHRE_BOX, GREY_BOX = "rgba(35, 120, 143, 0.22)", "rgba(192, 120, 24, 0.2)", "rgba(143, 132, 120, 0.25)"
PDF_BOXES = {"company": "#cfe1e6", "index": "#e7e2db", "peer": "#f3e2c8"}
# Correlation colours: teal = move together, grey = unrelated, red = move in opposite directions.
CORRELATION_COLOURS = [[0, "#ec4647"], [0.5, "#f3ece0"], [0.75, "#7fb8c7"], [1, "#0f4656"]]
DASHES = ["solid", "dash", "dot", "dashdot", "longdash"]  # so lines differ by pattern too, not only by colour
DEFAULT_RISK_FREE = 6.5
FIRST_DAY = date(2019, 1, 1)  # the first day with saved prices
# 1D looks back ten days, to be sure of two trading days, and then keeps the last two.
PERIODS = {"1D": {"days": 10}, "3M": {"months": 3}, "6M": {"months": 6}, "1Y": {"years": 1}, "3Y": {"years": 3},
           "5Y": {"years": 5}, "Max": {"years": 100}}
ALL_DATES = "Dates"  # the chart follows the dates of the whole page
STRATEGIES = {"rebalanced": "rebalanced monthly", "buy_and_hold": "buy and hold"}
OWN_INDEX_COLOURS = [GREY, OCHRE, *PEER_COLOURS[::2]]  # no peers on that page, so the indices can have clear colours
ONE, OWN = "One stock", "My portfolio"  # what the page is about
YOURS = "Your portfolio"
DISCLAIMER = "For education only. Past risk does not predict future returns. This is not investment advice."

st.set_page_config(page_title="Risk Tool", page_icon=":material/monitoring:", layout="wide",
                   initial_sidebar_state="collapsed")
# Streamlit has no setting for these: grey notes at 12px instead of 14px, headings that open on a click not faded,
# the method notes at the bottom of the sidebar, a large company name on a band with a picture,
# the peers switch after its text, the download button beside the menu, and the colours of the chosen peers and indices.
PICTURE, PAPER = (b64encode((Path(__file__).parent / "src" / name).read_bytes()).decode() for name in ("banner.svg", "paper.svg"))
st.html("""<style>
    :root {--picture: url("data:image/svg+xml;base64,PICTURE"); --paper: url("data:image/svg+xml;base64,PAPER")}
    .stApp, [data-testid="stHeader"] {background-image: var(--paper); background-blend-mode: multiply}
    [data-testid="stCaptionContainer"] p {font-size: 0.75rem}
    [data-testid="stExpander"] summary {opacity: 1}
    [data-testid="stSidebarUserContent"] > div > .stVerticalBlock {min-height: calc(100vh - 8rem)}
    [data-testid="stLayoutWrapper"]:has(> .st-key-method) {margin-top: auto}
    [class*="st-key-banner"] {background: var(--picture) right 1.5rem bottom / auto 9.5rem no-repeat, #7b1e3a var(--paper); background-blend-mode: normal, multiply;
        border-bottom: 10px solid #4d1024; padding: 1.25rem 24rem 1.25rem 1.5rem; min-height: 12rem; justify-content: center}
    [class*="st-key-banner"] :is(h1, h2, p) {color: #fdf0d8}
    .st-key-banner_results h1 {font-size: 1.1rem; font-weight: 400; padding: 0}
    .st-key-banner_results h2 {font-size: clamp(1.8rem, 3.4vw, 2.8rem); line-height: 1.15}
    @media (max-width: 800px) {[class*="st-key-banner"] {padding: 1rem 1rem 8.5rem; background-size: auto 7.5rem, auto; background-position: right 50% bottom, 0 0}}
    [data-testid="stMainBlockContainer"]:has(.st-key-foot) {padding-bottom: 1rem}
    [data-testid="stMainBlockContainer"] > .stVerticalBlock:has(.st-key-foot) {min-height: calc(100vh - 6rem)}
    [data-testid="stLayoutWrapper"]:has(> .st-key-banner_start), .st-key-banner_start > [data-testid="stLayoutWrapper"] {flex: 1 0 auto; display: flex}
    .st-key-banner_start {background: #7b1e3a var(--paper); background-blend-mode: multiply; padding: 1.5rem}
    .st-key-start_form, .stVerticalBlock:has(> .stElementContainer > .stMetric), [data-testid="stTableStyledTable"], [data-testid="stDataFrameResizable"] {background: light-dark(#fdf8ef, #1a1110)}
    .st-key-start_form p {color: inherit}
    .st-key-start_form [data-testid="stLayoutWrapper"]:has(> .st-key-peers_switch) {margin-bottom: -0.75rem}
    .st-key-picture {justify-content: end}
    .st-key-picture::after {content: ""; width: calc(100% + 1.5rem); aspect-ratio: 322 / 150; position: relative; top: 1.5rem;
        background: var(--picture) center bottom / contain no-repeat; transform-origin: bottom; animation: pop 0.7s ease-out}
    @media (min-width: 641px) {  /* beside each other: sized by the window, not the band, so it stays still when the box grows */
        .st-key-banner_start {position: relative}
        .st-key-banner_start [data-testid="stColumn"]:first-child {position: relative; z-index: 1}
        [data-testid="stLayoutWrapper"]:has(> .st-key-start_form) {width: 165%; max-width: none}
        .st-key-picture::after {position: absolute; inset: auto 0 0 auto; width: 85%; height: calc(78vh - 7rem); aspect-ratio: auto; background-position: right bottom}
    }
    @keyframes pop {from {transform: scale(0.6); opacity: 0} 65% {transform: scale(1.06); opacity: 1}}
    @media (prefers-reduced-motion: reduce) {.st-key-picture::after {animation: none}}
    .st-key-skipped:has(button) {margin-top: -0.6rem}  /* close to the dates it belongs to */
    .st-key-skipped button {min-height: 0; padding-block: 0}
    .st-key-skipped .stButton p {font-size: 0.75rem}
    .st-key-skipped button :is(.stMarkdownBadge, [data-testid="stIconMaterial"]) {font-size: 0.75rem !important}  /* the badge sets its size inline */
    :is(.st-key-period, .st-key-kind, .st-key-risk_bar) [role="radiogroup"] button {min-height: 0; height: 1.9rem; padding: 0 0.7rem}
    :is(.st-key-period, .st-key-kind, .st-key-risk_bar) [role="radiogroup"] button p {font-size: 0.875rem}
    .st-key-peers_switch label {flex-direction: row-reverse; gap: 0.5rem}
    @media (min-width: 641px) {[data-testid="stHorizontalBlock"]:has(#price) .st-key-peers_switch {position: relative; top: 0.5rem}}  /* level with the heading, whose box is cut by 1rem below */
    /* While scrolling, the comparison bar stays under the header, and the tabs under the bar. */
    :root {--bar: 3.5rem}
    [data-testid="stLayoutWrapper"]:has(> .st-key-risk_bar), [data-testid="stTabs"] [role="tablist"] {position: sticky; top: 3.75rem; z-index: 100;
        background: light-dark(#fdf8ef, #1a1110) var(--paper); background-blend-mode: multiply}
    [data-testid="stTabs"] [role="tablist"] {top: calc(3.75rem + var(--bar)); z-index: 99}
    [data-testid="stTabs"] {min-height: calc(100vh - 3.75rem - var(--bar))}  /* a short tab must not pull the page down */
    .st-key-risk_bar {min-height: var(--bar); flex-wrap: nowrap}
    .st-key-risk_bar h2 {padding: 0}
    .st-key-risk_bar [data-testid="stMarkdownContainer"]:has(h2) {margin: 0}
    .st-key-risk_bar [data-testid="stButtonGroup"] {display: flex; align-items: center; gap: 0.75rem}
    .st-key-risk_bar [data-testid="stButtonGroup"] label {margin: 0; min-height: 0}
    .st-key-risk_bar [role="radiogroup"] {flex-wrap: nowrap; overflow-x: auto}
    @media (max-width: 640px) {
        :root {--bar: 5rem}
        .st-key-risk_bar {flex-direction: column; align-items: start; justify-content: center; gap: 0.4rem}
        .st-key-risk_bar label {display: none}
    }
    .st-key-download {position: fixed; top: 0.6rem; right: 4rem; width: auto; z-index: 999990}
    /* Online, Streamlit puts Fork and GitHub there too, and for the owner four buttons. */
    .stApp:has([data-testid="stToolbarActionButton"]) .st-key-download {right: 9.5rem}
    .stApp:has([data-testid="stToolbarActionButton"]:nth-of-type(3)) .st-key-download {right: 15rem}
    @media (max-width: 640px) {.stApp:has([data-testid="stToolbarActionButton"]:nth-of-type(3)) .st-key-download p {font-size: 0}}
    [data-testid="stMultiSelect"] [data-tag] {background-color: #945708}
    [data-testid="stMultiSelect"] [data-tag][aria-label^="Nifty"] {background-color: #6e635a}
</style>""".replace("PICTURE", PICTURE).replace("PAPER", PAPER))


# ---------- Reading from storage. "version" is the last update time, so an update clears the cache.

@st.cache_data
def load_universe(version):
    return store.read_table("SELECT * FROM universe ORDER BY symbol")


@st.cache_data
def load_companies(version):
    """Companies with stored results. The online copy stores none, and lists its Nifty 500 companies instead."""
    stored = store.read_table("SELECT company FROM group_metrics ORDER BY company")["company"].tolist()
    return stored or store.read_table("SELECT symbol FROM index_members WHERE symbol IN (SELECT symbol FROM prices) "
                                      "ORDER BY symbol")["symbol"].tolist()


@st.cache_data
def load_saved_peers(company, version):
    return store.read_table("SELECT * FROM peers WHERE company = ? ORDER BY rank", [company])


@st.cache_data(max_entries=200)
def load_group(company, version):
    return store.load_group(company)


@st.cache_data(max_entries=50)
def load_prices(symbols, version):
    return demergers.adjust(store.load_prices([*symbols, store.NIFTY]))


@st.cache_data(max_entries=50)
def analyse_choice(company, peers, start, end, base, version):
    return analyse(load_prices((company, *with_base(peers, base)), version), company, peers, start, end, base)


@st.cache_data(max_entries=50)
def load_returns(company, peers, start, end, base, version):
    """The same cleaned daily returns that analyse() uses."""
    together = with_base(peers, base)
    return daily_returns(clean_prices(load_prices((company, *together), version), company, together, start, end)[0])


@st.cache_data(max_entries=50)
def compare_choice(company, peers, calm, stress, weights, version):
    return regimes.compare(load_prices((company, *peers), version), company, peers, calm, stress, dict(weights))


@st.cache_data(max_entries=50)
def later_fall(company, peers, version):
    return regimes.later_fall(load_prices((company, *peers), version), company, peers)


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


def note(text):
    """A side remark, marked with a star."""
    st.caption(rf"\* {text}")


def cards(count):
    """A row of equal cards that wraps onto more rows on a small screen."""
    return st.grid(count, min_column_width=150)


def show(figure, height, alt):
    figure.update_layout(height=height, margin=dict(l=0, r=0, t=30, b=0),
                         legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))
    st.plotly_chart(figure, config={"displayModeBar": False}, alt=alt)


def day_ticks(dates):
    """With only two days on the chart, label those days; otherwise the axis would show hours."""
    return dict(tickvals=list(dates), tickformat="%d %b %Y") if len(dates) == 2 else {}


def scatter_with_line(market, stock, slope, company, base):
    """One dot per day, and the regression line through them."""
    ends = [market.min(), market.max()]
    fitted = [stock.mean() + slope * (end - market.mean()) for end in ends]  # the line always passes through the averages
    figure = go.Figure(go.Scatter(
        x=market * 100, y=stock * 100, mode="markers", name="One day", marker=dict(color=TEAL, size=6, opacity=0.35),
        customdata=market.index.strftime("%d %b %Y"),
        hovertemplate="%{customdata}<br>" + base + " %{x:.1f}%, " + company + " %{y:.1f}%<extra></extra>"))
    figure.add_scatter(x=[end * 100 for end in ends], y=[value * 100 for value in fitted], mode="lines",
                       name=f"Regression line: slope {slope:.2f} (beta)", line=dict(color=GREY, width=3), hoverinfo="skip")
    figure.update_xaxes(title=f"{base}, move in a day", ticksuffix="%")
    figure.update_yaxes(title=f"{company}, move in a day", ticksuffix="%")
    show(figure, 400, f"Daily moves of {company} against {base}; the regression line has a slope of {slope:.2f}")


def line_chart(dates, lines, height=340, value_format=",.0f", unit="", alt=""):
    figure = go.Figure()
    for (name, (values, colour)), dash in zip(lines.items(), DASHES):
        figure.add_scatter(x=dates, y=values, name=name, mode="lines", line=dict(color=colour, width=3 if colour == TEAL else 2, dash=dash),
                           hovertemplate="%{y:" + value_format + "}" + unit)
    figure.update_layout(hovermode="x unified", showlegend=len(lines) > 1)
    figure.update_xaxes(hoverformat="%d %b %Y", **day_ticks(dates))
    figure.update_yaxes(ticksuffix=unit)
    show(figure, height, alt)


def heatmap(matrix, names, alt, colour_bar=True, first_is_special=True):
    small = len(names) <= 11
    figure = go.Figure(go.Heatmap(
        z=matrix, x=names, y=names, zmin=-1, zmax=1, colorscale=CORRELATION_COLOURS, xgap=2 if small else 1, ygap=2 if small else 1,
        texttemplate="%{z:.2f}" if small else None, showscale=colour_bar,
        # many names need the whole width, above all on a phone, so the colour bar goes on top
        colorbar=dict(title="Correlation", thickness=12, **({} if small else dict(orientation="h", y=1, yanchor="bottom"))),
        hovertemplate="%{y} and %{x}: %{z:.2f}<extra></extra>"))
    figure.update_yaxes(autorange="reversed", **axis_names(names))
    figure.update_xaxes(tickangle=-45, **axis_names(names))
    if first_is_special:  # a teal box around the row of the company
        figure.add_shape(type="rect", x0=-0.5, x1=len(names) - 0.5, y0=-0.5, y1=0.5, line=dict(color=TEAL, width=3))
    show(figure, 160 + 26 * max(len(names), 8), alt)


def axis_names(symbols):
    """For a chart's axis: the company's name in bold."""
    return dict(tickvals=list(symbols), ticktext=[f"<b>{symbol}</b>" if symbol == company else symbol for symbol in symbols])


def name_box(name):
    # No colour for the letters: the page does not run again when the theme changes, so they could vanish.
    if name.endswith(tuple(STRATEGIES.values())):  # a mix is neither the company nor a peer
        return ""
    if name == company:
        return f"background-color: {TEAL_BOX}; font-weight: bold"
    return f"background-color: {GREY_BOX if name in INDICES.values() else OCHRE_BOX}"


def return_box(value):
    """Green for a gain, red for a loss. The colour is deepest from 50% on."""
    colour = "0, 168, 136" if value >= 0 else "236, 70, 71"
    return f"background-color: rgba({colour}, {0.12 + 0.4 * min(abs(value) / 0.5, 1):.2f}); font-weight: bold"


def show_returns(table, returns):
    """A table with one row for each line of the chart. Its first column shows the returns."""
    shown = table.rename_axis("Name").reset_index()
    styles = pd.DataFrame("", index=shown.index, columns=shown.columns)
    styles.loc[shown["Name"] == company] = name_box(company)
    styles["Name"] = [name_box(name) for name in shown["Name"]]
    styles[table.columns[0]] = [return_box(value) for value in returns]
    st.table(shown.style.apply(lambda _: styles, axis=None), hide_index=True)


def colour_key():
    st.markdown(f":blue-background[{company}] :gray-background[Indices]{' :orange-background[Peers]' if peers else ''}")


def peer_colours(table):
    """Teal for the row of the chosen company, which is the first, and red for the falls: the deeper, the redder."""
    styles = pd.DataFrame("", index=table.index, columns=table.columns)
    styles.iloc[0] = f"font-weight: bold; background-color: {TEAL_BOX}"
    styles["Symbol"] = table["Symbol"].map(name_box)
    for column in ("Biggest fall", "From peak"):
        # The same scale for every company, so a colour means the same fall on every page.
        styles[column] = [f"background-color: rgba(236, 70, 71, {-fall / 100 * 0.8:.3f})" for fall in table[column]]
    styles.loc[0, ["Biggest fall", "From peak"]] += "; font-weight: bold"
    return styles


def big_move_texts(moves):
    return [f"{symbol} jumps {explain.pct(move, 0)} from one price to the next on {day}. If this is a data error "
            "at Yahoo or a demerger, it is not a real gain or loss, and it distorts the numbers here."
            for symbol, day, move in moves]


def warn_about(texts):
    for text in texts:
        st.warning(text, icon=":material/warning:")


def remember(key, default):
    """Keep an input's value when it moves between the landing page and the results page."""
    st.session_state[key] = st.session_state.get(key, default)
    return key


def pick_window(label, key, value, first, last, help_text, **look):
    """A date range input. Streamlit returns one date while the user is still choosing the second."""
    chosen = st.date_input(label, min_value=first, max_value=last, help=help_text, key=remember(key, as_dates(value)), **look)
    if len(chosen) == 2:
        st.session_state[f"{key}_used"] = str(chosen[0]), str(chosen[1])
    else:  # stopping here would make Streamlit forget every choice further down the page
        st.info("Now pick the end date. Until then, the page keeps the dates it had.")
    return st.session_state.get(f"{key}_used", value)


def as_dates(window):
    return tuple(date.fromisoformat(day) for day in window)


def set_dates(start, end):
    st.session_state["dates"] = as_dates((start, end))
    chart_follows_dates()


def offer_usual_dates(place, chosen):
    if chosen != default_dates:
        place.button("Back to the last 5 years", icon=":material/undo:", type="tertiary", on_click=set_dates, args=default_dates)


def set_windows(calm, stress):
    st.session_state["calm"], st.session_state["stress"] = as_dates(calm), as_dates(stress)


def use_peers(key):
    """Take the peers chosen inside a tab, as if they were chosen above the price chart."""
    st.session_state["peers_on"], st.session_state[f"peers_{company}"] = True, st.session_state[key]


def chart_follows_dates():
    st.session_state["period"] = ALL_DATES


def open_page(results):
    st.session_state["opened"] = results


@st.dialog("Preview", width="medium")
def preview(blocks, peers, subject, file_name):
    boxes = {**{name: PDF_BOXES["index"] for name in INDICES.values()}, **{peer: PDF_BOXES["peer"] for peer in peers},
             subject: PDF_BOXES["company"]}
    pdf = make_pdf(blocks, f"Risk Tool. {DISCLAIMER}", boxes, subject)
    st.download_button("Download", pdf, file_name=file_name, mime="application/pdf",
                       icon=":material/download:", type="primary", on_click="ignore")
    with st.container(height=600):
        st.image(page_images(pdf), width="stretch")


def pdf_button():
    with st.container(key="download"):  # beside the three dots; Streamlit does not allow own items inside that menu
        return st.button("Download PDF", icon=":material/download:", key="open_pdf")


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


def short_name(symbol):
    """An index by its name, a company by its symbol."""
    return INDICES.get(symbol, symbol)


def label(symbol):
    return INDICES.get(symbol) or f"{symbol} · {names.get(symbol, symbol)}"


# ---------- Inputs: on the landing page, and again on the results page (dates and peers around the chart, the rest in the sidebar)

def choose_company():
    return st.selectbox("Company", companies, index=None, format_func=label, filter_mode="contains",
                        key=remember("company", None), placeholder="Type a company name or symbol",
                        help=f"Type a name or symbol. {len(companies):,} NSE companies are here.")


def switch_peers():
    with st.container(horizontal=True, horizontal_alignment="right", key="peers_switch"):
        return st.toggle("Compare with peers", key=remember("peers_on", False),
                         help="Adds companies of the same industry and similar size. Off: only the Nifty is compared.")


def peer_options(company):
    """(all companies to choose from, the suggested ones)"""
    suggested, _ = suggest_peers(company, lambda symbol: load_saved_peers(symbol, version), universe)
    suggested = [s for s in suggested if s in names]
    # The list opens with the suggested peers, then its other peers and its industry (nearest in size first),
    # then everyone else.
    other_peers = [s for s in nearest_first(company, load_saved_peers(company, version), universe) if s in names]
    return tidy_selection(company, [*suggested, *other_peers, *industry_peers(company, universe, limit=None), *symbols]), suggested


def choose_peers(company, place=st, **look):
    in_order, suggested = peer_options(company)
    chosen = place.multiselect(
        "Peers", in_order, format_func=label, placeholder="Type to add a company",
        key=remember(f"peers_{company}", suggested),
        wrap=False, filter_mode="contains", select_all=False, **look,  # so pressing Enter adds one company, not every match
        help="Suggested: companies within 10% of its market cap (or the three nearest in size, if fewer are) and the market leader. The list shows its other peers first; type a name to find any company. Press × to remove.")
    return tidy_selection(company, chosen)


def choose_dates(**look):
    return pick_window("Date range", "dates", default_dates, FIRST_DAY, date.fromisoformat(last_price),
                       "Used for every number and chart on the page. Only calm versus crisis has its own dates.",
                       on_change=chart_follows_dates, **look)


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
                                help="What a very safe investment pays. Used only for alpha and the Sharpe ratio.") / 100
    return stress, calm, risk_free


def open_list():
    """Put the stocks of the chosen file into the inputs."""
    st.session_state["list_message"] = None
    if not (file := st.session_state["list_file"]):
        return
    try:
        found, unused = holdings.read_list(file, set(companies))
    except ValueError as error:
        st.session_state["list_message"] = str(error)
        return
    if found:
        st.session_state["holdings"] = list(found)
        for symbol, count in found.items():
            st.session_state[f"shares_{symbol}"] = count
    if unused or not found:
        names_unused = ", ".join(unused[:10]) + (" and more" if len(unused) > 10 else "")
        st.session_state["list_message"] = (f"{len(found)} {'stock' if len(found) == 1 else 'stocks'} read. " + (
            f"Not used, because the stock is not in this app or the number of shares is not a whole number above 0: {names_unused}." if unused else ""))


def choose_holdings():
    """The stocks of an own portfolio, and how many shares of each."""
    chosen = st.multiselect("Your stocks", companies, format_func=label, key=remember("holdings", []),
                            placeholder="Type to add a company", filter_mode="contains", select_all=False,
                            help=f"Only companies on the NSE: {len(companies):,} are here. Not mutual funds, gold or deposits.")
    if chosen:
        raw = load_prices(tuple(chosen), version)
        prices, worth = holdings.today(raw, dict.fromkeys(chosen, 1)), holdings.today(raw, shares_held())
        # Lines that belong together are one element: Streamlit puts a wide gap between two.
        grid = st.grid(3, min_column_width=130)
        for symbol in chosen:
            with grid.cell():
                st.number_input(f"{symbol}: shares", min_value=0, step=1, value=None, placeholder="Number",
                                key=remember(f"shares_{symbol}", None))
                facts = [f"Price: {explain.rupees(prices[symbol], 2)}"] if symbol in prices else []
                if symbol in worth:
                    facts.append(f"Worth {explain.rupees(worth[symbol])}: **{explain.pct(worth[symbol] / worth.sum())}** of your money")
                st.caption("  \n".join(facts))
    with st.container(horizontal=True):
        if held := shares_held():
            st.download_button("Save my list", pd.DataFrame(held.items(), columns=["symbol", "shares"]).to_csv(index=False),
                               file_name="my-portfolio.csv", mime="text/csv", icon=":material/save:", on_click="ignore")
        with st.popover("Open a saved list", icon=":material/folder_open:"):
            st.file_uploader("A CSV file with the columns symbol and shares", type="csv", key="list_file", on_change=open_list, max_upload_size=1,
                             help="A file saved here, or any CSV with these two columns. It replaces the stocks in your list. The file is not stored.")
    if message := st.session_state.get("list_message"):
        st.warning(message, icon=":material/warning:")
    if chosen:
        note(f"Prices are the closing prices of {explain.long_date(date.fromisoformat(last_price))}, not live. "
             "Share of your money = shares × price ÷ the total of all your stocks.  \n"
             "\\* Your list is not saved anywhere: it is gone when you close or reload this page. Save it as a file to use it again.")


def shares_held():
    """{symbol: shares} for the stocks whose number is filled in."""
    counts = {symbol: st.session_state.get(f"shares_{symbol}") for symbol in st.session_state.get("holdings", [])}
    return {symbol: count for symbol, count in counts.items() if count}


# ---------- Page 1: the landing page

mode = st.session_state.get("mode", ONE)
# Streamlit forgets an input that is not on the page. Keep both choices when the user switches between them.
for key in [key for key in st.session_state if key in ("mode", "company", "holdings", "own_indices") or str(key).startswith("shares_")]:
    st.session_state[key] = st.session_state[key]

if not (st.session_state.get("opened") and (shares_held() if mode == OWN else st.session_state.get("company"))):
    open_page(False)  # if the company was cleared on the results page, wait for Analyse again
    with st.container(key="banner_start"):
        st.title("Risk Tool")
        st.markdown("How risky is an Indian stock next to its peers, and how closely do they move together? "
                    "Choose a company to see its price since listing, its risk, and how it compares, or put in your own portfolio.")
        left, right = st.columns([2, 3])
    with left.container(border=True, key="start_form"):
        mode = st.segmented_control("What to look at", [ONE, OWN], required=True, key=remember("mode", ONE),
                                    label_visibility="collapsed", width="stretch")
        company = None
        if mode == OWN:
            choose_holdings()
        else:
            company = choose_company()
        if company:
            dates_place, peers_place = st.columns(2)  # beside each other, so switching peers on moves nothing
            with peers_place:
                if switch_peers():
                    choose_peers(company, label_visibility="collapsed")  # the switch above it is its label
            with dates_place:
                choose_dates()
            choose_crisis()
        ready = shares_held() if mode == OWN else company
        st.button(f"Analyse {'my portfolio' if mode == OWN else company or ''}", type="primary", disabled=not ready, icon=":material/monitoring:",
                  width="stretch", on_click=open_page, args=[True])
    with right.container(key="picture", height="stretch"):
        st.empty()  # the picture comes from the style above; a container with nothing in it is not drawn
    with st.container(key="foot"):
        note(f"Latest price: {last_price}. {DISCLAIMER}")
    # A browser remembers an opened sidebar for good, over the "collapsed" setting above. Forget it, so it starts closed.
    st.html("""<script>
        Object.keys(localStorage).filter(key => key.startsWith("stSidebarCollapsed")).forEach(key => localStorage.removeItem(key))
    </script>""", unsafe_allow_javascript=True)
    st.stop()

# ---------- Page 2, for an own portfolio

def fall_table(periods):
    """One row for each period. periods: {name: from holdings.falls, with the money it covers}."""
    return pd.DataFrame({
        YOURS: [explain.dated_fall(each["fall"], each["dates"]) for each in periods.values()],
        "On today's money": [explain.rupees(each["fall"] * each["money"]) for each in periods.values()],
        "Nifty 50": [explain.dated_fall(each["nifty"], each["nifty_dates"]) for each in periods.values()],
        "Yours while the Nifty 50 fell": [f"{each['with_nifty']:+.1%}" for each in periods.values()]}, index=list(periods))


if mode == OWN:
    company, peers = YOURS, []  # the subject of this page: teal, and bold in tables
    shares = shares_held()
    raw = load_prices(tuple(shares), version)
    values = holdings.today(raw, shares)  # never cached: what someone owns stays in their own session
    total = values.sum()
    with st.sidebar:
        st.button("Start page", icon=":material/arrow_back:", on_click=open_page, args=[False])
        st.header("Guide")
        with st.expander(OWN, type="compact"):
            st.markdown(OWN_GUIDE)
        with st.container(key="method"), st.expander("Method and notes", icon=":material/menu_book:", type="compact"):
            st.markdown(OWN_METHOD)
    with st.container(key="banner_results"):
        st.title("Risk Tool")
        st.header(YOURS)
        worth_text = (f"{len(values)} {'stock' if len(values) == 1 else 'stocks'} worth **{explain.rupees(total)}** at the closing prices of "
                      f"{explain.long_date(date.fromisoformat(last_price))}.")
        st.markdown(worth_text)
    with st.expander("Change stocks or shares", icon=":material/edit:"):
        choose_holdings()
    if empty := [symbol for symbol in st.session_state["holdings"] if symbol not in shares]:
        st.info(f"Not counted yet, because the number of shares is missing: {', '.join(empty)}.", icon=":material/info:")
    left, right = st.columns(2)
    with left:
        dates = choose_dates()
    offer_usual_dates(left, dates)
    others = right.multiselect("Compare with indices", list(INDICES), format_func=label, max_selections=len(OWN_INDEX_COLOURS),
                               key=remember("own_indices", [store.NIFTY, "^CRSLDX"]), placeholder="Nifty 50, Nifty Bank…",
                               select_all=False, filter_mode="contains",
                               help=f"Up to {len(OWN_INDEX_COLOURS)}, shown in section 4. The cards always use the Nifty 50, as the whole market.")

    result = holdings.analyse(raw, values, *dates)
    skipped = result["skipped"]
    left_out_text = ""
    if skipped:
        left_out_text = (f"**{explain.pct(values[list(skipped)].sum() / total, 0)} of your money is not in the risk numbers below.** "
                         + " ".join(f"{symbol}: {why}." for symbol, why in skipped.items()))
        st.warning(left_out_text, icon=":material/warning:")
        can_join = [day for day in late_starts(skipped).values() if sum(used >= day for used in result["dates"]) > MIN_DAYS]
        if can_join:
            st.button(f"Start the dates from {explain.long_date(date.fromisoformat(max(can_join)))}", icon=":material/event_repeat:",
                      on_click=set_dates, args=[max(can_join), dates[1]],
                      help="Brings in the stocks that are newer than the dates above. All numbers then cover fewer days.")
    if "error" in result:
        st.error(result["error"], icon=":material/error:")
        note(DISCLAIMER)
        st.stop()

    money, table = result["covered"], result["table"].sort_values("risk", ascending=False)
    used_text = (f"Dates actually used: **{result['dates'][0]} to {result['dates'][-1]}** ({result['days']:,} daily returns). "
                 f"Data last updated {version}. Today's split of your money is used on all past days.")
    note(used_text)
    warnings = big_move_texts(result["big_moves"])
    warn_about(warnings)
    source_text = explain.risk_source(table)
    st.info(source_text, icon=":material/lightbulb:")
    limit, average_bad = result["bad_day"]
    main_numbers = [
        ("Yearly swing (standard deviation)", explain.pct(result["swing"]),
         f"The size of normal swings over a year: about {explain.rupees(result['swing'] * money)}. Nifty 50: {explain.pct(result['nifty_swing'])}."),
        ("A bad day (1 day in 20)", explain.rupees(limit * money),
         f"On 1 day in 20 it moved by {explain.pct(limit)} or worse, and by {explain.pct(average_bad)} on the average of those days. "
         f"Nifty 50: {explain.pct(result['nifty_bad_day'][0])}."),
        ("Biggest fall (maximum drawdown)", explain.pct(result["falls"]["fall"]),
         f"From a peak to the lowest value after it: {explain.rupees(result['falls']['fall'] * money)} on today's money. "
         f"Nifty 50: {explain.pct(result['falls']['nifty'])}."),
        ("Beta to the Nifty 50", f"{result['beta']:.2f}", "Its average move, in %, when the Nifty 50 moves 1%.")]
    row = cards(4)
    for card in main_numbers:
        number(row, *card)

    st.header("1. Where does the risk come from?")
    figure = go.Figure()
    for column, name, colour in [("money", "Share of your money", PEER_BAR), ("risk", "Share of the risk", TEAL)]:
        figure.add_bar(y=table.index, x=table[column] * 100, name=name, orientation="h", marker=dict(color=colour, cornerradius=4),
                       texttemplate="%{x:.0f}%", textposition="outside", cliponaxis=False, hovertemplate="%{y}: %{x:.1f}%")
    figure.update_layout(bargap=0.4, bargroupgap=0.15)
    figure.update_yaxes(autorange="reversed", showgrid=False)  # the most risk on top
    figure.update_xaxes(ticksuffix="%", range=[min(0, table["risk"].min() * 120), table[["money", "risk"]].max().max() * 112])
    show(figure, 90 + 70 * len(table), source_text.replace("*", ""))
    holdings_table = pd.DataFrame({
        "Symbol": table.index, "Shares": [f"{shares[symbol]:,}" for symbol in table.index],
        "Price": [explain.rupees(values[symbol] / shares[symbol], 2) for symbol in table.index],
        "Worth today": [explain.rupees(values[symbol]) for symbol in table.index],
        "Share of money": table["money"].map(explain.pct), "Share of risk": table["risk"].map(explain.pct),
        "Yearly swing": table["swing"].map(explain.pct), "Beta": table["beta"].map("{:.2f}".format)}).reset_index(drop=True)
    st.dataframe(holdings_table.style.map(name_box, subset=["Symbol"]), hide_index=True)
    RISK_NOTE = ("Share of money: shares × price, divided by the total of the stocks in this table. "
                 + (f"Without {', '.join(skipped)}, so it is higher than the share of all your money. " if skipped else "")
                 + "Share of risk: how much of the portfolio's swings each stock brings. Above its share of money: riskier than its size. "
                 "Below zero: it tends to rise when the others fall, so it softens them.")
    note(RISK_NOTE)

    st.header("2. Is too much in one place?")
    place_blocks = []
    for column, title in [("sector", "Sector"), ("industry", "Industry")]:
        place = universe.set_index("symbol")[column].reindex(values.index).fillna("").replace("", "Not known")
        split = values.groupby(place).sum().sort_values(ascending=False)
        place_blocks += [
            ("text", f"The biggest {column} is **{split.index[0]}**: **{explain.pct(split.iloc[0] / total, 0)}** of your money."),
            ("table", pd.DataFrame({title: split.index, "Stocks": [", ".join(values.index[place == name]) for name in split.index],
                                    "Share of money": [explain.pct(each / total) for each in split]}))]
    for kind, block in place_blocks:
        if kind == "text":
            st.markdown(block)
        else:
            st.table(block, hide_index=True)
    PLACE_NOTE = ("A sector is a wide group and an industry is a narrow part of it: a bank and an insurer are two industries in one sector. "
                  "Stocks of one sector often fall together; the correlation shows how much yours do. Both names come from Yahoo.")
    note(PLACE_NOTE)

    together_texts = []
    if result["average"] is not None:
        st.header("3. Do they fall together?")
        together_texts = [f"The average correlation is **{result['average']:.2f}**: {explain.togetherness(result['average'])}.",
                          explain.diversification(result["risk"])]
        for each in together_texts:
            st.markdown(each)
        heatmap(result["correlation"].to_numpy(), result["members"], f"Correlation heatmap, average {result['average']:.2f}",
                first_is_special=False)

    st.header("4. Next to the indices")
    crash = holdings.crash(raw, values)
    beside, index_curves, no_prices = holdings.against(load_prices(tuple(s for s in others if s != store.NIFTY), version), result, crash,
                                                       {symbol: INDICES[symbol] for symbol in others})
    growth_lines = {YOURS: (result["curve"], TEAL),
                    **{name: (curve, colour) for (name, curve), colour in zip(index_curves.items(), OWN_INDEX_COLOURS)}}
    line_chart(result["dates"], growth_lines, alt="From 100: " + ", ".join(f"{name} ends at {line.iloc[-1]:.0f}" for name, (line, _) in growth_lines.items()))
    if nearest := explain.nearest_index(beside):
        st.markdown(nearest)
    if no_prices:
        st.info(f"Not shown, because there are not enough prices in these dates: {', '.join(no_prices)}.", icon=":material/info:")
    plain = lambda value: "–" if pd.isna(value) else f"{value:.2f}"
    index_table = pd.DataFrame({
        "Name": beside.index, "Total return": beside["total_return"].map(explain.pct), "Yearly swing": beside["swing"].map(explain.pct),
        "A bad day": beside["bad_day"].map(explain.pct), "Biggest fall": beside["fall"].map(explain.pct),
        **({"Fall in Covid crash": ["–" if pd.isna(value) else explain.pct(value) for value in beside["crash"]]} if crash else {}),
        "Your beta to it": beside["beta"].map(plain),
        "Correlation with yours": beside["correlation"].map(plain)}).reset_index(drop=True)
    st.dataframe(index_table.style.map(name_box, subset=["Name"]), hide_index=True)
    INDEX_NOTE = ("All lines start at 100 and cover the same days. Dividends count for your stocks but not for the indices, which lifts your line by "
                  "about 1% a year. People often buy a stock after it did well, which flatters it too.")
    note(INDEX_NOTE)

    st.header("5. How far did it fall?")
    periods = {"In the dates above": {**result["falls"], "money": money}}
    crash_text = "None of these stocks has enough prices in the Covid crash of 2020, so that is not shown."
    if crash:
        periods["Covid crash, Feb to Apr 2020"] = {**crash, "money": crash["covered"] * total}
        missing = [symbol for symbol in values.index if symbol not in crash["members"]]
        crash_text = (f"The Covid row covers only {explain.pct(crash['covered'], 0)} of your money: {', '.join(missing)} had too few prices then."
                      if missing else "")
    falls_shown = fall_table(periods)
    st.table(falls_shown)
    FALL_NOTE = ("Each fall has its own dates, from the highest close to the lowest after it. The last column uses the "
                 "Nifty's dates for your portfolio too; + means it rose. This is what today's split would have gone through, not what you really "
                 "earned or lost.")
    if crash_text:
        st.info(crash_text, icon=":material/info:")
    note(FALL_NOTE)

    st.header("6. What if you change it?")
    st.markdown("Buy, sell or add one or more stocks here, only to see what it does to the risk. Your list stays as it is.")
    chosen = st.multiselect("Stocks to change", [*values.index, *(symbol for symbol in companies if symbol not in values.index)],
                            format_func=label, filter_mode="contains", select_all=False, placeholder="Yours, or new ones", key="change_stocks")
    change_blocks = []
    if chosen:
        change_raw = load_prices(tuple(sorted({*shares, *chosen})), version)
        prices_now = holdings.today(change_raw, dict.fromkeys(chosen, 1))
        changed, grid = {}, st.grid(3, min_column_width=130)
        for symbol in chosen:
            held = shares.get(symbol, 0)
            with grid.cell():
                # The key holds the old number, so that the box starts again when your list changes.
                count = st.number_input(f"{symbol}: shares after", min_value=0, step=1, value=held or None, placeholder="Number",
                                        key=f"change_{symbol}_{held}")
                st.caption(f"Now {held:,}" + (f". Price: {explain.rupees(prices_now[symbol], 2)}" if symbol in prices_now else ""))
            if count is not None and count != held:
                changed[symbol] = count
        if not changed:
            note("Type how many shares you would have after the change. 0 means you sell all of them.")
        else:
            new_shares = {symbol: number for symbol, number in {**shares, **changed}.items() if number}
            new_values = holdings.today(change_raw, new_shares)
            before, after, unusable = holdings.before_and_after(change_raw, values, new_values, *dates)
            if unmeasured := [f"{symbol}: {unusable[symbol]}" for symbol in changed if symbol in unusable]:
                st.warning(f"This change cannot be measured in these dates. {'; '.join(unmeasured)}.", icon=":material/warning:")
            elif before is None or "error" in before or "error" in after:
                st.warning("Nothing is left to measure after this change: no other stock has enough prices in these dates.", icon=":material/warning:")
            else:
                change_text = (", ".join(f"**{symbol}** from {shares.get(symbol, 0):,} to {count:,} shares" for symbol, count in changed.items()) + ". "
                               + explain.change_effect(before["swing"], after["swing"]))
                st.info(change_text, icon=":material/compare_arrows:")
                change_table = pd.DataFrame({name: {
                    "Worth today": explain.rupees(each["covered"]),
                    "Yearly swing": explain.pct(each["swing"]),
                    "A bad day (1 day in 20)": f"{explain.pct(each['bad_day'][0])} ({explain.rupees(each['bad_day'][0] * each['covered'])})",
                    "Biggest fall": explain.pct(each["falls"]["fall"]),
                    "Beta to the Nifty 50": f"{each['beta']:.2f}",
                    "Average correlation": "Only one stock" if each["average"] is None else f"{each['average']:.2f}",
                    "Most risk comes from": f"{each['table']['risk'].idxmax()} ({explain.pct(each['table']['risk'].max(), 0)})",
                } for name, each in [("Now", before), ("After the change", after)]})
                st.table(change_table)
                CHANGE_NOTE = (f"Both columns use the same days, {before['dates'][0]} to {before['dates'][-1]}"
                               + (f", and leave out {', '.join(unusable)}" if unusable else "") + ". "
                               "If you buy for more than you sell, the rest is new money; if you sell for more, the rest leaves the portfolio. "
                               "So compare the % first and the ₹ second. "
                               "Less risk does not make a better portfolio: this says nothing about future gains.")
                note(CHANGE_NOTE)
                change_blocks = [("heading", "6. What if you change it?"), ("text", change_text),
                                 ("table", change_table.rename_axis("Number").reset_index()), ("note", CHANGE_NOTE)]
    note(DISCLAIMER)

    if pdf_button():
        preview([
            ("title", YOURS), ("text", worth_text), ("note", used_text.replace("*", "")),
            *([("text", left_out_text)] if skipped else []), ("heading", "The main numbers"), ("text", source_text),
            ("table", pd.DataFrame(main_numbers, columns=["Number", "Value", "What it is"])), *(("note", text) for text in warnings),
            ("heading", "1. Where does the risk come from?"), ("table", holdings_table), ("note", RISK_NOTE),
            ("heading", "2. Is too much in one place?"), *place_blocks, ("note", PLACE_NOTE),
            *([("heading", "3. Do they fall together?"), *(("text", text) for text in together_texts),
               ("heatmap", (result["correlation"].to_numpy(), result["members"], CORRELATION_COLOURS))] if together_texts else []),
            ("heading", "4. Next to the indices"), ("lines", (result["dates"], growth_lines)), *([("text", nearest)] if nearest else []),
            ("table", index_table), ("note", INDEX_NOTE), ("heading", "5. How far did it fall?"),
            ("table", falls_shown.rename_axis("Period").reset_index()), *([("note", crash_text)] if crash_text else []), ("note", FALL_NOTE), *change_blocks,
            ("new_page", None), ("heading", "Guide: what each number means"), ("text", OWN_GUIDE),
            ("heading", "Method and notes"), ("text", OWN_METHOD)], values.index, YOURS, f"my-portfolio-risk-{result['dates'][-1]}.pdf")
    st.stop()

# ---------- Page 2: the results

with st.sidebar:
    st.button("Start page", icon=":material/arrow_back:", on_click=open_page, args=[False])
    st.header("Choose what to compare")
    company = choose_company()
    with st.expander("Crisis comparison and risk-free rate", icon=":material/tune:", type="compact"):
        stress, calm, risk_free = choose_crisis()
crisis_on = stress is not None
saved_peers = load_saved_peers(company, version)
facts = universe.set_index("symbol").loc[company].astype(object).fillna("")  # so a missing fact is left out

overview = explain.about(load_about().get(company), facts["industry"], facts["market_cap_cr"], facts["listed_on"])
with st.container(key="banner_results"):
    st.title("Risk Tool")
    st.header(names[company])
    for line in [*overview[-1:], *overview[:-1]]:  # the industry, size and listing date, then what the company does
        st.markdown(line)


# ---------- Price since listing, and comparison with peers and indices

def price_chart(history, kind):
    """One company's own price, as candles or as a line."""
    if kind == "Candles":
        figure = go.Figure(go.Candlestick(
            x=history.index, open=history["Open"], high=history["High"], low=history["Low"], close=history["Close"],
            increasing=dict(line=dict(color=GREEN, width=1), fillcolor=GREEN),
            decreasing=dict(line=dict(color=RED, width=1), fillcolor=RED), name=company))
        figure.update_layout(xaxis_rangeslider_visible=False, showlegend=False, hovermode="x")
        figure.update_xaxes(**day_ticks(history.index))
        figure.update_yaxes(tickprefix="₹", tickformat=",")
        show(figure, 420, f"Candlestick chart of {company}, latest close ₹{history['Close'].iloc[-1]:,.2f}")
    else:
        line_chart(history.index, {company: (history["Close"], TEAL)}, 420, ",.2f", alt=f"Closing price of {company}")


def one_day_caption(closes):
    """What the last trading day did. Only one price a day is saved, so there is nothing within the day to show."""
    note(f"{explain.long_date(closes.index[-1])}: closed at ₹{closes.iloc[-1]:,.2f}, "
         f"{explain.pct(closes.iloc[-1] / closes.iloc[-2] - 1, 2)} from the trading day before. "
         "Only one price a day is saved, so moves within a day are not shown.")


def compare_chart(others, peers, start, end):
    """The company and the chosen lines, all starting at 100."""
    prices = load_prices(tuple(s for s in dict.fromkeys([company, *others, *peers]) if s != store.NIFTY), version)
    gap = last_long_gap(prices, company, start, end)
    prices = prices.loc[gap[1] if gap else start:end]
    lines = pd.DataFrame({company: prices.get(company)})
    for symbol in others:
        lines[INDICES.get(symbol, symbol)] = prices.get(symbol)
    if priced := [peer for peer in peers if peer in prices and prices[peer].notna().any()]:
        lines[f"Peers (average of {len(priced)})"] = compare.peer_index(prices[priced])
    lines = lines.astype(float).dropna()
    one_day = period == "1D"
    lines = compare.from_100(lines.tail(2) if one_day else lines)
    if len(lines) < (2 if one_day else 20):
        st.info("These have fewer than 20 days of prices in common. Remove one, or choose a longer period.",
                icon=":material/info:")
        return
    grey, orange = iter(INDEX_COLOURS), iter(PEER_COLOURS)
    colours = {name: TEAL if name == company else next(grey) if name in INDICES.values() else
               OCHRE if name.startswith("Peers (") else next(orange) for name in lines}
    line_chart(lines.index, {name: (lines[name], colours[name]) for name in lines}, 420, ",.1f",
               alt=f"{', '.join(lines)} from a common start of 100")
    if one_day:  # one day's move cannot show risk, so only the return is shown
        table = pd.DataFrame({"total_return": lines.iloc[-1] / 100 - 1})
        st.markdown(explain.comparison(table, company))
        show_returns(pd.DataFrame({"Return in one day": table["total_return"].map(explain.pct)}), table["total_return"])
        note(f"From the close on {explain.long_date(lines.index[0])} to the close on "
             f"{explain.long_date(lines.index[1])}. Only one price a day is saved, so moves within a day are not shown.")
        return
    table = compare.comparison_table(lines, company)
    st.markdown(explain.comparison(table, company))
    show_returns(pd.DataFrame({
        "Total return": table["total_return"].map(explain.pct),
        f"Correlation with {company}": table["correlation"].map("{:.2f}".format)}), table["total_return"])
    note(f"All lines start at 100 on {explain.long_date(lines.index[0])}.")


left, right = st.columns(2, vertical_alignment="center")
key_place = left.empty()
with right:
    dates = choose_dates(label_visibility="collapsed")  # a change here changes the whole page
skipped_place = st.container(key="skipped", horizontal=True, horizontal_alignment="right")
offer_usual_dates(skipped_place, dates)
left, right = st.columns(2, vertical_alignment="center")
left.header("Price")
with right:
    peers_on = switch_peers()
row = st.columns(2)
peers = choose_peers(company, row[1]) if peers_on else []  # a change here changes the whole page
with key_place:
    colour_key()
others = row[0].multiselect(
    "Compare with an index or a peer", [*INDICES, *peers], format_func=label, max_selections=3, key=f"compare_{company}",
    default=[store.NIFTY, "^CRSLDX"],  # Nifty 50 and Nifty 500
    placeholder="Nifty 50, Nifty Bank, a peer…", select_all=False, filter_mode="contains",
    help="Up to three. Peers are the ones chosen in the box beside this.")
row = st.columns(2)
period = row[0].segmented_control("Period", [ALL_DATES, *PERIODS], required=True, key=remember("period", ALL_DATES),
                                  help="How much of the price to show, up to the last day of the date range. This changes only this chart.")
start, end = dates
if period != ALL_DATES:
    start = str((pd.Timestamp(end) - pd.DateOffset(**PERIODS[period])).date())
kind = row[1].segmented_control("Show as", ["Compare", "Candles", "Line"], default="Compare", required=True, key="kind")
if kind == "Compare" and (others or peers):
    compare_chart(others, peers, start, end)
elif kind == "Compare":
    st.info("Choose an index or a company above to compare with, or show the price as candles or a line.", icon=":material/info:")
else:
    history = load_candles(company, version)
    if history is None:
        closes = load_prices((company,), version).get(company, pd.Series(dtype=float)).dropna().loc[start:end]
        closes = closes.tail(2) if period == "1D" else closes
        line_chart(closes.index, {company: (closes, TEAL)}, 420, ",.2f", alt=f"Closing price of {company}")
        if period == "1D" and len(closes) == 2:
            one_day_caption(closes)
        note("No candles are saved for this company, so this is its closing price since 2019, with dividends added back.")
    else:
        first = history.index[0]
        errors = candles.price_errors(history)
        history = history[~errors]
        history = history.loc[start:end].tail(2) if period == "1D" else history.loc[start:end]
        if history.empty:
            st.info(f"{company} has no prices in these dates. Its first is {explain.long_date(first)}.", icon=":material/info:")
        else:
            split_off = demergers.between([company], str(history.index[0].date()), str(history.index[-1].date()))
            weekly = kind == "Candles" and len(history) > 260  # about a year; more daily candles are too thin to read
            price_chart(candles.weekly(history) if weekly else history, kind)
            if period == "1D" and len(history) == 2:
                one_day_caption(history["Close"])
            note(f"Prices since {explain.long_date(first)}, the first day Yahoo has."
                 f"{' Each candle is one week; choose 1Y or less for daily candles.' if weekly else ''}"
                 f"{' Green: the price rose. Red: it fell.' if kind == 'Candles' else ''}"
                 f"{''.join(f' The jump on {explain.long_date(date.fromisoformat(day))} is a demerger.' for _, day in split_off)}"
                 f"{f' Days left out because the price is clearly a mistake: {errors.sum()}.' if errors.any() else ''}")

# ---------- Results: stored ones for the suggested peers, a small recalculation for anything else

with st.container(key="risk_bar", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
    st.header("Risk comparison", width="content")
    base = st.segmented_control(
        "Compare the risk with", others or [store.NIFTY], format_func=short_name, default=(others or [store.NIFTY])[0], required=True,
        key=f"base_{company}_{'_'.join(others)}", width="content",  # a new choice in the box above starts again from its first item
        help="The items chosen in “Compare with an index or a peer”. The cards, the tabs and the PDF then measure against this one.")
with st.spinner("Loading results…"):
    stored = load_group(company, version)
    is_default = stored is not None and set(peers) == set(stored["peers"])
    if is_default and dates == default_dates and base == store.NIFTY:
        result = stored
    else:
        result = analyse_choice(company, tuple(peers), *dates, base, version)


if "error" in result:
    st.error(result["error"], icon=":material/error:")
    note(f"Data last updated {version}. Latest price: {last_price}.")
    note(DISCLAIMER)
    st.stop()

called = {**INDICES, **names}
skipped = result["skipped"]
if skipped:
    with skipped_place.popover(f":red-badge[:material/block: {len(skipped)} skipped, and why]", type="tertiary"):
        for item, why in skipped.items():
            st.markdown(f"**{called[item]}:** {why}")  # wraps, where a table would cut the reason off
        note("What is skipped is not in any risk number on this page.")
        # One press goes to the newest company that still leaves enough days to measure risk.
        starts = late_starts(skipped)
        can_join = {peer: day for peer, day in starts.items()
                    if sum(used >= day for used in result["dates"]) > MIN_DAYS}
        too_new = [called[peer] for peer in starts if peer not in can_join]
        if can_join:
            newest = max(can_join.values())
            st.button(f"Start the dates from {explain.long_date(date.fromisoformat(newest))}", icon=":material/event_repeat:",
                      on_click=set_dates, args=[newest, dates[1]],
                      help="The newest company that can be compared starts here.")
            note(f"This brings in {', '.join(called[peer] for peer in can_join)}. All numbers then cover only "
                 f"{sum(used >= newest for used in result['dates']):,} trading days instead of {len(result['dates']):,}.")
        if too_new:
            note(f"Still too new to measure: {', '.join(too_new)}. At least {MIN_DAYS + 1} days of prices are needed.")

members = result["members"]
stocks = pd.DataFrame(result["stocks"]).T.loc[members]
has_peers = len(members) > 1
average = average_correlation(result["correlation"]) if has_peers else None
me = stocks.loc[company]
note(f"Dates actually used: **{result['start']} to {result['end']}** ({result['days']:,} daily returns). "
     f"Data last updated {version}. Latest price: {last_price}.")

if result.get("base", store.NIFTY) != base:
    st.info(f"{short_name(base)} does not have enough prices in these dates, so the risk is compared with the Nifty 50.", icon=":material/info:")
    base = store.NIFTY
base_name = short_name(base)
the_base = f"the {base_name}" if base in INDICES else base_name  # inside a sentence
base_colour = GREY if base in INDICES else PEER_COLOURS[0]
base_curve = pd.Series(result["curves"]["nifty"])
base_std = result["market_std"] * TRADING_DAYS ** 0.5
base_return = base_curve.iloc[-1] / base_curve.iloc[0] - 1
sector = result["sector"]  # the peers without the base; empty if no other peer is left
headline = explain.headline(company, stocks) if has_peers else explain.headline_without_peers(
    company, me, base_return, base_std, bool(peers), the_base)
st.info(headline, icon=":material/lightbulb:")
main_numbers = [
    ("Yearly swing (standard deviation)", explain.pct(me["annual_std"]), f"The size of normal swings over a year. {base_name}: {explain.pct(base_std)}."),
    ("Biggest fall (maximum drawdown)", explain.pct(me["biggest_fall"]),
     f"From a peak to the lowest price after it, in these dates. {base_name}: {explain.pct(backtest.max_drawdown(base_curve))}."),
    ("Distance from the peak", explain.pct(me["from_peak"]), f"The latest price against the highest one in these dates. {base_name}: {explain.pct(base_curve.iloc[-1] / base_curve.max() - 1)}."),
    (f"Beta to {the_base}", f"{me['beta']:.2f}",
     f"Its average move, in %, when {the_base} moves 1%. {the_base[0].upper()}{the_base[1:]} explains about {explain.pct(me['r_squared'], 0)} "
     "of its daily moves.")]
row = cards(4)
for main_number in main_numbers:
    number(row, *main_number)

warnings = big_move_texts(result["big_moves"])
if result["suspended"]:
    warnings.insert(0, f"{company} has no prices between {result['suspended'][0]} and {result['suspended'][1]}, probably because "
                       f"trading was suspended. Everything {'except the Crisis tab ' if crisis_on else 'below '}uses only the dates after that.")
split_offs = [
    f"{symbol} split off a business on {explain.long_date(date.fromisoformat(day))} (a demerger). The price jump that day "
    "is not a gain or a loss, so it is left out of the numbers and of the comparison chart."
    for symbol, day in demergers.between(members, result["start"], result["end"])]
warn_about(warnings)
for split_off_text in split_offs:
    note(split_off_text)

colour_key()
risk_tab, correlation_tab, regression_tab, portfolio_tab, backtest_tab, *crisis_tab = st.tabs(
    ["Risk", "Correlation", "Regression", "Portfolio", "Backtest", *(["Crisis"] if crisis_on else [])])


def need_a_peer(tab):
    """Say that a peer is missing, and let the user add some right here."""
    st.info("None of the chosen peers has enough prices in these dates. Add another peer, or choose other dates."
            if peers else "This needs at least one peer with prices for these dates. Choose your peers here; they are used in "
            "every tab, and you can change them later above the price chart.", icon=":material/info:")
    in_order, suggested = peer_options(company)
    key = "_".join(["add", tab, company, *peers])  # the peers are in it, so that a change above the chart starts it afresh
    chosen = st.multiselect("Add peers", in_order, default=peers or suggested, format_func=label, key=key,
                            placeholder="Type to add a company", filter_mode="contains", select_all=False)
    st.button("Compare with these peers", key=f"use_{key}", type="primary", icon=":material/group_add:",
              disabled=not chosen or chosen == peers, on_click=use_peers, args=[key])


# With the tabs fixed at the top, a newly chosen tab would open in the middle. This takes it to its start.
st.html("""<script>
    if (!window.tabsStartAtTheTop) {
        window.tabsStartAtTheTop = true
        document.addEventListener("click", event => {
            const tabs = event.target.closest('[role="tab"]')?.closest('[data-testid="stTabs"]')
            const bar = document.querySelector(".st-key-risk_bar")
            if (!tabs || !bar) return
            const hidden = tabs.getBoundingClientRect().top - bar.getBoundingClientRect().bottom
            if (hidden < 0) document.querySelector('[data-testid="stMain"]').scrollBy(0, hidden)
        }, true)  // true: the tabs do not pass the click on
    }
</script>""", unsafe_allow_javascript=True)

# ---------- 1. Peer table

with risk_tab:
    st.header("1. The peers")
    saved_cap = saved_peers.dropna(subset=["symbol"]).drop_duplicates("symbol").set_index("symbol")["market_cap_cr"]
    yahoo_cap = universe.set_index("symbol")["market_cap_cr"]

    if not has_peers:
        need_a_peer("risk")

    rows = []
    for item in [company, *(peer for peer in peers if peer not in skipped)]:
        size = yahoo_cap.get(item)  # refreshed every day; the one saved with the peers is older
        rows.append({
            "Symbol": item, "Name": names[item],
            "Market cap (₹ crore)": size if pd.notna(size) else saved_cap.get(item),
            "Beta": stocks["beta"].get(item), "Biggest fall": stocks["biggest_fall"].get(item) * 100,
            "From peak": stocks["from_peak"].get(item) * 100})
    peer_table = pd.DataFrame(rows).astype({"Market cap (₹ crore)": float}).round({"Market cap (₹ crore)": 0})
    st.dataframe(peer_table.style.apply(peer_colours, axis=None), hide_index=True, height="content", placeholder="–", column_config={
        "Symbol": st.column_config.TextColumn(pinned=True, width=125),
        "Beta": st.column_config.NumberColumn(format="%.2f", help=f"Move for each 1% move in {the_base}."),
        "Biggest fall": st.column_config.NumberColumn(format="%.1f%%", help="Worst fall from a peak in these dates."),
        "From peak": st.column_config.NumberColumn(format="%.1f%%", help="How far the latest price is below the highest one."),
        "Market cap (₹ crore)": st.column_config.NumberColumn(format="localized",
                                                              help="Company size. 1 crore = 10 million.")})
    note("The deeper the red, the bigger the fall.")
    if result["fills"]:
        with st.expander("Days without a price, and what was used", icon=":material/edit_calendar:", type="compact"):
            for symbol, days in result["fills"].items():
                symbol = short_name(symbol)
                missing = ", ".join(explain.long_date(date.fromisoformat(day)) for day in days)
                st.markdown(f"**{symbol}:** Yahoo has no price for {missing}, so the last price before it is used.")

    # ---------- 2. Standard deviation

    if has_peers:
        st.header("2. Who swings the most?")
        ranked = stocks["annual_std"].sort_values()
        position = int((stocks["annual_std"] > me["annual_std"]).sum()) + 1
        st.markdown(f"**{company}** (teal) ranks **{position} of {len(ranked)}**, where 1 is the biggest swings.")
        figure = go.Figure(go.Bar(
            x=ranked * 100, y=ranked.index, orientation="h", text=[explain.pct(value) for value in ranked],
            marker=dict(color=[TEAL if symbol == company else PEER_BAR for symbol in ranked.index], cornerradius=4),
            textposition="inside", insidetextanchor="start",  # at the start of the bar, away from the dashed line
            textfont_color=["white" if symbol == company else "black" for symbol in ranked.index],
            hovertemplate="%{y}: %{x:.1f}% a year<extra></extra>"))
        figure.update_xaxes(showgrid=False, showticklabels=False, range=[0, ranked.max() * 115])  # room for the dashed line's label
        middle = ranked.drop(company).median()  # the same number as in the headline
        figure.update_yaxes(**axis_names(ranked.index))
        figure.add_vline(x=middle * 100, line=dict(color=DARK_GREY, width=2, dash="dash"),
                         annotation=dict(text=f"Middle value of the peers {explain.pct(middle)}", yanchor="bottom",
                                         xanchor="right"),
                         annotation_position="top")
        show(figure, 90 + 28 * len(ranked), f"{company} ranks {position} of {len(ranked)} by annualised standard deviation")

# ---------- 3. Correlation

with correlation_tab:
    pair = me["r_squared"] ** 0.5 * (1 if me["beta"] >= 0 else -1)
    correlation_text = f"**{company}** and {the_base} have a correlation of **{pair:.2f}**: {explain.togetherness(pair)}."
    st.markdown(correlation_text)
    if has_peers:
        st.header("3. Do they move together?")
        st.markdown(explain.sector_effect(average))
        heatmap(result["correlation"], members, f"Correlation heatmap; the average pair is {average:.2f}")
        rolling = result["rolling"]
        if rolling["values"]:
            st.subheader("Average correlation over time")
            line_chart(rolling["dates"], {"Average pairwise correlation, past year": (rolling["values"], GREEN)}, 260, ".2f",
                       alt=f"Rolling correlation, latest {rolling['values'][-1]:.2f}")

        # ---------- 4. Sector and the base

        if sector:
            st.header("4. The peers as one sector line")
            from_100 = base_curve / backtest.START_CAPITAL * 100
            st.markdown(explain.sector_vs_market(sector["beta"], sector["correlation"], the_base))
            line_chart(result["dates"], {"Peers (equal weight)": (sector["index"], OCHRE), base_name: (from_100, base_colour)},
                       alt=f"Peer index ends at {sector['index'][-1]:.0f} and {base_name} at {from_100.iloc[-1]:.0f}, both from 100")
            note(f"Both lines start at 100. {company} itself is not in the peer line{'' if base in INDICES else f', and neither is {base}'}.")
    else:
        need_a_peer("correlation")

# ---------- 5. Regression

REGRESSION_NOTE = (
    "In brackets: the range that probably holds the true number (95%). Alpha is an average day × 252, not the return you "
    "would have earned."
    + (f" Dividends count for the stock but not for {the_base}, which lifts alpha by about 1% a year." if base in INDICES else "")
    + (f" In the second column, each number is what is left when the other one stays still, so the number of {the_base} can even fall "
       "below zero when the peers already carry its moves." if sector else ""))

with regression_tab:
    st.header("5. The market or the industry?")
    # Alpha counts only what was earned above the risk-free rate. The slopes and R² are the same either way.
    daily = load_returns(company, tuple(peers), *dates, base, version)
    excess = daily - risk_free / TRADING_DAYS
    factors = pd.DataFrame({the_base: excess[base]})
    alone, alone_share = regression(excess[company], factors)
    regression_texts = [explain.alpha(company, alone)]
    fits = {f"{base_name} only": (alone, alone_share)}
    if sector:
        factors["the peers"] = sector_returns(excess[[peer for peer in members[1:] if peer != base]])
        both, both_share = regression(excess[company], factors)
        regression_texts.append(explain.peers_add(alone_share, both_share, both.loc["the peers", "estimate"], the_base))
        fits[f"{base_name} and peers"] = (both, both_share)
    for text in regression_texts:
        st.markdown(text)
    scatter_with_line(daily[base], daily[company], alone.loc[the_base, "estimate"], company, base_name)

    def with_range(fit, item, show_value):
        if item not in fit.index:
            return "–"
        value, low, high = (show_value(each) for each in fit.loc[item, ["estimate", "low", "high"]])
        return f"{value} ({low} to {high})"

    regression_table = pd.DataFrame({name: {
        **{f"Move for each 1% in {factor}": with_range(fit, factor, "{:.2f}".format) for factor in factors},
        "Alpha, a year": with_range(fit, "alpha", explain.pct),
        "Share of moves explained (R²)": explain.pct(share, 0)} for name, (fit, share) in fits.items()})
    st.table(regression_table)
    note(REGRESSION_NOTE)

# ---------- 6. Portfolio

risk = None  # stays empty without peers, or when all weights are zero
own_weights = ()  # stays empty while every stock has the same weight

with portfolio_tab:
    if has_peers:
        st.header("6. What if you held them all?")
        note("Edit the weights. They are scaled to add up to 100%. The Backtest and Crisis tabs then use them too.")
        left, right = st.columns([1, 2])
        with left:
            weights = st.data_editor(
                pd.DataFrame({"Symbol": members, "Weight": [round(100 / len(members), 2)] * len(members)})
                .style.map(name_box, subset=["Symbol"]),
                key=f"weights_{'_'.join(members)}", hide_index=True, disabled=["Symbol"], height="content",
                column_config={"Weight": st.column_config.NumberColumn(min_value=0.0, max_value=1000.0, format="%.2f")})
        with right:
            values = weights["Weight"].fillna(0)
            if values.sum() <= 0:
                st.error("Give at least one stock a weight above zero.", icon=":material/error:")
            else:
                risk = portfolio_risk(values, result["covariance"])
                if values.nunique() > 1:
                    own_weights = tuple(zip(members, normalise(values).tolist()))
                st.markdown(explain.diversification(risk))
                row = cards(3)
                number(row, "Portfolio risk (daily)", explain.pct(risk["portfolio_std"], 2),
                       f"Normal daily swing of the mix; {explain.pct(risk['portfolio_std'] * TRADING_DAYS ** 0.5)} a year.")
                number(row, "Average of separate risks", explain.pct(risk["average_std"], 2),
                       "What the swing would be if all moved in perfect step.")
                number(row, "Diversification benefit", explain.pct(risk["benefit"], 2),
                       "The gap between the two: risk removed by mixing.")
    else:
        need_a_peer("portfolio")

# ---------- 7. Backtest

with backtest_tab:
    st.header("7. What would have happened?")
    if own_weights:
        days_of_prices = (1 + daily[members]).cumprod()
        days_of_prices.loc[pd.Timestamp(result["dates"][0])] = 1.0
        split = [share for _, share in own_weights]
        mixes = {key: how(days_of_prices.sort_index(), weights=split).tolist()
                 for key, how in [("rebalanced", backtest.monthly_rebalanced), ("buy_and_hold", backtest.buy_and_hold)]}
    else:
        mixes = result["curves"]
    curves = {f"{'Your weights' if own_weights else 'Equal weight'}, {name}": mixes[key] for key, name in STRATEGIES.items()}
    if not has_peers:  # with one stock both strategies are the same
        curves = {company: result["curves"]["buy_and_hold"]}
    curves[base_name] = result["curves"]["nifty"]
    lakh = {name: ([value / 100_000 for value in values], colour)
            for (name, values), colour in zip(curves.items(), [GREEN, PURPLE, base_colour] if has_peers else [TEAL, base_colour])}
    line_chart(result["dates"], lakh, value_format=".2f", unit=" lakh", alt=f"Growth of ₹1 lakh: {', '.join(curves)}")
    note("Value of ₹1 lakh (₹100,000) invested on the first day.")
    days = pd.to_datetime(result["dates"])
    table = pd.DataFrame({name: backtest.summarise(pd.Series(values, days), risk_free) for name, values in curves.items()}).T
    backtest_table = pd.DataFrame({"Total return": table["total_return"].map(explain.pct),
                           "Annualised return": table["annual_return"].map(explain.pct),
                           "Maximum drawdown": table["max_drawdown"].map(explain.pct),
                           "Sharpe ratio": table["sharpe"].map("{:.2f}".format)})
    show_returns(backtest_table, table["total_return"])
    if (days[-1] - days[0]).days < 365:
        st.info("These dates cover less than a year, so the annualised return stretches a short run into a full year. "
                "Go by the total return instead.", icon=":material/info:")
    if has_peers:
        note("Today's peers were chosen with hindsight, which flatters the first two lines.")

# ---------- 8. Calm and stress, only if switched on

CRISIS_NOTE = ("Biggest fall: from the highest price inside the stress window to the lowest one after it, so each row has its own dates. "
               "While the Nifty 50 fell: the same dates for every row, so the rows can be compared; + means it rose. The mix is bought on the first day "
               "of the window and never traded. To check a fall, compare the closing prices of its two dates on any chart; dividends are "
               "counted here, so a chart without them can show a slightly bigger fall. One past crisis does not tell how the next one will go.")

if crisis_on:
    with crisis_tab[0]:
        st.header("8. Does it hold in a crisis?")
        windows = compare_choice(company, tuple(peers), calm, stress, own_weights, version)
        if (calm, stress) != (regimes.CALM, regimes.STRESS):
            st.button("Back to the usual dates", icon=":material/undo:", type="tertiary", on_click=set_windows,
                      args=[regimes.CALM, regimes.STRESS])
        if not peers:
            need_a_peer("crisis")
        elif "error" in windows:
            st.info(windows["error"], icon=":material/info:")
            if later := later_fall(company, tuple(peers), version):
                later_calm, later_stress, fall = later
                first, last = (explain.long_date(date.fromisoformat(day)) for day in later_stress)
                st.button(f"Use the fall of {first} to {last}", icon=":material/event_repeat:", on_click=set_windows,
                          args=[later_calm, later_stress])
                note(f"The Nifty 50 fell {explain.pct(-fall)} then. It is the biggest fall with enough earlier prices of {company} "
                     "and a peer to compare with.")
        else:
            warn_about(big_move_texts(windows["big_moves"]))
            crisis_text = explain.crisis_loss(company, windows["stress"], *(["your mix"] if own_weights else []))
            left_out = [symbol for symbol, share in own_weights if share and symbol not in windows["members"]]
            if left_out:
                crisis_text += (f" {', '.join(left_out)} {'has' if len(left_out) == 1 else 'have'} no prices for both windows, so "
                                "that part of your money is spread over the others.")
            st.markdown(crisis_text)
            stress_window, mix_name = windows["stress"], "Your mix" if own_weights else f"Equal mix of all {len(windows['members'])}"
            crisis_rows = {company: "company", mix_name: "mix", "Nifty 50": "nifty"}
            falls = [stress_window["falls"][key] for key in crisis_rows.values()]
            crisis_table = pd.DataFrame({
                "Biggest fall": [explain.dated_fall(stress_window["falls"][key], stress_window["fall_dates"][key])
                                 for key in crisis_rows.values()],
                "₹1 lakh at its peak became": [f"₹{backtest.START_CAPITAL * (1 + fall):,.0f}" for fall in falls]}, index=list(crisis_rows))
            if stress_window["falls"]["nifty"] < 0:
                crisis_table[f"While the Nifty 50 fell ({explain.short_dates(stress_window['fall_dates']['nifty'])})"] = [
                    f"{stress_window['with_nifty'][key]:+.1%}" for key in crisis_rows.values()]
            st.table(crisis_table)
            note(CRISIS_NOTE)
            st.markdown(explain.calm_to_stress(windows["calm"], windows["stress"]))
            pair = st.grid(2, min_column_width=320, gap="medium")
            for name, title in [("calm", "Calm"), ("stress", "Stress")]:
                window = windows[name]
                with pair.cell():
                    number(st, f"{title}: average correlation", f"{window['average']:.2f}",
                           f"Average over all pairs, {window['start']} to {window['end']} ({window['days']} daily returns).")
                    heatmap(window["matrix"], windows["members"],
                            f"{title} correlation heatmap, average {window['average']:.2f}", colour_bar=False)
            if windows["skipped"]:
                with st.expander(f"{len(windows['skipped'])} not included here, and why", icon=":material/block:", type="compact"):
                    st.dataframe(pd.DataFrame(windows["skipped"].items(), columns=["Company", "Why"]), hide_index=True)

# ---------- In the sidebar: what each number means, and at the bottom how it is calculated

with st.sidebar:
    st.header("Guide")
    with st.container(gap="xsmall"):
        for part, meaning in GUIDE.items():
            with st.expander(part, type="compact"):
                st.markdown(meaning)
    with st.container(key="method"), st.expander("Method and notes", icon=":material/menu_book:", type="compact"):
        st.markdown(METHOD)
note(DISCLAIMER)

# ---------- The same research as a PDF. It is only made when the button is pressed.


def growth(symbol):
    return [100, *(100 * (1 + daily[symbol]).cumprod())]


def named(table, first):
    """The PDF has no index column, so make it an ordinary one."""
    return table.rename_axis(first).reset_index()


def research():
    """The page as a list of blocks for src/report.py, ending with the guide."""
    blocks = [
        ("title", f"{names[company]} ({company})"),
        *(("text", line) for line in overview),
        ("note", f"Daily prices from {result['start']} to {result['end']} ({result['days']:,} daily returns). "
                 f"Risk-free rate: {explain.pct(risk_free, 2)} a year. Data last updated {version}."),
        ("heading", "Risk comparison"), ("text", headline),
        ("table", pd.DataFrame(main_numbers, columns=["Number", "Value", "What it is"])),
        *(("note", text) for text in [*warnings, *split_offs])]
    lines = {company: (growth(company), TEAL), base_name: (growth(base), base_colour)}
    if sector:
        lines["Peers (equal weight)"] = (sector["index"], OCHRE)
    blocks += [("subheading", "Growth from 100"), ("lines", (result["dates"], lines)),
               ("note", "Every line starts at 100. Dividends are counted for the companies, not for an index.")]

    shown = peer_table.assign(**{
        "Market cap (₹ crore)": [f"{size:,.0f}" if size > 0 else "–" for size in peer_table["Market cap (₹ crore)"]],
        "Beta": peer_table["Beta"].map("{:.2f}".format),
        "Biggest fall": peer_table["Biggest fall"].map("{:.1f}%".format),
        "From peak": peer_table["From peak"].map("{:.1f}%".format)})
    blocks += [("heading", "1. The peers"), ("table", shown)]
    if skipped:
        blocks += [("subheading", "Skipped, and not in any number"), ("table", pd.DataFrame(
            {"Company": [names.get(item, item) for item in skipped], "Why": list(skipped.values())}))]

    if has_peers:
        blocks += [
            ("heading", "2. Who swings the most?"),
            ("text", f"**{company}** ranks **{position} of {len(ranked)}**, where 1 is the biggest swings."),
            ("bars", (ranked, [TEAL if symbol == company else PEER_BAR for symbol in ranked.index], middle)),
            ("heading", "3. Do they move together?"), ("text", correlation_text), ("text", explain.sector_effect(average)),
            ("heatmap", (result["correlation"], members, CORRELATION_COLOURS))]
        if rolling["values"]:
            blocks += [("subheading", "Average correlation over time"),
                       ("lines", (rolling["dates"], {"Average pairwise correlation, past year": (rolling["values"], GREEN)}))]
    if sector:
        blocks += [("heading", "4. The peers as one sector line"),
                   ("text", explain.sector_vs_market(sector["beta"], sector["correlation"], the_base)),
                   ("note", "The line itself is in the first chart, \"Growth from 100\".")]

    blocks += [("heading", "5. The market or the industry?"), *(("text", text) for text in regression_texts),
               ("dots", (daily[base], daily[company], alone.loc[the_base, "estimate"], company, TEAL, GREY, base_name)),
               ("table", named(regression_table, "")),
               ("note", REGRESSION_NOTE)]

    if risk:
        share = values / values.sum()
        blocks += [
            ("heading", "6. What if you held them all?"), ("text", explain.diversification(risk)),
            ("table", pd.DataFrame({"Company": members, "Weight": [explain.pct(each) for each in share]})),
            ("table", pd.DataFrame({
                "Risk in a day": ["Portfolio risk (daily)", "Average of separate risks", "Diversification benefit"],
                "Value": [explain.pct(risk[key], 2) for key in ("portfolio_std", "average_std", "benefit")]}))]

    blocks += [("heading", "7. What would have happened?"), ("lines", (result["dates"], lakh, " lakh")),
               ("note", "Value of ₹1 lakh (₹100,000) invested on the first day. Costs and taxes are ignored."),
               ("table", named(backtest_table, "Strategy"))]
    if has_peers:
        blocks += [("note", "Today's peers were chosen with hindsight, which flatters the first two lines.")]

    if crisis_on:
        blocks += [("heading", "8. Does it hold in a crisis?")]
        if "error" in windows:
            blocks += [("text", windows["error"])]
        else:
            blocks += [("text", crisis_text), ("table", named(crisis_table, "")), ("note", CRISIS_NOTE),
                       ("text", explain.calm_to_stress(windows["calm"], windows["stress"])),
                       *(("note", text) for text in big_move_texts(windows["big_moves"]))]
            for name in ("calm", "stress"):
                window = windows[name]
                blocks += [("subheading", f"{name.title()}, {window['start']} to {window['end']}: average correlation {window['average']:.2f}"),
                           ("heatmap", (window["matrix"], windows["members"], CORRELATION_COLOURS))]

    blocks += [("new_page", None), ("heading", "Guide: what each number means")]
    for part, meaning in GUIDE.items():
        blocks += [("subheading", part), ("text", meaning)]
    return [*blocks, ("heading", "Method and notes"), ("text", METHOD)]


if pdf_button():
    preview(research(), peers, company, f"{company}-risk-{result['end']}.pdf")
