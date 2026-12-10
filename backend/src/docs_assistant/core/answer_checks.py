"""Contrôles d'une réponse au-delà des numéros de citation (voir AUDIT.md, QUA-1 et SEC-3).

- Un nombre d'une phrase doit figurer dans un passage que cette phrase cite. Sinon :
  avertissement, pas refus, car un calcul juste (« 30 € x 12 = 360 € ») serait signalé aussi.
- Une phrase qui affirme quelque chose doit citer au moins une source. Sinon : avertissement.
- Une URL, une adresse e-mail ou un téléphone absent de tous les passages fournis est masqué :
  un faux contact est le moyen d'une arnaque. Avec une liste de domaines de confiance, une URL
  ou une adresse d'un autre domaine est masquée même si un document piégé la contient.

Ces contrôles ne prouvent pas qu'une phrase est vraie : ils attrapent des erreurs fréquentes
et faciles à vérifier sans second modèle.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from docs_assistant.core.citations import (
    citation_markers,
    cited_numbers,
    says_information_is_missing,
)

# --- Contacts ------------------------------------------------------------------------------

_URL = r"\b(?:https?://|www\.)[^\s<>\"'()\[\]]+"
_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
# Un téléphone commence par + ou 0 et compte 9 à 14 chiffres : ni une date (2025-01-15) ni
# un montant (1 080 000) ne ressemblent à ça.
_PHONE = r"(?<![\w+])(?:\+\d{1,3}|0)(?:[ .\-]?\d){8,13}(?!\d)"
_CONTACT = re.compile(rf"(?P<url>{_URL})|(?P<email>{_EMAIL})|(?P<phone>{_PHONE})", re.IGNORECASE)
_TRAILING = ".,;:!?"


@dataclass(frozen=True)
class _Contact:
    start: int
    end: int
    kind: str
    key: str  # forme normalisée, pour comparer réponse et passages

    @property
    def domain(self) -> str | None:
        if self.kind == "url":
            return self.key.split("/", 1)[0]
        if self.kind == "email":
            return self.key.rsplit("@", 1)[1]
        return None


def _contacts(text: str) -> list[_Contact]:
    found = []
    for m in _CONTACT.finditer(text):
        kind = m.lastgroup or ""
        raw = m.group(0).rstrip(_TRAILING) if kind == "url" else m.group(0)
        if kind == "url":
            key = re.sub(r"^(?:https?://)?(?:www\.)?", "", raw.lower()).rstrip("/")
        elif kind == "email":
            key = raw.lower()
        else:
            key = re.sub(r"\D", "", raw)[-9:]  # +33 1 23… et 01 23… : mêmes 9 derniers chiffres
        found.append(_Contact(m.start(), m.start() + len(raw), kind, key))
    return found


def _trusted(contact: _Contact, trusted_domains: Sequence[str]) -> bool:
    domain = contact.domain
    if not trusted_domains or domain is None:
        return True
    return any(domain == d or domain.endswith("." + d) for d in trusted_domains)


def _in_sources(contact: _Contact, source_keys: set[str]) -> bool:
    if contact.kind == "url":  # une URL raccourcie (acme.com pour acme.com/refunds) est admise
        return any(key == contact.key or key.startswith(contact.key + "/") for key in source_keys)
    return contact.key in source_keys


def mask_contacts(
    text: str, sources: Sequence[str], trusted_domains: Sequence[str], placeholder: str
) -> tuple[str, int]:
    """Texte où chaque contact absent des sources (ou d'un domaine non admis) est remplacé
    par `placeholder`, et nombre de contacts masqués."""
    source_keys = {c.key for source in sources for c in _contacts(source)}
    out, last, removed = [], 0, 0
    for contact in _contacts(text):
        if _in_sources(contact, source_keys) and _trusted(contact, trusted_domains):
            continue
        out += [text[last : contact.start], placeholder]
        last = contact.end
        removed += 1
    return "".join(out) + text[last:], removed


_PHONE_CHARS = set("0123456789+.-() \t\n")


def stream_cut(text: str, limit: int) -> int:
    """Position, au plus `limit`, jusqu'où le texte reçu peut partir vers l'écran.

    On coupe après un espace, puis on recule au-delà d'une suite de chiffres : aucune URL,
    adresse ou téléphone n'est coupé en deux, et le début masqué ne change plus ensuite.
    """
    cut = max(0, min(limit, len(text)))
    while cut > 0 and not text[cut - 1].isspace():
        cut -= 1
    while cut > 0 and text[cut - 1] in _PHONE_CHARS:
        cut -= 1
    return cut


# --- Phrases et nombres --------------------------------------------------------------------


@dataclass(frozen=True)
class Sentence:
    text: str
    cited: tuple[int, ...]


def split_sentences(text: str) -> list[Sentence]:
    """Phrases de la réponse avec leurs citations ; chaque ligne de liste est une phrase,
    et une citation isolée après le point (« … jours. [1] ») revient à la phrase d'avant."""
    sentences: list[Sentence] = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line).strip()
        for part in re.split(r"(?<=[.!?])\s+", line):
            if not part:
                continue
            numbers = tuple(cited_numbers(part))
            if sentences and not re.search(r"\w", citation_markers().sub("", part)):
                previous = sentences.pop()
                part = f"{previous.text} {part}"
                numbers = previous.cited + numbers
            sentences.append(Sentence(part, numbers))
    return sentences


