"""Turn the results page into a PDF.

The page hands over a list of blocks, in order: [(kind, content), ...]. Each kind has a draw_ method below.
"""
import io
import math
import re
from pathlib import Path
from threading import Lock

import matplotlib
import pandas as pd
import pypdfium2
from fpdf import FPDF
from fpdf.enums import TableCellFillMode
from fpdf.fonts import FontFace
from matplotlib.figure import Figure

FONTS = Path(matplotlib.get_data_path()) / "fonts" / "ttf"  # these fonts have ₹, √ and Σ; the PDF built-in ones do not
INK, MUTED, LINE = (45, 27, 22), (111, 90, 80), (228, 212, 185)
MAROON, CREAM = (123, 30, 58), (253, 240, 216)  # the title, as on the page
matplotlib.rcParams["font.family"] = "DejaVu Serif"
WIDTH = 180  # mm between the margins of an A4 page


class Report(FPDF):
    def __init__(self, footer, colours, company):
        super().__init__()
        self.footer_text = footer
        self.colours = colours  # {name: colour of its box}, for the company, the indices and the peers
        self.company = company  # its name is bold in tables and charts
        for style, name in [("", "DejaVuSerif"), ("B", "DejaVuSerif-Bold"), ("I", "DejaVuSerif-Italic")]:
            self.add_font("body", style, FONTS / f"{name}.ttf")
        self.set_margins(15, 15)
        self.set_auto_page_break(True, 18)
        self.add_page()

    def footer(self):
        self.set_y(-12)
        self.write_line(f"{self.footer_text}  Page {self.page_no()} of {{nb}}", 6.5, colour=MUTED)

    def write_line(self, text, size, style="", colour=INK, gap=0.0, markdown=False):
        self.set_font("body", style, size)
        self.set_text_color(*colour)
        look = dict(w=WIDTH, h=size * 0.53, text=text, markdown=markdown, align="L", new_x="LMARGIN", new_y="NEXT")
        if self.will_page_break(self.multi_cell(**look, dry_run=True, output="HEIGHT")):
            self.add_page()  # so no paragraph leaves one line on the next page
        self.multi_cell(**look)
        self.ln(gap)

    # ---------- One method for each kind of block

    def draw_title(self, text):
        with self.local_context(text_color=CREAM, fill_color=MAROON):  # so the tables do not take these colours
            self.set_font("body", "B", 18)
            self.multi_cell(WIDTH, 9.5, text, align="L", fill=True, padding=5, new_x="LMARGIN", new_y="NEXT")
        self.ln(4)

    def draw_heading(self, text):
        self.ln(3)
        self.write_line(text, 13, "B", gap=1.5)

    def draw_subheading(self, text):
        self.write_line(text, 10.5, "B", gap=1)

    def draw_text(self, markdown):
        for paragraph in paragraphs(markdown):
            self.write_line(paragraph, 9, gap=1.8, markdown=True)

    def draw_note(self, text):
        self.write_line(f"* {text}", 7.5, colour=MUTED, gap=1.5)

    def draw_new_page(self, _):
        self.add_page()

    def draw_table(self, frame):
        """A table. Columns of numbers go to the right, texts to the left."""
        self.set_font("body", "B", 8)  # bold while measuring, as the company's row is
        self.set_text_color(*INK)
        self.set_draw_color(*LINE)
        rows = [[str(value) for value in row] for row in frame.itertuples(index=False)]
        columns = [[str(name), *(row[place] for row in rows)] for place, name in enumerate(frame.columns)]
        widths = [min(max(self.get_string_width(value) for value in column), 55) + 4 for column in columns]
        self.set_font("body", "", 8)
        numbers = [all(re.match(r"[-–\d][^(]*$", value) for value in column[1:]) for column in columns]  # a number with dates is a text
        with self.table(width=WIDTH, col_widths=widths, line_height=5, padding=1, markdown=False, borders_layout="HORIZONTAL_LINES",
                        cell_fill_mode=TableCellFillMode.NONE,
                        text_align=["RIGHT" if is_number else "LEFT" for is_number in numbers]) as table:
            table.row([column[0] for column in columns])
            for values in rows:
                bold = "B" if values[0] == self.company else ""
                row = table.row()
                row.cell(values[0], style=FontFace(emphasis=bold, fill_color=self.colours.get(values[0])))
                for value in values[1:]:
                    row.cell(value, style=FontFace(emphasis=bold))
        self.ln(3)

    def chart(self, figure):
        """A drawn figure, as wide as the page, with the names on its axes in boxes of their colours."""
        for name in [*figure.axes[0].get_xticklabels(), *figure.axes[0].get_yticklabels()]:
            if name.get_text() in self.colours:
                name.set_bbox({"facecolor": self.colours[name.get_text()], "edgecolor": "none", "pad": 1.5})
                name.set_fontweight("bold" if name.get_text() == self.company else "normal")
        picture = io.BytesIO()
        figure.savefig(picture, format="png", dpi=170)
        wide, high = figure.get_size_inches()
        self.image(picture, w=WIDTH, h=WIDTH * high / wide)
        self.ln(2)

    def draw_lines(self, content):
        self.chart(line_figure(*content))

    def draw_bars(self, content):
        self.chart(bar_figure(*content))

    def draw_heatmap(self, content):
        self.chart(heat_figure(*content))

    def draw_dots(self, content):
        self.chart(dot_figure(*content))


