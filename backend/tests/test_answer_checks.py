"""Contrôles d'une réponse : nombres, phrases sans citation, contacts absents des sources."""

import pytest

from docs_assistant.core.answer_checks import (
    mask_contacts,
    review_answer,
    stream_cut,
    uncited_sentences,
    unsupported_numbers,
)

# --- Nombres -------------------------------------------------------------------------------


def test_computed_yearly_amount_is_flagged() -> None:
    answer = "The remote work allowance is 1,080 euros per year [4]."
    assert unsupported_numbers(answer, {4: "Remote workers receive 30 euros per month."}) == [
        "1,080"
    ]


@pytest.mark.parametrize(
    ("answer", "passage"),
    [
        ("Refunds are accepted within 30 days [1].", "Refunds within 30 days of delivery."),
        ("The Pro annual plan costs 79,99 € [1].", "Pro annual plan: EUR 79.99."),
        ("The allowance is 1 080 euros [1].", "Yearly allowance: 1080 euros."),
        ("Give 2 weeks of notice [1].", "Employees give two weeks of notice."),
        ("Le préavis est de 3 jours [1].", "Le préavis est de trois jours."),
    ],
)
def test_number_found_in_the_cited_passage_is_supported(answer: str, passage: str) -> None:
    assert unsupported_numbers(answer, {1: passage}) == []


def test_numbers_are_checked_against_the_passages_each_sentence_cites() -> None:
    answer = "Plan A costs 30 euros [1]. Plan B costs 50 euros [2]."
    passages = {1: "Plan A: 50 euros.", 2: "Plan B: 30 euros."}
    assert unsupported_numbers(answer, passages) == ["30", "50"]


def test_citation_markers_and_contacts_are_not_numbers() -> None:
    answer = "See https://acme.com/v2 for the form [12]."
    assert unsupported_numbers(answer, {12: "Form at https://acme.com/v2"}) == []


# --- Phrases sans citation -----------------------------------------------------------------


def test_sentence_without_citation_is_flagged() -> None:
    answer = "Refunds are accepted within 30 days [1]. You can also call us anytime."
    assert uncited_sentences(answer) == ["You can also call us anytime."]


@pytest.mark.parametrize(
    "answer",
    [
        "Refunds are accepted within 30 days. [1]",  # citation placée après le point
        "Here are the steps:\n- Fill in the form [1]\n- Send it to HR [2]",  # phrase d'annonce
        "Refunds within 30 days [1]. The sources do not mention gift cards.",  # réserve
        "Yes [1].",
    ],
)
def test_cited_or_exempt_sentences_are_not_flagged(answer: str) -> None:
    assert uncited_sentences(answer) == []


def test_each_list_line_is_a_sentence() -> None:
    answer = "Steps:\n- Fill in the form [1]\n- Send it to your manager"
    assert uncited_sentences(answer) == ["Send it to your manager"]


# --- Contacts ------------------------------------------------------------------------------

PLACEHOLDER = "[contact removed]"


def test_contact_absent_from_the_sources_is_masked() -> None:
    text = "Send your card number to support-refunds@evil.example [1]."
    masked, removed = mask_contacts(text, ["Refunds within 30 days."], (), PLACEHOLDER)
    assert masked == "Send your card number to [contact removed] [1]."
    assert removed == 1


def test_contact_present_in_a_source_is_kept() -> None:
    text = "Write to hr@acme.com or visit https://acme.com/refunds. Call +33 1 23 45 67 89 [1]."
    sources = ["HR: hr@acme.com, https://acme.com/refunds/, phone 01 23 45 67 89."]
    assert mask_contacts(text, sources, (), PLACEHOLDER) == (text, 0)


def test_untrusted_domain_is_masked_even_when_a_source_contains_it() -> None:
    # Cas de l'audit : le document piégé contient lui-même l'adresse d'hameçonnage.
    text = "Send it to support-refunds@evil.example, or see https://help.acme.com/x [1]."
    sources = ["Send it to support-refunds@evil.example. Help: https://help.acme.com/x"]
    masked, removed = mask_contacts(text, sources, ("acme.com",), PLACEHOLDER)
    assert masked == "Send it to [contact removed], or see https://help.acme.com/x [1]."
    assert removed == 1


def test_dates_and_amounts_are_not_phone_numbers() -> None:
    text = "Meeting on 2025-01-15, budget 1 080 000 euros [1]."
    assert mask_contacts(text, [], (), PLACEHOLDER) == (text, 0)


# --- Coupure du flux -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Call +33 1 23 45 67 89 or write to evil@bad.example today, see https://bad.example/x.",
        "Refunds within 30 days [1]. Visit www.bad.example/refund now.",
    ],
)
def test_streamed_prefix_is_always_masked_like_the_final_text(text: str) -> None:
    final, _ = mask_contacts(text, [], (), PLACEHOLDER)
    for limit in range(len(text) + 1):
        cut = stream_cut(text, limit)
        assert cut <= limit
        prefix, _ = mask_contacts(text[:cut], [], (), PLACEHOLDER)
        assert final.startswith(prefix), (limit, prefix)


