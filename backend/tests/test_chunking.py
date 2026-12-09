from itertools import pairwise

import pytest

from docs_assistant.core.chunking import chunk_document, split_sentences
from docs_assistant.core.parsing import Block, ParsedDocument


def _doc(*blocks: Block) -> ParsedDocument:
    return ParsedDocument("Doc", blocks)


def _sentences(n: int, prefix: str = "Sentence") -> str:
    return " ".join(f"{prefix} number {i} says something useful." for i in range(n))


def test_small_blocks_of_one_section_become_one_chunk() -> None:
    chunks = chunk_document(
        _doc(Block("A first idea.", section="S"), Block("A second.", section="S"))
    )
    assert [c.content for c in chunks] == ["A first idea. A second."]
    assert chunks[0].section == "S"


def test_chunks_never_mix_pages_or_sections() -> None:
    doc = _doc(
        Block("Page one text.", page=1, section="A"),
        Block("Page two text.", page=2, section="A"),
        Block("Other section.", page=2, section="B"),
    )
    chunks = chunk_document(doc)
    assert [(c.page, c.section) for c in chunks] == [(1, "A"), (2, "A"), (2, "B")]
    assert [c.ordinal for c in chunks] == [0, 1, 2]


def test_long_text_is_split_under_max_chars_with_overlap() -> None:
    chunks = chunk_document(
        _doc(Block(_sentences(60), section="S")), max_chars=300, overlap_chars=80
    )
    assert len(chunks) > 5
    assert all(len(c.content) <= 300 for c in chunks)
    for previous, current in pairwise(chunks):
        last_sentence = split_sentences(previous.content)[-1]
        assert current.content.startswith(last_sentence)


def test_no_text_is_lost() -> None:
    text = _sentences(40)
    chunks = chunk_document(_doc(Block(text)), max_chars=250, overlap_chars=0)
    assert " ".join(c.content for c in chunks) == text


def test_a_single_huge_word_run_is_cut_between_words() -> None:
    chunks = chunk_document(_doc(Block("word " * 500)), max_chars=200, overlap_chars=0)
    assert all(len(c.content) <= 200 for c in chunks)
    assert sum(c.content.count("word") for c in chunks) == 500


def test_overlap_must_be_smaller_than_chunk() -> None:
    with pytest.raises(ValueError, match="overlap_chars"):
        chunk_document(_doc(Block("x")), max_chars=100, overlap_chars=100)


def test_embedding_text_carries_title_and_section() -> None:
    chunk = chunk_document(_doc(Block("Body.", section="Refunds")))[0]
    assert chunk.embedding_text("Policy") == "Policy > Refunds\nBody."
