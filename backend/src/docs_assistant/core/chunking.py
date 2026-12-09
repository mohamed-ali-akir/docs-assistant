"""Découpage d'un document en passages (« chunks ») prêts à être indexés.

Règles :
- un passage ne mélange jamais deux pages ni deux sections, pour qu'une citation soit exacte ;
- un passage fait au plus `max_chars` caractères ; on coupe entre paragraphes, sinon entre
  phrases, sinon entre mots ;
- deux passages consécutifs d'une même section partagent jusqu'à `overlap_chars` caractères
  (les dernières phrases du précédent), pour ne pas perdre une idée coupée en deux.
"""

import re
from dataclasses import dataclass
from itertools import groupby

from docs_assistant.core.parsing import Block, ParsedDocument

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Þ0-9\"'(«])")


@dataclass(frozen=True)
class Chunk:
    ordinal: int
    content: str
    page: int | None
    section: str | None

    def context(self, title: str) -> str:
        """« Titre > Section » : situe le passage pour la recherche (vecteurs et plein texte)."""
        return f"{title} > {self.section}" if self.section else title

    def embedding_text(self, title: str) -> str:
        """Texte donné au modèle d'embedding : le contexte aide à retrouver le passage."""
        return f"{self.context(title)}\n{self.content}"


def split_sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE_END.split(text) if s.strip()]


def _split_long(piece: str, max_chars: int) -> list[str]:
    """Coupe un paragraphe trop long en phrases, puis une phrase trop longue en mots."""
    if len(piece) <= max_chars:
        return [piece]
    out: list[str] = []
    for sentence in split_sentences(piece):
        if len(sentence) <= max_chars:
            out.append(sentence)
            continue
        words, current = sentence.split(), ""
        for word in words:
            if current and len(current) + 1 + len(word) > max_chars:
                out.append(current)
                current = word
            else:
                current = f"{current} {word}" if current else word
        if current:
            out.append(current)
    return out


def _overlap_tail(pieces: list[str], overlap_chars: int) -> list[str]:
    """Dernières phrases des morceaux, dans la limite de overlap_chars."""
    tail: list[str] = []
    size = 0
    for sentence in reversed([s for p in pieces for s in split_sentences(p)]):
        if size + len(sentence) > overlap_chars:
            break
        tail.insert(0, sentence)
        size += len(sentence) + 1
    return tail


def _pack(pieces: list[str], max_chars: int, overlap_chars: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    fresh = 0  # nombre de morceaux nouveaux (hors chevauchement) dans current
    for piece in pieces:
        candidate = " ".join([*current, piece])
        if current and len(candidate) > max_chars:
            chunks.append(" ".join(current))
            current = _overlap_tail(current, overlap_chars)
            if len(" ".join([*current, piece])) > max_chars:
                current = []
            fresh = 0
        current.append(piece)
        fresh += 1
    if current and fresh:
        chunks.append(" ".join(current))
    return chunks


def chunk_document(
    doc: ParsedDocument, max_chars: int = 1000, overlap_chars: int = 150
) -> list[Chunk]:
    if overlap_chars >= max_chars:
        raise ValueError("overlap_chars doit être inférieur à max_chars")

    def location(block: Block) -> tuple[int | None, str | None]:
        return (block.page, block.section)

    chunks: list[Chunk] = []
    for (page, section), group in groupby(doc.blocks, key=location):
        pieces = [p for block in group for p in _split_long(block.text, max_chars)]
        for content in _pack(pieces, max_chars, overlap_chars):
            chunks.append(Chunk(len(chunks), content, page, section))
    return chunks
