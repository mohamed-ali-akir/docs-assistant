"""Génère le corpus de démonstration de Nordivia (entreprise fictive) dans un dossier.

    python -m uv run python -m scripts.generer_corpus ../data/corpus [--fillers 120]

Déterministe (graine fixe) : deux exécutions produisent les mêmes fichiers.
Contenu : les documents clés de corpus_cles.py (faits connus, utilisés par l'évaluation)
et des documents de remplissage de 5 types (comptes rendus, fiches produit, tickets
support, rapports de magasin, notes de version), qui contiennent des mots proches
(« refund », « warranty »...) pour que la recherche ne soit pas triviale.
"""

import argparse
import random
from datetime import date, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document as DocxDocument
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

from scripts.corpus_cles import KEY_DOCS, KeyDoc, Section, s

# --- Écriture d'un document dans chaque format -------------------------------------------


def write_pdf(doc: KeyDoc, path: Path) -> None:
    styles = getSampleStyleSheet()
    story: list[object] = [Paragraph(escape(doc.title), styles["Title"])]
    for i, section in enumerate(doc.sections):
        story.append(Paragraph(escape(section.heading), styles["Heading2"]))
        story.extend(Paragraph(escape(p), styles["BodyText"]) for p in section.paragraphs)
        story.append(Spacer(1, 8))
        if i in doc.page_break_after:
            story.append(PageBreak())
    pdf = SimpleDocTemplate(str(path), pagesize=A4, title=doc.title, invariant=True)
    pdf.build(story)


def write_docx(doc: KeyDoc, path: Path) -> None:
    d = DocxDocument()
    d.core_properties.title = doc.title
    d.add_heading(doc.title, level=0)
    for section in doc.sections:
        d.add_heading(section.heading, level=1)
        for p in section.paragraphs:
            d.add_paragraph(p)
    d.save(str(path))


def write_md(doc: KeyDoc, path: Path) -> None:
    lines = [f"# {doc.title}", ""]
    for section in doc.sections:
        lines += [f"## {section.heading}", ""]
        for p in section.paragraphs:
            lines += [p, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def write_html(doc: KeyDoc, path: Path) -> None:
    body = [f"<h1>{escape(doc.title)}</h1>"]
    for section in doc.sections:
        body.append(f"<h2>{escape(section.heading)}</h2>")
        body += [f"<p>{escape(p)}</p>" for p in section.paragraphs]
    html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{escape(doc.title)}</title></head><body>"
        "<nav>Nordivia intranet | Home | Policies | Contact</nav>"
        f"<main>{''.join(body)}</main>"
        "<footer>© Nordivia - internal use only</footer></body></html>"
    )
    path.write_text(html, encoding="utf-8")


