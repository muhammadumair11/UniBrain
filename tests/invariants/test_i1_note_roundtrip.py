"""I-1: reading a note and writing it back changes nothing, byte for byte."""

from hypothesis import given
from strategies import NOTE_TEXT

from brain.kernel.notes.note import Note


@given(NOTE_TEXT)
def test_parse_then_render_is_identity(text: str) -> None:
    assert Note.parse(text).render() == text


@given(NOTE_TEXT)
def test_reading_fields_does_not_change_the_text(text: str) -> None:
    note = Note.parse(text)
    if note.frontmatter_error is None:
        note.fields()
    assert note.render() == text
