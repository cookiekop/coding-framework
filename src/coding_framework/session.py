import json
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TypeGuard
from uuid import UUID, uuid4

from .adapters import agy, codex, cursor, grok, pi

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

    adapter = {"agy": agy, "grok": grok}[harness]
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


def start_codex(root: Path, prompt: str, pin: Callable[[str], None]) -> int:
    marker = f"CFW launch ID {uuid4()}"
    with subprocess.Popen(codex.start_command(marker, prompt), cwd=root) as process:
        try:
            while True:
                finished = process.poll() is not None
                try:
                    candidate = codex.interactive_id(root, marker)
                except sqlite3.Error as error:
                    if finished:
                        raise ValueError(f"cannot read Codex session metadata: {error}") from error
                    candidate = None
                if valid_session_id(candidate):
                    pin(candidate)
                    return process.wait()
                if finished:
                    print("cfw: no unique interactive Codex session found. Session ID unchanged.", file=sys.stderr)
                    return process.returncode or 1
                try:
                    process.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    pass
        except BaseException:
            if process.poll() is None:
                process.terminate()
            raise


def start_pi(root: Path, prompt: str, pin: Callable[[str], None]) -> int:
    session_id = str(uuid4())
    with subprocess.Popen(pi.start_command(session_id, prompt), cwd=root) as process:
        try:
            while True:
                finished = process.poll() is not None
                if pi.has_persisted_session(root, session_id):
                    pin(session_id)
                    return process.wait()
                if finished:
                    print("cfw: no persisted Pi session found. Session ID unchanged.", file=sys.stderr)
                    return process.returncode or 1
                try:
                    process.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    pass
        except BaseException:
            if process.poll() is None:
                process.terminate()
            raise