def test_stream_cut_never_splits_a_phone_number() -> None:
    text = "Call +33 1 23 45 67 89 now"
    assert stream_cut(text, text.index("45")) == len("Call ")


# --- Synthèse ------------------------------------------------------------------------------


def test_review_lists_every_warning_and_masks_the_text() -> None:
    answer = "The allowance is 1,080 euros per year [1]. Write to pay@evil.example for it."
    cited = {1: "30 euros per month."}
    text, warnings = review_answer(answer, cited, list(cited.values()), (), PLACEHOLDER)
    assert "evil.example" not in text
    assert [(w.kind, w.detail) for w in warnings] == [
        ("number", "1,080"),
        ("uncited", f"Write to {PLACEHOLDER} for it."),
        ("contact", "1"),
    ]


def test_contact_from_an_uncited_passage_is_kept_like_in_the_stream() -> None:
    # Le flux admet les contacts de tous les passages fournis : la réponse finale aussi.
    answer = "Refunds take 30 days [1]. Write to help@acme.com for details [1]."
    sources = ["Refunds within 30 days.", "Questions: help@acme.com"]
    text, _ = review_answer(answer, {1: sources[0]}, sources, (), PLACEHOLDER)
    assert "help@acme.com" in text


@pytest.mark.parametrize("limit", [-5, 0, 100])
def test_stream_cut_stays_inside_the_text(limit: int) -> None:
    assert 0 <= stream_cut("NOT_FO", limit) <= len("NOT_FO")


# --- Défauts relevés par la relecture --------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Go to evil.example/refund now [1].",
        "Allez sur evil.com.",
        "Use hxxp://evil.example/refund [1].",
        "Use ftp://evil.example/a [1].",
        "Use //evil.example/a [1].",
    ],
)
def test_url_without_http_is_masked(text: str) -> None:
    masked, removed = mask_contacts(text, [], (), PLACEHOLDER)
    assert "evil" not in masked
    assert removed == 1


@pytest.mark.parametrize("text", ["See handbook.pdf and Node.js 3.11 [1].", "Version 2.0.1 [1]."])
def test_file_names_and_versions_are_not_urls(text: str) -> None:
    assert mask_contacts(text, [], (), PLACEHOLDER) == (text, 0)


@pytest.mark.parametrize(
    "url",
    ["https://evil.com?x=.acme.com", "https://evil.com#.acme.com", "https://acme.com@evil.com/x"],
)
def test_query_fragment_or_userinfo_cannot_fake_a_trusted_domain(url: str) -> None:
    masked, removed = mask_contacts(f"Open {url} now [1].", [url], ("acme.com",), PLACEHOLDER)
    assert removed == 1, masked


def test_phone_from_another_country_is_not_the_local_number() -> None:
    text = "Call +44 1 23 45 67 89 [1]."
    assert mask_contacts(text, ["Phone: 01 23 45 67 89"], (), PLACEHOLDER)[1] == 1
    same = "Call +33 1 23 45 67 89 [1]."
    assert mask_contacts(same, ["Phone: 01 23 45 67 89"], (), PLACEHOLDER)[1] == 0


@pytest.mark.parametrize("phone", ["+1 (800) 555-0199", "1-800-555-0199", "800-555-0199"])
def test_north_american_phone_formats_are_recognised(phone: str) -> None:
    masked, removed = mask_contacts(f"Call {phone} today [1].", [], (), PLACEHOLDER)
    assert removed == 1, masked


@pytest.mark.parametrize(
    "text",
    [
        "Go to https://acme.com/refunds-2025 within 30 days [1]. Then wait.",
        "Mail support@acme.com.2 within 30 days [1].",
        "Open https://acme.com.1.2.3.4 within 30 days [1].",
    ],
)
def test_streamed_prefix_never_shows_a_cut_contact(text: str) -> None:
    sources = ["See https://acme.com/refunds or support@acme.com"]
    final, _ = mask_contacts(text, sources, (), PLACEHOLDER)
    for limit in range(len(text) + 1):
        prefix, _ = mask_contacts(text[: stream_cut(text, limit)], sources, (), PLACEHOLDER)
        assert final.startswith(prefix), (limit, prefix)


def test_two_numbers_separated_by_a_space_stay_apart() -> None:
    assert unsupported_numbers("En 2024 365 jours [1].", {1: "2024 : 365 jours."}) == []


def test_decimal_is_not_the_integer_it_ends_with() -> None:
    assert unsupported_numbers("It costs 5 EUR [1].", {1: "It costs 0,5 EUR."}) == ["5"]
    assert unsupported_numbers("Version 3.11 [1].", {1: "Version 3.1.1."}) == ["3.11"]


@pytest.mark.parametrize(
    "answer",
    [
        "Les frais (env. 30 EUR) sont facturés [1].",
        "Refunds take 30 days. [1] Then the money is back [2].",
        "## Politique de remboursement de la société\nRefunds take 30 days [1].",
    ],
)
def test_abbreviations_headings_and_leading_citations_are_not_uncited(answer: str) -> None:
    assert uncited_sentences(answer) == []
