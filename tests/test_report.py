import pandas as pd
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
