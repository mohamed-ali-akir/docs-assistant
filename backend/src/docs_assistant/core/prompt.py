"""Construction du prompt RAG : la question et les passages numérotés à citer."""

from dataclasses import dataclass

# Réponse imposée quand les passages ne contiennent pas la réponse ; le service la remplace
# par une phrase dans la langue de l'utilisateur.
NOT_FOUND = "NOT_FOUND"

SYSTEM_PROMPT = f"""You are DocsAssistant, the internal documentation assistant of a company.
You answer employee questions using ONLY the numbered sources given in the user message.

Rules:
1. Every sentence of your answer states facts taken from the sources and ends with the
   number of the source it comes from, in square brackets, like [1] or [2][3].
2. Never use outside knowledge, never guess, never invent a number, date or rule.
3. If the sources do not contain the answer, reply with exactly {NOT_FOUND} and nothing else.
4. Write the answer in the language required at the end of the user message.
5. Be concise: 1 to 5 sentences, or a short list when the question asks for several items.
"""


@dataclass(frozen=True)
class Passage:
    """Passage donné au modèle, numéroté à partir de 1."""

    n: int
    document_title: str
    location: str
    content: str


def build_messages(question: str, passages: list[Passage]) -> list[dict[str, str]]:
    sources = "\n\n".join(
        f"[{p.n}] {p.document_title} ({p.location})\n{p.content}" for p in passages
    )
    # La langue est choisie ici, pas par le modèle : un 7B répond parfois en français à
    # une question anglaise quand les consignes mentionnent les deux langues.
    language = "French" if looks_french(question) else "English"
    user = f"Sources:\n\n{sources}\n\nQuestion: {question}\n\nAnswer in {language}."
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


_FRENCH_HINTS = {
    "quel", "quelle", "quels", "combien", "comment", "est-ce", "les", "des", "nous",
    "notre", "pour", "pourquoi", "quand", "jours", "politique", "le", "la", "une",
}  # fmt: skip


def looks_french(question: str) -> bool:
    words = set(question.lower().replace("?", " ").split())
    return bool(words & _FRENCH_HINTS) or any(c in question for c in "éèêàùçô")


def refusal_message(question: str) -> str:
    if looks_french(question):
        return "Je ne trouve pas cette information dans les documents."
    return "I couldn't find this information in the documents."
