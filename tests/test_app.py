"""Run the real dashboard page against a small made-up database."""
import ast
import json
import re
import tomllib
from pathlib import Path
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src import candles, demergers, guide, hosted, precompute, regimes, report, store, universe
from src.store import NIFTY


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "app.db")
    st.cache_data.clear()
    symbols = ["POLYCAB", "KEI", "LATE", "ALONE"]
    universe.save_universe(pd.DataFrame([[s, f"{s} Limited", "", "EQ", ""] for s in symbols],
                                        columns=["symbol", "name", "isin", "series", "listed_on"]))
    store.write_rows("UPDATE universe SET industry = 'Cables', market_cap_cr = 100 WHERE symbol = ?",
                     [("POLYCAB",), ("KEI",), ("LATE",)])
    dates = pd.bdate_range("2019-01-01", "2026-12-24").strftime("%Y-%m-%d")
    moves = np.random.default_rng(3).normal(0.0004, 0.01, (len(dates), 5))
    prices = 100 * np.exp(moves.cumsum(axis=0))
    rows = [(symbol, day, prices[i, j]) for j, symbol in enumerate([*symbols, NIFTY])
            for i, day in enumerate(dates) if symbol != "LATE" or day > "2025-06-01"]
    rows += [("^CRSLDX", day, price) for symbol, day, price in rows if symbol == NIFTY]
    store.write_rows("INSERT INTO prices VALUES (?, ?, ?)", rows)
    monkeypatch.setattr(precompute, "ProcessPoolExecutor", ThreadPoolExecutor)  # four companies do not need a process per core
    precompute.precompute_all()
    monkeypatch.setattr(candles, "FOLDER", tmp_path / "candles")
    monkeypatch.setattr(demergers, "FILE", tmp_path / "actions.csv")
    page = AppTest.from_file("../app.py", default_timeout=60)
    page.session_state["opened"] = True  # skip the landing page
    page.session_state["company"] = "POLYCAB"
    page.session_state["peers_on"] = True  # off for a new visitor; most tests need the peers
    return page


def line_names(table):
    return table.value["Name"].tolist()


def text(app):
    return " ".join(item.value for item in [*app.markdown, *app.caption, *app.info, *app.error])


def test_default_page_uses_stored_results(app, monkeypatch):
    app.run()
    assert not app.exception
    assert app.main.multiselect[1].value == ["KEI", "LATE"]
    assert app.header[0].value == "POLYCAB Limited" and app.session_state["period"] == "Dates"
    assert len(app.header) == 12  # the company, price, risk, seven panels and two sidebar headings; the crisis panel is off
    assert "StockScans" not in text(app) and "industry-based" not in text(app) and "This is not investment advice" in text(app)
    table = app.tabs[0].dataframe[0].value
    assert table["Symbol"].tolist() == ["POLYCAB", "KEI"] and "Status" not in table  # LATE is only in the skipped list
    assert any("red" in box.proto.popover.label and "1 skipped, and why" in box.proto.popover.label for box in app.get("popover"))
    assert "**LATE Limited:** prices start only on 2025-06-02, too late for this date range" in text(app)


def test_page_opens_with_the_answer_and_tabs(app):
    app.run()
    assert "than its only peer" in text(app)  # LATE is skipped, so KEI is the only peer used
    assert [tab.label for tab in app.tabs] == ["Risk", "Correlation", "Regression", "Portfolio", "Backtest"]


def test_tabs_that_need_a_peer_say_so(app):
    app.run()
    app.main.multiselect[1].set_value([]).run()
    assert not app.exception
    assert len(app.tabs) == 5
    for tab in (app.tabs[1], app.tabs[3]):
        assert "at least one peer" in tab.info[0].value


def test_peers_can_be_added_inside_a_tab(app):
    app.session_state["peers_on"], app.session_state["crisis_on"] = False, True
    app.run()
    boxes = [tab.multiselect for tab in app.tabs]
    assert not app.exception and [len(box) for box in boxes] == [1, 1, 0, 1, 0, 1]
    assert boxes[1][0].value == ["KEI", "LATE"]  # the suggested ones are ready
    boxes[1][0].set_value([]).run()
    assert app.tabs[1].button[0].disabled
    app.tabs[1].multiselect[0].set_value(["KEI", "ALONE"]).run()
    app.tabs[1].button[0].click().run()
    assert not app.exception and peers_switch(app).value is True and app.main.multiselect[1].value == ["KEI", "ALONE"]
    assert [len(tab.multiselect) for tab in app.tabs] == [0] * 6


def test_peers_can_be_removed_and_added(app):
    app.run()
    app.main.multiselect[1].set_value(["ALONE"]).run()
    assert not app.exception
    table = app.tabs[0].dataframe[0].value
    assert table["Symbol"].tolist() == ["POLYCAB", "ALONE"]
    assert table.columns.tolist() == ["Symbol", "Name", "Market cap (₹ crore)", "Beta", "Biggest fall", "From peak"]
    app.main.multiselect[1].set_value([]).run()
    assert not app.exception and "needs at least one peer" in app.tabs[0].info[0].value


def test_other_company_dates_and_rate(app):
    app.run()
    app.sidebar.selectbox[0].set_value("ALONE").run()
    assert not app.exception and app.main.multiselect[1].value == []
    app.sidebar.selectbox[0].set_value("LATE").run()
    app.sidebar.toggle[0].set_value(True).run()
    assert not app.exception and "may not have been listed yet" in text(app)
    app.sidebar.selectbox[0].set_value("POLYCAB").run()
    app.main.date_input[0].set_value((pd.Timestamp("2025-07-01").date(), pd.Timestamp("2026-12-24").date())).run()
    assert not app.exception and len(app.tabs[0].dataframe[0].value) == 3
    app.main.date_input[0].set_value((pd.Timestamp("2026-12-01").date(), pd.Timestamp("2026-12-24").date())).run()
    assert not app.exception and "usable prices" in text(app)


