import pytest

from agent_ci_mcp.schema import validate


@pytest.mark.parametrize("value,typ,ok", [
    (1, "integer", True), (True, "integer", False), (1.5, "number", True), (True, "number", False),
    ("s", "string", True), (None, "null", True), ([], "array", True), ({}, "object", True), (False, "boolean", True),
    (1, ["string", "integer"], True), ({}, ["string", "array"], False),
])
def test_types(value, typ, ok):
    assert (validate(value, {"type": typ}) == []) is ok


def test_required_and_additional():
    s = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"], "additionalProperties": False}
    errs = validate({"b": 1}, s)
    assert "$: missing required property 'a'" in errs and "$: unexpected property 'b'" in errs


def test_additional_properties_schema():
    s = {"type": "object", "additionalProperties": {"type": "number"}}
    assert validate({"x": "no"}, s) == ["$.x: expected number, got string"]


def test_numeric_bounds():
    s = {"type": "number", "minimum": 0, "maximum": 1}
    assert validate(-1, s) and validate(2, s) and validate(0.5, s) == []
    assert validate(0, {"exclusiveMinimum": 0})


def test_string_constraints():
    assert validate("", {"type": "string", "minLength": 1})
    assert validate("abc", {"type": "string", "pattern": "^z"})


def test_array_items_paths():
    errs = validate([1, "x"], {"type": "array", "items": {"type": "integer"}, "minItems": 3})
    assert any("at least 3" in e for e in errs) and "$[1]: expected integer, got string" in errs


def test_enum_and_min_properties():
    assert validate("c", {"enum": ["a", "b"]})
    assert validate({}, {"type": "object", "minProperties": 1})
