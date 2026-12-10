import uuid
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from docs_assistant.config import EMBEDDING_DIM
from docs_assistant.providers.embeddings import FakeEmbedder
from docs_assistant.services.ingestion import ingest_folder
from docs_assistant.services.retrieval import SearchMode, search
from docs_assistant.storage.models import Chunk
from docs_assistant.storage.search import keyword_search

pytestmark = pytest.mark.db

DOCS = {
    "refund.md": "# Refund Policy\n\n## Window\n\nCustomers can get a refund within 30 days.\n",
    "expenses.md": "# Expenses\n\n## Meals\n\nLunch is reimbursed up to EUR 25.\n",
    "remote.md": "# Remote work\n\n## Rule\n\nEmployees work from home two days per week.\n",
    "code.md": "# Procedures\n\n## Incidents\n\nFollow procedure IR-7 for any outage.\n",
}


@pytest.fixture
def indexed(db_session: Session, tmp_path: Path) -> Session:
    for name, text in DOCS.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    ingest_folder(db_session, tmp_path, FakeEmbedder())
    return db_session


def test_best_passage_comes_first_with_its_location(indexed: Session) -> None:
    hits = search(indexed, FakeEmbedder(), "What is our refund policy?", k=3)
    assert hits[0].document_title == "Refund Policy"
    assert hits[0].section == "Window"
    assert hits[0].location == "Window"
    assert hits[0].vector_rank == 1
    assert hits[0].keyword_rank == 1


def test_exact_term_is_found_by_keyword_search(indexed: Session) -> None:
    hits = search(indexed, FakeEmbedder(), "IR-7", k=1)
    assert hits[0].document_title == "Procedures"
    assert hits[0].keyword_rank == 1


def test_k_limits_results_and_scores_decrease(indexed: Session) -> None:
    hits = search(indexed, FakeEmbedder(), "lunch reimbursed", k=2)
    assert len(hits) == 2
    assert hits[0].score >= hits[1].score


def test_wrong_embedding_size_is_refused(indexed: Session) -> None:
    with pytest.raises(ValueError, match="dimensions"):
        search(indexed, FakeEmbedder(dim=8), "refund")


def test_words_of_the_document_title_are_searchable(indexed: Session) -> None:
    hits = search(indexed, FakeEmbedder(), "Expenses", k=1)
    assert hits[0].document_title == "Expenses"
    assert hits[0].keyword_rank == 1


@pytest.mark.parametrize(
    "query", ["http://x.com/a?b=1&c=2 refund", "refund's & (policy) | !", "l'entreprise: refund"]
)
def test_special_characters_do_not_break_keyword_search(indexed: Session, query: str) -> None:
    hits = search(indexed, FakeEmbedder(), query, k=1)
    assert hits[0].document_title == "Refund Policy"
    assert hits[0].keyword_rank == 1


@pytest.mark.parametrize("query", ["", "   ", "?!"])
def test_query_without_words_returns_nothing(indexed: Session, query: str) -> None:
    assert search(indexed, FakeEmbedder(), query) == []


@pytest.mark.parametrize("k", [0, -1])
def test_invalid_k_is_refused(indexed: Session, k: int) -> None:
    with pytest.raises(ValueError, match="k"):
        search(indexed, FakeEmbedder(), "refund", k=k)


def _tickets_and_voucher(db_session: Session, tmp_path: Path) -> None:
    for i in range(5):
        (tmp_path / f"ticket{i}.md").write_text(
            f"# Ticket {i}\n\n## Notes\n\nThe customer called. The customer was happy. "
            "Every customer gets an answer.\n",
            encoding="utf-8",
        )
    (tmp_path / "loyalty.md").write_text(
        "# Loyalty\n\n## Points\n\nA voucher is worth EUR 10.\n", encoding="utf-8"
    )
    ingest_folder(db_session, tmp_path, FakeEmbedder())


def _first_title(db_session: Session, ids: list[uuid.UUID]) -> str:
    first = db_session.get(Chunk, ids[0])
    assert first is not None
    return first.document.title


def test_rare_word_beats_repeated_common_words(db_session: Session, tmp_path: Path) -> None:
    """Sans IDF, les passages qui répètent « customer » passaient devant le seul passage
    qui contient « voucher », le mot qui porte la question (cas réel du banc d'évaluation)."""
    _tickets_and_voucher(db_session, tmp_path)
    assert _first_title(db_session, keyword_search(db_session, "customer voucher", 6)) == "Loyalty"


def test_without_idf_repeated_common_words_win(db_session: Session, tmp_path: Path) -> None:
    # Ce que mesure l'ablation « mots sans IDF » : le classement d'avant l'IDF.
    _tickets_and_voucher(db_session, tmp_path)
    ids = keyword_search(db_session, "customer voucher", 6, idf_weighting=False)
    assert _first_title(db_session, ids).startswith("Ticket")


class _NoEmbedder:
    dim = EMBEDDING_DIM

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise AssertionError("la recherche par mots seule ne calcule pas d'embedding")


def test_keyword_mode_never_embeds_the_question(indexed: Session) -> None:
    hits = search(indexed, _NoEmbedder(), "refund days", k=2, mode=SearchMode.KEYWORDS)
    assert hits[0].document_title == "Refund Policy"
    assert all(h.vector_rank is None for h in hits)


def test_vector_mode_ignores_keywords(indexed: Session) -> None:
    hits = search(indexed, FakeEmbedder(), "refund days", k=2, mode=SearchMode.VECTORS)
    assert hits
    assert all(h.keyword_rank is None for h in hits)