def test_yearly_return_of_a_short_period_is_flagged(app):
    app.run()
    assert "less than a year" not in text(app)
    app.main.date_input[0].set_value((pd.Timestamp("2026-07-01").date(), pd.Timestamp("2026-12-24").date())).run()
    assert not app.exception and "less than a year" in text(app)


def test_search_box_covers_every_company(app):
    app.run()
    assert app.sidebar.selectbox[0].value == "POLYCAB"
    assert {option.split(" · ")[0] for option in app.sidebar.selectbox[0].options} == {"POLYCAB", "KEI", "LATE", "ALONE"}


def test_all_weights_zero_shows_a_message(app, monkeypatch):
    zero = lambda table, **_: table.data.assign(Weight=0.0)
    monkeypatch.setattr(st, "data_editor", zero)  # the test tool cannot type into an editable table
    app.run()
    assert not app.exception
    assert "Give at least one stock a weight above zero" in text(app)


def test_start_page_shows_the_options_without_a_dropdown(app):
    app.session_state["opened"] = False
    app.run()
    assert not app.exception and not app.main.expander
    assert "Compare a calm and a crisis period" in [each.label for each in app.main.toggle]
    assert app.main.number_input[0].label == "Risk-free rate (% a year)"


def test_own_weights_reach_the_backtest_and_the_crisis(app, monkeypatch):
    monkeypatch.setattr(st, "data_editor", lambda table, **_: table.data.assign(Weight=[100.0, 0.0]))  # all in POLYCAB
    app.session_state["crisis_on"] = True
    app.run()
    assert not app.exception
    backtest_table, crisis = app.tabs[4].table[0].value, app.tabs[5].table[0].value
    assert backtest_table["Name"].tolist() == ["Your weights, rebalanced monthly", "Your weights, buy and hold", "Nifty 50"]
    assert f"POLYCAB returned {backtest_table['Total return'][1]}" in text(app)
    assert crisis.index.tolist() == ["POLYCAB", "Your mix", "Nifty 50"]
    assert crisis.columns.tolist()[:2] == ["Biggest fall", "₹1 lakh at its peak became"]
    assert crisis.columns[2].startswith("While the Nifty 50 fell (") and crisis.iloc[2, 0].startswith(crisis.iloc[2, 2])
    assert crisis.loc["Your mix"].tolist() == crisis.loc["POLYCAB"].tolist()


def test_later_fall_button_fills_in_the_windows(app, monkeypatch):
    windows = ("2025-06-02", "2026-01-30"), ("2026-02-02", "2026-04-30")
    monkeypatch.setattr(regimes, "later_fall", lambda *_: (*windows, -0.12))
    app.session_state["company"], app.session_state["crisis_on"] = "LATE", True
    app.session_state["peers_LATE"] = ["KEI"]
    app.run()
    button = next(each for each in app.button if each.label.startswith("Use the fall of"))
    assert "fell 12.0% then" in text(app)
    button.click().run()
    assert not app.exception and "In the stress window (2 February 2026 to 30 April 2026)" in text(app)
    next(each for each in app.button if each.label == "Back to the usual dates").click().run()
    assert not app.exception and "LATE has too few prices" in text(app)


def test_no_data_yet(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "empty.db")
    monkeypatch.setattr(hosted, "FOLDER", tmp_path / "online")  # or the real online copy is loaded instead
    st.cache_data.clear()
    empty = AppTest.from_file("../app.py", default_timeout=60).run()
    assert not empty.exception and "python -m src.update" in text(empty)


def test_only_companies_with_results_can_be_opened(app):
    store.write_rows("DELETE FROM group_metrics WHERE company = ?", [("ALONE",)])  # as in the small online copy
    app.run()
    assert "ALONE" not in {option.split(" · ")[0] for option in app.sidebar.selectbox[0].options}
    assert "ALONE" in {option.split(" · ")[0] for option in app.main.multiselect[1].options}  # still can be added as a peer


def test_online_copy_without_stored_results_shows_the_same_page(app):
    app.run()
    before, table = text(app), app.tabs[0].dataframe[0].value
    store.write_rows("INSERT INTO index_members VALUES (?)", [("POLYCAB",), ("KEI",), ("NOPRICES",)])
    store.write_rows("DELETE FROM group_metrics WHERE company <> ?", [("",)])
    st.cache_data.clear()
    app.run()
    assert not app.exception and text(app) == before and app.tabs[0].dataframe[0].value.equals(table)
    assert [option.split(" · ")[0] for option in app.sidebar.selectbox[0].options] == ["KEI", "POLYCAB"]


def button(app, label):
    return next(item for item in app.button if label in item.label)


def test_landing_page_choices_are_kept_on_the_next_page_and_back(app):
    app.session_state["opened"] = False
    app.run()
    assert not app.exception and len(app.tabs) == 0 and len(app.sidebar.selectbox) == 0
    app.selectbox[0].set_value("KEI").run()
    app.multiselect[0].set_value(["ALONE"]).run()
    app.date_input[0].set_value((pd.Timestamp("2024-01-01").date(), pd.Timestamp("2026-06-30").date())).run()
    app.number_input[0].set_value(5.0).run()
    button(app, "Analyse").click().run()
    assert not app.exception and len(app.tabs) == 5
    assert app.sidebar.selectbox[0].value == "KEI" and app.main.multiselect[1].value == ["ALONE"]
    assert app.sidebar.number_input[0].value == 5.0 and "2024-01-01 to 2026-06-30" in text(app)
    button(app, "Start page").click().run()
    assert len(app.tabs) == 0 and app.selectbox[0].value == "KEI" and app.multiselect[0].value == ["ALONE"]


def peers_switch(app):
    return next(item for item in app.toggle if "peers" in item.label)


