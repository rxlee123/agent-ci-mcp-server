import pytest

from agent_ci_mcp.tools import ToolInputError, audit_llm_cost

PRICE = {"m": {"input_per_mtok": 1.0, "output_per_mtok": 2.0, "cached_input_per_mtok": 0.1}}


def test_example_totals(example):
    r = audit_llm_cost(example("audit_llm_cost"))
    assert r["total_calls"] == 5 and r["logical_requests"] == 3
    assert r["total_cost_usd"] == pytest.approx(0.148775)
    assert r["cached_savings_usd"] == pytest.approx(0.0216)
    assert r["retry_calls"] == 2 and r["retry_ratio"] == 0.4
    assert r["retry_storms"] == [{"request_id": "r2", "attempts": 3, "waste_usd": 0.072, "succeeded": True}]


def test_single_call_cost():
    r = audit_llm_cost({"calls": [{"model": "m", "input_tokens": 1_000_000, "output_tokens": 500_000}], "pricing": PRICE})
    assert r["total_cost_usd"] == 2.0 and r["retry_calls"] == 0


def test_cached_tokens_discounted():
    call = {"model": "m", "input_tokens": 1_000_000, "cached_input_tokens": 1_000_000, "output_tokens": 0}
    r = audit_llm_cost({"calls": [call], "pricing": PRICE})
    assert r["total_cost_usd"] == pytest.approx(0.1)
    assert r["cached_savings_usd"] == pytest.approx(0.9)


def test_cached_price_defaults_to_input_price():
    call = {"model": "m", "input_tokens": 1_000_000, "cached_input_tokens": 500_000, "output_tokens": 0}
    r = audit_llm_cost({"calls": [call], "pricing": {"m": {"input_per_mtok": 1.0, "output_per_mtok": 1.0}}})
    assert r["total_cost_usd"] == 1.0 and r["cached_savings_usd"] == 0.0


def test_cached_exceeding_input_rejected():
    call = {"model": "m", "input_tokens": 10, "cached_input_tokens": 11, "output_tokens": 0}
    with pytest.raises(ToolInputError):
        audit_llm_cost({"calls": [call], "pricing": PRICE})


def test_unpriced_model_reported_not_costed():
    r = audit_llm_cost({"calls": [{"model": "x", "input_tokens": 100, "output_tokens": 100}], "pricing": PRICE})
    assert r["unpriced_models"] == ["x"] and r["total_cost_usd"] == 0.0
    assert r["per_model"]["x"]["priced"] is False


def test_failed_request_all_attempts_waste():
    calls = [{"model": "m", "input_tokens": 1_000_000, "output_tokens": 0, "request_id": "r", "attempt": a, "status": "error"} for a in (1, 2)]
    r = audit_llm_cost({"calls": calls, "pricing": PRICE})
    assert r["retry_waste_usd"] == 2.0 and r["retry_storms"] == []


def test_storm_threshold_configurable():
    calls = [{"model": "m", "input_tokens": 1_000_000, "output_tokens": 0, "request_id": "r", "attempt": a} for a in (1, 2)]
    r = audit_llm_cost({"calls": calls, "pricing": PRICE, "retry_storm_threshold": 2})
    assert len(r["retry_storms"]) == 1 and r["retry_storm_waste_usd"] == 1.0


def test_calls_without_request_id_are_standalone():
    calls = [{"model": "m", "input_tokens": 1, "output_tokens": 1}] * 4
    r = audit_llm_cost({"calls": calls, "pricing": PRICE})
    assert r["logical_requests"] == 4 and r["retry_calls"] == 0


def test_attempt_order_independent_of_input_order():
    mk = lambda a, s: {"model": "m", "input_tokens": 1_000_000, "output_tokens": 0, "request_id": "r", "attempt": a, "status": s}
    r1 = audit_llm_cost({"calls": [mk(1, "error"), mk(2, "ok")], "pricing": PRICE})
    r2 = audit_llm_cost({"calls": [mk(2, "ok"), mk(1, "error")], "pricing": PRICE})
    assert r1["retry_waste_usd"] == r2["retry_waste_usd"] == 1.0


def test_per_model_sorted():
    calls = [{"model": n, "input_tokens": 1, "output_tokens": 1} for n in ("z", "a")]
    r = audit_llm_cost({"calls": calls, "pricing": PRICE})
    assert list(r["per_model"]) == ["a", "z"]
