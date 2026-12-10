from pathlib import Path

import pytest
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from docs_assistant.cli import app
from docs_assistant.core.evaluation import Case
from docs_assistant.providers.embeddings import FakeEmbedder
from docs_assistant.providers.llm import FakeLLM
from docs_assistant.services.evaluation import evaluate, load_reference
from docs_assistant.services.ingestion import ingest_folder

pytestmark = pytest.mark.db

DOCS = {
    "refund.md": "# Refund Policy\n\n## Window\n\nCustomers can get a refund within 30 days.\n",
    "expenses.md": "# Expenses\n\n## Meals\n\nLunch is reimbursed up to EUR 25.\n",
}
REFERENCE = (
    '{"question": "How many days for a refund?", "expected_source": "refund.md",'
    ' "expected_facts": [["30 days", "30 jours"]]}\n'
    '{"question": "How much is lunch reimbursed?", "expected_source": "expenses.md",'
    ' "expected_facts": ["EUR 25"]}\n'
    '{"question": "Who won the 2018 World Cup?", "expected_source": null}\n'
)


@pytest.fixture
def indexed(db_session: Session, tmp_path: Path) -> Session:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    for name, text in DOCS.items():
        (corpus / name).write_text(text, encoding="utf-8")
    ingest_folder(db_session, corpus, FakeEmbedder())
    return db_session


@pytest.fixture
def reference(tmp_path: Path) -> Path:
    path = tmp_path / "reference.jsonl"
    path.write_text(REFERENCE, encoding="utf-8")
    return path


def test_full_run_with_fake_providers(indexed: Session, reference: Path) -> None:
    seen: list[int] = []
    run = evaluate(
        indexed,
        FakeEmbedder(),
        FakeLLM(),
        load_reference(reference),
        k=1,
        on_result=lambda i, _: seen.append(i),
    )
    assert seen == [1, 2, 3]
    refund, _, outside = run.results
    assert refund.retrieved[0] == "refund.md"  # nom de fichier, pas chemin
    assert refund.cited == ("refund.md",)
    assert refund.answer is not None
    assert "30 days" in refund.answer
    assert outside.refused
    m = run.metrics
    assert (m.hit_at_k, m.mrr, m.citation_precision, m.fact_recall) == (1.0, 1.0, 1.0, 1.0)
    assert (m.correct_refusal_rate, m.false_refusal_rate) == (1.0, 0.0)


def test_retrieval_only_never_calls_the_model(indexed: Session) -> None:
    run = evaluate(indexed, FakeEmbedder(), None, [Case("refund window", "refund.md")], k=5)
    assert run.results[0].answer is None
    assert run.metrics.hit_at_k == 1.0
    assert run.metrics.false_refusal_rate is None


def test_document_missing_from_the_index_is_a_retrieval_failure(indexed: Session) -> None:
    run = evaluate(indexed, FakeEmbedder(), FakeLLM(), [Case("refund", "absent.pdf")], k=5)
    assert run.metrics.hit_at_k == 0.0
    assert run.metrics.citation_precision == 0.0


@pytest.mark.usefixtures("indexed")
def test_cli_writes_the_report(reference: Path, tmp_path: Path) -> None:
    report = tmp_path / "out" / "rapport.md"
    args = ["--k", "1", "--reference", str(reference), "--report", str(report)]
    result = CliRunner().invoke(app, ["eval", *args])
    assert result.exit_code == 0, result.output
    assert "hit@1 : 1.00" in result.output
    text = report.read_text(encoding="utf-8")
    assert "| hit@1 | 1.00 | >= 0.85 : atteint |" in text
    assert "- Mode : recherche et réponse" in text


@pytest.mark.usefixtures("indexed")
def test_cli_ablation_measures_each_search_mode(reference: Path, tmp_path: Path) -> None:
    report = tmp_path / "ablation.md"
    args = ["--k", "1", "--reference", str(reference), "--report", str(report)]
    result = CliRunner().invoke(app, ["ablation", *args])
    assert result.exit_code == 0, result.output
    text = report.read_text(encoding="utf-8")
    for label in ["Vecteurs seuls", "Mots seuls, sans IDF", "Mots seuls", "Hybride sans IDF"]:
        assert f"| {label} |" in text
    assert "| Hybride (production) | 1.00 |" in text
    assert "| Mots seuls | 1.00 |" in result.output


@pytest.mark.usefixtures("indexed")
def test_cli_accepts_k_above_the_default_candidates(reference: Path, tmp_path: Path) -> None:
    args = ["--retrieval-only", "--k", "40", "--reference", str(reference)]
    result = CliRunner().invoke(app, ["eval", *args, "--report", str(tmp_path / "r.md")])
    assert result.exit_code == 0, result.output


def test_cli_reports_an_unreadable_reference(tmp_path: Path) -> None:
    bad = tmp_path / "bad.jsonl"
    bad.write_text("not json\n")
    for path in (bad, tmp_path / "absent.jsonl"):
        result = CliRunner().invoke(app, ["eval", "--reference", str(path)])
        assert result.exit_code == 1
        assert "Jeu de référence illisible" in result.output
        assert result.exception is None or isinstance(result.exception, SystemExit)


@pytest.mark.usefixtures("indexed")
def test_cli_fails_when_a_threshold_is_missed(tmp_path: Path) -> None:
    reference = tmp_path / "reference.jsonl"
    reference.write_text('{"question": "refund", "expected_source": "absent.pdf"}\n')
    report = tmp_path / "rapport.md"
    args = ["--retrieval-only", "--reference", str(reference), "--report", str(report)]
    result = CliRunner().invoke(app, ["eval", *args])
    assert result.exit_code == 1
    assert "Seuils non atteints : hit_at_k" in result.output
    assert "- Mode : recherche seule" in report.read_text(encoding="utf-8")
