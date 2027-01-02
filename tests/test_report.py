import pandas as pd
import pypdfium2
import pytest

from src import report


@pytest.mark.parametrize("text", ["1.00", "-25.2% (5 February 2020 to 23 March 2020), and some more words"])
@pytest.mark.parametrize("lines_before", range(0, 50, 7))
def test_a_heading_stays_on_the_page_of_its_table(monkeypatch, lines_before, text):
    pages = []
    for name in ("draw_heading", "draw_table"):
        original = getattr(report.Report, name)

        def spy(self, content, original=original):
            pages.append(self.page_no())
            original(self, content)
            pages.append(self.page_no())
        monkeypatch.setattr(report.Report, name, spy)
    table = pd.DataFrame({"Company": list("ABCDEF"), "Beta": [text] * 6, "Fall": [text] * 6, "Worst": [text] * 6})
    report.make_pdf([*[("text", "A line.")] * lines_before, ("heading", "Peers"), ("text", "All."), ("table", table)], "Footer")
    assert len(set(pages)) == 1


def test_a_line_above_a_table_goes_with_it_to_the_next_page():
    table = pd.DataFrame({"Industry": ["Banks"] * 5, "Share of money": ["20.0%"] * 5})
    for lines_before in range(20, 40):  # so the line lands at every height near the end of the page
        pdf = report.make_pdf([("text", "Filler.")] * lines_before + [("note", "x"), ("text", "The biggest industry."), ("table", table)], "Footer")
        with pypdfium2.PdfDocument(pdf) as document:
            pages = [page.get_textpage().get_text_range() for page in document]
        assert [("The biggest" in page) for page in pages] == [("Share of money" in page) for page in pages]


def test_a_note_does_not_leave_a_line_on_the_next_page():
    for lines_before in range(30, 40):
        pdf = report.make_pdf([*[("text", "A line.")] * lines_before, ("note", "first " + "word " * 80 + "last")], "Footer")
        with pypdfium2.PdfDocument(pdf) as document:
            pages = [page.get_textpage().get_text_range() for page in document]
        assert [("first" in page) == ("last" in page) for page in pages] == [True] * len(pages)


def test_bullets_and_italics_are_ready_for_the_pdf():
    assert report.paragraphs("**A.** one\ntwo *three*\n\n- **B:** four\n  five\n- six") == [
        "**A.** one two __three__", "• **B:** four five", "• six"]


def test_page_images_shows_every_page():
    pdf = report.make_pdf([("text", "One."), ("new_page", None), ("text", "Two.")], "Footer")
    pages = report.page_images(pdf)
    assert len(pages) == 2 and all(page.height > page.width > 1000 for page in pages)


def test_a_long_symbol_stays_on_one_line():
    table = pd.DataFrame({"Symbol": ["APOLLOHOSP"], "Name": ["Yatharth Hospital & Trauma Care Services Limited"],
                          "Market cap (₹ crore)": ["135,984"], "Beta": ["0.60"], "Biggest fall": ["-18.5%"], "From peak": ["-1.8%"]})
    pdf = report.make_pdf([("table", table)], "Footer", {"APOLLOHOSP": "#d3e5f9"}, "APOLLOHOSP")
    with pypdfium2.PdfDocument(pdf) as document:
        assert "APOLLOHOSP" in document[0].get_textpage().get_text_range()


def test_the_maroon_of_the_title_does_not_run_into_the_tables():
    table = pd.DataFrame({"Name": ["A", "B"], "Value": ["1", "2"]})
    page = pypdfium2.PdfDocument(report.make_pdf([("title", "A company"), ("table", table)], "Footer"))[0]
    pixels = page.render(scale=1).to_pil().convert("RGB").get_flattened_data()
    assert 0.03 < sum(pixel == report.MAROON for pixel in pixels) / len(pixels) < 0.08  # only the band of the title
