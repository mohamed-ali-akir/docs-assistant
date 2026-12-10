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

_SCHEME = r"(?:[a-z][a-z0-9+.\-]*:)?//"  # https://, hxxp://, ftp://, ou // seul
_PATH = r"[^\s<>\"'()\[\]]"
# Un domaine nu (evil.example/refund) : extension alphabétique, ce qui écarte 3.11 et 2.0.1.
_BARE = rf"\b(?:[a-z0-9-]+\.)+(?P<tld>[a-z]{{2,24}})\b(?:/{_PATH}*)?"
_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
# Un téléphone commence par + ou 0 et compte 9 à 14 chiffres, ou suit le format nord-américain
# (800) 555-0199 : ni une date (2025-01-15) ni un montant (1 080 000) ne ressemblent à ça.
_PHONE = (
    r"(?<![\w+])(?:\+\d{1,3}|0)(?:[ .\-]?\d){8,13}(?!\d)"
    r"|(?<![\w+])(?:\+?1[ .\-]?)?\(?\d{3}\)?[ .\-]?\d{3}[ .\-]\d{4}(?!\d)"
)
_CONTACT = re.compile(
    rf"(?P<url>(?:{_SCHEME}|\bwww\.){_PATH}+)|(?P<email>{_EMAIL})|(?P<phone>{_PHONE})"
    rf"|(?P<bare>{_BARE})",
    re.IGNORECASE,
)
_TRAILING = ".,;:!?"
# « handbook.pdf » ou « Node.js » ont l'air de domaines : ce sont des noms de fichiers.
_FILE_EXTENSIONS = {
    "pdf", "doc", "docx", "md", "html", "htm", "txt", "csv", "json", "xml", "xls", "xlsx",
    "ppt", "pptx", "png", "jpg", "jpeg", "gif", "svg", "zip", "js", "ts", "py", "sh", "exe",
}  # fmt: skip
# Un numéro local (01 23 45 67 89) est lu comme français : les documents visés le sont.
_LOCAL_COUNTRY_CODE = "33"


@dataclass(frozen=True)
class _Contact:
    start: int
    end: int
    kind: str  # "url", "email" ou "phone"
    key: str  # forme normalisée, pour comparer réponse et passages

    @property
    def domain(self) -> str | None:
        if self.kind == "url":
            host = re.split(r"[/?#]", self.key, maxsplit=1)[0]
            return host.rsplit("@", 1)[-1].split(":", 1)[0]  # sans identifiant ni port
        if self.kind == "email":
            return self.key.rsplit("@", 1)[1]
        return None


def _phone_key(raw: str) -> str:
    """Numéro au format international : +33 1 23…, 0033 1 23… et 01 23… sont égaux."""
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        return "+" + digits
    if digits.startswith("00"):
        return "+" + digits[2:]
    if digits.startswith("0"):
        return f"+{_LOCAL_COUNTRY_CODE}{digits[1:]}"
    return "+" + digits if len(digits) == 11 else "+1" + digits  # format nord-américain


