"""Deterministic, local-only tool implementations.

Every tool is a pure function: ``arguments dict -> result dict``. No network,
no filesystem access and no randomness, so results are reproducible in CI.
"""

from __future__ import annotations

import math
import re
from typing import Any, Callable


class ToolInputError(ValueError):
    """Raised when arguments pass the schema but are semantically invalid."""


def _round(value: float, digits: int = 6) -> float:
    return round(float(value), digits)


def percentile(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile (deterministic, no interpolation)."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100.0 * len(ordered)))
    return ordered[rank - 1]


# ---------------------------------------------------------------------------
# 1. eval_agent_regression
# ---------------------------------------------------------------------------

_CASE_SCHEMA = {
    "description": "One evaluation result with an ID unique within the run.",
    "type": "object",
    "properties": {
        "id": {"type": "string", "minLength": 1, "description": "Stable case identifier."},
        "passed": {"type": "boolean", "description": "Whether the case passed."},
        "cost_usd": {"type": "number", "minimum": 0, "description": "Cost of the case run in USD."},
        "latency_ms": {"type": "number", "minimum": 0, "description": "Wall-clock latency in ms."},
    },
    "required": ["id", "passed"],
    "additionalProperties": False,
}

_RUN_SCHEMA = {
    "type": "object",
    "properties": {
        "cases": {"type": "array", "items": _CASE_SCHEMA, "description": "Per-case results."},
    },
    "required": ["cases"],
    "additionalProperties": False,
}

EVAL_AGENT_REGRESSION_SCHEMA = {
    "type": "object",
    "properties": {
        "baseline": {**_RUN_SCHEMA, "description": "Reference agent run (e.g. main branch)."},
        "candidate": {**_RUN_SCHEMA, "description": "Agent run under test (e.g. PR branch)."},
        "max_pass_rate_drop": {
            "type": "number", "minimum": 0, "maximum": 1,
            "description": "Allowed absolute pass-rate drop (0-1). Default 0.",
        },
        "max_cost_increase_pct": {
            "type": "number", "minimum": 0,
            "description": "Allowed total cost increase in percent. Default 10.",
        },
        "max_p95_latency_ms": {
            "type": "number", "minimum": 0,
            "description": "Optional ceiling for candidate p95 latency in ms.",
        },
    },
    "required": ["baseline", "candidate"],
    "additionalProperties": False,
}


def _run_stats(cases: list[dict]) -> dict:
    seen: set[str] = set()
    for case in cases:
        if case["id"] in seen:
            raise ToolInputError(f"duplicate case id '{case['id']}'")
        seen.add(case["id"])
    total = len(cases)
    passed = sum(1 for c in cases if c["passed"])
    latencies = [c["latency_ms"] for c in cases if "latency_ms" in c]
    return {
        "cases": total,
        "passed": passed,
        "pass_rate": _round(passed / total) if total else 0.0,
        "total_cost_usd": _round(sum(c.get("cost_usd", 0.0) for c in cases)),
        "p95_latency_ms": percentile(latencies, 95),
    }


def eval_agent_regression(args: dict) -> dict:
    base_cases = args["baseline"]["cases"]
    cand_cases = args["candidate"]["cases"]
    if not cand_cases:
        raise ToolInputError("candidate.cases must not be empty")
    base = _run_stats(base_cases)
    cand = _run_stats(cand_cases)
    base_by_id = {c["id"]: c for c in base_cases}
    cand_by_id = {c["id"]: c for c in cand_cases}

    regressed = sorted(i for i, c in cand_by_id.items() if not c["passed"] and base_by_id.get(i, {}).get("passed"))
    fixed = sorted(i for i, c in cand_by_id.items() if c["passed"] and i in base_by_id and not base_by_id[i]["passed"])
    new_failing = sorted(i for i, c in cand_by_id.items() if not c["passed"] and i not in base_by_id)
    missing = sorted(set(base_by_id) - set(cand_by_id))

    pass_rate_delta = _round(cand["pass_rate"] - base["pass_rate"])
    if base["total_cost_usd"] > 0:
        cost_delta_pct: float | None = _round((cand["total_cost_usd"] - base["total_cost_usd"]) / base["total_cost_usd"] * 100, 4)
    else:
        cost_delta_pct = None

    max_drop = args.get("max_pass_rate_drop", 0.0)
    max_cost = args.get("max_cost_increase_pct", 10.0)
    max_p95 = args.get("max_p95_latency_ms")

    failures: list[str] = []
    if -pass_rate_delta > max_drop + 1e-12:
        failures.append(f"pass rate dropped by {-pass_rate_delta:.4f} (allowed {max_drop})")
    if cost_delta_pct is not None and cost_delta_pct > max_cost + 1e-9:
        failures.append(f"cost increased by {cost_delta_pct:.2f}% (allowed {max_cost}%)")
    if max_p95 is not None and cand["p95_latency_ms"] is not None and cand["p95_latency_ms"] > max_p95:
        failures.append(f"candidate p95 latency {cand['p95_latency_ms']}ms exceeds {max_p95}ms")
    if regressed:
        failures.append(f"{len(regressed)} case(s) regressed: {', '.join(regressed)}")

    return {
        "status": "fail" if failures else "pass",
        "failures": failures,
        "baseline": base,
        "candidate": cand,
        "pass_rate_delta": pass_rate_delta,
        "cost_delta_pct": cost_delta_pct,
        "regressed_case_ids": regressed,
        "fixed_case_ids": fixed,
        "new_failing_case_ids": new_failing,
        "missing_case_ids": missing,
    }


# ---------------------------------------------------------------------------
# 2. audit_llm_cost
# ---------------------------------------------------------------------------

AUDIT_LLM_COST_SCHEMA = {
    "type": "object",
    "properties": {
        "calls": {
            "type": "array",
            "minItems": 1,
            "description": "Token usage for every HTTP attempt, including retries and failures.",
            "items": {
                "description": "One attempt. Reuse request_id across retries of the same request.",
                "type": "object",
                "properties": {
                    "model": {"type": "string", "minLength": 1, "description": "Exact pricing key. Unknown models appear in unpriced_models and add no cost."},
                    "input_tokens": {"type": "integer", "minimum": 0, "description": "Prompt tokens, including cached tokens."},
                    "output_tokens": {"type": "integer", "minimum": 0, "description": "Generated token count billed at the output rate."},
                    "cached_input_tokens": {"type": "integer", "minimum": 0, "description": "Cached token count from 0 through input_tokens. Defaults to 0."},
                    "request_id": {"type": "string", "description": "Logical request id shared by retries of the same request."},
                    "attempt": {"type": "integer", "minimum": 1, "description": "1 for the first try, 2+ for retries."},
                    "status": {"type": "string", "enum": ["ok", "error"], "description": "Outcome of this attempt. Default ok."},
                },
                "required": ["model", "input_tokens", "output_tokens"],
                "additionalProperties": False,
            },
        },
        "pricing": {
            "type": "object",
            "minProperties": 1,
            "description": "USD prices per 1M tokens keyed by model name. Use your provider's current price sheet.",
            "additionalProperties": {
                "description": "Rates for one model in USD per million tokens.",
                "type": "object",
                "properties": {
                    "input_per_mtok": {"type": "number", "minimum": 0, "description": "USD per million uncached input tokens."},
                    "output_per_mtok": {"type": "number", "minimum": 0, "description": "USD per million generated tokens."},
                    "cached_input_per_mtok": {"type": "number", "minimum": 0, "description": "USD per million cached input tokens. Defaults to input_per_mtok."},
                },
                "required": ["input_per_mtok", "output_per_mtok"],
                "additionalProperties": False,
            },
        },
        "retry_storm_threshold": {
            "type": "integer", "minimum": 2,
            "description": "Attempts per request_id at or above which a request counts as a retry storm. Default 3.",
        },
    },
    "required": ["calls", "pricing"],
    "additionalProperties": False,
}


def _call_cost(call: dict, price: dict) -> tuple[float, float]:
    """Return (cost_usd, cached_savings_usd) for one call."""
    cached = call.get("cached_input_tokens", 0)
    if cached > call["input_tokens"]:
        raise ToolInputError("cached_input_tokens cannot exceed input_tokens")
    in_price = price["input_per_mtok"]
    cached_price = price.get("cached_input_per_mtok", in_price)
    uncached = call["input_tokens"] - cached
    cost = (uncached * in_price + cached * cached_price + call["output_tokens"] * price["output_per_mtok"]) / 1_000_000
    savings = cached * (in_price - cached_price) / 1_000_000
    return cost, savings


def audit_llm_cost(args: dict) -> dict:
    calls = args["calls"]
    pricing = args["pricing"]
    threshold = args.get("retry_storm_threshold", 3)

    per_model: dict[str, dict] = {}
    unpriced: set[str] = set()
    costs: list[float] = []
    total_cost = total_savings = 0.0
    for call in calls:
        model = call["model"]
        price = pricing.get(model)
        stats = per_model.setdefault(model, {
            "calls": 0, "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0,
            "cost_usd": 0.0, "cached_savings_usd": 0.0, "priced": price is not None,
        })
        stats["calls"] += 1
        stats["input_tokens"] += call["input_tokens"]
        stats["cached_input_tokens"] += call.get("cached_input_tokens", 0)
        stats["output_tokens"] += call["output_tokens"]
        if price is None:
            unpriced.add(model)
            costs.append(0.0)
            continue
        cost, savings = _call_cost(call, price)
        costs.append(cost)
        stats["cost_usd"] += cost
        stats["cached_savings_usd"] += savings
        total_cost += cost
        total_savings += savings

    for stats in per_model.values():
        stats["cost_usd"] = _round(stats["cost_usd"])
        stats["cached_savings_usd"] = _round(stats["cached_savings_usd"])

    # Group attempts by logical request. Calls without request_id are standalone.
    groups: dict[str, list[int]] = {}
    for idx, call in enumerate(calls):
        key = call.get("request_id", f"__call_{idx}")
        groups.setdefault(key, []).append(idx)

    retries = 0
    retry_waste = storm_waste = 0.0
    storms: list[dict] = []
    for key, idxs in groups.items():
        ordered = sorted(idxs, key=lambda i: (calls[i].get("attempt", 1), i))
        extra = len(ordered) - 1
        retries += extra
        # Every attempt except the last successful one is waste; if none succeeded, all attempts are waste.
        ok = [i for i in ordered if calls[i].get("status", "ok") == "ok"]
        keep = ok[-1] if ok else None
        waste = sum(costs[i] for i in ordered if i != keep)
        if extra:
            retry_waste += waste
        if len(ordered) >= threshold and not key.startswith("__call_"):
            storm_waste += waste
            storms.append({"request_id": key, "attempts": len(ordered), "waste_usd": _round(waste), "succeeded": keep is not None})

    storms.sort(key=lambda s: (-s["attempts"], s["request_id"]))
    total_calls = len(calls)
    return {
        "total_calls": total_calls,
        "logical_requests": len(groups),
        "total_cost_usd": _round(total_cost),
        "cached_savings_usd": _round(total_savings),
        "retry_calls": retries,
        "retry_ratio": _round(retries / total_calls),
        "retry_waste_usd": _round(retry_waste),
        "retry_storm_threshold": threshold,
        "retry_storms": storms,
        "retry_storm_waste_usd": _round(storm_waste),
        "per_model": dict(sorted(per_model.items())),
        "unpriced_models": sorted(unpriced),
    }


# ---------------------------------------------------------------------------
# 3. score_rag_retrieval
# ---------------------------------------------------------------------------

SCORE_RAG_RETRIEVAL_SCHEMA = {
    "type": "object",
    "properties": {
        "cases": {
            "type": "array",
            "minItems": 1,
            "description": "Retrieval evaluation cases.",
            "items": {
                "description": "One query with a unique ID, ranked results and at least one relevant document.",
                "type": "object",
                "properties": {
                    "id": {"type": "string", "minLength": 1, "description": "Query identifier."},
                    "retrieved": {"type": "array", "items": {"type": "string", "description": "Document ID in rank order."}, "description": "Ranked document ids returned by the retriever."},
                    "relevant": {"type": "array", "items": {"type": "string", "description": "Ground-truth document ID."}, "description": "Relevant document ids (binary relevance)."},
                    "relevance": {
                        "type": "object",
                        "description": "Graded relevance: document id -> grade (> 0). Overrides 'relevant'.",
                        "additionalProperties": {"type": "number", "minimum": 0, "description": "Relevance grade for one document. Zero means irrelevant."},
                    },
                },
                "required": ["id", "retrieved"],
                "additionalProperties": False,
            },
        },
        "k": {"type": "integer", "minimum": 1, "description": "Cut-off rank. Default 5."},
        "min_recall": {"type": "number", "minimum": 0, "maximum": 1, "description": "Optional mean Recall@k gate."},
        "min_mrr": {"type": "number", "minimum": 0, "maximum": 1, "description": "Optional MRR gate."},
        "min_ndcg": {"type": "number", "minimum": 0, "maximum": 1, "description": "Optional mean nDCG@k gate."},
    },
    "required": ["cases"],
    "additionalProperties": False,
}


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def score_case(retrieved: list[str], grades: dict[str, float], k: int) -> dict:
    top = _dedupe(retrieved)[:k]
    relevant = {d for d, g in grades.items() if g > 0}
    hits = [d for d in top if d in relevant]
    recall = len(hits) / len(relevant)
    precision = len(hits) / k
    rr = 0.0
    for rank, doc in enumerate(top, start=1):
        if doc in relevant:
            rr = 1.0 / rank
            break
    dcg = sum((2 ** grades.get(doc, 0) - 1) / math.log2(rank + 1) for rank, doc in enumerate(top, start=1))
    ideal = sorted((g for g in grades.values() if g > 0), reverse=True)[:k]
    idcg = sum((2 ** g - 1) / math.log2(rank + 1) for rank, g in enumerate(ideal, start=1))
    return {
        "recall": _round(recall),
        "precision": _round(precision),
        "hit": bool(hits),
        "reciprocal_rank": _round(rr),
        "ndcg": _round(dcg / idcg) if idcg else 0.0,
    }


def score_rag_retrieval(args: dict) -> dict:
    k = args.get("k", 5)
    per_case = []
    ids: set[str] = set()
    for case in args["cases"]:
        if case["id"] in ids:
            raise ToolInputError(f"duplicate case id '{case['id']}'")
        ids.add(case["id"])
        if "relevance" in case:
            grades = dict(case["relevance"])
        elif "relevant" in case:
            grades = {d: 1.0 for d in case["relevant"]}
        else:
            raise ToolInputError(f"case '{case['id']}' needs 'relevant' or 'relevance'")
        if not any(g > 0 for g in grades.values()):
            raise ToolInputError(f"case '{case['id']}' has no relevant documents")
        per_case.append({"id": case["id"], **score_case(case["retrieved"], grades, k)})

    n = len(per_case)
    metrics = {
        "recall_at_k": _round(sum(c["recall"] for c in per_case) / n),
        "precision_at_k": _round(sum(c["precision"] for c in per_case) / n),
        "hit_rate_at_k": _round(sum(1 for c in per_case if c["hit"]) / n),
        "mrr": _round(sum(c["reciprocal_rank"] for c in per_case) / n),
        "ndcg_at_k": _round(sum(c["ndcg"] for c in per_case) / n),
    }
    failures = []
    for gate, metric in (("min_recall", "recall_at_k"), ("min_mrr", "mrr"), ("min_ndcg", "ndcg_at_k")):
        if gate in args and metrics[metric] < args[gate]:
            failures.append(f"{metric} {metrics[metric]} < {gate} {args[gate]}")
    return {
        "status": "fail" if failures else "pass",
        "failures": failures,
        "k": k,
        "cases": n,
        "metrics": metrics,
        "zero_hit_query_ids": sorted(c["id"] for c in per_case if not c["hit"]),
        "per_case": per_case,
    }


# ---------------------------------------------------------------------------
# 4. lint_mcp_manifest
# ---------------------------------------------------------------------------

_MANIFEST_SCHEMA = {
    "type": ["object", "array"],
    "description": "A tools/list result ({\"tools\": [...]}) or a bare array of tool definitions.",
}

LINT_MCP_MANIFEST_SCHEMA = {
    "type": "object",
    "properties": {
        "manifest": {**_MANIFEST_SCHEMA, "description": "Current tools/list result ({\"tools\": [...]}) or bare tool array."},
        "baseline": {**_MANIFEST_SCHEMA, "description": "Optional previous manifest to detect breaking drift against."},
        "fail_on_warnings": {"type": "boolean", "description": "Treat warnings as failures. Default false."},
    },
    "required": ["manifest"],
    "additionalProperties": False,
}

TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
_JSON_TYPES = {"object", "array", "string", "number", "integer", "boolean", "null"}


def _tools_of(manifest: Any, label: str) -> list:
    if isinstance(manifest, dict):
        tools = manifest.get("tools")
        if not isinstance(tools, list):
            raise ToolInputError(f"{label} object must contain a 'tools' array")
        return tools
    return manifest


def _lint_tools(tools: list) -> tuple[list[str], list[str], dict[str, dict]]:
    errors: list[str] = []
    warnings: list[str] = []
    by_name: dict[str, dict] = {}
    for i, tool in enumerate(tools):
        where = f"tools[{i}]"
        if not isinstance(tool, dict):
            errors.append(f"{where}: tool must be an object")
            continue
        name = tool.get("name")
        if not isinstance(name, str) or not name:
            errors.append(f"{where}: missing or non-string 'name'")
            continue
        where = f"tool '{name}'"
        if not TOOL_NAME_RE.match(name):
            errors.append(f"{where}: name must match {TOOL_NAME_RE.pattern}")
        if name in by_name:
            errors.append(f"{where}: duplicate tool name")
        by_name[name] = tool
        desc = tool.get("description")
        if desc is None or (isinstance(desc, str) and not desc.strip()):
            warnings.append(f"{where}: missing description")
        elif not isinstance(desc, str):
            errors.append(f"{where}: description must be a string")
        schema = tool.get("inputSchema")
        if schema is None:
            errors.append(f"{where}: missing inputSchema")
            continue
        if not isinstance(schema, dict):
            errors.append(f"{where}: inputSchema must be an object")
            continue
        if schema.get("type") != "object":
            errors.append(f"{where}: inputSchema.type must be 'object'")
        props = schema.get("properties", {})
        if not isinstance(props, dict):
            errors.append(f"{where}: inputSchema.properties must be an object")
            props = {}
        required = schema.get("required", [])
        if not isinstance(required, list) or not all(isinstance(r, str) for r in required):
            errors.append(f"{where}: inputSchema.required must be an array of strings")
            required = []
        for req in required:
            if req not in props:
                errors.append(f"{where}: required property '{req}' is not defined in properties")
        if len(set(required)) != len(required):
            errors.append(f"{where}: inputSchema.required contains duplicates")
        for pname, pschema in props.items():
            if not isinstance(pschema, dict):
                errors.append(f"{where}: property '{pname}' schema must be an object")
                continue
            ptype = pschema.get("type")
            if ptype is None and not any(k in pschema for k in ("enum", "anyOf", "oneOf", "allOf", "$ref", "const")):
                warnings.append(f"{where}: property '{pname}' has no type")
            elif ptype is not None:
                ptypes = ptype if isinstance(ptype, list) else [ptype]
                bad = [t for t in ptypes if t not in _JSON_TYPES]
                if bad:
                    errors.append(f"{where}: property '{pname}' has invalid type {bad!r}")
            if not pschema.get("description"):
                warnings.append(f"{where}: property '{pname}' missing description")
    return errors, warnings, by_name


def _type_set(pschema: Any) -> tuple:
    if not isinstance(pschema, dict):
        return ()
    t = pschema.get("type")
    if t is None:
        return ()
    return tuple(sorted(t if isinstance(t, list) else [t]))


def _diff(base: dict[str, dict], cur: dict[str, dict]) -> tuple[list[str], list[str]]:
    breaking: list[str] = []
    additive: list[str] = []
    for name in sorted(set(base) - set(cur)):
        breaking.append(f"tool '{name}' was removed")
    for name in sorted(set(cur) - set(base)):
        additive.append(f"tool '{name}' was added")
    for name in sorted(set(base) & set(cur)):
        bs = base[name].get("inputSchema") or {}
        cs = cur[name].get("inputSchema") or {}
        bprops = bs.get("properties", {}) if isinstance(bs, dict) else {}
        cprops = cs.get("properties", {}) if isinstance(cs, dict) else {}
        breq = set(bs.get("required", []) if isinstance(bs, dict) else [])
        creq = set(cs.get("required", []) if isinstance(cs, dict) else [])
        for p in sorted(set(bprops) - set(cprops)):
            breaking.append(f"tool '{name}': property '{p}' was removed")
        for p in sorted(set(cprops) - set(bprops)):
            if p in creq:
                breaking.append(f"tool '{name}': new required property '{p}'")
            else:
                additive.append(f"tool '{name}': optional property '{p}' was added")
        for p in sorted(set(bprops) & set(cprops)):
            bt, ct = _type_set(bprops[p]), _type_set(cprops[p])
            if bt and ct and not set(bt) <= set(ct):
                breaking.append(f"tool '{name}': property '{p}' type changed {list(bt)} -> {list(ct)}")
            benum = bprops[p].get("enum") if isinstance(bprops[p], dict) else None
            cenum = cprops[p].get("enum") if isinstance(cprops[p], dict) else None
            if isinstance(benum, list) and isinstance(cenum, list):
                removed = [v for v in benum if v not in cenum]
                if removed:
                    breaking.append(f"tool '{name}': property '{p}' enum values removed {removed!r}")
            if p in creq and p not in breq:
                breaking.append(f"tool '{name}': property '{p}' became required")
    return breaking, additive


def lint_mcp_manifest(args: dict) -> dict:
    tools = _tools_of(args["manifest"], "manifest")
    errors, warnings, by_name = _lint_tools(tools)
    breaking: list[str] = []
    additive: list[str] = []
    if "baseline" in args:
        _, _, base_by_name = _lint_tools(_tools_of(args["baseline"], "baseline"))
        breaking, additive = _diff(base_by_name, by_name)
    fail_on_warnings = args.get("fail_on_warnings", False)
    failed = bool(errors or breaking or (fail_on_warnings and warnings))
    return {
        "status": "fail" if failed else "pass",
        "tool_count": len(tools),
        "errors": errors,
        "warnings": warnings,
        "breaking_changes": breaking,
        "additive_changes": additive,
    }


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

TOOLS: dict[str, dict[str, Any]] = {
    "eval_agent_regression": {
        "title": "Agent eval regression check",
        "description": (
            "Compare a baseline and a candidate AI agent eval run. Reports pass-rate delta, "
            "total cost delta %, p95 latency and the IDs of regressed, fixed, new-failing and "
            "missing cases, with a pass/fail verdict against configurable thresholds."
        ),
        "inputSchema": EVAL_AGENT_REGRESSION_SCHEMA,
        "handler": eval_agent_regression,
    },
    "audit_llm_cost": {
        "title": "LLM cost & retry audit",
        "description": (
            "Audit token usage across calls using model pricing in USD per million tokens. "
            "Returns total_cost_usd, per-model costs, cache savings, retry waste and storms. "
            "The caller sets the USD budget and fails CI if total_cost_usd exceeds it or "
            "unpriced_models is nonempty. This report has no status verdict."
        ),
        "inputSchema": AUDIT_LLM_COST_SCHEMA,
        "handler": audit_llm_cost,
    },
    "score_rag_retrieval": {
        "title": "RAG retrieval scoring",
        "description": (
            "Score RAG retrieval cases with Recall@k, Precision@k, HitRate@k, MRR and nDCG@k "
            "(binary or graded relevance). Flags zero-hit queries and applies optional metric gates."
        ),
        "inputSchema": SCORE_RAG_RETRIEVAL_SCHEMA,
        "handler": score_rag_retrieval,
    },
    "lint_mcp_manifest": {
        "title": "MCP manifest lint & drift check",
        "description": (
            "Validate an MCP tools/list manifest for contract and JSON Schema errors, and detect "
            "breaking drift (removed tools/properties, new required params, type or enum narrowing) "
            "against an optional baseline manifest."
        ),
        "inputSchema": LINT_MCP_MANIFEST_SCHEMA,
        "handler": lint_mcp_manifest,
    },
}


def _document_example(schema: dict, value: Any) -> None:
    """Keep nested examples consistent with the runnable tools/call arguments."""
    schema["examples"] = [value]
    for key, child in schema.get("properties", {}).items():
        _document_example(child, value[key])
    if "items" in schema:
        _document_example(schema["items"], value[0])
    extra = schema.get("additionalProperties")
    if isinstance(extra, dict):
        _document_example(extra, next(iter(value.values())))


_run = {"cases": [{"id": "refund", "passed": True, "cost_usd": 0.01, "latency_ms": 250}]}
_document_example(EVAL_AGENT_REGRESSION_SCHEMA, {
    "baseline": _run, "candidate": _run, "max_pass_rate_drop": 0.02,
    "max_cost_increase_pct": 10, "max_p95_latency_ms": 500,
})
_document_example(AUDIT_LLM_COST_SCHEMA, {
    "calls": [{
        "model": "demo", "input_tokens": 1000, "cached_input_tokens": 200,
        "output_tokens": 100, "request_id": "refund", "attempt": 1, "status": "ok",
    }],
    "pricing": {"demo": {"input_per_mtok": 2, "cached_input_per_mtok": 1, "output_per_mtok": 4}},
    "retry_storm_threshold": 3,
})
_document_example(SCORE_RAG_RETRIEVAL_SCHEMA, {
    "cases": [{"id": "refund", "retrieved": ["policy"], "relevant": ["policy"], "relevance": {"policy": 2}}],
    "k": 5, "min_recall": 0.8, "min_mrr": 0.7, "min_ndcg": 0.8,
})
_manifest = {"tools": [{
    "name": "refund_policy", "description": "Read the refund policy.",
    "inputSchema": {"type": "object", "properties": {}},
}]}
_document_example(LINT_MCP_MANIFEST_SCHEMA, {
    "manifest": _manifest, "baseline": _manifest, "fail_on_warnings": False,
})

Handler = Callable[[dict], dict]
