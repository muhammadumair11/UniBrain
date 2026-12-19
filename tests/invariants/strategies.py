"""Hypothesis strategies shared by the invariant tests."""

from hypothesis import strategies as st

# Any text a file could hold, including Windows line endings and odd characters (no surrogates,
# which UTF-8 files cannot store).
TEXT = st.text(st.characters(blacklist_categories=("Cs",)), max_size=200)
LINES = st.lists(
    st.sampled_from(["", "a", "---", "title: x", "  - item", "# H", "\r", "\t", "é ✓", "{{t}}"]),
    max_size=8,
).map("\n".join)
NOTE_TEXT = st.one_of(TEXT, LINES, st.builds(lambda f, b: f"---\n{f}\n---\n{b}", LINES, TEXT))
PATHS = st.sampled_from(["a.md", "notes/b.md", "notes/deep/c.md", "d e.md"])
