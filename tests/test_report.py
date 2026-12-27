import pandas as pd
import pypdfium2
import pytest

from src import report


@pytest.mark.parametrize("lines_before", range(0, 50, 7))
def test_a_heading_stays_on_the_page_of_its_table(monkeypatch, lines_before):
    pages = []
    for name in ("draw_heading", "draw_table"):
        original = getattr(report.Report, name)

        def spy(self, content, original=original):
            pages.append(self.page_no())
            original(self, content)
            pages.append(self.page_no())
        monkeypatch.setattr(report.Report, name, spy)
    table = pd.DataFrame({"Company": list("ABCDEF"), "Beta": ["1.00"] * 6})
    report.make_pdf([*[("text", "A line.")] * lines_before, ("heading", "Peers"), ("text", "All."), ("table", table)], "Footer")
    assert len(set(pages)) == 1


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


def test_every_page_has_the_seal_and_nothing_is_printed_over_it():
    table = pd.DataFrame({"Name": ["A"] * 60, "Value": ["1"] * 60})
    blocks = [("text", "One short line."), ("new_page", None), ("table", table), *[("text", "A long line of text. " * 30)] * 30]
    corners = [page.convert("RGB").crop([int(place * page.width / 210) for place in (175.5, 275, 195.5, 295)])
               for page in report.page_images(report.make_pdf(blocks, "Footer. " * 15))]
    assert len(corners) > 3 and corners[0].getextrema()[1][0] < 230  # green falls well below white, so the seal is there
    assert all(corner.tobytes() == corners[0].tobytes() for corner in corners)
