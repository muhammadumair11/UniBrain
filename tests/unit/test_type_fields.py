"""Each mistake an owner can make in a type file's fields gets its own clear problem."""

from pathlib import Path

import pytest

from brain.kernel.types.reader import TypeFileReader

BASE = {
    "type": "thing",
    "version": 1,
    "layer": "memory",
    "description": "A thing.",
    "folder": "Things",
    "filename": "{title}",
}

CASES = [
    ("fields must be a mapping", ["a"], "fields"),
    ("bad field name", {"Bad Name": {"kind": "text"}}, "Bad Name"),
    ("reserved name", {"title": {"kind": "text"}}, "title"),
    ("status is reserved", {"status": {"kind": "text"}}, "status"),
    ("body is reserved", {"body": {"kind": "text"}}, "body"),
    ("spec not a mapping", {"a": "text"}, "must be a mapping"),
    ("unknown kind", {"a": {"kind": "colour"}}, "colour"),
    ("flag not boolean", {"a": {"kind": "text", "required": "yes"}}, "required"),
    ("number not a number", {"a": {"kind": "integer", "min": "low"}}, "min"),
    ("count not a count", {"a": {"kind": "text", "list": True, "min_items": -1}}, "min_items"),
    ("max_length not a count", {"a": {"kind": "text", "max_length": 1.5}}, "max_length"),
    ("description not text", {"a": {"kind": "text", "description": 3}}, "description"),
    ("enum without values", {"a": {"kind": "enum"}}, "values"),
    ("enum values twice", {"a": {"kind": "enum", "values": ["x", "x"]}}, "twice"),
    ("values on non-enum", {"a": {"kind": "text", "values": ["x"]}}, "values"),
    ("min on text", {"a": {"kind": "text", "min": 1}}, "min"),
    ("min above max", {"a": {"kind": "integer", "min": 5, "max": 1}}, "greater than max"),
    ("pattern on integer", {"a": {"kind": "integer", "pattern": "x"}}, "pattern"),
    ("broken pattern", {"a": {"kind": "text", "pattern": "("}}, "pattern"),
    ("items without list", {"a": {"kind": "text", "min_items": 1}}, "list: true"),
    (
        "min_items above max_items",
        {"a": {"kind": "text", "list": True, "min_items": 3, "max_items": 1}},
        "greater than max_items",
    ),
    (
        "relation name bad",
        {"a": {"kind": "relation", "relation": "Bad Name", "targets": ["note"]}},
        "relation",
    ),
    (
        "relation targets bad",
        {"a": {"kind": "relation", "relation": "about", "targets": "note"}},
        "targets",
    ),
    ("relation on text", {"a": {"kind": "text", "relation": "about"}}, "relation"),
    ("default of wrong kind", {"a": {"kind": "integer", "default": "many"}}, "default"),
]


@pytest.mark.parametrize(("label", "fields", "named"), CASES, ids=[c[0] for c in CASES])
def test_each_field_mistake_is_named(label: str, fields: object, named: str) -> None:
    problems: list = []
    typedef = TypeFileReader(Path("thing.yaml"), {**BASE, "fields": fields}, problems).read()
    assert typedef is None and problems, label
    text = " ".join(f"{p.where} {p.message} {p.fix}" for p in problems)
    assert named in text, text


def test_a_correct_definition_reads_cleanly() -> None:
    fields = {
        "a": {"kind": "enum", "values": ["x", "y"], "default": "x"},
        "b": {"kind": "integer", "min": 0, "max": 9},
        "c": {"kind": "text", "list": True, "min_items": 1, "max_items": 3, "pattern": "^[a-z]+$"},
        "d": {"kind": "relation", "relation": "about", "targets": ["*"], "list": True},
    }
    problems: list = []
    assert TypeFileReader(Path("thing.yaml"), {**BASE, "fields": fields}, problems).read()
    assert problems == []
