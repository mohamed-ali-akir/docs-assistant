import json
from pathlib import Path

import pytest

from docs_assistant.core.evaluation import (
    Case,
    CaseResult,
    compute_metrics,
    contains_fact,
    failures,
    first_rank,
    missing_facts,
    parse_reference,
    render_report,
)
from scripts.corpus_cles import KEY_DOCS

REFERENCE = Path(__file__).parents[1] / "eval" / "jeu_reference.jsonl"

REFUND = Case("refund?", "refund.pdf", (("30 days", "30 jours"),))
OUTSIDE = Case("World Cup?", None)


# --- Jeu de référence -------------------------------------------------------------------


def test_reference_lines_are_parsed_with_fact_variants() -> None:
    text = (
        '{"question": " refund? ", "expected_source": "refund.pdf",'
        ' "expected_facts": ["110%", ["30 days", "30 jours"]]}\n'
        "\n"
        '{"question": "World Cup?", "expected_source": null}\n'
    )
    assert parse_reference(text) == [
        Case("refund?", "refund.pdf", (("110%",), ("30 days", "30 jours"))),
        OUTSIDE,
    ]


@pytest.mark.parametrize(
    "line",
    [
        "not json",
        "[]",
        '{"expected_source": "a.pdf"}',
        '{"question": "  ", "expected_source": "a.pdf"}',
        '{"question": "q", "expected_source": ""}',
        '{"question": "q", "expected_source": "a.pdf", "expected_facts": [[]]}',
        '{"question": "q", "expected_source": "a.pdf", "expected_facts": [""]}',
        '{"question": "q", "expected_source": null, "expected_facts": ["x"]}',
    ],
)
def test_invalid_reference_line_is_reported_with_its_number(line: str) -> None:
    valid = '{"question": "q", "expected_source": "a.pdf"}'
    with pytest.raises(ValueError, match="ligne 2"):
        parse_reference(f"{valid}\n{line}\n")


def test_shipped_reference_set_covers_the_key_documents() -> None:
    cases = parse_reference(REFERENCE.read_text(encoding="utf-8"))
    key_files = {f"{doc.slug}.{doc.fmt}" for doc in KEY_DOCS}
    in_corpus = [c for c in cases if c.in_corpus]
    assert len(in_corpus) >= 30
    assert len(cases) - len(in_corpus) >= 10
    assert {c.expected_source for c in in_corpus} <= key_files
    assert all(c.expected_facts for c in in_corpus)
    assert len({c.question for c in cases}) == len(cases)  # pas de doublon
    # Questions en anglais et en français.
    assert any("é" in c.question or "ç" in c.question for c in in_corpus)
    assert any(c.question.startswith(("How", "What", "Can")) for c in in_corpus)
    for line in REFERENCE.read_text(encoding="utf-8").splitlines():
        assert set(json.loads(line)) <= {"question", "expected_source", "expected_facts"}


# --- Faits attendus ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("answer", "variants", "found"),
    [
        ("You have 30 days [1].", ["30 days"], True),
        ("Vous avez 30 jours [1].", ["30 days", "30 jours"], True),
        ("Up to EUR 40 [1].", ["eur 40"], True),
        ("Jusqu'à 40 € [1].", ["40 eur"], True),
        ("Up to €40 [1].", ["eur 40"], True),
        ("40 euros maximum.", ["40 eur"], True),
        ("0,42 € par kilomètre.", ["0.42"], True),
        ("Store credit of 110 % [1].", ["110%"], True),
        ("THIRTY DAYS", ["thirty days"], True),
        ("Les offres sont exclues [2].", ["exclu"], True),
        ("Price: EUR 100.", ["10"], False),  # un nombre n'est pas trouvé dans un autre
        ("Since 2010.", ["10"], False),
        ("Version 1.10 is out.", ["10"], False),
        ("Wait 10 days.", ["10"], True),
        ("Open from 10.00 to 19.30.", ["10"], True),
        ("Rate 10.5 %.", ["10"], False),
        ("Within 30" + chr(0xA0) + "days.", ["30 days"], True),  # espace insécable
        ("", ["30 days"], False),
    ],
)
def test_fact_matching(answer: str, variants: list[str], found: bool) -> None:
    assert contains_fact(answer, variants) is found


def test_missing_facts_lists_the_first_variant_of_each_missing_fact() -> None:
    facts = (("30 days", "30 jours"), ("110%",), ("5 to 7 business days", "5 à 7 jours"))
    assert missing_facts("30 jours ou un avoir de 110 %.", facts) == ["5 to 7 business days"]


# --- Recherche ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("retrieved", "k", "rank"),
    [
        (["a", "refund.pdf", "refund.pdf"], 5, 2),
        (["a", "b", "refund.pdf"], 2, None),  # au-delà de k : absent
        ([], 5, None),
        (["refund.pdf"], 1, 1),
    ],
)
def test_first_rank(retrieved: list[str], k: int, rank: int | None) -> None:
    assert first_rank(retrieved, "refund.pdf", k) == rank


# --- Métriques ---------------------------------------------------------------------------