def test_peers_are_off_until_switched_on(app):
    del app.session_state["peers_on"]
    app.session_state["opened"] = False
    app.run()
    app.selectbox[0].set_value("KEI").run()
    assert peers_switch(app).value is False and len(app.multiselect) == 0
    button(app, "Analyse").click().run()
    assert not app.exception and "Peers" not in [box.label for box in app.main.multiselect]
    assert "Peers (average" not in str(app.dataframe) and "No peers are chosen" in text(app)
    peers_switch(app).set_value(True).run()  # the results page has the same switch
    assert not app.exception and "POLYCAB" in app.main.multiselect[1].value
    button(app, "Start page").click().run()
    assert peers_switch(app).value is True and "POLYCAB" in app.multiselect[0].value
    peers_switch(app).set_value(False).run()
    button(app, "Analyse").click().run()
    assert not app.exception and "Peers" not in [box.label for box in app.main.multiselect]


def test_landing_page_starts_with_no_company(app):
    app.session_state["opened"] = False
    app.session_state["company"] = None
    app.run()
    assert not app.exception and app.selectbox[0].value is None
    assert len(app.multiselect) == 0 and len(app.date_input) == 0 and button(app, "Analyse").disabled
    app.selectbox[0].set_value("KEI").run()
    assert len(app.multiselect) == 1 and not button(app, "Analyse").disabled


def test_landing_page_returns_when_the_company_is_cleared(app):
    app.run()
    app.sidebar.selectbox[0].set_value(None).run()
    assert not app.exception and len(app.tabs) == 0 and button(app, "Analyse").disabled
    app.selectbox[0].set_value("KEI").run()
    assert len(app.tabs) == 0  # waits for Analyse


def own_portfolio(app, **shares):
    app.session_state["mode"], app.session_state["holdings"] = "My portfolio", list(shares)
    for symbol, count in shares.items():
        app.session_state[f"shares_{symbol}"] = count
    return app


def test_own_portfolio_from_the_start_page(app):
    app.session_state["opened"] = False
    own_portfolio(app).run()
    assert not app.exception and button(app, "Analyse my portfolio").disabled and len(app.selectbox) == 0
    app.multiselect[0].set_value(["POLYCAB", "KEI"]).run()
    assert button(app, "Analyse my portfolio").disabled  # no numbers yet
    captions = [each.value for each in app.caption]
    assert sum(each.startswith("Price: ₹") for each in captions) == 2 and not any("Worth" in each for each in captions)
    app.number_input[0].set_value(10).run()
    button(app, "Analyse my portfolio").click().run()
    assert not app.exception and app.header[0].value == "Your portfolio" and "missing: KEI" in text(app)
    assert "All your risk comes from **POLYCAB**" in text(app) and "3. Do they fall together?" not in [each.value for each in app.header]
    assert any("**100.0%** of your money" in each.value for each in app.caption)
    app.number_input[1].set_value(5).run()  # the same boxes are on the results page
    assert not app.exception and sorted(app.dataframe[0].value["Symbol"]) == ["KEI", "POLYCAB"]
    button(app, "Start page").click().run()
    assert app.multiselect[0].value == ["POLYCAB", "KEI"] and app.number_input[0].value == 10
    app.session_state["mode"] = "One stock"
    app.run()
    assert app.selectbox[0].value == "POLYCAB"
    app.session_state["mode"] = "My portfolio"
    app.run()
    assert app.number_input[1].value == 5  # typed numbers survive a look at the other page


def test_own_portfolio_with_a_new_stock(app, monkeypatch):
    own_portfolio(app, POLYCAB=10, KEI=5, LATE=20).run()
    assert not app.exception and "of your money is not in the risk numbers" in app.warning[0].value
    assert "LATE had too few prices then" in text(app)
    button(app, "Start the dates from").click().run()
    assert not app.exception and len(app.warning) == 0 and "LATE" in app.dataframe[0].value["Symbol"].tolist()
    assert button(app, "Back to the last 5 years")
    made = []
    make = report.make_pdf
    monkeypatch.setattr(report, "make_pdf", lambda *a: made.append(a[0]) or make(*a))
    app.button(key="open_pdf").click().run()
    assert not app.exception and made[0][0] == ("title", "Your portfolio")


def test_no_line_prints_itself():
    # Streamlit shows the value of any line that is only an expression, except a call. AppTest does not show this.
    tree = ast.parse((Path(__file__).parents[1] / "app.py").read_text(encoding="utf-8"))
    loose = [node.lineno for node in ast.walk(tree) if isinstance(node, ast.Expr) and not isinstance(node.value, (ast.Call, ast.Constant))]
    assert not loose


def test_own_portfolio_adds_up_a_sector_across_its_industries(app, pdf_calls):
    store.write_rows("UPDATE universe SET sector = ?, industry = ? WHERE symbol = ?",
                     [("Financial Services", "Banks", "POLYCAB"), ("Financial Services", "Insurance", "KEI")])
    own_portfolio(app, POLYCAB=10, KEI=10, ALONE=10).run()
    sectors, industries = [each.value for each in app.table if "Share of money" in each.value][:2]
    assert not app.exception and sectors["Sector"].tolist() == ["Financial Services", "Not known"]
    assert sectors["Stocks"].tolist() == ["POLYCAB, KEI", "ALONE"] and len(industries) == 3
    assert "The biggest sector is **Financial Services**" in text(app)
    app.button(key="open_pdf").click().run()
    assert sum(kind == "table" and "Sector" in block for kind, block, *_ in pdf_calls["blocks"][0]) == 1


