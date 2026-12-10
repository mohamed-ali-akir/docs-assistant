"""Lecture des fichiers : chaque format devient une suite de blocs de texte localisés.

Un bloc garde sa page (PDF) ou sa section (titre le plus proche au-dessus), pour que les
citations puissent dire d'où vient un passage.
"""

import re
import zipfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from docx import Document as DocxDocument
from docx.table import Table
from pypdf import PdfReader

SUPPORTED_SUFFIXES = (".pdf", ".docx", ".md", ".markdown", ".html", ".htm", ".txt")


@dataclass(frozen=True)
class Block:
    text: str
    page: int | None = None
    section: str | None = None


@dataclass(frozen=True)
class ParsedDocument:
    title: str
    blocks: tuple[Block, ...]

    @property
    def text(self) -> str:
        return "\n\n".join(b.text for b in self.blocks)


class DocumentTooLargeError(ValueError):
    """Document refusé parce qu'il dépasse une limite de taille."""


class UnsupportedFormatError(ValueError):
    pass


def _clean(text: str) -> str:
    return re.sub(r"[ \t\u00a0]+", " ", text).strip()


def _read_text(path: Path) -> str:
    """Texte d'un fichier en UTF-8 (avec ou sans BOM), sinon en Windows-1252 : les vieux
    fichiers .txt d'entreprise sont souvent dans l'encodage par défaut de Windows."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _title_from_name(path: Path) -> str:
    return path.stem.replace("-", " ").replace("_", " ").strip().capitalize()


_UPPER = "A-ZÀ-ÖØ-Þ"
# Un PDF ne dit pas où sont ses titres. Deux indices : la police (gras ou plus grande que le
# corps du texte) et, pour les PDF sans style, la numérotation (« 2. Meals »).
_PDF_NUMBERED_HEADING = re.compile(rf"^\d+(\.\d+)*\.\s+[{_UPPER}].{{0,70}}$")
_STARTS_LOWER = re.compile(r"^[a-zà-ÿ]")


@dataclass(frozen=True)
class _PdfLine:
    text: str
    size: float
    bold: bool


def _pdf_lines(page: Any) -> list[_PdfLine]:
    """Lignes d'une page avec la taille et la graisse de leur police."""
    lines: list[_PdfLine] = []

    def visit(text: str, _cm: Any, _tm: Any, font: Any, size: float) -> None:
        name = str(font.get("/BaseFont", "")) if font else ""
        bold = "bold" in name.lower()
        for piece in text.splitlines():
            if piece.strip():
                lines.append(_PdfLine(piece.strip(), float(size), bold))

    page.extract_text(visitor_text=visit)
    return lines


def _is_pdf_heading(line: _PdfLine, next_line: str, body_size: float) -> bool:
    """Ligne courte, mise en valeur ou numérotée, qui ne se poursuit pas à la ligne suivante."""
    text = line.text
    if len(text) > 100 or text.endswith((".", ":", ",", ";")) or _STARTS_LOWER.match(next_line):
        return False
    styled = line.bold or line.size > body_size * 1.1
    return (styled and not _STARTS_LOWER.match(text)) or bool(_PDF_NUMBERED_HEADING.match(text))


def parse_pdf(path: Path) -> ParsedDocument:
    reader = PdfReader(path)
    meta_title = reader.metadata.title if reader.metadata else None
    title = str(meta_title) if meta_title else _title_from_name(path)
    pages = [_pdf_lines(page) for page in reader.pages]
    # Taille du corps du texte : la plus fréquente, pondérée par le nombre de caractères.
    sizes = Counter[float]()
    for line in (ln for page in pages for ln in page):
        sizes[line.size] += len(line.text)
    body_size = sizes.most_common(1)[0][0] if sizes else 0.0

    # Chaque ligne est rangée sous (page, section) ; un titre ouvre une nouvelle section.
    groups: list[tuple[int, str | None, list[str]]] = []
    section: str | None = None
    for number, lines in enumerate(pages, start=1):
        groups.append((number, section, []))
        for i, line in enumerate(lines):
            if line.text == title:
                continue
            next_text = lines[i + 1].text if i + 1 < len(lines) else ""
            if _is_pdf_heading(line, next_text, body_size):
                section = line.text
                groups.append((number, section, []))
            else:
                groups[-1][2].append(line.text)
    blocks = [
        Block(text, page=number, section=group_section)
        for number, group_section, group_lines in groups
        if (text := _clean(" ".join(group_lines)))
    ]
    return ParsedDocument(title, tuple(blocks))


# Un DOCX est une archive zip : quelques centaines de Ko peuvent se décompresser en
# centaines de Mo de XML (bombe de décompression). La taille déclarée de chaque membre
# borne aussi la lecture : zipfile ne rend jamais plus d'octets que cette taille.
MAX_DOCX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024


