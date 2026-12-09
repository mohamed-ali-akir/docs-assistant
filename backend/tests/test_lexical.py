import pytest

from docs_assistant.core.lexical import idf


def test_rare_word_weighs_more_than_common_word() -> None:
    assert idf(1000, 1) > idf(1000, 100) > idf(1000, 900) > 0


def test_word_present_everywhere_still_has_a_positive_weight() -> None:
    assert idf(10, 10) > 0


def test_word_absent_from_the_corpus_has_the_highest_weight() -> None:
    assert idf(10, 0) > idf(10, 1)


@pytest.mark.parametrize(("total", "df"), [(10, 11), (10, -1), (-1, 0)])
def test_impossible_frequencies_are_refused(total: int, df: int) -> None:
    with pytest.raises(ValueError, match="document_frequency"):
        idf(total, df)
