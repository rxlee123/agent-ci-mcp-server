import pytest

from agent_ci_mcp.tools import ToolInputError, score_case, score_rag_retrieval


def test_example_metrics(example):
    r = score_rag_retrieval(example("score_rag_retrieval"))
    assert r["status"] == "pass" and r["k"] == 3
    assert r["metrics"]["mrr"] == 0.625
    assert r["metrics"]["hit_rate_at_k"] == 0.75
    assert r["zero_hit_query_ids"] == ["q-warranty"]


def test_perfect_retrieval():
    s = score_case(["a", "b"], {"a": 1, "b": 1}, 2)
    assert s == {"recall": 1.0, "precision": 1.0, "hit": True, "reciprocal_rank": 1.0, "ndcg": 1.0}


def test_no_hits():
    s = score_case(["x", "y"], {"a": 1}, 2)
    assert s["recall"] == 0.0 and s["ndcg"] == 0.0 and s["hit"] is False


def test_reciprocal_rank_second_position():
    assert score_case(["x", "a"], {"a": 1}, 5)["reciprocal_rank"] == 0.5


def test_k_cutoff_excludes_late_hits():
    assert score_case(["x", "y", "a"], {"a": 1}, 2)["hit"] is False


def test_duplicates_in_retrieved_are_ignored():
    s = score_case(["a", "a", "b"], {"a": 1, "b": 1}, 2)
    assert s["recall"] == 1.0


def test_precision_uses_k_denominator():
    assert score_case(["a"], {"a": 1}, 4)["precision"] == 0.25


def test_graded_ndcg_prefers_higher_grade_first():
    good = score_case(["hi", "lo"], {"hi": 3, "lo": 1}, 2)["ndcg"]
    bad = score_case(["lo", "hi"], {"hi": 3, "lo": 1}, 2)["ndcg"]
    assert good == 1.0 and bad < good


def test_relevance_overrides_relevant():
    r = score_rag_retrieval({"k": 1, "cases": [{"id": "q", "retrieved": ["a"], "relevant": ["b"], "relevance": {"a": 2}}]})
    assert r["metrics"]["recall_at_k"] == 1.0


def test_default_k_is_5():
    assert score_rag_retrieval({"cases": [{"id": "q", "retrieved": [], "relevant": ["a"]}]})["k"] == 5


@pytest.mark.parametrize("gate", ["min_recall", "min_mrr", "min_ndcg"])
def test_gates_fail(gate):
    r = score_rag_retrieval({"cases": [{"id": "q", "retrieved": ["x"], "relevant": ["a"]}], gate: 0.5})
    assert r["status"] == "fail" and gate in r["failures"][0]


def test_missing_relevance_rejected():
    with pytest.raises(ToolInputError, match="needs"):
        score_rag_retrieval({"cases": [{"id": "q", "retrieved": []}]})


def test_all_zero_grades_rejected():
    with pytest.raises(ToolInputError, match="no relevant"):
        score_rag_retrieval({"cases": [{"id": "q", "retrieved": [], "relevance": {"a": 0}}]})


def test_duplicate_case_id_rejected():
    c = {"id": "q", "retrieved": [], "relevant": ["a"]}
    with pytest.raises(ToolInputError, match="duplicate"):
        score_rag_retrieval({"cases": [c, c]})
