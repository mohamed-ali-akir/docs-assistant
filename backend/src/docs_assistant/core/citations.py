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
_NON_ANSWER = re.compile(
    r"(?i)^\W*not[ _]found[\s.!\[\]\d]*$"  # « not found [1] » seul, pas « si le colis n'est... »
    r"|\b(?:could ?n[o']t|cannot|can't|unable to|did ?n[o']t)\s+(?:find|locate)\b"
    r"|\bno information\b"
    r"|\b(?:sources?|documents?|passages?|context)\s+(?:do|does|did)\s*(?:n't|\s+not)\s+"
    r"(?:contain|mention|provide|include|specify|say)\b"
    r"|\bje ne (?:trouve|vois) pas\b|\baucune information\b"
    r"|\bne (?:contien|mentionn|précis|indiqu)(?:en)?t pas\b"
)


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