def write_txt(doc: KeyDoc, path: Path) -> None:
    lines = [doc.title.upper(), ""]
    for section in doc.sections:
        lines += [section.heading, ""]
        for p in section.paragraphs:
            lines += [p, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


WRITERS = {
    "pdf": write_pdf,
    "docx": write_docx,
    "md": write_md,
    "html": write_html,
    "txt": write_txt,
}


def write_doc(doc: KeyDoc, folder: Path) -> Path:
    path = folder / f"{doc.slug}.{doc.fmt}"
    WRITERS[doc.fmt](doc, path)
    return path


# --- Documents de remplissage -------------------------------------------------------------

TEAMS = ["Support", "Logistics", "Marketing", "Trail App", "Stores", "Finance", "IT", "Buying"]
PEOPLE = [
    "Lena Berg", "Hugo Martin", "Sofia Rossi", "Jonas Lund", "Amira Haddad", "Tom Becker",
    "Clara Dubois", "Nils Eriksen", "Yasmine Benali", "Pablo Ortega", "Ingrid Holm", "Malik Diallo",
]  # fmt: skip
CITIES = ["Lyon", "Annecy", "Grenoble", "Oslo", "Zurich", "Bergen", "Chamonix", "Geneva"]
PRODUCTS = [
    ("Fjord", "tent"), ("Ridge", "backpack"), ("Tundra", "sleeping bag"), ("Glacier", "jacket"),
    ("Summit", "hiking boots"), ("Aurora", "headlamp"), ("Boreal", "trekking poles"),
    ("Lynx", "trail shoes"), ("Polar", "gloves"), ("Skagen", "rain pants"),
]  # fmt: skip
TOPICS = [
    "Return rates for footwear rose by {n}% compared with last quarter.",
    "A customer asked why the refund for order #{id} took more than ten days; the bank delay "
    "was explained.",
    "The warehouse in {city} will move to a new carrier for parcels above 20 kg.",
    "Black Friday campaign: the team expects {n} thousand visits on the first day.",
    "The Trail app crash on Android 15 is fixed in the next release.",
    "Store staff asked for a clearer script to explain the warranty to customers.",
    "Inventory count in {city} found {n} missing headlamps.",
    "Supplier invoices from Q{q} are still waiting for approval in Finance.",
    "The loyalty points dashboard shows a drop of {n}% in active members.",
    "Several customers confused store credit with gift cards at the checkout.",
    "New onboarding sessions for seasonal staff start on the first Monday of the month.",
    "The VPN will be replaced; IT will send instructions to all office employees.",
    "Damaged parcel claims increased after the change of packaging supplier.",
    "Marketing wants to test free express delivery for Summit Gold members in {city}.",
]
TICKET_ISSUES = [
    "asked for a refund on {product} that were worn on a hike",
    "received the wrong size of {product} and requested an exchange",
    "reported a broken zip on a {product} after {n} months",
    "could not cancel a Trail Plus subscription from the app",
    "asked whether a clearance {product} could be returned",
    "complained that the parcel arrived {n} days late",
    "wanted to use loyalty points on a {product} bought online",
]
TICKET_OUTCOMES = [
    "The agent explained the applicable policy and closed the ticket.",
    "The agent created a return label and the customer accepted.",
    "The ticket was escalated to a Support Team Lead.",
    "The agent offered store credit and the customer accepted.",
    "The customer did not answer and the ticket was closed after 7 days.",
]
FEATURES = [
    "offline maps load faster",
    "new elevation profile on routes",
    "weather alerts for Pro users in more regions",
    "dark mode for the route editor",
    "export of routes to GPX",
    "fix of a crash when syncing large routes",
    "improved battery usage during tracking",
]


def _fill(rng: random.Random, template: str) -> str:
    product = " ".join(rng.choice(PRODUCTS))
    return template.format(
        n=rng.randint(2, 40),
        id=rng.randint(100000, 999999),
        city=rng.choice(CITIES),
        q=rng.randint(1, 4),
        product=product,
    )


def meeting_notes(rng: random.Random, i: int, day: date) -> KeyDoc:
    team = rng.choice(TEAMS)
    attendees = ", ".join(rng.sample(PEOPLE, 4))
    topics = [_fill(rng, t) for t in rng.sample(TOPICS, 3)]
    actions = [f"{rng.choice(PEOPLE)} will follow up on point {k + 1}." for k in range(2)]
    return KeyDoc(
        f"meeting-{team.lower().replace(' ', '-')}-{day.isoformat()}-{i}",
        f"{team} weekly meeting - {day.isoformat()}",
        rng.choice(["md", "docx"]),
        (s("Attendees", attendees), s("Discussion", *topics), s("Action items", *actions)),
    )


def product_sheet(rng: random.Random, i: int, _day: date) -> KeyDoc:
    name, kind = rng.choice(PRODUCTS)
    model = f"{name} {kind} {rng.choice(['Lite', 'Pro', 'XT', '2', '3'])}"
    weight = rng.randint(150, 3200)
    price = rng.randint(19, 450) + 0.95
    return KeyDoc(
        f"product-{name.lower()}-{kind.replace(' ', '-')}-{i}",
        f"Product sheet: {model}",
        rng.choice(["html", "pdf"]),
        (
            s("Overview", f"The {model} is designed for {rng.choice(['day hikes', 'treks', 'camping', 'trail running'])}. Price: EUR {price:.2f}."),  # noqa: E501
            s("Specifications", f"Weight: {weight} g.", f"Main material: {rng.choice(['recycled polyester', 'merino wool', 'ripstop nylon', 'aluminium'])}."),  # noqa: E501
            s("Care", "Wash at 30 degrees. Do not tumble dry.", "For returns and warranty, see the customer policies on the intranet."),  # noqa: E501
        ),
    )  # fmt: skip


def support_ticket(rng: random.Random, i: int, day: date) -> KeyDoc:
    issue = _fill(rng, rng.choice(TICKET_ISSUES))
    return KeyDoc(
        f"ticket-{100000 + i}",
        f"Support ticket {100000 + i}",
        "txt",
        (
            s("Summary", f"On {day.isoformat()}, a customer {issue}."),
            s("Resolution", rng.choice(TICKET_OUTCOMES)),
        ),
    )


def store_report(rng: random.Random, i: int, day: date) -> KeyDoc:
    city = rng.choice(CITIES)
    month = day.strftime("%B %Y")
    return KeyDoc(
        f"store-report-{city.lower()}-{day.strftime('%Y-%m')}-{i}",
        f"Store report {city} - {month}",
        rng.choice(["pdf", "docx"]),
        (
            s("Sales", f"Revenue: EUR {rng.randint(80, 900)} thousand. Visitors: {rng.randint(4, 40)} thousand."),  # noqa: E501
            s("Highlights", _fill(rng, rng.choice(TOPICS)), _fill(rng, rng.choice(TOPICS))),
            s("Staff", f"Team of {rng.randint(6, 25)} people. Store manager: {rng.choice(PEOPLE)}."),  # noqa: E501
        ),
    )  # fmt: skip


def release_notes(rng: random.Random, i: int, day: date) -> KeyDoc:
    version = f"{1 + i // 40}.{(i // 8) % 5}.{i % 8}"
    return KeyDoc(
        f"trail-release-{version.replace('.', '-')}",
        f"Nordivia Trail {version} release notes",
        rng.choice(["md", "html"]),
        (
            s("Release date", f"Published on {day.isoformat()}."),
            s("What's new", *(f.capitalize() + "." for f in rng.sample(FEATURES, 3))),
        ),
    )


FILLERS = [meeting_notes, product_sheet, support_ticket, store_report, release_notes]


def filler_docs(per_kind: int, seed: int = 42) -> list[KeyDoc]:
    rng = random.Random(seed)
    start = date(2025, 1, 6)
    return [
        make(rng, i, start + timedelta(days=rng.randint(0, 690)))
        for make in FILLERS
        for i in range(per_kind)
    ]


def generate(folder: Path, per_kind: int = 120) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    return [write_doc(doc, folder) for doc in (*KEY_DOCS, *filler_docs(per_kind))]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--fillers", type=int, default=120, help="documents par type")
    args = parser.parse_args()
    paths = generate(args.folder, args.fillers)
    formats = sorted({p.suffix for p in paths})
    print(f"{len(paths)} documents écrits dans {args.folder} ({', '.join(formats)})")


__all__ = ["KEY_DOCS", "Section", "generate", "write_doc"]

if __name__ == "__main__":
    main()
