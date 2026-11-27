import sys

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl
import os
import subprocess
import tempfile
import tomllib
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .adapters import HARNESSES
from .session import valid_session_id


def git_path(option: str) -> Path:
    result = subprocess.run(["git", "rev-parse", option], capture_output=True, text=True)
    if result.returncode:
        raise ValueError("run cfw inside a Git working tree")
    return Path(result.stdout.rstrip("\n")).resolve()


def check_state_path(path: Path) -> None:
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError("refusing symlinked project state")


def write_state(path: Path, data: bytes) -> None:
    check_state_path(path)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            delete=False,
            prefix=f".{path.stem}.",
            suffix=".tmp",
        ) as stream:
            tmp_path = Path(stream.name)
            stream.write(data)
        os.replace(tmp_path, path)
    except BaseException:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


@dataclass(frozen=True)
class Project:
    root: Path
    manifest: Path
    checkpoint: Path
    sessions: Path
    lock: Path

    @classmethod
    def discover(cls) -> "Project":
        root = git_path("--show-toplevel")
        state = root / ".coding"
        manifest, checkpoint, sessions = state / "project.toml", state / "checkpoint.md", state / "sessions.toml"
        for path in (manifest, checkpoint, sessions):
            check_state_path(path)
        return cls(root, manifest, checkpoint, sessions, git_path("--git-common-dir") / "cfw-manager.lock")

    def initialize(self) -> None:
        self.manifest.parent.mkdir(exist_ok=True)
        try:
            with self.manifest.open("x") as stream:
                stream.write("")
        except FileExistsError:
            raise ValueError("project already initialized; manifest unchanged") from None

    def harness(self) -> str | None:
        check_state_path(self.manifest)
        if not self.manifest.is_file():
            raise ValueError("run cfw init first")
        data = tomllib.loads(self.manifest.read_text())
        if "harness" not in data:
            return None
        value = data["harness"]
        if not isinstance(value, str) or value not in HARNESSES:
            raise ValueError("project harness must be codex or agy")
        return value

    def write_manifest_bytes(self, data: bytes) -> None:
        write_state(self.manifest, data)

    def set_harness(self, harness: str) -> bytes:
        if harness not in HARNESSES:
            raise ValueError("project harness must be codex or agy")
        check_state_path(self.manifest)
        previous = self.manifest.read_bytes()
        self.write_manifest_bytes(f'harness = "{harness}"\n'.encode("utf-8"))
        return previous

    def session_ids(self) -> dict[str, str]:
        check_state_path(self.sessions)
        try:
            data = tomllib.loads(self.sessions.read_text())
        except FileNotFoundError:
            return {}
        sessions = {}
        for harness, session_id in data.items():
            if harness not in HARNESSES or not valid_session_id(session_id):
                raise ValueError("invalid harness or session ID in .coding/sessions.toml")
            sessions[harness] = session_id
        return sessions

    def pin_session(self, harness: str, session_id: str) -> None:
        if harness not in HARNESSES or not valid_session_id(session_id):
            raise ValueError("invalid harness or session ID")
        sessions = self.session_ids()
        sessions[harness] = session_id
        data = "".join(f'{name} = "{value}"\n' for name, value in sessions.items())
        write_state(self.sessions, data.encode("utf-8"))

    @contextmanager
    def manager_lock(self):
        with self.lock.open("a") as stream:
            try:
                if sys.platform == "win32":
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except (BlockingIOError, PermissionError):
                raise ValueError("a cfw manager is already active for this repository") from None
            yield
