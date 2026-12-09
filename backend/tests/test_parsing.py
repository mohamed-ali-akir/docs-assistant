from pathlib import Path

import pytest

from docs_assistant.core.parsing import Block, UnsupportedFormatError, parse
from scripts.corpus_cles import KeyDoc, s
from scripts.generer_corpus import write_doc

SAMPLE_SECTIONS = (
    s("1. Refund window", "Customers can ask for a refund within 30 days.", "Second paragraph."),
    s("2. Processing", "Refunds take 5 to 7 business days."),
)


def _sample(fmt: str, tmp_path: Path) -> Path:
    doc = KeyDoc("sample", "Sample Policy", fmt, SAMPLE_SECTIONS, frozenset({0}))
    return write_doc(doc, tmp_path)


@pytest.mark.parametrize("fmt", ["pdf", "docx", "md", "html", "txt"])
def test_each_format_keeps_title_text_and_section(fmt: str, tmp_path: Path) -> None:
    parsed = parse(_sample(fmt, tmp_path))

    assert parsed.title.lower() == "sample policy"
    assert "within 30 days" in parsed.text
    assert "5 to 7 business days" in parsed.text
    refund_block = next(b for b in parsed.blocks if "30 days" in b.text)
    assert refund_block.section == "1. Refund window"
    processing_block = next(b for b in parsed.blocks if "5 to 7" in b.text)
    assert processing_block.section == "2. Processing"


def test_pdf_blocks_know_their_page(tmp_path: Path) -> None:
    parsed = parse(_sample("pdf", tmp_path))
    pages = {b.section: b.page for b in parsed.blocks}
    assert pages == {"1. Refund window": 1, "2. Processing": 2}


def test_html_ignores_navigation_and_footer(tmp_path: Path) -> None:
    parsed = parse(_sample("html", tmp_path))
    assert "intranet" not in parsed.text
    assert "internal use only" not in parsed.text


def test_unknown_format_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "image.png"
    path.write_bytes(b"\x89PNG")
    with pytest.raises(UnsupportedFormatError):
        parse(path)


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_markdown_heading_directly_followed_by_text(tmp_path: Path) -> None:
    parsed = parse(_write(tmp_path, "a.md", "# Policy\n## Window\nCustomers have 30 days.\n"))
    assert parsed.blocks == (Block("Customers have 30 days.", section="Window"),)


def test_txt_short_line_without_period_is_kept_as_text(tmp_path: Path) -> None:
    text = "RULES\n\nRefunds\n\nRefunds are processed within 5 business days\n\nShort note\n"
    parsed = parse(_write(tmp_path, "a.txt", text))
    assert parsed.title == "Rules"
    assert "within 5 business days" in parsed.text
    assert "Short note" in parsed.text


def test_txt_title_keeps_its_case(tmp_path: Path) -> None:
    parsed = parse(_write(tmp_path, "a.txt", "API guide for the IT team\n\nSome body text.\n"))
    assert parsed.title == "API guide for the IT team"


def test_html_text_in_div_is_kept_and_nested_text_is_not_duplicated(tmp_path: Path) -> None:
    html = (
        "<html><body><h1>T</h1><div>Refunds within 30 days</div>"
        "<ul><li><p>Free shipping over EUR 60</p></li></ul></body></html>"
    )
    parsed = parse(_write(tmp_path, "a.html", html))
    assert [b.text for b in parsed.blocks] == [
        "Refunds within 30 days",
        "Free shipping over EUR 60",
    ]


def test_docx_tables_are_indexed(tmp_path: Path) -> None:
    from docx import Document as DocxDocument

    d = DocxDocument()
    d.add_heading("Prices", level=1)
    table = d.add_table(rows=2, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Plan", "Price"
    table.cell(1, 0).text, table.cell(1, 1).text = "Pro", "EUR 9.99"
    d.save(str(tmp_path / "t.docx"))

    parsed = parse(tmp_path / "t.docx")
    assert Block("Pro | EUR 9.99", section="Prices") in parsed.blocks


def test_pdf_wrapped_numbered_item_is_not_a_heading_and_accents_are_headings(
    tmp_path: Path,
) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(tmp_path / "p.pdf"), pagesize=A4)
    for y, line in [
        (800, "2. Éligibilité"),
        (780, "Tous les salariés sont concernés."),
        (760, "1. Open the return form on your"),
        (740, "account page and print the label."),
    ]:
        c.drawString(50, y, line)
    c.save()

    parsed = parse(tmp_path / "p.pdf")
    assert {b.section for b in parsed.blocks} == {"2. Éligibilité"}
    assert "1. Open the return form on your account page" in parsed.text


def test_pdf_unnumbered_bold_headings_become_sections(tmp_path: Path) -> None:
    doc = KeyDoc(
        "plain",
        "Plain Policy",
        "pdf",
        (s("Customer data", "Kept 3 years."), s("Logs", "Kept 1 year.")),
    )
    parsed = parse(write_doc(doc, tmp_path))
    assert [(b.section, b.text) for b in parsed.blocks] == [
        ("Customer data", "Kept 3 years."),
        ("Logs", "Kept 1 year."),
    ]
