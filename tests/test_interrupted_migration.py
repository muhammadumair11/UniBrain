"""A separate writer dies without unwinding Python frames, then the parent recovers."""

import datetime as dt
import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from brain.history import asset_journal, changelog
from brain.history.changelog import FileChange

MOMENT = dt.datetime(2026, 1, 3, 12, tzinfo=dt.UTC)
LOG = "_brain/changelog/2026-01.jsonl"
FILES = [FileChange(f"notes/{n}.md", f"before {n}\n", f"after {n}\n") for n in range(3)]


def _writer(root, phase, operation):
    original_write = changelog._write
    original_append = changelog._append

    def write(folder, item):
        if phase == "before":
            os._exit(73)
        original_write(folder, item)
        if phase == "middle" and item == FILES[1]:
            os._exit(73)

    def append(folder, change, moment):
        if phase == "partial":
            path = folder / LOG
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("ab") as handle:
                handle.write(json.dumps(asdict(change), sort_keys=True).encode()[:30])
                handle.flush()
                os.fsync(handle.fileno())
                os._exit(73)
        original_append(folder, change, moment)
        os._exit(73)

    changelog._write = write
    changelog._append = append
    changelog.apply_changes(
        root,
        op=operation,
        by="ai:test",
        files=FILES,
        consent=None,
        details={"migration": {"batch_size": 3}} if operation != "undo" else {},
        now=MOMENT,
    )


@pytest.mark.parametrize("phase", ["before", "middle", "partial", "committed"])
@pytest.mark.parametrize("operation", ["update_field", "undo"])
def test_process_loss(tmp_path, phase, operation):
    (tmp_path / "crash-worker.fixture").touch()
    (tmp_path / "notes").mkdir()
    for item in FILES:
        (tmp_path / item.path).write_bytes(item.before.encode())
    launch = Path(__file__).parent / "scenarios" / "_launch.py"
    worker = subprocess.run(
        [sys.executable, str(launch), __file__, str(tmp_path), phase, operation],
        check=False,
        timeout=45,
    )
    assert worker.returncode == 73
    assert asset_journal.pending(tmp_path)
    recovered = asset_journal.recover(tmp_path, by="ai:test")
    committed = phase == "committed"
    assert recovered[0]["status"] == ("completed" if committed else "rolled-back")
    for item in FILES:
        expected = item.after if committed else item.before
        assert (tmp_path / item.path).read_bytes() == expected.encode()
    assert asset_journal.recover(tmp_path, by="ai:test") == []
    assert len(list(changelog.read_log(tmp_path))) == int(committed)


def test_changed_history_prefix_stops_recovery(tmp_path):
    log = tmp_path / LOG
    log.parent.mkdir(parents=True)
    log.write_bytes(b"original\n")
    change = {"id": "c_guard", "op": "undo", "files": []}
    asset_journal.begin(tmp_path, change, LOG)
    log.write_bytes(b"modified\n")
    with pytest.raises(ValueError, match="history changed"):
        asset_journal.recover(tmp_path, by="ai:test")
    assert log.read_bytes() == b"modified\n"
    assert asset_journal.pending(tmp_path)


if __name__ == "__main__":
    # Only the pytest parent creates this fresh, dedicated worker folder.
    root = Path(sys.argv[1])
    if not (root / "crash-worker.fixture").is_file():
        raise ValueError("A disposable crash fixture is required.")
    _writer(root, sys.argv[2], sys.argv[3])
