"""Install the cfw launcher using uv and Git."""

import os
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path.home() / ".coding"
BIN = ROOT / "bin"
REPO = "https://github.com/cookiekop/coding-framework.git"


def link_directories() -> list[Path]:
    if os.name == "nt":
        local = Path(os.environ["LOCALAPPDATA"])
        candidates = [local / "Microsoft/WinGet/Links", local / "Microsoft/WindowsApps"]
    else:
        candidates = [Path.home() / ".local/bin", Path.home() / "bin", Path("/usr/local/bin")]
        if sys.platform == "darwin":
            candidates.append(Path("/opt/homebrew/bin"))
    return candidates


def is_launcher_link(link: Path, launcher: Path) -> bool:
    if link.is_symlink():
        return link.resolve() == launcher.resolve()
    return link.is_file() and launcher.is_file() and link.samefile(launcher)


def link_launcher(launcher: Path) -> Path:
    search_path = {Path(entry).resolve() for entry in os.get_exec_path() if entry and Path(entry).is_absolute()}
    errors = []
    for directory in link_directories():
        if directory.resolve() not in search_path:
            continue
        link = directory / launcher.name
        if is_launcher_link(link, launcher):
            return link
        try:
            directory.mkdir(parents=True, exist_ok=True)
            try:
                link.symlink_to(launcher)
            except OSError as error:
                if getattr(error, "winerror", None) != 1314:
                    raise
                link.hardlink_to(launcher)
            return link
        except FileExistsError:
            sys.exit(f"{link} already exists. Resolve the conflict and rerun the installer.")
        except OSError as error:
            errors.append(str(error))
    sys.exit(f"Could not link {launcher} into a standard directory on PATH. "
             f"Create a symlink in a writable directory on PATH. {' '.join(errors)}")


def install():
    if not shutil.which("uv") or not shutil.which("git"):
        sys.exit("cfw requires Git and uv.")
    if (ROOT / ".git").is_dir():
        origin = subprocess.check_output(["git", "-C", ROOT, "config", "--get", "remote.origin.url"], text=True).strip()
        branch = subprocess.check_output(["git", "-C", ROOT, "branch", "--show-current"], text=True).strip()
        if origin != REPO or branch != "main":
            sys.exit(f"Expected the cfw main checkout at {ROOT}.")
        subprocess.run(["git", "-C", ROOT, "pull", "--ff-only", "origin", "main"], check=True)
    else:
        subprocess.run(["git", "clone", "--branch", "main", REPO, ROOT], check=True)
    BIN.mkdir(exist_ok=True)
    if os.name == "nt":
        launcher = BIN / "cfw.cmd"
        launcher.write_text(f'@echo off\nuv run --no-project --python 3.11 --script "{ROOT / "scripts" / "launch.py"}" %*\n')
    else:
        launcher = BIN / "cfw"
        launcher.write_text('#!/bin/sh\nexec uv run --no-project --python 3.11 --script "$HOME/.coding/scripts/launch.py" "$@"\n')
        launcher.chmod(0o755)
    link = link_launcher(launcher)
    src_dir = str(ROOT / "src")
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)
    from coding_framework import herdr

    herdr.ensure_herdr(ROOT, update=False)
    print(f"Installed {link}. Run cfw --help.")


if __name__ == "__main__":
    install()
