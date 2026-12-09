"""Documents clés de Nordivia, entreprise fictive (matériel outdoor + appli « Nordivia Trail »).

Leurs faits sont connus : le banc d'évaluation (J6) pose des questions dessus.
Chaque document : slug (nom de fichier), titre, format, sections (titre, paragraphes).
Pour les PDF, `page_break_after` force un saut de page après la section d'indice donné,
pour que les citations aient de vrais numéros de page.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Section:
    heading: str
    paragraphs: tuple[str, ...]


@dataclass(frozen=True)
class KeyDoc:
    slug: str
    title: str
    fmt: str  # pdf | docx | md | html | txt
    sections: tuple[Section, ...]
    page_break_after: frozenset[int] = field(default_factory=frozenset)


def s(heading: str, *paragraphs: str) -> Section:
    return Section(heading, paragraphs)


KEY_DOCS: tuple[KeyDoc, ...] = (
    KeyDoc(
        "refund-policy",
        "Nordivia Refund Policy",
        "pdf",
        (
            s(
                "1. Purpose and scope",
                "This policy explains when and how Nordivia refunds customers who bought "
                "products in our stores, on nordivia.example or through the Nordivia Trail app. "
                "It applies to all customers in the European Union and Switzerland.",
                "Customer Support agents must apply this policy as written. Exceptions above "
                "EUR 200 require written approval from a Support Team Lead.",
            ),
            s(
                "2. Refund window for physical products",
                "Customers can request a full refund within 30 days of delivery for any "
                "unused product in its original packaging. The 30-day window starts on the "
                "delivery date shown in the carrier tracking, not on the order date.",
                "Products that have been used outdoors, washed or altered are not eligible for "
                "a refund, except when they are defective (see section 4).",
                "Clearance items marked 'Final sale' cannot be refunded or exchanged.",
            ),
            s(
                "3. Refund method and processing time",
                "Refunds are issued to the original payment method. Once the returned item has "
                "been received and inspected by the warehouse, the refund is processed within "
                "5 to 7 business days. Banks may need up to 3 additional days to show it.",
                "Instead of a refund, customers may choose store credit worth 110% of the "
                "purchase price. Store credit is valid for 2 years.",
                "Original shipping fees are not refunded, unless the product was defective or "
                "we shipped the wrong item.",
            ),
            s(
                "4. Defective products",
                "A product that fails under normal use is refunded in full, including shipping "
                "fees, during the first 30 days. After 30 days the warranty policy applies "
                "instead of this refund policy.",
            ),
            s(
                "5. Digital subscriptions (Nordivia Trail app)",
                "Nordivia Trail Plus and Pro subscriptions can be refunded within 14 days of "
                "the first payment, with no questions asked. After 14 days, annual subscriptions "
                "are refunded pro rata for the full months remaining; monthly subscriptions are "
                "not refunded and simply stop at the end of the current period.",
            ),
            s(
                "6. How to request a refund",
                "Customers open a return request from their account page or by contacting "
                "support@nordivia.example. Support creates a return label (RMA) valid for "
                "15 days. In stores, refunds of card payments are made on the same card at the "
                "checkout; cash payments are refunded in cash up to EUR 150.",
            ),
        ),
        page_break_after=frozenset({1, 3}),
    ),
    KeyDoc(
        "shipping-policy",
        "Shipping and Delivery",
        "html",
        (
            s(
                "Delivery options",
                "Standard delivery takes 3 to 5 business days and costs EUR 4.90. It is free for "
                "orders over EUR 60.",
                "Express delivery is delivered the next business day when ordered before 2 p.m. "
                "and costs EUR 9.90.",
                "Click and collect in a Nordivia store is free and ready within 2 hours.",
            ),
            s(
                "Countries",
                "We deliver to all EU countries, Switzerland and Norway. Orders to Switzerland "
                "and Norway may be charged import duties by the carrier.",
            ),
            s(
                "Damaged parcels",
                "If a parcel arrives damaged, the customer must report it within 48 hours with "
                "photos. We send a replacement at no cost.",
            ),
        ),
    ),
    KeyDoc(
        "warranty",
        "Product Warranty",
        "html",
        (
            s(
                "Standard warranty",
                "All Nordivia hardware products carry a 2-year warranty against manufacturing "
                "defects, starting on the delivery date.",
                "Tents and backpacks of the Nordivia Expedition line carry an extended 5-year "
                "warranty.",
            ),
            s(
                "What is not covered",
                "Normal wear, damage caused by misuse, and products repaired by a third party "
                "are not covered by the warranty.",
            ),
            s(
                "Making a claim",
                "Warranty claims are made with proof of purchase. We repair the product first; "
                "if repair is impossible, we replace it, and if replacement is impossible, we "
                "refund it.",
            ),
        ),
    ),
    KeyDoc(
        "teletravail",
        "Politique de télétravail",
        "docx",
        (
            s(
                "Principe",
                "Les salariés en CDI ou en CDD de plus de 6 mois peuvent télétravailler deux "
                "jours par semaine. Après un an d'ancienneté, ils peuvent passer à trois jours "
                "par semaine avec l'accord de leur manager.",
                "Les jours de télétravail sont déclarés dans l'outil RH au plus tard le vendredi "
                "pour la semaine suivante.",
            ),
            s(
                "Indemnité et équipement",
                "Nordivia verse une indemnité de télétravail de 30 euros par mois, quel que soit "
                "le nombre de jours télétravaillés.",
                "L'entreprise fournit un écran et un siège ergonomique sur demande auprès du "
                "service IT.",
            ),
            s(
                "Exceptions",
                "Les équipes des magasins et de l'entrepôt ne sont pas concernées par cette "
                "politique, sauf pour les fonctions administratives.",
            ),
        ),
    ),
    KeyDoc(
        "conges-payes",
        "Congés payés et RTT",
        "md",
        (
            s(
                "Droits",
                "Chaque salarié à temps plein dispose de 25 jours ouvrés de congés payés par an "
                "et de 8 jours de RTT.",
                "Les jours de congés sont acquis à raison de 2,08 jours par mois travaillé.",
            ),
            s(
                "Demande de congés",
                "Les congés de plus de 5 jours consécutifs doivent être demandés au moins quatre "
                "semaines à l'avance dans l'outil RH. Le manager répond sous 5 jours ouvrés.",
                "Pendant la période de forte activité (du 15 novembre au 31 décembre), les "
                "équipes des magasins ne peuvent pas poser plus de 5 jours consécutifs.",
            ),
            s(
                "Report",
                "Au plus 5 jours de congés non pris peuvent être reportés jusqu'au 31 mars de "
                "l'année suivante.",
            ),
        ),
    ),
    KeyDoc(
        "expense-policy",
        "Travel and Expense Policy",
        "pdf",
        (
            s(
                "1. General rules",
                "Employees are reimbursed for reasonable expenses incurred for Nordivia "
                "business. Every expense must be submitted in the Spendly tool with a receipt "
                "within 30 days.",
            ),
            s(
                "2. Meals",
                "Lunch during a business trip is reimbursed up to EUR 25. Dinner is reimbursed "
                "up to EUR 40. Alcohol is never reimbursed.",
            ),
            s(
                "3. Hotels",
                "Hotel nights are capped at EUR 140 per night, or EUR 180 per night in Paris, "
                "London, Zurich and Oslo.",
            ),
            s(
                "4. Transport",
                "Train is preferred for trips under 4 hours. Flights shorter than 6 hours are "
                "booked in economy class. Use of a personal car is reimbursed at EUR 0.42 per "
                "kilometre.",
                "All travel is booked through TravelDesk at least 14 days before departure, "
                "unless the trip is urgent and approved by a director.",
            ),
        ),
        page_break_after=frozenset({1}),
    ),
    KeyDoc(
        "security-policy",
        "Information Security Policy",
        "md",
        (
            s(
                "Passwords and MFA",
                "Passwords must be at least 14 characters long and stored in the company "
                "password manager, Keepr. Multi-factor authentication is mandatory on every "
                "company account.",
            ),
            s(
                "Reporting incidents",
                "Any suspected security incident (phishing click, lost laptop, data leak) must "
                "be reported to security@nordivia.example within 1 hour. Do not try to "
                "investigate on your own.",
            ),
            s(
                "Devices",
                "Laptops are encrypted and managed by IT. Personal devices may access email "
                "only through the managed mobile app.",
            ),
        ),
    ),
    KeyDoc(
        "data-retention",
        "Data Retention Policy",
        "pdf",
        (
            s(
                "Customer data",
                "Customer account data is kept for 3 years after the customer's last purchase "
                "or login, then deleted or anonymised.",
                "Invoices are kept for 10 years to meet accounting obligations.",
            ),
            s(
                "Technical data",
                "Application logs are kept for 12 months. Security logs are kept for 24 months.",
            ),
            s(
                "Requests from customers",
                "Requests to access or delete personal data are answered within 30 days by the "
                "Data Protection Officer, reachable at dpo@nordivia.example.",
            ),
        ),
        page_break_after=frozenset({0}),
    ),
    KeyDoc(
        "support-sla",
        "Customer Support Service Levels",
        "md",
        (
            s(
                "Response times",
                "Nordivia Trail Pro customers receive a first response within 4 business hours. "
                "Plus customers receive a first response within 12 business hours, and Free "
                "users and store customers within 24 business hours.",
            ),
            s(
                "Opening hours",
                "Support is open Monday to Saturday, 8 a.m. to 8 p.m. Central European Time. "
                "There is no phone support on Sundays.",
            ),
            s(
                "Escalation",
                "A ticket without an answer after 3 customer messages is escalated to a Support "
                "Team Lead.",
            ),
        ),
    ),
    KeyDoc(
        "trail-pricing",
        "Nordivia Trail Plans and Pricing",
        "html",
        (
            s(
                "Plans",
                "Free: offline maps for one region, 3 saved routes.",
                "Plus: EUR 4.99 per month or EUR 39.99 per year; unlimited regions and routes.",
                "Pro: EUR 9.99 per month or EUR 79.99 per year; adds live weather alerts, "
                "satellite maps and priority support.",
            ),
            s(
                "Trial and students",
                "Plus and Pro start with a 7-day free trial. Students get 50% off the annual "
                "plans with a valid student card.",
            ),
        ),
    ),
    KeyDoc(
        "loyalty-program",
        "Nordivia Summit loyalty program",
        "txt",
        (
            s(
                "Earning points",
                "Members earn 1 point per euro spent in stores and online. Points are added "
                "when the return window of the order has ended.",
            ),
            s(
                "Using points",
                "500 points give a EUR 10 voucher. Points expire after 24 months without any "
                "purchase.",
            ),
            s(
                "Levels",
                "Members who spend more than EUR 800 in a calendar year reach the Summit Gold "
                "level, with free express delivery for the following year.",
            ),
        ),
    ),
    KeyDoc(
        "price-match",
        "Price Match Guarantee",
        "docx",
        (
            s(
                "Rule",
                "If a customer finds the same product cheaper at an authorised retailer within "
                "14 days of their purchase, Nordivia refunds the difference.",
            ),
            s(
                "Exclusions",
                "Marketplace sellers, flash sales of less than 24 hours and Black Friday offers "
                "are excluded from the price match guarantee.",
            ),
        ),
    ),
    KeyDoc(
        "equipement-it",
        "Équipement informatique des salariés",
        "docx",
        (
            s(
                "Ordinateurs",
                "Chaque salarié de bureau reçoit un ordinateur portable, au choix MacBook Air ou "
                "ThinkPad T14. Il est renouvelé tous les 3 ans.",
            ),
            s(
                "Perte ou vol",
                "La perte ou le vol d'un ordinateur doit être déclaré au service sécurité dans "
                "l'heure, puis à la police sous 48 heures.",
            ),
        ),
    ),
    KeyDoc(
        "conge-parental",
        "Congé parental et naissance",
        "md",
        (
            s(
                "Congé de naissance",
                "En plus du congé légal, Nordivia accorde 10 jours ouvrés supplémentaires "
                "rémunérés au second parent, à prendre dans les 6 mois suivant la naissance.",
            ),
            s(
                "Retour",
                "Au retour d'un congé parental, le salarié peut travailler à 80% payé 90% "
                "pendant 3 mois.",
            ),
        ),
    ),
    KeyDoc(
        "incident-runbook",
        "Incident Response Runbook IR-7",
        "md",
        (
            s(
                "Severity levels",
                "SEV1: the shop or the Trail app is down for all users. SEV2: a major feature "
                "is broken. SEV3: a minor bug with a workaround.",
            ),
            s(
                "Procedure",
                "For a SEV1, the on-call engineer opens a channel named #inc-<date>, pages the "
                "incident commander, and posts a status update every 30 minutes on "
                "status.nordivia.example.",
                "A written postmortem is published within 5 business days after every SEV1 or "
                "SEV2.",
            ),
        ),
    ),
    KeyDoc(
        "gifts-policy",
        "Code of Conduct: Gifts and Hospitality",
        "txt",
        (
            s(
                "Gifts",
                "Employees may accept gifts from suppliers worth up to EUR 50 per year and per "
                "supplier. Anything above must be declared to the Compliance team.",
            ),
            s(
                "Conflicts of interest",
                "Employees must declare any personal relationship with a supplier or a "
                "candidate they are evaluating.",
            ),
        ),
    ),
    KeyDoc(
        "onboarding",
        "Guide d'intégration des nouveaux arrivants",
        "docx",
        (
            s(
                "Première semaine",
                "Le premier jour, le nouvel arrivant reçoit son ordinateur et ses accès. Un "
                "parrain ou une marraine l'accompagne pendant ses 3 premiers mois.",
            ),
            s(
                "Formations obligatoires",
                "La formation sécurité informatique et la formation RGPD doivent être suivies "
                "dans les 30 premiers jours.",
            ),
        ),
    ),
    KeyDoc(
        "store-opening-hours",
        "Store Opening Hours",
        "html",
        (
            s(
                "Regular hours",
                "Nordivia stores are open Monday to Saturday from 10 a.m. to 7:30 p.m. Stores in "
                "shopping centres follow the centre's hours.",
            ),
            s(
                "Sundays and holidays",
                "Stores are closed on Sundays, except the four Sundays before Christmas.",
            ),
        ),
    ),
)
