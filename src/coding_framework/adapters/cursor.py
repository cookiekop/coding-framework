from pathlib import Path
import re
import shutil
import subprocess
import sys


EXECUTABLE = "cursor-agent"


def launcher() -> str:
    executable = shutil.which(EXECUTABLE)
    if executable is None:
        raise FileNotFoundError(f"{EXECUTABLE} is not installed or not on PATH")
    return executable


def resume_command(session_id: str, prompt: str) -> list[str]:
    executable = launcher()
    shim = Path(executable)
    args = ["--resume", session_id, prompt]
    if sys.platform != "win32" or shim.suffix.lower() == ".exe":
        return [executable, *args]

    # Let Cursor promote updates and select its version before forwarding the
    # prompt directly to Node. Its Windows batch shim reparses prompt text.
    version = subprocess.run(
        [executable, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        encoding="utf-8", errors="replace",
    )
    if version.returncode:
        raise OSError(f"cursor-agent --version exited with status {version.returncode}")
    bundle = shim.parent
    if not (bundle / "node.exe").is_file():
        name = version.stdout.strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
            raise OSError("cursor-agent --version returned an invalid bundle name")
        bundle = bundle / "versions" / name
    node, entry = bundle / "node.exe", bundle / "index.js"
    if not node.is_file() or not entry.is_file():
        raise FileNotFoundError(f"cannot locate Cursor Agent's bundled Node entry point in {bundle}")
    return [str(node), str(entry), *args]
