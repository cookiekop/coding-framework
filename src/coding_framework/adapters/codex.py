from contextlib import closing
import os
import sqlite3
from pathlib import Path
import shutil
import sys


def _executable() -> list[str]:
    if sys.platform == "linux":
        return ["codex", "--no-alt-screen"]
    if sys.platform != "win32":
        return ["codex"]
    command = shutil.which("codex")
    if command is None:
        raise FileNotFoundError("codex is not installed or not on PATH")
    shim = Path(command)
    if shim.suffix.lower() == ".cmd":
        # Invoke npm's entry point directly so cmd.exe never parses the manager prompt.
        entry = shim.parent / "node_modules/@openai/codex/bin/codex.js"
        if entry.is_file():
            node = shim.with_name("node.exe")
            return [str(node) if node.is_file() else "node", str(entry)]
    return [command]


def resume_command(session_id: str, prompt: str) -> list[str]:
    return [*_executable(), "resume", session_id, prompt]


def start_command(marker: str, prompt: str) -> list[str]:
    return [*_executable(), f"{marker}\n\n{prompt}"]


def interactive_id(root: Path, marker: str) -> str | None:
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    database = home / "state_5.sqlite"
    if not database.is_file():
        return None
    with closing(sqlite3.connect(database.absolute().as_uri() + "?mode=ro", uri=True, timeout=0.2)) as db:
        rows = db.execute(
            "SELECT id, cwd FROM threads WHERE source IN ('cli', 'vscode') "
            "AND instr(first_user_message, ?) = 1 LIMIT 2",
            (marker + "\n",),
        ).fetchall()
    if len(rows) == 1 and Path(rows[0][1]) == root:
        return rows[0][0]
    return None
