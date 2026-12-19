"""I-5: the same question on the same vault always gives the same context bundle.
I-6: notes whose use limits exclude the purpose never appear: not as results, not on the path
that explains a result, not in the overflow list."""

import dataclasses
import datetime as dt

from hypothesis import given
from hypothesis import strategies as st
from vaults import TITLES, note, template_vault, write

from brain.index.store import Index
from brain.kernel.types.resolve import load_registry
from brain.read.context import context

NOW = dt.datetime(2026, 12, 11, 12, 0, tzinfo=dt.UTC)
GRAPH = st.dictionaries(
    st.sampled_from(TITLES), st.lists(st.sampled_from(TITLES), max_size=3), min_size=2
)


def _ask(root, query: str, purpose: str, seeds: tuple[str, ...]):
    return context(
        Index(root),
        load_registry(root),
        query,
        purpose=purpose,
        seeds=seeds,
        now=NOW,
        meaning=False,
    )


@given(GRAPH, st.sampled_from(TITLES))
def test_same_question_same_bundle(graph, seed) -> None:
    with template_vault() as root:
        for title, links in graph.items():
            write(root, title, note(title, links, "shared words here"))
        first = _ask(root, "shared words", "plan this week", (seed,))
        second = _ask(root, "shared words", "plan this week", (seed,))
        assert dataclasses.asdict(first) == dataclasses.asdict(second)


@given(GRAPH, st.sets(st.sampled_from(TITLES), min_size=1), st.sampled_from(TITLES))
def test_purpose_excluded_notes_never_appear(graph, excluded, seed) -> None:
    with template_vault() as root:
        for title, links in graph.items():
            limits = {"use_limits": "{not_for: [health]}"} if title in excluded else {}
            write(root, title, note(title, links, "shared words here", **limits))
        bundle = _ask(root, "shared words", "health check-in", (seed,))
        assert bundle.ok, bundle.issues
        hidden = {f"06 Notes/{title}.md" for title in excluded if title in graph}
        assert bundle.excluded_by_use_limits >= len(hidden), "the limits were not applied"
        seen = {item.path for item in bundle.items}
        for item in bundle.items:
            for step in item.why:
                seen |= {step.source_path or "", step.target_path or ""}
                assert step.source not in excluded & graph.keys()
                assert step.target not in excluded & graph.keys()
        seen |= {entry.get("path", "") for entry in bundle.more}
        assert not hidden & seen