def test_own_portfolio_what_if(app, pdf_calls):
    own_portfolio(app, POLYCAB=10, KEI=5).run()
    app.multiselect(key="change_stocks").set_value(["KEI"]).run()
    assert "0 means you sell all" in text(app) and "**KEI** from" not in text(app)  # it starts at your own number: no change yet
    app.number_input(key="change_KEI_5").set_value(0).run()
    assert not app.exception and "**KEI** from 5 to 0 shares" in text(app)
    assert app.table[-1].value.loc["Average correlation"].tolist()[1] == "Only one stock"
    app.number_input(key="change_KEI_5").set_value(50).run()
    now, then = app.table[-1].value["Now"], app.table[-1].value["After the change"]
    assert now["Yearly swing"] == app.metric[0].value and now["Worth today"] != then["Worth today"]
    app.button(key="open_pdf").click().run()
    assert ("heading", "6. What if you change it?") in pdf_calls["blocks"][0]
    app.multiselect(key="change_stocks").set_value(["ALONE"]).run()
    assert "shares. The yearly" not in text(app)  # nothing before a number is typed
    app.number_input(key="change_ALONE_0").set_value(7).run()
    assert not app.exception and "**ALONE** from 0 to 7 shares" in text(app)
    alone = app.table[-1].value["After the change"]
    app.multiselect(key="change_stocks").set_value(["ALONE", "KEI"]).run()
    app.number_input(key="change_KEI_5").set_value(0).run()  # a swap: both changes count together
    assert "**ALONE** from 0 to 7 shares, **KEI** from 5 to 0 shares" in text(app)
    assert app.table[-1].value["After the change"]["Worth today"] != alone["Worth today"]
    own_portfolio(app, POLYCAB=10, ALONE=7).run()  # the same portfolio, put in as a list
    swapped = app.metric[0].value
    own_portfolio(app, POLYCAB=10, KEI=5).run()
    app.multiselect(key="change_stocks").set_value(["ALONE", "KEI"]).run()
    app.number_input(key="change_ALONE_0").set_value(7).run()
    app.number_input(key="change_KEI_5").set_value(0).run()
    assert app.table[-1].value["After the change"]["Yearly swing"] == swapped
    app.multiselect(key="change_stocks").set_value(["LATE"]).run()
    app.number_input(key="change_LATE_0").set_value(7).run()
    assert not app.exception and "cannot be measured in these dates. LATE" in app.warning[-1].value
    assert app.session_state["holdings"] == ["POLYCAB", "KEI"] and app.session_state["shares_KEI"] == 5


def test_own_portfolio_next_to_indices(app, pdf_calls):
    own_portfolio(app, POLYCAB=10, KEI=5).run()
    table = next(each.value for each in app.dataframe if "Your beta to it" in each.value)
    assert table["Name"].tolist() == ["Your portfolio", "Nifty 50", "Nifty 500"]
    assert table["Yearly swing"][0] == app.metric[0].value and table["Your beta to it"][1] == app.metric[3].value
    box = next(each for each in app.multiselect if each.label == "Compare with indices")
    assert len(box.options) == 16
    box.set_value(["^CRSLDX", "^NSEBANK"]).run()  # the Nifty Bank has no prices here
    assert not app.exception and "Not shown" in text(app) and "Nifty Bank" in text(app)
    button(app, "Start page").click().run()
    button(app, "Analyse my portfolio").click().run()
    assert next(each for each in app.multiselect if each.label == "Compare with indices").value == ["^CRSLDX", "^NSEBANK"]
    app.button(key="open_pdf").click().run()
    assert ("heading", "4. Next to the indices") in pdf_calls["blocks"][0]
    next(each for each in app.multiselect if each.label == "Compare with indices").set_value([]).run()
    assert not app.exception


def test_own_portfolio_when_everything_is_sold(app):
    own_portfolio(app, POLYCAB=10).run()
    app.multiselect(key="change_stocks").set_value(["POLYCAB"]).run()
    app.number_input(key="change_POLYCAB_10").set_value(0).run()
    assert not app.exception and "Nothing is left to measure" in app.warning[-1].value


def test_own_portfolio_from_a_file(app, pdf_calls):
    app.session_state["opened"] = False
    own_portfolio(app).run()
    app.file_uploader[0].set_value(("mine.csv", b"symbol,shares\nKEI,5\nPOLYCAB,10\nGOLD,1\n", "text/csv")).run()
    assert not app.exception and app.multiselect[0].value == ["KEI", "POLYCAB"] and [each.value for each in app.number_input] == [5, 10]
    assert "2 stocks read" in app.warning[0].value and "GOLD" in app.warning[0].value
    assert pdf_calls["offered"][-1][0].split() == ["symbol,shares", "KEI,5", "POLYCAB,10"]
    button(app, "Analyse my portfolio").click().run()
    assert not app.exception and app.header[0].value == "Your portfolio"


def test_own_portfolio_of_only_new_stocks_says_so(app):
    own_portfolio(app, LATE=20).run()
    assert not app.exception and "None of these stocks has enough prices" in text(app)
    button(app, "Start the dates from").click().run()
    assert not app.exception and "All your risk comes from **LATE**" in text(app)


def test_price_chart_and_comparison(app):
    days = pd.bdate_range("2010-01-01", "2026-12-24")
    candles.save("POLYCAB", pd.DataFrame({"Open": 10.0, "High": 12.0, "Low": 9.0, "Close": 11.0}, index=days))
    app.run()
    assert not app.exception
    assert line_names(app.table[0]) == ["POLYCAB", "Nifty 50", "Nifty 500", "Peers (average of 2)"]  # chosen for you
    app.session_state["kind"] = "Candles"
    app.session_state["period"] = "Max"
    app.run()
    assert not app.exception and "since 1 January 2010" in text(app)
    app.session_state["kind"] = "Compare"
    app.main.multiselect[0].set_value([NIFTY, "KEI"]).run()
    assert not app.exception
    assert line_names(app.table[0]) == ["POLYCAB", "Nifty 50", "KEI", "Peers (average of 2)"]


def chart_days(app):
    return [str(day)[:10] for day in json.loads(app.get("plotly_chart")[0].proto.spec)["data"][0]["x"]]


