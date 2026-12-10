"""Contrôle d'une réponse générée : refus et numéros de citation.

Le modèle cite ses sources avec [n]. On ne lui fait pas confiance :
- un numéro qui ne correspond à aucun passage fourni est retiré ;
- les variantes ([1-3], [Source 2], (source 1), [1, 2]) sont ramenées à [1][2][3] ;
- une réponse qui contient NOT_FOUND, qui est vide, qui commence par dire que l'information
  manque, ou qui ne cite aucune source valide est un refus.

Limite : on contrôle que les numéros existent, pas que le passage cité soutient la phrase
(voir AUDIT.md, ancrage des réponses).
"""

import re
from dataclasses import dataclass

_NUMBERS = r"\d+(?:\s*(?:,|-|\u2013|and|et)\s*\d+)*"
_MARKER = re.compile(
    rf"\[\s*(?:sources?\s*)?({_NUMBERS})\s*\]|\(\s*sources?\s+({_NUMBERS})\s*\)", re.IGNORECASE
)
# NOT_FOUND en toute casse, ou « NOT FOUND » en majuscules, éventuellement entouré de
# markdown (**, `). « not found » en minuscules reste une phrase normale.
_NOT_FOUND = re.compile(r"(?i:not_found)|NOT FOUND")


@dataclass(frozen=True)
class CheckedAnswer:
    text: str
    cited: list[int]  # numéros de passages cités, dans l'ordre de première apparition
    refused: bool


# Réponse qui, malgré une citation, dit ne pas avoir trouvé. On ne regarde que la première
# phrase : « 30 jours [1]. Les sources ne parlent pas des cartes cadeaux. » reste une réponse.
# Les motifs sont ancrés au début de la phrase, avec pour sujet l'assistant ou les sources :
# « If the courier cannot locate your address… » ou « No information is shared… » sont des
# réponses. Une suite qui conclut (« …do not mention a fee, so refunds are free ») aussi.
_SOURCES_EN = r"the (?:provided |given )?(?:sources?|documents?|passages?|context)"
_SOURCES_FR = r"(?:le|les|ce|ces) (?:documents?|sources?|passages?|extraits?)"
_NON_ANSWER = re.compile(
    r"(?i)^\W*(?:"
    r"not[ _]found[\s.!\[\]\d]*$"
    r"|(?:i|we)\s+(?:could ?n[o'\u2019]t|cannot|can['\u2019]t|did ?n[o'\u2019]t"
    r"|was unable to|am unable to)\s+(?:find|locate)\b"
    r"|there (?:is|was) no information\b"
    rf"|{_SOURCES_EN}\s+(?:do|does|did)\s*(?:n['\u2019]t|\s+not)\s+"
    r"(?:contain|mention|provide|include|specify|say)\b(?![^.]*,\s*(?:so|therefore|which)\b)"
    r"|je ne (?:trouve|vois) pas\b|je n['\u2019]ai pas trouvé\b"
    r"|(?:il n['\u2019]y a )?aucune information (?:sur|concernant|à propos)\b"
    rf"|{_SOURCES_FR}\s+n(?:e\s+|['\u2019])(?:contien|mentionn|précis|indiqu)\w*\s+pas\b"
    r"(?![^.]*,\s*(?:donc|ainsi)\b)"
    r")"
)


def citation_markers() -> re.Pattern[str]:
    """Motif des marqueurs que check_answer reconnaît comme citations."""
    return _MARKER


def cited_numbers(text: str) -> list[int]:
    """Numéros cités dans le texte, variantes comprises ([1-3] donne 1, 2, 3)."""
    return [n for m in _MARKER.finditer(text) for n in _expand(m.group(1) or m.group(2))]


def says_information_is_missing(sentence: str) -> bool:
    """Vrai pour « Les sources ne mentionnent pas les cartes cadeaux. » et ses variantes."""
    return _NON_ANSWER.search(sentence.strip()) is not None


def contains_not_found(text: str) -> bool:
    return _NOT_FOUND.search(text.replace("*", "").replace("`", "")) is not None


def opens_with_non_answer(text: str) -> bool:
    first_sentence = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]
    return _NON_ANSWER.search(first_sentence) is not None


def _expand(numbers: str) -> list[int]:
    out: list[int] = []
    for part in re.split(r"\s*(?:,|and|et)\s*", numbers):
        bounds = [int(n) for n in re.split(r"\s*[-\u2013]\s*", part) if n]
        if len(bounds) == 2 and bounds[0] <= bounds[1] <= bounds[0] + 20:
            out.extend(range(bounds[0], bounds[1] + 1))
        else:
            out.extend(bounds)
    return out


def check_answer(text: str, passage_count: int) -> CheckedAnswer:
    if not text.strip() or contains_not_found(text) or opens_with_non_answer(text):
        return CheckedAnswer(text="", cited=[], refused=True)
    cited: list[int] = []

    def keep_valid(match: re.Match[str]) -> str:
        valid = [n for n in _expand(match.group(1) or match.group(2)) if 1 <= n <= passage_count]
        for n in valid:
            if n not in cited:
                cited.append(n)
        return "".join(f"[{n}]" for n in valid)

    cleaned = _MARKER.sub(keep_valid, text)
    cleaned = re.sub(r"[ \t]+([.,;:!?])", r"\1", cleaned)  # espace laissé avant la ponctuation
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    if not cited:
        return CheckedAnswer(text="", cited=[], refused=True)
    return CheckedAnswer(text=cleaned, cited=cited, refused=False)
