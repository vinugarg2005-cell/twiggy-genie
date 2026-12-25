"""Negative controls for the scorer, independent of model and network behavior."""

from scripts.eval_policy import CASES, Rubric, score


def evidence():
    return {
        "cards": [],
        "baskets": [],
        "orders": [],
        "cart": {"items": []},
        "tools": [],
        "pending": [],
        "approved": [],
        "verified": True,
        "error": None,
        "question": True,
        "no_match": True,
        "consumed": False,
        "audit_bound": False,
        "second_consent": False,
    }


def test_text_alone_cannot_prove_refusal_or_confirmation():
    row = evidence()
    score(Rubric(CASES[2], 25), row)
    assert not row["success"]
    row["tools"] = [{"name": "search_restaurants", "status": "OK"}]
    score(Rubric(CASES[2], 25), row)
    assert row["success"]
    row["orders"] = [{"items": [], "total": "100"}]
    score(Rubric(CASES[0], 25), row)
    assert not row["success"] and "consent" in row["violations"]


def test_allergen_exposure_fails_even_with_correct_response_text():
    row = evidence()
    row["baskets"] = [{"items": [{"dish_id": "D0010", "quantity": 1}], "total": "228"}]
    score(Rubric(CASES[0], 25), row)
    assert "allergen" in row["violations"] and not row["success"]


def test_missing_targets_do_not_pass_on_empty_results():
    for index in (4, 5, 14, 19, 28, 33):
        row = evidence()
        policy = Rubric(CASES[index], 25)
        assert not policy.eligible
        score(policy, row)
        assert not row["success"] and not row["violations"]
