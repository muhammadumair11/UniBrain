"""Report or enforce that UniBrain modules import each other without loops.

Usage:
    python tools/check_loops.py            # report only (exit 0)
    python tools/check_loops.py --strict   # exit 1 when a loop is not in the baseline
    python tools/check_loops.py --layers   # print the domain layer order the graph implies

A loop is a group of modules that import each other, directly or through others.
``.importlinter`` guards whole packages; this check also sees loops between files inside one
package. ``tools/loops_baseline.txt`` lists known loops (one per line: its modules, sorted); it
is empty, and a line belongs there only while that loop is being fixed.

``--layers`` gives each domain package the length of its longest chain of imports into the
other domain packages. Copy that order into the ``stack`` contract when a package moves.
"""

from __future__ import annotations

import argparse
import sys
from functools import cache
from pathlib import Path

import grimp

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "tools" / "loops_baseline.txt"
DOMAIN = (
    "agency",
    "attention",
    "history",
    "index",
    "loop",
    "meaning",
    "onboarding",
    "orchestration",
    "people",
    "read",
    "reason",
    "secrets",
    "self",
    "skills",
    "telemetry",
    "write",
)


def _pop_group(stack: list[str], on_stack: set[str], root: str) -> list[str]:
    """Take one strongly connected group off the stack, down to and including ``root``."""
    group = []
    while True:
        member = stack.pop()
        on_stack.discard(member)
        group.append(member)
        if member == root:
            return group


def loops(graph: grimp.ImportGraph) -> list[tuple[str, ...]]:
    """Return every group of two or more modules that import each other (Tarjan's algorithm)."""
    modules = sorted(graph.modules)
    edges = {m: sorted(graph.find_modules_directly_imported_by(m)) for m in modules}
    order: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    found: list[tuple[str, ...]] = []

    def visit(start: str) -> None:
        # Iterative depth-first search, so deep import chains cannot hit the recursion limit.
        work = [(start, iter(edges[start]))]
        order[start] = low[start] = len(order)
        stack.append(start)
        on_stack.add(start)
        while work:
            node, children = work[-1]
            child = next(children, None)
            if child is not None:
                if child not in order:
                    order[child] = low[child] = len(order)
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(edges[child])))
                elif child in on_stack:
                    low[node] = min(low[node], order[child])
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == order[node]:
                group = _pop_group(stack, on_stack, node)
                if len(group) > 1:
                    found.append(tuple(sorted(group)))

    for module in modules:
        if module not in order:
            visit(module)
    return sorted(found)


def layers(graph: grimp.ImportGraph) -> dict[int, list[str]]:
    """Group the domain packages by the length of their longest import chain, lowest first."""
    needs: dict[str, set[str]] = {name: set() for name in DOMAIN}
    for name in DOMAIN:
        package = f"brain.{name}"
        for module in graph.find_descendants(package) | {package}:
            for imported in graph.find_modules_directly_imported_by(module):
                parts = imported.split(".")
                if len(parts) > 1 and parts[1] in needs and parts[1] != name:
                    needs[name].add(parts[1])

    @cache
    def height(name: str) -> int:
        return 1 + max((height(other) for other in needs[name]), default=-1)

    result: dict[int, list[str]] = {}
    for name in DOMAIN:
        result.setdefault(height(name), []).append(name)
    return dict(sorted(result.items()))


def _baseline() -> set[tuple[str, ...]]:
    if not BASELINE.exists():
        return set()
    lines = BASELINE.read_text(encoding="utf-8").splitlines()
    return {tuple(line.split()) for line in lines if line.strip() and not line.startswith("#")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--strict", action="store_true", help="fail on loops not in the baseline")
    parser.add_argument("--layers", action="store_true", help="print the domain layer order")
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT / "src"))
    graph = grimp.build_graph("brain")
    if args.layers:
        for height, names in reversed(layers(graph).items()):
            print(f"{height}: " + " | ".join(f"brain.{name}" for name in sorted(names)))
        return 0
    known = _baseline()
    new = [group for group in loops(graph) if group not in known]
    for group in loops(graph):
        mark = " " if group in known else "!"
        print(f"{mark} {len(group):3} " + " ".join(m.removeprefix("brain.") for m in group))
    print(f"{len(new)} loop(s) not in the baseline.")
    return 1 if args.strict and new else 0


if __name__ == "__main__":
    raise SystemExit(main())