def _result(case: Case, retrieved: tuple[str, ...], **kwargs: object) -> CaseResult:
    return CaseResult(case, retrieved, **kwargs)  # type: ignore[arg-type]


def test_metrics_on_a_small_run() -> None:
    results = [
        # rang 1, bonne réponse, une citation sur deux du bon document
        _result(REFUND, ("refund.pdf", "x"), answer="30 days [1][2].", cited=("refund.pdf", "x")),
        # rang 2, réponse sans le fait attendu
        _result(REFUND, ("x", "refund.pdf"), answer="Yes [1].", cited=("refund.pdf",)),
        # absent des k premiers, faux refus
        _result(REFUND, ("x", "y", "refund.pdf"), answer="Je ne trouve pas.", refused=True),
        _result(OUTSIDE, ("x",), answer="No.", refused=True),
        _result(OUTSIDE, ("x",), answer="France won [1].", cited=("x",)),
    ]
    m = compute_metrics(results, k=2)
    assert (m.corpus_questions, m.out_of_corpus_questions) == (3, 2)
    assert m.hit_at_k == pytest.approx(2 / 3)
    assert m.mrr == pytest.approx((1 + 1 / 2 + 0) / 3)
    assert m.citation_precision == pytest.approx(2 / 3)  # refus et hors corpus non comptés
    assert m.fact_recall == pytest.approx(1 / 3)  # le refus compte 0
    assert m.correct_refusal_rate == pytest.approx(1 / 2)
    assert m.false_refusal_rate == pytest.approx(1 / 3)
    assert m.failed_thresholds() == ["hit_at_k", "correct_refusal_rate"]


def test_retrieval_only_run_measures_retrieval_and_nothing_else() -> None:
    m = compute_metrics([_result(REFUND, ("refund.pdf",)), _result(OUTSIDE, ("x",))], k=5)
    assert (m.hit_at_k, m.mrr) == (1.0, 1.0)
    assert m.citation_precision is None
    assert m.fact_recall is None
    assert m.correct_refusal_rate is None
    assert m.false_refusal_rate is None
    assert m.failed_thresholds() == []  # non mesuré n'est pas un échec


def test_metrics_without_questions_are_undefined_not_zero() -> None:
    m = compute_metrics([], k=5)
    assert m.hit_at_k is None
    assert m.mrr is None
    assert m.correct_refusal_rate is None


def test_answers_without_citations_give_no_citation_precision() -> None:
    m = compute_metrics([_result(REFUND, ("refund.pdf",), answer="x", refused=True)], k=5)
    assert m.citation_precision is None
    assert m.fact_recall == 0.0


@pytest.mark.parametrize("k", [0, -3])
def test_invalid_k_is_refused(k: int) -> None:
    with pytest.raises(ValueError, match="k"):
        compute_metrics([], k=k)


# --- Échecs et rapport -------------------------------------------------------------------


def test_failures_explain_what_went_wrong() -> None:
    bad = _result(
        REFUND, ("x.md", "x.md", "y.md"), answer="Yes [1].", cited=("x.md",), refused=False
    )
    reasons = failures(bad, k=5)
    assert reasons[0].startswith("document attendu absent des 5 premiers")
    assert "x.md, y.md" in reasons[0]  # chaque fichier une seule fois
    assert reasons[1] == "faits manquants : « 30 days »"
    assert reasons[2] == "citations hors du document attendu : x.md"
    assert failures(_result(OUTSIDE, (), answer="Paris [1].", cited=("x",)), k=5) == [
        "pas de refus alors que la réponse n'est dans aucun document"
    ]
    assert failures(_result(OUTSIDE, (), answer="Je ne trouve pas.", refused=True), k=5) == []
    assert failures(_result(REFUND, ("refund.pdf",)), k=5) == []  # recherche seule


def test_report_has_the_metrics_table_and_the_failures() -> None:
    results = [
        _result(REFUND, ("refund.pdf",), answer="30 days [1].", cited=("refund.pdf",)),
        _result(Case("a | b ?", "refund.pdf", (("x",),)), ("y.md",), answer="n", refused=True),
        _result(OUTSIDE, (), answer="Je ne trouve pas.", refused=True),
    ]
    report = render_report(compute_metrics(results, k=5), results, [("LLM", "fake")])
    assert report.startswith("# Rapport d'évaluation\n")
    assert "- LLM : fake" in report
    assert "| hit@5 | 0.50 | >= 0.85 : NON ATTEINT |" in report
    assert "| Refus correct | 1.00 | >= 0.80 : atteint |" in report
    assert "## Échecs (1 sur 3 questions)" in report
    assert "### 1. a | b ?" in report
    assert "- faux refus" in report
    assert "| 2 | a \\| b ? | refund.pdf | - | échec (refus) |" in report  # | échappé


def test_report_of_a_retrieval_only_run_marks_answer_metrics_as_not_measured() -> None:
    results = [_result(REFUND, ("refund.pdf",))]
    report = render_report(compute_metrics(results, k=5), results)
    assert "| Refus correct | n/a | >= 0.80 (non mesuré) |" in report
    assert "## Échecs (0 sur 1 questions)\n\nAucun." in report
