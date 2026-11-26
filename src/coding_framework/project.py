import fcntl
import subprocess
import tomllib
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


def git_path(option: str) -> Path:
    result = subprocess.run(["git", "rev-parse", option], capture_output=True, text=True)
    if result.returncode:
        raise ValueError("run cfw inside a Git working tree")
    return Path(result.stdout.rstrip("\n")).resolve()


@dataclass(frozen=True)
class Project:
    root: Path
    manifest: Path
    checkpoint: Path
    lock: Path

    @classmethod
    def discover(cls) -> "Project":
        root = git_path("--show-toplevel")
        state = root / ".coding"
        manifest, checkpoint = state / "project.toml", state / "checkpoint.md"
        if any(path.is_symlink() for path in (state, manifest, checkpoint)):
            raise ValueError("refusing symlinked project state")
        return cls(root, manifest, checkpoint, git_path("--git-common-dir") / "cfw-manager.lock")

    def initialize(self, harness: str) -> None:
        self.manifest.parent.mkdir(exist_ok=True)
        try:
            with self.manifest.open("x") as stream:
                stream.write(f'harness = "{harness}"\n')
        except FileExistsError:
            raise ValueError("project already initialized; manifest unchanged") from None

    def harness(self) -> str:
        if not self.manifest.is_file():
            raise ValueError("run cfw init --harness codex (or agy) first")
        value = tomllib.loads(self.manifest.read_text()).get("harness")
        if value not in ("codex", "agy"):
            raise ValueError("project harness must be codex or agy")
        return value

    @contextmanager
    def manager_lock(self):
        with self.lock.open("a") as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("a cfw manager is already active for this repository") from None
            yield
