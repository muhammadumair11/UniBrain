"""I-4: refreshing the index step by step gives exactly what a full rebuild gives."""

from hypothesis import given
from hypothesis import strategies as st
from vaults import TITLES, note, template_vault, write

from brain.index.store.reads import dump
from brain.index.store.sync import refresh
from brain.kernel.types.resolve import load_registry

EDIT = st.tuples(
    st.sampled_from(TITLES),
    st.one_of(
        st.none(),
        st.builds(
            note,
            st.sampled_from(TITLES),
            st.lists(st.sampled_from(TITLES), max_size=3),
            st.text("abc xyz\n", max_size=30),
        ),
    ),
)


@given(st.lists(st.lists(EDIT, min_size=1, max_size=4), min_size=1, max_size=4))
def test_incremental_refresh_equals_full_rebuild(batches) -> None:
    with template_vault() as root:
        registry = load_registry(root)
        refresh(root, registry)
        for batch in batches:
            for title, text in batch:
                write(root, title, text)
            refresh(root, registry)
        stepwise = dump(root)
        refresh(root, registry, full=True)
        assert stepwise == dump(root)