def _needs_citation(sentence: Sentence) -> bool:
    words = re.findall(r"\w+", citation_markers().sub("", sentence.text))
    return not (
        sentence.cited
        or len(words) <= 2
        or sentence.text.rstrip().endswith(":")  # phrase d'annonce d'une liste
        or says_information_is_missing(sentence.text)
    )


def uncited_sentences(answer: str) -> list[str]:
    return [s.text for s in split_sentences(answer) if _needs_citation(s)]


_NUMBER = re.compile(r"\d+(?:[.,]\d+)*(?:[ \u00a0\u202f]\d{3}(?!\d))*")
_NUMBER_WORDS = {
    **dict.fromkeys(["one", "un", "une"], 1),
    **dict.fromkeys(["two", "deux"], 2),
    **dict.fromkeys(["three", "trois"], 3),
    **dict.fromkeys(["four", "quatre"], 4),
    **dict.fromkeys(["five", "cinq"], 5),
    **dict.fromkeys(["six"], 6),
    **dict.fromkeys(["seven", "sept"], 7),
    **dict.fromkeys(["eight", "huit"], 8),
    **dict.fromkeys(["nine", "neuf"], 9),
    **dict.fromkeys(["ten", "dix"], 10),
    **dict.fromkeys(["eleven", "onze"], 11),
    **dict.fromkeys(["twelve", "douze"], 12),
    **dict.fromkeys(["fifteen", "quinze"], 15),
    **dict.fromkeys(["twenty", "vingt"], 20),
    **dict.fromkeys(["thirty", "trente"], 30),
}


def _digits(number: str) -> str:
    """« 1,080 », « 1 080 » et « 1080 » donnent tous « 1080 » ; « 79,99 » et « 79.99 » aussi."""
    return re.sub(r"\D", "", number).lstrip("0") or "0"


def _numbers(text: str) -> list[str]:
    text = citation_markers().sub(" ", text)
    for contact in reversed(_contacts(text)):  # les chiffres d'une URL ne sont pas un fait
        text = text[: contact.start] + " " + text[contact.end :]
    return [m.group(0).strip() for m in _NUMBER.finditer(text)]


def _number_keys(passage: str) -> set[str]:
    keys = {_digits(n) for n in _numbers(passage)}
    words = re.findall(r"[a-zà-ÿ]+", passage.lower())
    return keys | {str(_NUMBER_WORDS[w]) for w in words if w in _NUMBER_WORDS}


def unsupported_numbers(answer: str, passages: Mapping[int, str]) -> list[str]:
    """Nombres d'une phrase absents des passages qu'elle cite (ou de tous les passages cités
    par la réponse, pour une phrase sans citation)."""
    sentences = split_sentences(answer)
    cited_anywhere = {n for s in sentences for n in s.cited if n in passages}
    missing: list[str] = []
    for sentence in sentences:
        pool = [n for n in sentence.cited if n in passages] or sorted(cited_anywhere)
        keys = set().union(*(_number_keys(passages[n]) for n in pool)) if pool else set()
        missing += [n for n in _numbers(sentence.text) if _digits(n) not in keys]
    return missing


# --- Synthèse ------------------------------------------------------------------------------


@dataclass(frozen=True)
class AnswerWarning:
    kind: Literal["number", "uncited", "contact"]
    detail: str  # le nombre, la phrase, ou le nombre de contacts masqués


def review_answer(
    answer: str,
    passages: Mapping[int, str],
    trusted_domains: Sequence[str],
    placeholder: str,
) -> tuple[str, list[AnswerWarning]]:
    """Réponse aux contacts masqués, et avertissements à montrer sous la réponse."""
    masked, removed = mask_contacts(answer, list(passages.values()), trusted_domains, placeholder)
    warnings = [AnswerWarning("number", n) for n in unsupported_numbers(masked, passages)]
    warnings += [AnswerWarning("uncited", s) for s in uncited_sentences(masked)]
    if removed:
        warnings.append(AnswerWarning("contact", str(removed)))
    return masked, warnings
