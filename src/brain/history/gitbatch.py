"""Batched git commits: git as a backup, not part of each write.

The change log (``_brain/changelog``) records every write as it happens. Git is the backup on
top: ``commit`` writes **one commit for everything since the last one**, typically at the end of
a session (``session_end``), so a hundred writes cost one commit, not a hundred.

Why this module is careful (the network-share incident, 27 November 2026): a tool that ran
``git commit`` after every write, on a vault reached over SMB, kept starting git's automatic
maintenance (``repack``, ``pack-objects``); the processes hung in the kernel and only a restart
freed the machine. So:

* every git command the engine runs has **automatic maintenance and gc turned off**
  (``-c maintenance.auto=false -c gc.auto=0``); the owner's own git settings are not changed;
* the engine **refuses to run git on a network share** (the engine runs where the files
  are), unless the caller explicitly allows it;
* git runs with a **timeout**, no terminal prompts, and the vault write lock held, so no
  engine write lands half-way through a commit;
* if another git program is working (an ``index.lock`` exists, for example the Obsidian Git
  plugin), the engine says so and leaves the lock alone; removing it could break that program.

What goes into the commit: the notes, the change log, the review queue, types and settings.
What stays out (derived or per-machine): ``_brain/state/`` (the shadow copy, rebuilt by the next
observation), ``_brain/index/`` (rebuildable), ``_brain/lock`` and the engine's temporary
files. Each commit stages everything and then unstages these, so the owner's ``.gitignore`` is
never edited; a repository created by the engine also lists them in ``.git/info/exclude`` so
other git tools skip them too. Commit hooks are skipped (``--no-verify``): a backup commit must
not wait on, or be blocked by, a hook written for hand-made commits.

The commit message says how many logged changes it holds and by whom, and ends with a
``Brain-Last-Change`` trailer so the next commit knows where to start counting.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from brain.history.changelog import Change, read_log
from brain.index.store import Index
from brain.kernel.io.lock import vault_lock

GIT_TIMEOUT = 120.0  # seconds
SAFETY_CONFIG = ("maintenance.auto=false", "gc.auto=0")
EXCLUDED = ("_brain/state/", "_brain/index/", "_brain/runtime/", "_brain/lock", ".brain-*.tmp")
FALLBACK_NAME = "UniBrain engine"
FALLBACK_EMAIL = "brain@localhost"
TRAILER = "Brain-Last-Change"
NETWORK_FILE_SYSTEMS = frozenset(
    {"smbfs", "cifs", "smb3", "nfs", "nfs4", "afpfs", "webdav", "davfs", "fuse.sshfs", "sshfs"}
)


@dataclass
class CommitResult:
    """What `commit` did.

    `status` is one of: ``committed``, ``nothing-to-commit``, ``no-repository``, ``refused``
    (network share, vault inside another repository, git missing, timeout) or ``busy`` (another
    git program is working). Anything but ``committed`` and ``nothing-to-commit`` comes with a
    `reason` and a `fix`.
    """

    status: str
    commit: str | None = None
    changes: int = 0
    message: str = ""
    reason: str = ""
    fix: str = ""
    by_author: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status in ("committed", "nothing-to-commit")


class _GitFailed(RuntimeError):
    def __init__(self, args: Sequence[str], output: str) -> None:
        super().__init__(f"git {' '.join(args)} failed: {output.strip()}")
        self.output = output


# ------------------------------------------------------------------------- network shares

MountTable = list[tuple[str, str]]  # (mount point, file-system type)


def _mounts() -> MountTable:
    """Mounted file systems on macOS and Linux; empty if they can't be read."""
    if sys.platform.startswith("linux"):
        try:
            text = Path("/proc/self/mounts").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        return parse_proc_mounts(text)
    if sys.platform == "darwin":
        try:
            out = subprocess.run(
                ["mount"], capture_output=True, text=True, timeout=10, check=False
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        return parse_bsd_mount(out)
    return []


def parse_proc_mounts(text: str) -> MountTable:
    table = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            point = parts[1].replace("\\040", " ").replace("\\011", "\t").replace("\\134", "\\")
            table.append((point, parts[2]))
    return table


_BSD_MOUNT = re.compile(r"^.+? on (?P<point>.+) \((?P<fs>[^,)]+)")


def parse_bsd_mount(text: str) -> MountTable:
    """Parse macOS `mount` output: ``//u@host/share on /Volumes/Share (smbfs, nodev, …)``."""
    return [
        (m.group("point"), m.group("fs").strip())
        for m in (_BSD_MOUNT.match(line) for line in text.splitlines())
        if m
    ]


def network_file_system(path: os.PathLike[str], mounts: MountTable | None = None) -> str | None:
    """The network file-system type `path` lives on, or None if it's local (or unknown)."""
    text = str(path)
    if sys.platform == "win32":
        if text.startswith(("\\\\", "//")):
            return "unc"
        drive = os.path.splitdrive(text)[0]
        if drive:
            import ctypes

            drive_remote = 4
            kind = ctypes.windll.kernel32.GetDriveTypeW(drive + "\\")
            if kind == drive_remote:
                return "network-drive"
        return None
    table = _mounts() if mounts is None else mounts
    best: tuple[int, str] | None = None
    for point, fs in table:
        prefix = point.rstrip("/") + "/"
        if (text == point or text.startswith(prefix) or point == "/") and (
            best is None or len(point) > best[0]
        ):
            best = (len(point), fs)
    if best is not None and best[1].casefold() in NETWORK_FILE_SYSTEMS:
        return best[1]
    return None


# ----------------------------------------------------------------------------------- git


def _git(
    root: Path, *args: str, check: bool = True, stdin: str = ""
) -> subprocess.CompletedProcess[str]:
    """Run git in the vault with maintenance off, no prompts and a timeout."""
    command = ["git"]
    for setting in SAFETY_CONFIG:
        command += ["-c", setting]
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    result = subprocess.run(
        [*command, *args],
        cwd=root,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=GIT_TIMEOUT,
        env=env,
        check=False,
    )
    if check and result.returncode != 0:
        raise _GitFailed(args, result.stderr or result.stdout)
    return result


def _same_path(a: str | Path, b: str | Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _excluded_pathspec() -> list[str]:
    return [f":(glob)**/{item}" if "*" in item else item.rstrip("/") for item in EXCLUDED]


def _identity(root: Path) -> list[str]:
    """Use the owner's git identity; fall back to the engine's only if none is configured."""
    have_name = _git(root, "config", "user.name", check=False).returncode == 0
    have_email = _git(root, "config", "user.email", check=False).returncode == 0
    extra: list[str] = []
    if not have_name:
        extra += ["-c", f"user.name={FALLBACK_NAME}"]
    if not have_email:
        extra += ["-c", f"user.email={FALLBACK_EMAIL}"]
    return extra


def _last_committed_change(root: Path) -> str | None:
    found = _git(root, "log", "-1", f"--grep=^{TRAILER}: ", "--format=%B", check=False).stdout
    match = re.search(rf"^{TRAILER}: (\S+)", found, flags=re.MULTILINE)
    return match.group(1) if match else None


def _changes_since(root: Path, last: str | None) -> list[Change]:
    log = list(read_log(root))
    if last is None:
        return log
    for index, change in enumerate(log):
        if change.id == last:
            return log[index + 1 :]
    return log  # the last committed change isn't in this log: count everything


def _message(changes: Sequence[Change], reason: str | None) -> tuple[str, dict[str, int]]:
    authors = Counter(change.by for change in changes)
    ops = Counter(change.op for change in changes)
    if changes:
        who = ", ".join(f"{name} {count}" for name, count in sorted(authors.items()))
        noun = "change" if len(changes) == 1 else "changes"
        title = f"brain: {len(changes)} {noun} ({who})"
    else:
        title = "brain: vault backup (no logged changes)"
    lines = [title + (f" · {reason}" if reason else ""), ""]
    if ops:
        lines += [" · ".join(f"{op} {count}" for op, count in sorted(ops.items())), ""]
    if changes:
        lines += [f"Brain-Changes: {changes[0].id}..{changes[-1].id}"]
        lines += [f"{TRAILER}: {changes[-1].id}"]
    return "\n".join(lines).rstrip("\n") + "\n", dict(sorted(authors.items()))


def messages(root: Path) -> list[str]:
    """Commit messages, newest first; empty without a repository."""
    if not (root / ".git").exists():
        return []
    log = _git(root, "log", "--format=%B%x00", check=False).stdout
    return [message.strip() for message in log.split("\0") if message.strip()]


def init_repository(root: Path) -> None:
    """Create a git repository for the vault, with maintenance off and engine files excluded.

    The settings are written to this repository's own config, so they also protect any other
    git tool used on the vault (for example the Obsidian Git plugin).
    """
    _git(root, "init", "--quiet")
    for setting in SAFETY_CONFIG:
        key, value = setting.split("=", 1)
        _git(root, "config", key, value)
    exclude = Path(_git(root, "rev-parse", "--git-path", "info/exclude").stdout.strip())
    exclude = exclude if exclude.is_absolute() else root / exclude
    exclude.parent.mkdir(parents=True, exist_ok=True)
    existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    missing = [f"/{item}" if "*" not in item else item for item in EXCLUDED]
    missing = [line for line in missing if line not in existing.splitlines()]
    if missing:
        block = "# UniBrain engine: derived and per-machine files\n" + "\n".join(missing)
        joiner = "" if not existing or existing.endswith("\n") else "\n"
        exclude.write_text(existing + joiner + block + "\n", encoding="utf-8")


def commit(
    root: Path,
    *,
    by: str,
    reason: str | None = None,
    init: bool = False,
    allow_network: bool = False,
    network_check: Callable[[Path], str | None] = network_file_system,
) -> CommitResult:
    """Commit everything since the last commit as one commit. Never raises for expected cases.

    `init` creates the repository if the vault has none. `allow_network` lets git run on a
    network share (not recommended: see the module notes).
    """
    if shutil.which("git") is None:
        return CommitResult(
            "refused", reason="git is not installed", fix="install git, then run commit again"
        )
    fs = network_check(root)
    if fs is not None and not allow_network:
        return CommitResult(
            "refused",
            reason=f"the vault is on a network share ({fs}); running git there can jam the machine",
            fix="run the engine on the computer that holds the vault, and commit there",
        )
    try:
        with vault_lock(root, by=by):
            return _commit(root, by=by, reason=reason, init=init)
    except subprocess.TimeoutExpired:
        return CommitResult(
            "refused",
            reason=f"git did not finish within {GIT_TIMEOUT:.0f} s",
            fix="check that the vault is on a local disk and that no other git program is "
            "stuck, then try again",
        )


def _commit(root: Path, *, by: str, reason: str | None, init: bool) -> CommitResult:
    inside = _git(root, "rev-parse", "--show-toplevel", check=False)
    if inside.returncode != 0:
        if not init:
            return CommitResult(
                "no-repository",
                reason="the vault is not a git repository yet",
                fix="run commit with init (unibrain commit --init) to create one",
            )
        init_repository(root)
    elif not _same_path(inside.stdout.strip(), root):
        return CommitResult(
            "refused",
            reason=f"the vault is inside another git repository ({inside.stdout.strip()}); "
            "committing would include files outside the vault",
            fix="give the vault its own repository, or commit the outer repository yourself",
        )

    try:
        # Stage everything, then put the engine's derived files back as they were. Unstaging
        # (rather than excluding while adding) works whatever the repository already ignores,
        # and never untracks a file the owner chose to commit.
        _git(root, "add", "--all")
        if _git(root, "rev-parse", "--verify", "--quiet", "HEAD", check=False).returncode == 0:
            _git(root, "reset", "--quiet", "--", *_excluded_pathspec())
        else:
            _git(
                root,
                "rm",
                "--cached",
                "-r",
                "--quiet",
                "--ignore-unmatch",
                "--",
                *_excluded_pathspec(),
            )
    except _GitFailed as exc:
        return _busy_or_raise(exc)
    staged = _git(root, "diff", "--cached", "--quiet", check=False)
    if staged.returncode == 0:
        return CommitResult("nothing-to-commit")

    last = _last_committed_change(root)
    changes = _changes_since(root, last)
    message, authors = _message(changes, reason)
    try:
        _git(root, *_identity(root), "commit", "--quiet", "--no-verify", "--file=-", stdin=message)
    except _GitFailed as exc:
        return _busy_or_raise(exc)
    sha = _git(root, "rev-parse", "HEAD").stdout.strip()
    return CommitResult(
        "committed", commit=sha, changes=len(changes), message=message, by_author=authors
    )


def _busy_or_raise(exc: _GitFailed) -> CommitResult:
    if "index.lock" in exc.output:
        return CommitResult(
            "busy",
            reason="another git program is working on the vault (index.lock exists)",
            fix="wait for it to finish (for example the Obsidian Git plugin), then try again; "
            "if nothing is running, remove .git/index.lock yourself",
        )
    raise exc


def session_end(index: Index, *, by: str, init: bool = False) -> CommitResult:
    """End a working session: log the owner's edits made meanwhile, then commit once.

    Observing first means the commit's change log includes what the owner typed in Obsidian
    during the session, not only the engine's own writes.
    """
    from brain.history.observe import observe

    observe(index)
    return commit(index.root, by=by, reason="session end", init=init)