def test_the_dates_beside_the_skipped_list_change_the_chart_and_the_numbers(app):
    day = lambda text: pd.Timestamp(text).date()
    candles.save("POLYCAB", pd.DataFrame({"Open": 10.0, "High": 12.0, "Low": 9.0, "Close": 11.0},
                                         index=pd.bdate_range("2022-01-03", "2026-12-24")))
    app.session_state["period"] = "3M"
    app.run()
    app.main.date_input[0].set_value((day("2023-01-02"), day("2024-06-28"))).run()
    assert not app.exception and app.session_state["period"] == "Dates"
    assert "2023-01-02 to 2024-06-28" in text(app)
    assert (chart_days(app)[0], chart_days(app)[-1]) == ("2023-01-02", "2024-06-28")
    app.session_state["period"] = "3M"  # looks back from the end of the dates
    app.run()
    assert (chart_days(app)[0], chart_days(app)[-1]) == ("2024-03-28", "2024-06-28")
    app.main.date_input[0].set_value((day("2025-01-01"),)).run()  # only the first of the two dates is picked
    assert not app.exception and "Now pick the end date" in text(app) and "2023-01-02 to 2024-06-28" in text(app)
    assert app.session_state["peers_on"] and len(app.tabs) == 5  # nothing that was chosen is lost
    app.session_state["kind"] = "Line"
    app.main.date_input[0].set_value((day("2019-01-01"), day("2021-06-30"))).run()
    assert not app.exception and "no prices in these dates. Its first is 3 January 2022" in text(app)
    assert len(app.tabs) == 5  # the numbers use other prices, so they are still there


def beta_by_hand(company, base):
    """From the saved prices alone, for the default dates."""
    prices = store.load_prices([company, base]).loc["2021-12-24":"2026-12-24"].dropna()
    moves = prices.pct_change().dropna()
    return np.polyfit(moves[base], moves[company], 1)[0]


def test_the_whole_page_is_compared_with_the_chosen_index_or_peer(app):
    # Another index with moves of its own, so that its numbers cannot be mistaken for those of the Nifty 50.
    days = store.load_prices([NIFTY]).index
    own = 100 * np.exp(np.random.default_rng(9).normal(0, 0.02, len(days)).cumsum())
    store.write_rows("INSERT INTO prices VALUES (?, ?, ?)", [("^NSEBANK", str(day.date()), price) for day, price in zip(days, own)])
    app.run()
    assert app.metric[3].value == f"{beta_by_hand('POLYCAB', NIFTY):.2f}" and "Beta to the Nifty 50" in text(app)
    app.main.multiselect[0].set_value([NIFTY, "^NSEBANK", "KEI"]).run()
    assert "Beta to the Nifty 50" in text(app)  # the first one, until another is pressed
    for base, name, the_name in [("^NSEBANK", "Nifty Bank", "the Nifty Bank"), ("KEI", "KEI", "KEI")]:
        app.session_state["base_POLYCAB_^NSEI_^NSEBANK_KEI"] = base
        app.run()
        assert not app.exception and f"Beta to {the_name}" in text(app)
        assert app.metric[3].value == f"{beta_by_hand('POLYCAB', base):.2f}"
        assert app.tabs[2].table[0].value.loc[f"Move for each 1% in {the_name}", f"{name} only"].startswith(app.metric[3].value + " (")
        assert name in line_names(app.tabs[4].table[0]) and "Nifty 50" not in line_names(app.tabs[4].table[0])
        assert f"**POLYCAB** and {the_name} have a correlation of" in text(app)
        assert app.tabs[0].dataframe[0].value["Symbol"].tolist() == ["POLYCAB", "KEI"]  # an index does not become a peer
    # KEI is the only usable peer, so there is no peer line left to compare with KEI itself.
    assert "4. The peers as one sector line" not in [item.value for item in app.header]
    assert app.tabs[2].table[0].value.columns.tolist() == ["KEI only"]


def test_one_chosen_item_is_the_base_without_pressing_anything(app):
    app.session_state["peers_on"] = False
    app.run()
    app.main.multiselect[0].set_value(["^CRSLDX"]).run()
    assert not app.exception and "Beta to the Nifty 500" in text(app) and "so it is compared with the Nifty 500" in text(app)
    app.main.multiselect[0].set_value([]).run()
    assert not app.exception and "Beta to the Nifty 50" in text(app)


def test_a_base_without_enough_prices_falls_back_to_the_nifty(app):
    app.run()
    app.main.multiselect[0].set_value(["LATE"]).run()
    assert not app.exception and "LATE does not have enough prices in these dates" in text(app) and "Beta to the Nifty 50" in text(app)


def test_a_company_without_candles_still_has_a_line(app):
    app.session_state["kind"] = "Candles"
    app.run()
    assert not app.exception and "No candles are saved" in text(app)


def test_results_are_the_same_with_real_processes(app, monkeypatch):
    before = store.load_group("POLYCAB")
    monkeypatch.setattr(precompute, "ProcessPoolExecutor", lambda: ProcessPoolExecutor(2))
    # A page test leaves app.py as the main program, and new processes would try to run it.
    monkeypatch.setitem(sys.modules, "__main__", pytest)
    precompute.precompute_all()
    assert before and store.load_group("POLYCAB") == before


def test_peers_that_are_not_on_nse_are_not_mentioned(app):
    with store.connect() as db:
        db.execute("INSERT INTO skipped_peers VALUES ('POLYCAB', 'Bombay Only Ltd', 'not on NSE''s main equity list')")
    app.run()
    assert not app.exception and "LATE Limited" in text(app) and "Bombay Only" not in text(app)


