import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TypeGuard
from uuid import UUID

from .adapters import HARNESSES, cursor

BOOTSTRAP_PROMPT = "Reply only with Ready. Do not use tools or take any other action."


def valid_session_id(value: object) -> TypeGuard[str]:
    if not isinstance(value, str) or len(value) != 36:
        return False
    try:
        return str(UUID(value)) == value.lower()
    except ValueError:
        return False


def bootstrap(
    harness: str, root: Path, pin: Callable[[str], None], *, git_worktree: bool
) -> tuple[int, str | None]:
    if harness == "cursor":
        result = subprocess.run(
            [cursor.launcher(), "create-chat"], cwd=root, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, encoding="utf-8", errors="replace",
        )
        if result.returncode:
            print("cfw: cursor-agent create-chat failed.", file=sys.stderr)
            return result.returncode, None
        chat_id = result.stdout.strip()
        if valid_session_id(chat_id):
            pin(chat_id)
            return 0, chat_id
        return 0, None

    adapter = HARNESSES[harness]
    session_id = None
    diagnostic = None
    failed = False
    with subprocess.Popen(
        adapter.bootstrap_command(BOOTSTRAP_PROMPT, git_worktree=git_worktree),
        cwd=root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    ) as process:
        try:
            assert process.stdout is not None
            for line in process.stdout:
                try:
                    event = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if not isinstance(event, dict):
                    continue
                if session_id is None:
                    candidate = adapter.session_id(event)
                    if valid_session_id(candidate):
                        pin(candidate)
                        session_id = candidate
                terminal_error, message = adapter.bootstrap_error(event)
                failed = failed or terminal_error
                diagnostic = message or diagnostic
            returncode = process.wait()
        except BaseException:
            process.kill()
            process.wait()
            raise
    if returncode or failed:
        print(f"cfw: {harness} manager session bootstrap failed.", file=sys.stderr)
        if diagnostic:
            print(diagnostic, file=sys.stderr)
        if session_id:
            print(f"Retry the pinned session with cfw --harness {harness}.", file=sys.stderr)
        return returncode or 1, session_id
    return 0, session_id
