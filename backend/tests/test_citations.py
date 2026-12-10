import pytest

from docs_assistant.core.citations import check_answer
from docs_assistant.core.prompt import Passage, build_messages, looks_french, refusal_message


def test_valid_markers_are_kept_in_order_of_appearance() -> None:
    checked = check_answer("Refunds take 5 days [2]. Store credit is 110% [1][2].", 3)
    assert checked.cited == [2, 1]
    assert checked.text == "Refunds take 5 days [2]. Store credit is 110% [1][2]."
    assert not checked.refused


def test_unknown_source_numbers_are_removed() -> None:
    checked = check_answer("Thirty days [1]. Invented rule [7].", 2)
    assert checked.cited == [1]
    assert checked.text == "Thirty days [1]. Invented rule."


def test_grouped_markers_are_split() -> None:
    checked = check_answer("Both apply [1, 3].", 3)
    assert checked.text == "Both apply [1][3]."
    assert checked.cited == [1, 3]


@pytest.mark.parametrize(
    "text",
    [
        "NOT_FOUND",
        " not_found. ",
        "Sorry, NOT_FOUND",
        "**NOT_FOUND**",
        "NOT FOUND",
        "NOT_FOUND [1][2]",
        "NOT_FOUND\n\nRefunds take 30 days [1].",
        "",
        "   ",
    ],
)
def test_refusals_are_detected(text: str) -> None:
    checked = check_answer(text, 4)
    assert checked.refused
    assert checked.cited == []
    assert checked.text == ""


def test_answer_without_any_valid_citation_is_a_refusal() -> None:
    assert check_answer("Refunds take 30 days.", 2).refused
    assert check_answer("Refunds take 30 days [9].", 2).refused


def test_lowercase_not_found_in_a_sentence_is_a_normal_answer() -> None:
    checked = check_answer("If the parcel is not found, we refund it [1].", 1)
    assert not checked.refused
    assert checked.cited == [1]


@pytest.mark.parametrize(
    ("text", "expected", "cited"),
    [
        ("Rule [1-3].", "Rule [1][2][3].", [1, 2, 3]),
        ("Rule [Source 2].", "Rule [2].", [2]),
        ("Rule (source 1).", "Rule [1].", [1]),
        ("Rule [sources 1 and 3].", "Rule [1][3].", [1, 3]),
    ],
)
def test_citation_variants_are_normalized(text: str, expected: str, cited: list[int]) -> None:
    checked = check_answer(text, 3)
    assert (checked.text, checked.cited) == (expected, cited)


def test_prompt_numbers_sources_and_keeps_the_question() -> None:
    passages = [Passage(1, "Refund Policy", "page 2, Refunds", "Within 30 days.")]
    messages = build_messages("What's our refund policy?", passages)
    assert messages[0]["role"] == "system"
    source = "<source n=1> Refund Policy (page 2, Refunds)\nWithin 30 days.\n</source>"
    assert source in messages[1]["content"]
    assert "Question: What's our refund policy?" in messages[1]["content"]
    assert messages[1]["content"].endswith("Answer in English.")


def test_refusal_follows_the_language_of_the_question() -> None:
    assert looks_french("Combien de jours de télétravail ?")
    assert not looks_french("What's our refund policy?")
    assert refusal_message("Quelle est la règle ?").startswith("Je ne trouve pas")
    assert refusal_message("Who won the 2018 World Cup?").startswith("I couldn't find")
