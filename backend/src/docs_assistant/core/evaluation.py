"""Banc d'évaluation : jeu de référence, métriques et rapport (logique pure, sans base).

Un cas du jeu de référence est une question, le fichier qui doit y répondre (ou None si la
réponse n'est dans aucun document : l'assistant doit refuser) et les faits attendus dans la
réponse. Un fait est une liste de variantes équivalentes (« 30 days », « 30 jours ») : il est
présent si l'une d'elles apparaît dans la réponse.

Métriques (questions du corpus, sauf mention contraire) :
- hit@k : part des questions dont le document attendu est dans les k premiers passages ;
- MRR@k : moyenne de 1/rang du premier passage du document attendu (0 s'il est absent) ;
- précision des citations : part des passages cités qui viennent du document attendu,
  sur l'ensemble des citations des réponses acceptées ;
- rappel des faits : part moyenne des faits attendus présents dans la réponse
  (un refus compte 0 : l'utilisateur n'a rien appris) ;
- taux de refus correct : part des questions hors corpus refusées ;
- taux de faux refus : part des questions du corpus refusées.
Une métrique sans dénominateur (aucune question concernée) vaut None, pas 0.
"""

import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

# Seuils de « terminé » (SPEC.md, critère 6).
THRESHOLDS = {"hit_at_k": 0.85, "correct_refusal_rate": 0.8}


@dataclass(frozen=True)
class Case:
    question: str
    expected_source: str | None  # nom de fichier ; None : question hors corpus
    expected_facts: tuple[tuple[str, ...], ...] = ()  # chaque fait : ses variantes

    @property
    def in_corpus(self) -> bool:
        return self.expected_source is not None


def _parse_case(raw: object) -> Case:
    if not isinstance(raw, dict):
        raise ValueError("un objet JSON est attendu")
    question = raw.get("question")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("« question » manquante")
    source = raw.get("expected_source")
    if source is not None and (not isinstance(source, str) or not source.strip()):
        raise ValueError("« expected_source » doit être un nom de fichier ou null")
    facts: list[tuple[str, ...]] = []
    for fact in raw.get("expected_facts", []):
        variants = [fact] if isinstance(fact, str) else fact
        if (
            not isinstance(variants, list)
            or not variants
            or not all(isinstance(v, str) and v.strip() for v in variants)
        ):
            raise ValueError("un fait est une chaîne ou une liste de chaînes non vides")
        facts.append(tuple(variants))
    if source is None and facts:
        raise ValueError("une question hors corpus n'a pas de faits attendus")
    return Case(question=question.strip(), expected_source=source, expected_facts=tuple(facts))


def parse_reference(text: str) -> list[Case]:
    """Lit un jeu de référence JSONL (une question par ligne, lignes vides ignorées)."""
    cases = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            cases.append(_parse_case(json.loads(line)))
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"ligne {line_no} : {exc}") from exc
    return cases


def normalize(text: str) -> str:
    """Forme comparable d'un texte : casse, espaces, euros, virgule décimale, pour cent."""
    text = unicodedata.normalize("NFKC", text).lower().replace("\u2019", "'")
    text = text.replace("€", " eur ")
    text = re.sub(r"\beuros?\b", "eur", text)
    text = re.sub(r"(\d),(\d)", r"\1.\2", text)
    text = re.sub(r"(\d)\s+%", r"\1%", text)
    return re.sub(r"\s+", " ", text).strip()


def contains_fact(answer: str, variants: Sequence[str]) -> bool:
    """Vrai si une variante apparaît dans la réponse.

    Un nombre ne doit pas faire partie d'un autre : « 10 » ne se trouve ni dans « 100 », ni
    dans « 2010 », ni dans « 1.10 ». Le reste se compare en sous-chaîne (« exclu » trouve
    « exclues »).
    """
    text = normalize(answer)
    for variant in variants:
        needle = normalize(variant)
        before = r"(?<![\d.])" if needle[:1].isdigit() else ""
        # « 10 » est trouvé dans « 10.00 » (heure, prix) mais pas dans « 10.5 » ni « 105 ».
        after = r"(?!\d)(?!\.0*[1-9])" if needle[-1:].isdigit() else ""
        if needle and re.search(before + re.escape(needle) + after, text):
            return True
    return False


