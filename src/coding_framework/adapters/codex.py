from pathlib import Path
import shutil
import sys


def _executable() -> list[str]:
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


def bootstrap_command(prompt: str, *, git_worktree: bool) -> list[str]:
    flags = [] if git_worktree else ["--skip-git-repo-check"]
    return [*_executable(), "exec", "--json", *flags, prompt]


def resume_command(session_id: str, prompt: str) -> list[str]:
    return [*_executable(), "resume", session_id, prompt]


def session_id(event: dict) -> object:
    if event.get("type") == "thread.started":
        return event.get("thread_id")
    return None


def bootstrap_error(event: dict) -> tuple[bool, str | None]:
    event_type = event.get("type")
    if event_type == "turn.failed":
        error = event.get("error")
        message = error.get("message") if isinstance(error, dict) else None
        return True, message if isinstance(message, str) else None
    if event_type == "error":
        message = event.get("message")
        return False, message if isinstance(message, str) else None
    return False, None
