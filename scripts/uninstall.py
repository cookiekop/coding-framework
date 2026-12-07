"""Remove a cfw installation and its executable links."""

import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

src_dir = str(Path(__file__).resolve().parents[1] / "src")
if src_dir not in sys.path:
    sys.path.insert(0, src_dir)

from coding_framework.herdr import unlink_herdr_config
from install import BIN, REPO, ROOT, is_launcher_link, link_directories


def retry_readonly(function, path, error):
    if os.name != "nt" or not isinstance(error[1], PermissionError):
        raise error[1]
    os.chmod(path, stat.S_IWRITE)
    function(path)


def uninstall():
    if ROOT.is_symlink() or ROOT.resolve() != ROOT.parent.resolve() / ROOT.name:
        sys.exit(f"Expected an installation directory at {ROOT}.")
    launcher = BIN / ("cfw.cmd" if os.name == "nt" else "cfw")
    if ROOT.exists():
        if not (ROOT / ".git").is_dir():
            sys.exit(f"Unrecognized installation at {ROOT}.")
        origin = subprocess.check_output(["git", "-C", ROOT, "config", "--get", "remote.origin.url"], text=True)
        if origin.strip() != REPO:
            sys.exit(f"Unexpected origin at {ROOT}.")
        status = subprocess.check_output(
            ["git", "-C", ROOT, "status", "--porcelain", "--untracked-files=all",
             "--", ".", f":(exclude)bin/{launcher.name}"], text=True)
        if status.strip():
            sys.exit(f"Save local changes in {ROOT} before uninstalling.")
    for directory in link_directories():
        link = directory / launcher.name
        if is_launcher_link(link, launcher):
            link.unlink()
    unlink_herdr_config(ROOT)
    if ROOT.exists():
        shutil.rmtree(ROOT, onerror=retry_readonly)
    print("cfw uninstalled.")


if __name__ == "__main__":
    uninstall()
