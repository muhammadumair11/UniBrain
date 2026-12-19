"""The kernel never crashes on what an owner can type in Obsidian: broken type files are reported
as problems, odd field values get messages, and any note text can be split into links, headings
and sections. (Hypothesis generates the inputs; failures shrink to a minimal example.)"""

from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from brain.kernel.notes import body, links, record
from brain.kernel.notes.note import Note
from brain.kernel.types import Kind
from brain.kernel.types.model import FieldSpec
from brain.kernel.types.read_base import _FIELD_KEYS, _STEP_KEYS, _TOP_KEYS
from brain.kernel.types.reader import TypeFileReader
from brain.kernel.types.values import check_value, date_value

SCALARS = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(-5, 5),
    st.floats(allow_nan=False, width=32),
    st.text(max_size=12),
    st.sampled_from(["text", "{title}", "a/b", "memory", "*", "2026-13-01"]),
)
VALUES = st.recursive(
    SCALARS,
    lambda inner: st.one_of(
        st.lists(inner, max_size=3), st.dictionaries(st.text(max_size=6), inner, max_size=3)
    ),
    max_leaves=8,
)
KINDS = st.sampled_from([k.value for k in Kind] + ["colour", None])
FIELD = st.dictionaries(st.sampled_from([*sorted(_FIELD_KEYS), "bogus"]), VALUES, max_size=6).map(
    lambda spec: spec | {"kind": spec.get("kind", "text")}
)
TYPE_FILE = st.fixed_dictionaries(
    {"type": st.sampled_from(["thing", "Bad Name", "", 3])},
    optional={
        **{key: VALUES for key in sorted(_TOP_KEYS - {"type", "fields", "migrations"})},
        "fields": st.dictionaries(
            st.sampled_from(["a", "b", "title", "x y"]), st.one_of(FIELD, VALUES), max_size=3
        ),
        "migrations": st.lists(
            st.dictionaries(st.sampled_from(sorted(_STEP_KEYS)), VALUES, max_size=4), max_size=3
        ),
        "unknown_top": VALUES,
    },
)


@given(TYPE_FILE)
def test_broken_type_files_are_reported_never_crash(raw) -> None:
    problems: list = []
    typedef = TypeFileReader(Path("thing.yaml"), raw, problems).read()
    assert (typedef is None) == bool(problems) or problems
    for problem in problems:
        assert problem.where and problem.message


@given(KINDS.filter(lambda k: k in {k.value for k in Kind}), st.booleans(), VALUES)
def test_field_values_get_a_message_never_a_crash(kind, many, value) -> None:
    spec = FieldSpec(
        "f",
        Kind(kind),
        list=many,
        values=("a", "b"),
        minimum=0,
        maximum=3,
        max_length=5,
        pattern="^[a-z]+$",
        min_items=1,
        max_items=2,
    )
    issues = check_value(spec, value)
    assert all(isinstance(issue, str) and issue for issue in issues)
    date_value(value)


TEXT = st.text(st.characters(blacklist_categories=("Cs",)), max_size=300)
MARKDOWN = st.lists(
    st.sampled_from(
        [
            "# A",
            "## B",
            "### C",
            "text",
            "[[Note]]",
            "[[N|alias]]",
            "![[img.png]]",
            "[[a#h]]",
            "```",
            "`[[x]]`",
            "",
            "- [ ] t",
            "---",
        ]
    ),
    max_size=12,
).map("\n".join)


@given(st.one_of(TEXT, MARKDOWN))
def test_any_body_splits_into_links_headings_and_sections(text) -> None:
    found = links.body_links(text)
    assert all(link.target is not None for link in found)
    for heading in body.headings(text):
        try:
            assert body.section_text(text, heading.text) is not None
        except body.SectionError as error:  # two headings with this name: a clear refusal
            assert "rename one first" in str(error)
    try:
        record.split_sections(text)
    except record.RecordError as error:  # a section twice: a clear refusal
        assert "appears twice" in str(error)
    rewritten = links.rewrite_links(text, lambda link: None)
    assert isinstance(rewritten, str)


@given(st.one_of(TEXT, MARKDOWN.map(lambda b: f"---\ntype: note\ntitle: T\n---\n{b}")))
def test_any_note_text_reads_as_a_record_or_a_clear_error(text) -> None:
    try:
        parsed = record.from_markdown(text)
    except record.RecordError as error:
        assert str(error)
    else:
        assert isinstance(parsed.fields, dict)
    assert Note.parse(text).frontmatter_error is None or str(Note.parse(text).frontmatter_error)