def test_one_press_brings_in_every_company_that_can_be_compared(app):
    # A newer company, and one so new that nothing can be measured from its few days.
    days = pd.bdate_range("2019-01-01", "2026-12-24").strftime("%Y-%m-%d")
    store.write_rows("DELETE FROM prices WHERE symbol = 'ALONE' AND date < ?", [("2026-01-01",)])
    store.write_rows("INSERT INTO universe (symbol, name) VALUES (?, ?)", [("TINY", "TINY Limited")])
    store.write_rows("INSERT INTO prices VALUES (?, ?, ?)",
                     [("TINY", day, 100 + i % 7) for i, day in enumerate(days) if day > "2026-12-01"])
    app.run()
    app.main.multiselect[1].set_value(["KEI", "LATE", "ALONE", "TINY"]).run()
    assert not any("Back to" in item.label for item in app.button)
    assert "too new" in text(app) and "TINY Limited" in text(app)
    button(app, "Start the dates from 1 January 2026").click().run()
    assert not app.exception and app.tabs[0].dataframe[0].value["Symbol"].tolist() == ["POLYCAB", "KEI", "LATE", "ALONE"]
    assert not any("Start the dates" in item.label for item in app.button)  # nothing is left to press for
    assert str(app.main.date_input[0].value[0]) == "2026-01-01"
    button(app, "Back to").click().run()
    assert not app.exception and app.tabs[0].dataframe[0].value["Symbol"].tolist() == ["POLYCAB", "KEI"]


def test_swings_chart_marks_the_middle_value(app):
    app.run()
    charts = [chart.proto.spec for chart in app.get("plotly_chart")]
    assert sum("Middle value" in chart for chart in charts) == 1


def test_crisis_comparison_is_off_until_it_is_switched_on(app):
    app.run()
    assert len(app.sidebar.date_input) == 0 and app.sidebar.toggle[0].value is False
    assert "Average correlation over time" in [item.value for item in app.tabs[1].subheader]
    app.sidebar.toggle[0].set_value(True).run()
    assert not app.exception and len(app.sidebar.date_input) == 2
    assert app.tabs[-1].label == "Crisis" and "Stress: average correlation" in str(app.tabs[-1])
    assert app.tabs[-1].table[0].value.index.tolist() == ["POLYCAB", "Equal mix of all 2", "Nifty 50"]


def test_short_periods(app):
    app.run()
    assert list(app.get("button_group")[0].options)[:4] == ["Dates", "1D", "3M", "6M"]
    for period in ["1D", "3M", "6M"]:
        app.session_state["period"] = period
        app.session_state["kind"] = "Line"
        app.run()
        assert not app.exception
        assert ("from the trading day before" in text(app)) == (period == "1D")
        app.session_state["kind"] = "Compare"
        app.run()
        assert not app.exception and "days of prices in common" not in text(app)
        assert ("Correlation with POLYCAB" in app.table[0].value) == (period != "1D")


def test_peers_are_chosen_beside_the_chart_and_change_the_whole_page(app):
    app.run()
    assert len(app.sidebar.multiselect) == 0  # one place only
    assert [box.label for box in app.main.multiselect] == ["Compare with an index or a peer", "Peers"]
    app.main.multiselect[1].set_value(["ALONE"]).run()
    assert not app.exception
    assert line_names(app.table[0]) == ["POLYCAB", "Nifty 50", "Nifty 500", "Peers (average of 1)"]  # the price chart
    assert app.tabs[0].dataframe[0].value["Symbol"].tolist() == ["POLYCAB", "ALONE"]  # the peers table
    button(app, "Start page").click().run()
    assert app.multiselect[0].value == ["ALONE"]


def test_nothing_chosen_to_compare_with(app):
    app.run()
    app.main.multiselect[0].set_value([])
    app.main.multiselect[1].set_value([]).run()
    assert not app.exception and "Choose an index or a company above" in text(app)


def test_peers_without_prices_draw_no_line(app):
    store.write_rows("INSERT INTO universe (symbol, name) VALUES (?, ?)", [("EMPTY", "EMPTY Limited")])
    app.run()
    app.main.multiselect[1].set_value(["EMPTY"]).run()
    assert not app.exception and line_names(app.table[0]) == ["POLYCAB", "Nifty 50", "Nifty 500"]


def test_nothing_is_said_twice(app):
    app.run()
    assert app.table[0].value.columns.tolist() == ["Name", "Total return", "Correlation with POLYCAB"]  # swing and beta are below
    labels = [metric.label for metric in app.metric]
    assert labels[:4] == ["Yearly swing (standard deviation)", "Biggest fall (maximum drawdown)",
                          "Distance from the peak", "Beta to the Nifty 50"] and len(labels) == 7
    assert [box.label for box in app.sidebar.expander][-1] == "Method and notes" and "Sharpe ratio" in text(app)
    assert not any("Covariance" in box.label for box in app.expander) and "₹100,000 became" not in text(app)
    middle = re.search(r"a year, against a middle value of ([\d.]+%)", text(app))
    chart = next(chart.proto.spec for chart in app.get("plotly_chart") if "Middle value" in chart.proto.spec)
    assert f"Middle value of the peers {middle[1]}" in chart  # the same number as in the headline


def test_cards_and_table_show_the_same_falls(app):
    app.run()
    fall, peak = app.metric[1].value, app.metric[2].value
    first = app.tabs[0].dataframe[0].value.iloc[0]
    assert first["Symbol"] == "POLYCAB" and f"{first['Biggest fall']:.1f}%" == fall and f"{first['From peak']:.1f}%" == peak
    assert float(fall[:-1]) <= float(peak[:-1]) <= 0
    assert re.search(r"The Nifty 50 explains about \d+% of its daily moves", text(app))


def test_a_company_without_peers_is_compared_with_the_nifty(app):
    app.run()
    app.main.multiselect[1].set_value([]).run()
    assert "No peers are chosen, so it is compared with the Nifty 50" in text(app)
    assert "ranks" not in text(app) and "2. Who swings the most?" not in [header.value for header in app.header]
    assert line_names(app.tabs[4].table[0]) == ["POLYCAB", "Nifty 50"]  # the same line is not shown twice
    assert "hindsight" not in text(app)
    app.main.multiselect[1].set_value(["LATE"]).run()  # chosen, but too new for five years
    assert not app.exception and "None of its peers has enough prices in these dates" in text(app)
    assert "None of the chosen peers has enough prices" in text(app) and "Switch on “Compare with peers”" not in text(app)