HEADINGS = ("heading", "subheading")


def room_for(kind, content):
    """Roughly how many mm of the page a block takes."""
    if kind == "text":
        return sum(5 * (len(paragraph) // 100 + 1) + 2 for paragraph in paragraphs(content))
    return {"lines": lambda: 70, "dots": lambda: 80, "bars": lambda: 22 + 7 * len(content[0]),
            "heatmap": lambda: 34 + 7.5 * max(len(content[1]), 4), "table": lambda: table_room(content)}.get(kind, lambda: 12)()


def table_room(frame):
    """Long texts wrap, so the lines of each row are counted, with about 1.75 mm for a letter."""
    rows = [[1.75 * len(str(value)) for value in row] for row in [frame.columns, *frame.itertuples(index=False)]]
    widths = [min(max(column), 55) + 4 for column in zip(*rows)]
    share = WIDTH / sum(widths)
    return sum(3 + 5 * max(math.ceil(value / (width * share - 2)) for value, width in zip(row, widths)) for row in rows)


def room_together(blocks):
    """The room for a heading with its text and its first chart or table, which should share a page."""
    room = 0
    for place, (kind, content) in enumerate(blocks):
        if place and kind in HEADINGS and blocks[place - 1][0] not in HEADINGS:
            break
        room += room_for(kind, content)
        if kind not in (*HEADINGS, "text", "note"):
            break
    return room


def make_pdf(blocks, footer, colours=None, company=None):
    pdf = Report(footer, colours or {}, company)
    for place, (kind, content) in enumerate(blocks):
        # A text right above a table introduces it. After a heading, the heading has already made the room for both.
        introduces = kind == "text" and [each for each, _ in blocks[place + 1:place + 2]] == ["table"] and (
            place == 0 or blocks[place - 1][0] not in HEADINGS)
        if kind in (*HEADINGS, "table") or introduces:
            room = room_together(blocks[place:])
            if room < 250 and pdf.get_y() + room > 279:  # 279 mm: where the footer's margin begins
                pdf.add_page()
        getattr(pdf, f"draw_{kind}")(content)
    return bytes(pdf.output())


PDFIUM = Lock()  # the library below can only do one PDF at a time, and several people may use the app


def page_images(pdf):
    """The pages as pictures for the preview: these fit any screen, which PDF viewers on a phone do not."""
    with PDFIUM, pypdfium2.PdfDocument(pdf) as document:
        return [page.render(scale=2).to_pil() for page in document]


def paragraphs(markdown):
    """Split the page's text at empty lines and bullets, and mark *italic* the way the PDF library wants it."""
    parts = re.split(r"\n\s*\n|\n(?=- )", markdown.strip())
    parts = [re.sub(r"\s+", " ", part).strip() for part in parts]
    parts = [re.sub(r"(?<!\*)\*([^* ][^*]*)\*(?!\*)", r"__\1__", part) for part in parts]
    return ["• " + part[2:] if part.startswith("- ") else part for part in parts]


# ---------- Charts

def empty_figure(height):
    figure = Figure(figsize=(8, height), layout="constrained")
    axes = figure.add_subplot()
    axes.spines[["top", "right", "left"]].set_visible(False)
    axes.spines["bottom"].set_color("#e4d4b9")
    axes.tick_params(length=0, labelsize=8, labelcolor="#6f5a50")
    axes.set_axisbelow(True)
    return figure, axes


def line_figure(dates, lines, unit=""):
    """lines: {name: (values, colour)}"""
    figure, axes = empty_figure(3)
    for (name, (values, colour)), dash in zip(lines.items(), ["-", "--", ":", "-."]):
        axes.plot(pd.to_datetime(dates), values, dash, color=colour, linewidth=2 if dash == "-" else 1.4, label=name)
    axes.grid(axis="y", color="#efe4d0", linewidth=0.7)
    axes.yaxis.set_major_formatter(lambda value, _: f"{value:,.10g}{unit}")
    figure.legend(loc="outside upper left", ncols=2, frameon=False, fontsize=8)
    return figure


def bar_figure(values, colours, middle):
    """Yearly swings, one bar for each company, and a line at the middle value of the peers."""
    figure, axes = empty_figure(0.9 + 0.3 * len(values))
    bars = axes.barh(values.index, values * 100, color=colours, height=0.7)
    axes.bar_label(bars, [f"{value * 100:.1f}%" for value in values], padding=3, fontsize=8,
                   bbox=dict(facecolor="white", edgecolor="none", pad=1))  # so the dashed line does not cross a number
    axes.axvline(middle * 100, color="#6f5a50", linestyle="--", linewidth=1.4)
    axes.set_title(f"Dashed line: middle value of the peers, {middle * 100:.1f}%", fontsize=8, color="#6f5a50", loc="left")
    axes.set_xticks([])
    axes.margins(x=0.1)
    return figure


def heat_figure(matrix, names, colours):
    """colours: [[position from 0 to 1, colour], ...], for correlations from -1 to 1."""
    figure, axes = empty_figure(1.4 + 0.33 * max(len(names), 4))
    scale = matplotlib.colors.LinearSegmentedColormap.from_list("correlation", colours)
    axes.imshow(matrix, cmap=scale, vmin=-1, vmax=1, aspect="auto")
    axes.set_xticks(range(len(names)), names, rotation=45, ha="right")
    axes.set_yticks(range(len(names)), names)
    if len(names) <= 11:
        for y, row in enumerate(matrix):
            for x, value in enumerate(row):
                axes.text(x, y, f"{value:.2f}", ha="center", va="center", fontsize=8, color="white" if value > 0.6 else "black")
    return figure


def dot_figure(market, stock, slope, company, dot_colour, line_colour, base):
    figure, axes = empty_figure(3.4)
    axes.scatter(market * 100, stock * 100, s=9, color=dot_colour, alpha=0.35, linewidths=0, label="One day")
    ends = pd.Series([market.min(), market.max()])
    axes.plot(ends * 100, (stock.mean() + slope * (ends - market.mean())) * 100, color=line_colour, linewidth=2,
              label=f"Regression line: slope {slope:.2f} (beta)")
    axes.grid(color="#efe4d0", linewidth=0.7)
    axes.set_xlabel(f"{base}, move in a day (%)", fontsize=8)
    axes.set_ylabel(f"{company}, move in a day (%)", fontsize=8)
    figure.legend(loc="outside upper left", ncols=2, frameon=False, fontsize=8)
    return figure
