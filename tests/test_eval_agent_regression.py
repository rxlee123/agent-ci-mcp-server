import pytest

from agent_ci_mcp.tools import ToolInputError, eval_agent_regression, percentile


def run(*cases):
    return {"cases": [dict(id=i, passed=p, **kw) for i, p, kw in cases]}


def test_example_fails_on_cost_and_regression(example):
    r = eval_agent_regression(example("eval_agent_regression"))
    assert r["status"] == "fail"
    assert r["regressed_case_ids"] == ["order-status"]
    assert r["fixed_case_ids"] == ["escalate-angry"]
    assert r["cost_delta_pct"] == pytest.approx(14.5833)
    assert r["candidate"]["p95_latency_ms"] == 3100


def test_identical_runs_pass():
    b = run(("a", True, {}), ("b", False, {}))
    r = eval_agent_regression({"baseline": b, "candidate": b})
    assert r["status"] == "pass" and r["failures"] == []
    assert r["pass_rate_delta"] == 0.0


def test_pass_rate_drop_within_allowance():
    b = run(("a", True, {}), ("b", True, {}))
    c = run(("a", True, {}), ("b", False, {}))
    r = eval_agent_regression({"baseline": b, "candidate": c, "max_pass_rate_drop": 0.5})
    assert not any("pass rate" in f for f in r["failures"])
    assert r["regressed_case_ids"] == ["b"]  # regression is still reported


def test_pass_rate_drop_exceeds_allowance():
    b = run(("a", True, {}), ("b", True, {}))
    c = run(("a", False, {}), ("b", False, {}))
    r = eval_agent_regression({"baseline": b, "candidate": c, "max_pass_rate_drop": 0.1})
    assert any("pass rate dropped by 1.0000" in f for f in r["failures"])


def test_new_failing_and_missing_cases():
    b = run(("a", True, {}), ("gone", True, {}))
    c = run(("a", True, {}), ("new", False, {}))
    r = eval_agent_regression({"baseline": b, "candidate": c, "max_pass_rate_drop": 1})
    assert r["new_failing_case_ids"] == ["new"]
    assert r["missing_case_ids"] == ["gone"]


def test_zero_baseline_cost_gives_null_delta():
    b = run(("a", True, {}))
    c = run(("a", True, {"cost_usd": 1.0}))
    r = eval_agent_regression({"baseline": b, "candidate": c})
    assert r["cost_delta_pct"] is None and r["status"] == "pass"


def test_p95_latency_gate():
    b = run(("a", True, {"latency_ms": 100}))
    c = run(("a", True, {"latency_ms": 900}))
    r = eval_agent_regression({"baseline": b, "candidate": c, "max_p95_latency_ms": 500})
    assert r["status"] == "fail" and "p95" in r["failures"][0]


def test_cost_increase_within_threshold_passes():
    b = run(("a", True, {"cost_usd": 1.0}))
    c = run(("a", True, {"cost_usd": 1.05}))
    assert eval_agent_regression({"baseline": b, "candidate": c})["status"] == "pass"


def test_duplicate_ids_rejected():
    b = run(("a", True, {}), ("a", True, {}))
    with pytest.raises(ToolInputError, match="duplicate"):
        eval_agent_regression({"baseline": b, "candidate": run(("a", True, {}))})


def test_empty_candidate_rejected():
    with pytest.raises(ToolInputError):
        eval_agent_regression({"baseline": run(), "candidate": run()})


def test_empty_baseline_allowed():
    r = eval_agent_regression({"baseline": run(), "candidate": run(("a", True, {}))})
    assert r["baseline"]["pass_rate"] == 0.0 and r["status"] == "pass"


@pytest.mark.parametrize("values,pct,expected", [
    ([], 95, None), ([5], 95, 5), ([1, 2, 3, 4], 50, 2), (list(range(1, 101)), 95, 95), ([3, 1, 2], 100, 3),
])
def test_percentile_nearest_rank(values, pct, expected):
    assert percentile(values, pct) == expected