def test_a_demerger_is_left_out_and_explained(app):
    demergers.save_actions(pd.DataFrame({"symbol": ["POLYCAB"], "date": ["2025-10-14"], "factor": [None]}))
    store.write_rows("UPDATE prices SET close = close * 0.5 WHERE symbol = ? AND date >= '2025-10-14'", [("POLYCAB",)])
    precompute.precompute_all()
    st.cache_data.clear()
    app.run()
    assert not app.exception and len(app.warning) == 0  # the 50% fall is gone from the results
    assert "POLYCAB split off a business on 14 October 2025" in text(app)
    fall = float(app.metric[1].value.rstrip("%"))
    app.main.date_input[0].set_value((pd.Timestamp("2021-12-27").date(), pd.Timestamp("2026-12-24").date())).run()
    assert not app.exception and len(app.warning) == 0 and float(app.metric[1].value.rstrip("%")) == pytest.approx(fall, abs=0.5)


def test_peer_list_starts_with_the_recommended_companies(app):
    more = [("AAA", "Software", 100), ("SMALL", "Cables", 5), ("NEAR", "Cables", 90)]
    store.write_rows("INSERT INTO universe (symbol, name, industry, market_cap_cr) VALUES (?, 'X Limited', ?, ?)", more)
    app.run()
    order = [option.split(" · ")[0] for option in app.main.multiselect[1].options]
    assert set(order[:3]) == {"KEI", "LATE", "NEAR"}  # suggested: the same industry and a similar size
    assert order[3:] == ["SMALL", "AAA", "ALONE"]  # then the rest of the industry, then everyone else
    assert app.main.multiselect[1].value == order[:3]  # only the suggested ones are chosen


def test_every_note_starts_with_a_star(app):
    app.run()
    notes = [item.value for item in app.caption]
    starred = [note for note in notes if note.startswith(r"\* ")]
    assert any("not investment advice" in note for note in starred) and any("Dates actually used" in note for note in starred)
    assert len(notes) - len(starred) == len(app.metric)  # only the explanations inside the cards have no star
    button(app, "Start page").click().run()
    assert [note.startswith(r"\* ") for note in [item.value for item in app.caption]] == [True]


def test_regression_tab_agrees_with_the_beta_card(app):
    app.run()
    tab = app.tabs[2]
    assert tab.label == "Regression" and tab.header[0].value == "5. The market or the industry?"
    table = tab.table[0].value
    assert table.columns.tolist() == ["Nifty 50 only", "Nifty 50 and peers"]
    assert table.loc["Move for each 1% in the Nifty 50", "Nifty 50 only"].startswith(app.metric[3].value + " (")
    assert table.loc["Move for each 1% in the peers", "Nifty 50 only"] == "–"
    app.main.multiselect[1].set_value([]).run()  # without peers, only the Nifty is left
    assert not app.exception and app.tabs[2].table[0].value.columns.tolist() == ["Nifty 50 only"]


def test_what_opens_on_a_click_is_plain_text_without_a_box(app):
    store.write_rows("DELETE FROM prices WHERE symbol = ? AND date = ?", [("KEI", "2024-05-08")])
    precompute.precompute_all()
    st.cache_data.clear()
    app.run()
    gaps = next(box for box in app.main.expander if "without a price" in box.label)
    assert "KEI:** Yahoo has no price for 8 May 2024" in gaps.markdown[0].value
    assert {box.proto.type for box in app.expander} == {gaps.proto.COMPACT}
    assert "Method and notes" not in [box.label for box in app.main.expander]


def test_guide_explains_every_number_and_the_notes_come_last(app):
    app.session_state["crisis_on"] = True
    app.run()
    assert [header.value for header in app.sidebar.header] == ["Choose what to compare", "Guide"]
    boxes = [box.label for box in app.sidebar.expander]
    assert boxes[1:] == [*guide.GUIDE, "Method and notes"]
    explained = " ".join(guide.GUIDE.values()).replace("\n", " ")
    shown = [metric.label.split(": ")[-1] for metric in app.metric]  # "Calm: average correlation"
    shown += [name for table in (app.tabs[0].dataframe[0], app.tabs[4].table[0]) for name in table.value if name not in ("Symbol", "Name")]
    shown += app.tabs[2].table[0].value.index.tolist()
    missing = [name for name in shown if name.split(" (₹")[0].replace("in the peers", "in the Nifty 50") not in explained]
    assert missing == []


def test_every_part_of_the_guide_starts_with_an_interpretation(app, pdf_calls):
    app.run()
    app.button(key="open_pdf").click().run()
    in_pdf = [content for kind, content in pdf_calls["blocks"][0] if kind == "text"]
    in_sidebar = [box.markdown[0].value for box in app.sidebar.expander[1:-1]]
    assert len(in_sidebar) == len(guide.GUIDE)
    for meaning in in_sidebar:
        assert meaning.strip().startswith("**Interpretation.**") and "\n- " in meaning  # what it tells you, then how to read it
        assert meaning.strip() in [content.strip() for content in in_pdf]


@pytest.fixture
def pdf_calls(monkeypatch):
    """What the preview received: the blocks, the finished PDF, the pages shown and the download button's settings."""
    calls = {"blocks": [], "made": [], "shown": [], "offered": []}
    make = report.make_pdf

    def spy(blocks, *options):
        calls["blocks"].append(blocks)
        calls["made"].append(make(blocks, *options))
        return calls["made"][-1]
    monkeypatch.setattr(report, "make_pdf", spy)
    monkeypatch.setattr(st, "image", lambda images, **_: calls["shown"].append(images))
    monkeypatch.setattr(st, "download_button", lambda label, data, **options: calls["offered"].append((data, options)))
    return calls