def missing_facts(answer: str, facts: Sequence[Sequence[str]]) -> list[str]:
    return [variants[0] for variants in facts if not contains_fact(answer, variants)]


def first_rank(retrieved: Sequence[str], expected: str, k: int) -> int | None:
    """Rang (à partir de 1) du premier passage du document attendu parmi les k premiers."""
    for rank, source in enumerate(retrieved[:k], start=1):
        if source == expected:
            return rank
    return None


def _ratio(numerator: float, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


@dataclass(frozen=True)
class CaseResult:
    case: Case
    retrieved: tuple[str, ...]  # fichiers des passages trouvés, dans l'ordre
    answer: str | None = None  # None : évaluation de la recherche seule
    refused: bool = False
    cited: tuple[str, ...] = ()  # fichiers des passages cités
    seconds: float = 0.0

    @property
    def answered(self) -> bool:
        return self.answer is not None


@dataclass(frozen=True)
class Metrics:
    k: int
    corpus_questions: int
    out_of_corpus_questions: int
    hit_at_k: float | None
    mrr: float | None
    citation_precision: float | None
    fact_recall: float | None
    correct_refusal_rate: float | None
    false_refusal_rate: float | None

    def failed_thresholds(self) -> list[str]:
        """Seuils non atteints ; une métrique non mesurée n'est pas un échec."""
        return [
            name
            for name, minimum in THRESHOLDS.items()
            if (value := getattr(self, name)) is not None and value < minimum
        ]


def _fact_recall(result: CaseResult) -> float:
    """Part des faits attendus trouvés dans la réponse ; un refus vaut 0."""
    facts = result.case.expected_facts
    if result.refused or not facts:
        return 0.0
    return 1 - len(missing_facts(result.answer or "", facts)) / len(facts)


def compute_metrics(results: Sequence[CaseResult], k: int) -> Metrics:
    if k < 1:
        raise ValueError("k doit être >= 1")
    corpus = [r for r in results if r.case.in_corpus]
    outside = [r for r in results if not r.case.in_corpus]
    ranks = [first_rank(r.retrieved, r.case.expected_source or "", k) for r in corpus]

    answered_corpus = [r for r in corpus if r.answered]
    accepted = [r for r in answered_corpus if not r.refused]
    citations = [source for r in accepted for source in r.cited]
    good_citations = sum(
        1 for r in accepted for source in r.cited if source == r.case.expected_source
    )
    with_facts = [r for r in answered_corpus if r.case.expected_facts]
    recall = sum(_fact_recall(r) for r in with_facts)
    answered_outside = [r for r in outside if r.answered]
    return Metrics(
        k=k,
        corpus_questions=len(corpus),
        out_of_corpus_questions=len(outside),
        hit_at_k=_ratio(sum(1 for rank in ranks if rank is not None), len(corpus)),
        mrr=_ratio(sum(1 / rank for rank in ranks if rank is not None), len(corpus)),
        citation_precision=_ratio(good_citations, len(citations)),
        fact_recall=_ratio(recall, len(with_facts)),
        correct_refusal_rate=_ratio(
            sum(1 for r in answered_outside if r.refused), len(answered_outside)
        ),
        false_refusal_rate=_ratio(
            sum(1 for r in answered_corpus if r.refused), len(answered_corpus)
        ),
    )


def failures(result: CaseResult, k: int) -> list[str]:
    """Raisons d'échec d'une question, lisibles ; liste vide si tout va bien."""
    case = result.case
    if not case.in_corpus:
        if result.answered and not result.refused:
            return ["pas de refus alors que la réponse n'est dans aucun document"]
        return []
    expected = case.expected_source or ""
    reasons = []
    if first_rank(result.retrieved, expected, k) is None:
        found = ", ".join(dict.fromkeys(result.retrieved[:k])) or "aucun passage"
        reasons.append(f"document attendu absent des {k} premiers passages (trouvés : {found})")
    if not result.answered:
        return reasons
    if result.refused:
        reasons.append("faux refus")
        return reasons
    if missing := missing_facts(result.answer or "", case.expected_facts):
        reasons.append("faits manquants : " + ", ".join(f"« {m} »" for m in missing))
    if wrong := [s for s in result.cited if s != expected]:
        reasons.append("citations hors du document attendu : " + ", ".join(wrong))
    return reasons


def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


_LABELS = [
    ("hit_at_k", "hit@{k}", "document attendu dans les {k} premiers passages"),
    ("mrr", "MRR@{k}", "moyenne de 1/rang du document attendu"),
    ("citation_precision", "Précision des citations", "citations qui viennent du bon document"),
    ("fact_recall", "Rappel des faits", "faits attendus présents dans la réponse"),
    ("correct_refusal_rate", "Refus correct", "questions hors corpus refusées"),
    ("false_refusal_rate", "Faux refus", "questions du corpus refusées (plus bas = mieux)"),
]


def render_report(
    metrics: Metrics, results: Sequence[CaseResult], context: Sequence[tuple[str, str]] = ()
) -> str:
    """Rapport Markdown : contexte, tableau des métriques, détail des échecs."""
    k = metrics.k
    lines = ["# Rapport d'évaluation", ""]
    lines += [f"- {name} : {value}" for name, value in context]
    lines += [
        f"- Questions : {metrics.corpus_questions} sur le corpus, "
        f"{metrics.out_of_corpus_questions} hors corpus",
        "",
        "## Métriques",
        "",
        "| Métrique | Valeur | Seuil | Définition |",
        "|---|---|---|---|",
    ]
    for name, label, definition in _LABELS:
        value = getattr(metrics, name)
        minimum = THRESHOLDS.get(name)
        if minimum is None:
            threshold = ""
        elif value is None:
            threshold = f">= {minimum:.2f} (non mesuré)"
        else:
            threshold = f">= {minimum:.2f} : {'atteint' if value >= minimum else 'NON ATTEINT'}"
        lines.append(
            f"| {label.format(k=k)} | {_fmt(value)} | {threshold} | {definition.format(k=k)} |"
        )

    failed = [(r, reasons) for r in results if (reasons := failures(r, k))]
    lines += ["", f"## Échecs ({len(failed)} sur {len(results)} questions)", ""]
    if not failed:
        lines.append("Aucun.")
    for i, (result, reasons) in enumerate(failed, start=1):
        case = result.case
        lines += [f"### {i}. {case.question}", ""]
        lines.append(f"- Document attendu : {case.expected_source or 'aucun (refus attendu)'}")
        lines += [f"- {reason}" for reason in reasons]
        if result.answered:
            answer = (result.answer or "").strip().replace("\n", " ")
            shown = answer if len(answer) <= 400 else answer[:400] + "…"
            lines.append(f"- Réponse : {shown}")
        lines.append("")

    lines += ["## Toutes les questions", "", "| # | Question | Attendu | Rang | Résultat |"]
    lines.append("|---|---|---|---|---|")
    for i, result in enumerate(results, start=1):
        case = result.case
        rank = (
            first_rank(result.retrieved, case.expected_source, k) if case.expected_source else None
        )
        status = "échec" if failures(result, k) else "ok"
        if result.answered and result.refused:
            status += " (refus)"
        lines.append(
            f"| {i} | {_cell(case.question)} | {case.expected_source or '-'} "
            f"| {rank or '-'} | {status} |"
        )
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class AblationRow:
    label: str
    metrics: Metrics
    seconds: float


def render_ablation(rows: Sequence[AblationRow], context: Sequence[tuple[str, str]] = ()) -> str:
    """Tableau Markdown : une ligne par variante de la recherche, sur le même jeu de questions."""
    k = rows[0].metrics.k if rows else 0
    lines = ["# Ablation de la recherche", ""]
    lines += [f"- {name} : {value}" for name, value in context]
    lines += [
        "",
        "Recherche seule, sans LLM : chaque ligne retire ou ajoute une brique.",
        "",
        f"| Variante | hit@{k} | MRR@{k} | Durée |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {row.label} | {_fmt(row.metrics.hit_at_k)} | {_fmt(row.metrics.mrr)} "
        f"| {row.seconds:.1f} s |"
        for row in rows
    ]
    return "\n".join(lines) + "\n"
