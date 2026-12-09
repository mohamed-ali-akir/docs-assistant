from docs_assistant.core.fusion import reciprocal_rank_fusion


def test_item_found_by_both_lists_wins() -> None:
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["c", "d"]])
    assert fused[0][0] == "c"


def test_scores_follow_the_formula() -> None:
    fused = dict(reciprocal_rank_fusion([["a", "b"], ["b"]], k=60))
    assert fused["a"] == 1 / 61
    assert fused["b"] == 1 / 62 + 1 / 61


def test_ties_keep_first_list_order_and_empty_lists_are_fine() -> None:
    assert [i for i, _ in reciprocal_rank_fusion([["x", "y"], []])] == ["x", "y"]
    assert reciprocal_rank_fusion([[], []]) == []