def test_pdf_preview_has_the_whole_page_and_ends_with_the_guide(app, pdf_calls):
    app.session_state["crisis_on"] = True
    app.run()
    assert not app.exception and not pdf_calls["made"]  # nothing is made before the button is pressed
    numbered = [header.value for header in app.main.header if re.match(r"\d\. ", header.value)]
    numbers = [metric.value for metric in app.metric[:4]]
    app.button(key="open_pdf").click().run()
    assert not app.exception
    blocks, pdf = pdf_calls["blocks"][0], pdf_calls["made"][0]
    headings = [content for kind, content in blocks if kind == "heading"]
    assert [heading for heading in headings if re.match(r"\d\. ", heading)] == numbered and len(numbered) == 8
    assert headings[-2:] == ["Guide: what each number means", "Method and notes"]
    main = next(content for kind, content in blocks if kind == "table")
    assert main["Value"].tolist() == numbers  # the same numbers as on the page
    assert pdf.startswith(b"%PDF") and pdf.count(b"/Type /Page\n") >= 6
    offered, options = pdf_calls["offered"][0]
    assert offered == pdf and len(pdf_calls["shown"][0]) == pdf.count(b"/Type /Page\n")  # every page is shown
    assert options["file_name"] == "POLYCAB-risk-2026-12-24.pdf"


def test_pdf_uses_the_chosen_base(app, pdf_calls):
    app.run()
    app.main.multiselect[0].set_value(["KEI"]).run()
    app.button(key="open_pdf").click().run()
    assert not app.exception and pdf_calls["made"][0].startswith(b"%PDF")
    blocks = pdf_calls["blocks"][0]
    assert "KEI" in next(content for kind, content in blocks if kind == "lines")[1]
    assert next(content for kind, content in blocks if kind == "dots")[-1] == "KEI"


def test_pdf_preview_without_peers(app, pdf_calls):
    app.run()
    app.main.multiselect[1].set_value([]).run()
    app.button(key="open_pdf").click().run()
    assert not app.exception and pdf_calls["shown"][0]


def test_pdf_preview_with_all_weights_at_zero(app, pdf_calls, monkeypatch):
    monkeypatch.setattr(st, "data_editor", lambda data, **_: data.data.assign(Weight=0.0))
    app.run()
    app.button(key="open_pdf").click().run()
    assert not app.exception and pdf_calls["shown"][0]


def cell_style(shown, row, column):
    """The colours of one cell. pandas names it row0_col1 and writes them between the next { and }."""
    css = shown.proto.arrow_data.styler.styles
    name = f"row{row}_col{column}"
    return css.split(name)[1].split("{")[1].split("}")[0] if name in css else ""


def test_peers_table_marks_the_company_and_shades_the_falls(app):
    app.run()
    shown = app.tabs[0].dataframe[0]
    assert shown.value["Symbol"][0] == "POLYCAB"
    assert all("font-weight: bold" in cell_style(shown, 0, column) for column in range(6))
    assert cell_style(shown, 0, 1) != cell_style(shown, 1, 1) == ""
    # The box of the symbol has the colour, not its letters: teal for the company, ochre for the peers.
    assert "background-color: rgba(35, 120, 143" in cell_style(shown, 0, 0)
    assert "background-color: rgba(192, 120, 24" in cell_style(shown, 1, 0)
    assert not re.search(r"[ ;]color:", shown.proto.arrow_data.styler.styles)
    for column, name in ((4, "Biggest fall"), (5, "From peak")):
        depth = [float(re.search(r"rgba\(236, 70, 71, ([\d.]+)\)", cell_style(shown, row, column))[1]) for row in range(len(shown.value))]
        assert depth == [pytest.approx(-fall / 100 * 0.8, abs=0.001) for fall in shown.value[name]]


def test_company_indices_and_peers_keep_their_colours_everywhere(app):
    app.run()
    app.main.multiselect[0].set_value(["^NSEI", "KEI"]).run()
    assert not app.exception
    charts = [json.loads(chart.proto.spec)["data"] for chart in app.get("plotly_chart")]
    lines = {line["name"]: line["line"] for chart in charts for line in chart if line.get("mode") == "lines"}
    assert lines["POLYCAB"]["color"] == "#23788f" and lines["POLYCAB"]["width"] > lines["Nifty 50"]["width"]
    assert lines["Nifty 50"]["color"] == "#8f8478" and lines["Peers (equal weight)"]["color"] == "#c07818"
    others = [line["color"] for name, line in lines.items() if name != "POLYCAB"]
    assert "#23788f" not in others  # teal is only ever the chosen company
    assert line_names(app.table[0])[:3] == ["POLYCAB", "Nifty 50", "KEI"]
    for row, box in enumerate(("35, 120, 143", "143, 132, 120", "192, 120, 24")):  # teal, grey, ochre
        assert f"background-color: rgba({box}" in cell_style(app.table[0], row, 0)
    assert text(app).count(":blue-background[POLYCAB]") == 2  # the key, at the top and above the panels


def test_returns_are_green_for_a_gain_and_red_for_a_loss(app):
    app.run()
    for table in (app.table[0], app.tabs[4].table[0]):  # the price chart and the backtest
        for row, value in enumerate(table.value["Total return"]):
            colour = "236, 70, 71" if value.startswith("-") else "0, 168, 136"
            assert f"background-color: rgba({colour}" in cell_style(table, row, 1)


def has_block(app, key):
    return any(key in str(block.proto) for block in app.main.children.values())


def test_both_pages_open_with_the_picture_of_the_exchange(app):
    app.run()
    assert any("data:image/svg+xml;base64," in item.proto.body for item in app.get("html"))
    assert has_block(app, "banner_results")
    app.session_state["opened"] = False
    app.run()
    assert app.title[0].value == "Risk Tool"
    assert has_block(app, "banner_start") and not app.exception


def test_the_theme_file_and_the_page_use_the_same_boxes():
    theme = tomllib.loads((Path(__file__).parent.parent / ".streamlit" / "config.toml").read_text(encoding="utf-8"))["theme"]
    page = (Path(__file__).parent.parent / "app.py").read_text(encoding="utf-8")
    for colour in ("blue", "orange", "gray"):
        assert f'"{theme[colour + "BackgroundColor"]}"' in page