def _contacts(text: str) -> list[_Contact]:
    found = []
    for m in _CONTACT.finditer(text):
        kind = m.lastgroup or ""
        if kind == "bare" and m.group("tld").lower() in _FILE_EXTENSIONS:
            continue
        if kind in ("url", "bare"):
            kind, raw = "url", m.group(0).rstrip(_TRAILING)
            key = re.sub(rf"^{_SCHEME}|^www\.", "", raw.lower()).removeprefix("www.").rstrip("/")
        elif kind == "email":
            raw, key = m.group(0), m.group(0).lower()
        else:
            raw = m.group(0)
            key = _phone_key(raw)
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

    On coupe après un espace, puis on recule avant la suite de chiffres et d'espaces qui
    précède (un téléphone en contient). Si cette suite est collée à un mot (« refunds-2025 »,
    « Tel:+33 1 23 »), on recule avant ce mot entier. Aucune URL, adresse ou téléphone n'est
    coupé en deux : le début masqué ne change plus ensuite.
    """
    cut = max(0, min(limit, len(text)))
    while cut > 0 and not text[cut - 1].isspace():
        cut -= 1
    run = cut
    while run > 0 and text[run - 1] in _PHONE_CHARS:
        run -= 1
    while run < cut and text[run].isspace():
        run += 1
    if run == cut or run == 0 or text[run - 1].isspace():
        return run
    while run > 0 and not text[run - 1].isspace():
        run -= 1
    return run


# --- Phrases et nombres --------------------------------------------------------------------


@dataclass(frozen=True)
class Sentence:
    text: str
    cited: tuple[int, ...]


_LEADING_MARKERS = re.compile(rf"^(?:\s*(?:{citation_markers().pattern}))+", re.IGNORECASE)
_ABBREVIATION = re.compile(
    r"\b(?:env|ex|p|cf|etc|approx|e\.g|i\.e|vs|no|art|min|max|mr|mrs|dr|m)\.$", re.IGNORECASE
)


def split_sentences(text: str) -> list[Sentence]:
    """Phrases de la réponse avec leurs citations. Chaque ligne de liste est une phrase ; un
    titre Markdown n'en est pas une ; « env. » ou « p. ex. » ne coupent pas ; une citation
    placée après le point (« … jours. [1] Ensuite… ») revient à la phrase d'avant."""
    sentences: list[Sentence] = []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line).strip()
        parts: list[str] = []
        for part in re.split(r"(?<=[.!?])\s+", line):
            if parts and _ABBREVIATION.search(parts[-1]):
                parts[-1] += " " + part
            elif part:
                parts.append(part)
        for part in parts:
            lead = _LEADING_MARKERS.match(part)
            if lead and sentences:
                previous = sentences.pop()
                moved = lead.group(0).strip()
                sentences.append(
                    Sentence(
                        f"{previous.text} {moved}", previous.cited + tuple(cited_numbers(moved))
                    )
                )
                part = part[lead.end() :].strip()
            if part:
                sentences.append(Sentence(part, tuple(cited_numbers(part))))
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


# « 1 080 » est un nombre ; « 2024 365 » en sont deux : le groupe de tête a 1 à 3 chiffres.
_NUMBER = re.compile(r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?(?!\d)|\d+(?:[.,]\d+)*")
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
    """Forme comparable d'un nombre : « 1,080 », « 1 080 » et « 1080 » donnent « 1080 » ;
    « 79,99 » et « 79.99 » donnent « 79.99 » ; « 0,5 » reste différent de « 5 », et
    « 3.1.1 » de « 3.11 »."""
    parts = re.split(r"[.,]", re.sub(r"[ \u00a0\u202f]", "", number))
    if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
        parts = ["".join(parts)]  # séparateurs de milliers
    whole, *rest = parts
    if len(rest) == 1:
        rest = [rest[0].rstrip("0")] if rest[0].rstrip("0") else []
    return ".".join([whole.lstrip("0") or "0", *rest])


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
    kind: Literal["number", "uncited", "contact", "blocked"]
    detail: str  # le nombre, la phrase, le nombre de contacts masqués, ou la raison du blocage


def review_answer(
    answer: str,
    cited: Mapping[int, str],
    sources: Sequence[str],
    trusted_domains: Sequence[str],
    placeholder: str,
) -> tuple[str, list[AnswerWarning]]:
    """Réponse aux contacts masqués, et avertissements à montrer sous la réponse.

    Les nombres sont comparés aux passages cités (`cited`) ; les contacts à tous les passages
    fournis (`sources`), comme pendant le flux, pour que l'écran ne change pas d'avis.
    """
    masked, removed = mask_contacts(answer, sources, trusted_domains, placeholder)
    warnings = [AnswerWarning("number", n) for n in unsupported_numbers(masked, cited)]
    warnings += [AnswerWarning("uncited", s) for s in uncited_sentences(masked)]
    if removed:
        warnings.append(AnswerWarning("contact", str(removed)))
    return masked, warnings
