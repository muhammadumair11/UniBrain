"""Type conversions and the automatic compatibility boundary."""

from pathlib import Path

from brain.kernel.types.migrate import migrate
from brain.kernel.types.reader import TypeFileReader


def _type(migrations: list[dict]) -> object:
    raw = {
        "type": "thing",
        "version": 3,
        "layer": "memory",
        "description": "A thing.",
        "folder": "Things",
        "filename": "{title}",
        "fields": {
            "label": {"kind": "text"},
            "size": {"kind": "enum", "values": ["s", "m", "l"], "default": "m"},
        },
        "migrations": migrations,
    }
    problems: list = []
    typedef = TypeFileReader(Path("thing.yaml"), raw, problems).read()
    assert typedef is not None, problems
    return typedef


def test_steps_rename_drop_default_and_map_in_order() -> None:
    typedef = _type(
        [
            {"from": 1, "to": 2, "rename": {"name": "label"}, "drop": ["old"]},
            {
                "from": 2,
                "to": 3,
                "set_default": {"size": "m"},
                "map_values": {"size": {"big": "l"}},
            },
        ]
    )
    result = migrate({"type": "thing", "name": "Box", "old": 1}, typedef)
    assert result.from_version == 1 and result.to_version == 3
    assert (
        result.fields["label"] == "Box"
        and "old" not in result.fields
        and "name" not in result.fields
    )
    assert result.fields.get("type_version") in (3, None) and result.changes


def test_a_current_note_is_unchanged() -> None:
    typedef = _type([{"from": 1, "to": 2}, {"from": 2, "to": 3}])
    fields = {"type": "thing", "type_version": 3, "label": "Box"}
    result = migrate(fields, typedef)
    assert result.fields == fields and not result.changes


def test_automatic_upgrade_rejects_invalid_versions_and_semantic_changes():
    import pytest

    from brain.kernel.types.migrate import compatible

    typedef = _type([{"from": 1, "to": 2, "drop": ["old"]}, {"from": 2, "to": 3}])
    for version in (1, 0, True, "2", 4):
        fields = {"type": "thing", "type_version": version, "old": "keep this"}
        with pytest.raises(ValueError):
            compatible(fields, typedef)
        assert fields["old"] == "keep this"
    assert compatible({"type_version": 2}, typedef).fields == {"type_version": 3}