def _check_docx_archive(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            inflated = sum(member.file_size for member in archive.infolist())
    except zipfile.BadZipFile:
        return  # python-docx refusera le fichier avec son propre message
    if inflated > MAX_DOCX_UNCOMPRESSED_BYTES:
        limit_mb = MAX_DOCX_UNCOMPRESSED_BYTES // (1024 * 1024)
        raise DocumentTooLargeError(f"DOCX trop gros une fois décompressé (max {limit_mb} Mo)")


def parse_docx(path: Path) -> ParsedDocument:
    _check_docx_archive(path)
    doc = DocxDocument(str(path))
    title = doc.core_properties.title or ""
    section: str | None = None
    blocks: list[Block] = []
    # Paragraphes et tableaux, dans l'ordre du document.
    for item in doc.iter_inner_content():
        if isinstance(item, Table):
            for row in item.rows:
                cells = [_clean(c.text) for c in row.cells]
                text = " | ".join(dict.fromkeys(c for c in cells if c))
                if text:
                    blocks.append(Block(text, section=section))
            continue
        text = _clean(item.text)
        if not text:
            continue
        style = (item.style.name if item.style is not None else "") or ""
        if style == "Title":
            title = title or text
        elif style.startswith(("Heading", "Titre")):
            section = text
        else:
            blocks.append(Block(text, section=section))
    return ParsedDocument(title or _title_from_name(path), tuple(blocks))


_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*$")


def parse_markdown(path: Path) -> ParsedDocument:
    title = ""
    section: str | None = None
    blocks: list[Block] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            blocks.append(Block(_clean(" ".join(paragraph)), section=section))
            paragraph.clear()

    in_code = False
    for line in _read_text(path).splitlines():
        if line.strip().startswith(("```", "~~~")):
            in_code = not in_code
        heading = None if in_code else _MD_HEADING.match(line.strip())
        if heading:
            flush()
            if len(heading.group(1)) == 1 and not title:
                title = heading.group(2)
            else:
                section = heading.group(2)
        elif line.strip():
            paragraph.append(line.strip())
        else:
            flush()
    flush()
    return ParsedDocument(title or _title_from_name(path), tuple(blocks))


_HTML_BLOCKS = ["h2", "h3", "h4", "p", "li", "td", "th", "dt", "dd", "blockquote", "pre", "div"]


def parse_html(path: Path) -> ParsedDocument:
    soup = BeautifulSoup(_read_text(path), "html.parser")
    for noise in soup(["script", "style", "nav", "footer", "header"]):
        noise.decompose()
    h1 = soup.find("h1")
    title = _clean(h1.get_text()) if h1 else ""
    if not title and soup.title:
        title = _clean(soup.title.get_text())
    section: str | None = None
    blocks: list[Block] = []
    for el in soup.find_all(_HTML_BLOCKS):
        if el.find(_HTML_BLOCKS) is None:
            text = _clean(el.get_text(" "))
        else:
            # Un bloc qui en contient d'autres laisse parler ses enfants ; on garde seulement
            # son texte direct (« Note : <p>...</p> »), sinon il serait perdu.
            text = _clean(" ".join(el.find_all(string=True, recursive=False)))
        if not text:
            continue
        if el.name in ("h2", "h3", "h4"):
            section = text
        else:
            blocks.append(Block(text, section=section))
    return ParsedDocument(title or _title_from_name(path), tuple(blocks))


def _looks_like_heading(text: str) -> bool:
    return "\n" not in text and len(text) <= 80 and not text.endswith((".", ":", "!", "?", ";"))


def parse_text(path: Path) -> ParsedDocument:
    parts = [p.strip() for p in re.split(r"\n\s*\n", _read_text(path))]
    parts = [p for p in parts if p]

    def is_heading(i: int) -> bool:
        # Un titre est court, sans ponctuation finale, et suivi d'un vrai paragraphe.
        nxt = parts[i + 1] if i + 1 < len(parts) else None
        return _looks_like_heading(parts[i]) and nxt is not None and not _looks_like_heading(nxt)

    title = ""
    if len(parts) > 1 and _looks_like_heading(parts[0]):
        first = parts.pop(0)
        title = first.title() if first.isupper() else first
    section: str | None = None
    blocks: list[Block] = []
    for i, text in enumerate(parts):
        if is_heading(i):
            section = text
        else:
            blocks.append(Block(_clean(text.replace("\n", " ")), section=section))
    return ParsedDocument(title or _title_from_name(path), tuple(blocks))


PARSERS: dict[str, Callable[[Path], ParsedDocument]] = {
    ".pdf": parse_pdf,
    ".docx": parse_docx,
    ".md": parse_markdown,
    ".markdown": parse_markdown,
    ".html": parse_html,
    ".htm": parse_html,
    ".txt": parse_text,
}


def parse(path: Path) -> ParsedDocument:
    parser = PARSERS.get(path.suffix.lower())
    if parser is None:
        raise UnsupportedFormatError(f"format non pris en charge : {path.suffix}")
    return parser(path)
