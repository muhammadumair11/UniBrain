"""Edits to a note touch only what they mean to: a field, a section, a link."""

import datetime as dt

import pytest
from hypothesis import given
from hypothesis import strategies as st

from brain.kernel.notes import body, links, record
from brain.kernel.notes.note import FrontmatterError, Note
from brain.kernel.types import Kind

NOTE = (
    "---\ntype: note\ntitle: Plan  # keep this comment\ntags: [a, b]\n---\n"
    "# Body\nText [[Other|alias]].\n"
)
KEYS = st.sampled_from(["status", "rating", "tags", "title", "due"])
VALUES = st.one_of(
    st.text("abc xyz", max_size=10),
    st.integers(0, 9),
    st.lists(st.text("ab", min_size=1, max_size=3), max_size=3),
    st.booleans(),
)


@given(KEYS, VALUES)
def test_setting_a_field_changes_only_that_field(key, value) -> None:
    note = Note.parse(NOTE)
    note.set(key, value)
    assert note.get(key) == value
    assert note.body == Note.parse(NOTE).body
    if key != "title":
        assert "# keep this comment" in note.render()
    again = Note.parse(note.render())
    assert again.get(key) == value


@given(KEYS)
def test_deleting_a_field_removes_only_it(key) -> None:
    note = Note.parse(NOTE)
    had = key in set(note.keys())
    assert note.delete(key) is had
    assert key not in set(Note.parse(note.render()).keys())
    assert note.body == Note.parse(NOTE).body


def test_a_note_without_frontmatter_gets_some() -> None:
    note = Note.parse("Just text.\n")
    note.set("type", "note", first=True)
    assert note.render().startswith("---\ntype: note\n---\n") and note.body == "Just text.\n"


def test_broken_frontmatter_is_never_rewritten() -> None:
    note = Note.parse("---\ntitle: [unclosed\n---\nBody\n")
    assert note.frontmatter_error is not None
    with pytest.raises(FrontmatterError):
        note.set("x", 1)


def test_sections_are_replaced_created_and_appended() -> None:
    text = "## Notes\nold\n## Log\nentry\n"
    assert body.section_text(body.replace_section(text, "Notes", "new\n"), "Notes").strip() == "new"
    with pytest.raises(body.SectionError):
        body.replace_section(text, "Missing", "x")
    created = body.replace_section(text, "Missing", "x\n", create=True)
    assert body.section_text(created, "Missing").strip() == "x"
    appended = body.append_entry(text, "Log", "2026-12-11", "more")
    assert (
        "2026-12-11" in appended and "more" in appended and appended.startswith("## Notes\nold\n")
    )


def test_links_are_renamed_keeping_alias_heading_and_embed() -> None:
    text = "See [[Old]], [[Old|nice]], [[Old#Part]], ![[Old]] and [x](Old.md#part), `[[Old]]`."
    renamed = links.rewrite_links(
        text, lambda link: "New" if link.target.startswith("Old") else None
    )
    assert "[[New]]" in renamed and "[[New|nice]]" in renamed and "[[New#Part]]" in renamed
    assert "![[New]]" in renamed and "`[[Old]]`" in renamed  # code is left alone


def test_json_records_and_value_normalising() -> None:
    parsed = record.from_input(
        '{"type": "note", "title": "T", "body": "## A\\ntext", "sections": {"B": "more"}}'
    )
    assert parsed.sections == {"A": "text", "B": "more"}
    for bad in (
        "{not json",
        "[1, 2]",
        '{"body": 3}',
        '{"sections": {"A": 1}}',
        '{"body": "## A\\nx", "sections": {"A": "y"}}',
    ):
        with pytest.raises(record.RecordError):
            record.from_json(bad)
    assert record.normalise_value(Kind.DATE, "2026-12-11") == dt.date(2026, 12, 11)
    assert record.normalise_value(Kind.DATE, "soon") == "soon"
    assert record.normalise_value(Kind.DATETIME, "2026-12-11T09:30:15Z").endswith(":15")
    assert (
        record.normalise_value(Kind.DATETIME, dt.datetime(2026, 12, 11, 9, 30))
        == "2026-12-11T09:30"
    )
    assert record.normalise_value(Kind.DATETIME, "later") == "later"
    assert record.normalise_value(Kind.RELATION, " [[X]] ") == "[[X]]"
