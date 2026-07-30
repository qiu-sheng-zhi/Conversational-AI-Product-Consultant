import json
from pathlib import Path


DATASET_PATH = Path("data/eval_queries.json")
REQUIRED_CATEGORIES = {
    "parameter_query",
    "product_compare",
    "recommendation",
    "solution",
    "multi_turn",
    "no_answer",
    "ambiguous",
}
VALID_DIFFICULTIES = {"easy", "medium", "hard"}
VALID_INTENTS = {
    "product_query",
    "product_compare",
    "recommendation",
    "solution",
    "smalltalk",
    "unknown",
}


def load_cases() -> list[dict]:
    return json.loads(DATASET_PATH.read_text(encoding="utf-8"))


def test_evaluation_dataset_has_balanced_schema() -> None:
    cases = load_cases()

    assert len(cases) >= 50
    assert len({case["id"] for case in cases}) == len(cases)
    assert {case["category"] for case in cases} == REQUIRED_CATEGORIES

    for case in cases:
        assert case["query"].strip()
        assert case["difficulty"] in VALID_DIFFICULTIES
        assert case["expected_intent"] in VALID_INTENTS
        assert isinstance(case["expected_slots"], dict)
        assert isinstance(case["expected_sources"], list)
        assert isinstance(case["answerable"], bool)
        assert isinstance(case["expected_facts"], list)


def test_unanswerable_and_multi_turn_cases_have_required_labels() -> None:
    cases = load_cases()

    for case in cases:
        if case["category"] == "no_answer":
            assert case["answerable"] is False
            assert case["expected_sources"] == []
        if case["category"] == "multi_turn":
            assert case.get("history") or case.get("summary") or case.get("profile")
            assert case.get("expected_rewrite_terms")
