"""I-7: two writers never interleave. Several processes and threads append to one file through
checked changes at once; no line is lost or doubled, and the log holds every write."""

import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import pytest
from support.writers import append_lines

from brain.history.changelog import read_log
from brain.kernel.io import fileio

WRITERS, LINES = 4, 15


@pytest.mark.skipif(os.name != "nt", reason="Windows sharing errors")
def test_transient_replace_conflict(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    original = os.replace
    attempts = []

    def busy_once(source, target):
        attempts.append(source)
        if len(attempts) == 1:
            error = PermissionError("sharing violation")
            error.winerror = 32
            raise error
        original(source, target)

    fileio.write_new(tmp_path, "n.md", "before")
    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", busy_once)
        fileio.replace(tmp_path, "n.md", "after")
    assert len(attempts) == 2 and attempts[0] == attempts[1]
    assert fileio.read_text(tmp_path, "n.md") == "after"


@pytest.mark.parametrize("kind", ["processes", "threads"])
def test_concurrent_writers_lose_nothing(tmp_path: Path, kind: str) -> None:
    fileio.write_new(tmp_path, "n.md", "")
    names = [f"w{i}" for i in range(WRITERS)]
    if kind == "processes":
        pool = ProcessPoolExecutor(WRITERS, mp_context=multiprocessing.get_context("spawn"))
    else:
        pool = ThreadPoolExecutor(WRITERS)
    with pool:
        list(pool.map(append_lines, [str(tmp_path)] * WRITERS, names, [LINES] * WRITERS))
    lines = fileio.read_text(tmp_path, "n.md").splitlines()
    assert sorted(lines) == sorted(f"{n}-{i}" for n in names for i in range(LINES))
    for name in names:  # each writer's own lines stay in its order
        own = [line for line in lines if line.startswith(f"{name}-")]
        assert own == [f"{name}-{i}" for i in range(LINES)]
    assert len([c for c in read_log(tmp_path) if c.op == "append"]) == WRITERS * LINES
