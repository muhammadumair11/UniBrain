"""Owner-facing text (previews, proposals, progress) and note IDs."""

import datetime as dt

import pytest

from brain.kernel.blocks import render
from brain.kernel.notes.ids import id_created_at, is_valid_id, new_id


def test_plan_preview_reads_in_order() -> None:
    preview = {"operation": "reset vault", "vault": None, "notice": "Nothing happens yet."}
    for key, _ in render.PLAN_SECTIONS:
        preview[key] = [f"one {key} item"]
    lines = render.plan_lines(preview)
    assert lines[0] == "Operation: reset vault\nVault: None configured"
    assert lines[-1] == "Nothing happens yet."
    assert all(f"  one {key} item" in lines for key, _ in render.PLAN_SECTIONS)
    assert render.plan_counts(preview).count("1 ") == len(render.PLAN_SECTIONS)


def test_proposal_text_needs_a_table() -> None:
    assert render.proposal_text({"proposal_id": "p_1"}) is None
    text = render.proposal_text({"proposal_id": "p_1", "review": {"table_markdown": "| a |"}})
    assert text.startswith("Proposal: p_1\n| a |") and "review decide" in text


def test_progress_lines_name_each_section() -> None:
    assert render.progress_lines({}) == ""
    data = {
        "track": "quick",
        "sections": [
            {
                "name": "Profile",
                "answered": 2,
                "total": 5,
                "declined": 1,
                "later": 0,
                "required_open": 2,
            },
            {"name": "Values", "answered": 3, "total": 3, "required_open": 0},
        ],
    }
    text = render.progress_lines(data)
    assert "Track: quick" in text
    assert "Profile: 2 of 5 answered, 1 declined, 2 required left" in text
    assert "Values: 3 of 3 answered" in text


def test_tables_escape_their_cells() -> None:
    table = render.table(["Name", "Value"], [["a|b", None], ["line\nbreak", ["x", "y"]]])
    rows = table.splitlines()
    assert rows[1] == "| --- | --- |" and len(rows) == 4  # a pipe or line break never splits a row
    assert "a&#124;b" in rows[2] and "line<br>break" in rows[3] and "&quot;x&quot;" in rows[3]


def test_ids_are_ordered_valid_and_carry_their_time() -> None:
    at = int(dt.datetime(2026, 12, 11, tzinfo=dt.UTC).timestamp() * 1000)
    first, second = new_id(timestamp_ms=at, randomness=bytes(10)), new_id(timestamp_ms=at + 1)
    assert is_valid_id(first) and first < second
    assert id_created_at(first) == dt.datetime(2026, 12, 11, tzinfo=dt.UTC)
    for bad in ({"timestamp_ms": -1}, {"randomness": b"short"}):
        with pytest.raises(ValueError):
            new_id(**bad)
    with pytest.raises(ValueError, match="not a valid ID"):
        id_created_at("nope")
    assert not is_valid_id(42)
