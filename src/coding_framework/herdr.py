"""Install, configure, and update Herdr for cfw."""

from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import IO
import urllib.request


POSIX_INSTALL_URL = "https://herdr.dev/install.sh"
WINDOWS_INSTALL_URL = "https://herdr.dev/install.ps1"


def herdr_config_source(root: Path) -> Path:
    return root / "scripts" / "herdr" / "config.toml"


def herdr_config_path() -> Path:
    env_val = os.environ.get("HERDR_CONFIG_PATH")
    if env_val:
        return Path(env_val).expanduser()
    if os.name == "nt":
        return Path(os.environ["APPDATA"]) / "herdr" / "config.toml"
    return Path.home() / ".config" / "herdr" / "config.toml"


def find_herdr() -> str | None:
    found = shutil.which("herdr")
    if found:
        return found
    install_dir = os.environ.get("HERDR_INSTALL_DIR")
    if os.name == "nt":
        if install_dir:
            base = Path(install_dir).expanduser()
        else:
            local_appdata = os.environ.get("LOCALAPPDATA")
            if not local_appdata:
                return None
            base = Path(local_appdata) / "Programs" / "Herdr" / "bin"
        candidate = base / "herdr.exe"
        return str(candidate) if candidate.is_file() else None
    base = Path(install_dir).expanduser() if install_dir else Path.home() / ".local" / "bin"
    candidate = base / "herdr"
    return str(candidate) if candidate.is_file() and os.access(candidate, os.X_OK) else None


def install_herdr(*, output: IO[str] | int | None = None, timeout: int = 120) -> str:
    url = WINDOWS_INSTALL_URL if os.name == "nt" else POSIX_INSTALL_URL
    suffix = ".ps1" if os.name == "nt" else ".sh"
    temp_path: Path | None = None
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            payload = response.read()
        with tempfile.NamedTemporaryFile(mode="wb", suffix=suffix, delete=False) as temp:
            temp.write(payload)
            temp_path = Path(temp.name)
        command = (
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(temp_path)]
            if os.name == "nt"
            else ["sh", str(temp_path)]
        )
        subprocess.run(command, check=True, stdout=output, timeout=timeout)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    herdr = find_herdr()
    if herdr is None:
        raise RuntimeError("Herdr installer completed, but the herdr executable was not found.")
    return herdr


def is_config_link(link: Path, source: Path) -> bool:
    if link.is_symlink():
        try:
            return link.resolve() == source.resolve()
        except (OSError, RuntimeError):
            return False
    try:
        return link.is_file() and source.is_file() and link.samefile(source)
    except OSError:
        return False


def _unique_backup_path(dest: Path) -> Path:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    base = f"{dest.name}.backup-{timestamp}-{os.getpid()}"
    candidate = dest.with_name(base)
    counter = 1
    while candidate.exists() or candidate.is_symlink():
        candidate = dest.with_name(f"{base}-{counter}")
        counter += 1
    return candidate


def link_herdr_config(root: Path, *, output: IO[str] | int | None = None) -> bool:
    source = herdr_config_source(root)
    if not source.is_file():
        raise FileNotFoundError(f"Herdr config source not found: {source}")
    resolved_source = source.resolve()
    dest = herdr_config_path()
    if is_config_link(dest, resolved_source):
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    backup: Path | None = None
    if dest.exists() or dest.is_symlink():
        backup = _unique_backup_path(dest)
        dest.rename(backup)
    try:
        try:
            dest.symlink_to(resolved_source)
        except OSError as error:
            if getattr(error, "winerror", None) != 1314:
                raise
            dest.hardlink_to(resolved_source)
    except BaseException:
        if backup is not None and not dest.exists() and not dest.is_symlink() and (backup.exists() or backup.is_symlink()):
            backup.rename(dest)
        raise
    if backup is not None and not isinstance(output, int):
        print(f"Backed up existing Herdr config to {backup}.", file=output)
    return True


def unlink_herdr_config(root: Path) -> bool:
    source = herdr_config_source(root)
    dest = herdr_config_path()
    if is_config_link(dest, source):
        dest.unlink()
        return True
    return False


def reload_herdr_config(herdr: str, *, timeout: int = 5) -> None:
    try:
        subprocess.run(
            [herdr, "server", "reload-config"],
            check=False,
            capture_output=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def update_herdr(herdr: str, *, output: IO[str] | int | None = None, timeout: int = 20) -> None:
    subprocess.run([herdr, "update"], check=True, stdout=output, timeout=timeout)


def ensure_herdr(
    root: Path,
    *,
    update: bool = False,
    reload_config: bool = False,
    output: IO[str] | int | None = None,
) -> None:
    herdr = find_herdr()
    installed_now = False
    if herdr is None:
        herdr = install_herdr(output=output)
        installed_now = True
    config_changed = link_herdr_config(root, output=output)
    if config_changed or reload_config:
        reload_herdr_config(herdr)
    if update and not installed_now:
        update_herdr(herdr, output=output)
