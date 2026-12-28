import json
import os
from pathlib import Path
import re
import shutil
import sys


AUTO_COMPACT_EXTENSION = Path(__file__).resolve().with_name("pi_auto_compact.js")


def _executable() -> list[str]:
    if sys.platform != "win32":
        return ["pi"]
    command = shutil.which("pi")
    if command is None:
        raise FileNotFoundError("pi is not installed or not on PATH")
    shim = Path(command)
    if shim.suffix.lower() == ".cmd":
        # Invoke npm's entry point directly so cmd.exe never parses the manager prompt.
        for relative in (
            "node_modules/@earendil-works/pi-coding-agent/dist/bundle/cli.js",
            "node_modules/@mariozechner/pi-coding-agent/dist/cli.js",
        ):
            entry = shim.parent / relative
            if entry.is_file():
                node = shim.with_name("node.exe")
                return [str(node) if node.is_file() else "node", str(entry)]
    return [command]


def start_command(session_id: str, prompt: str) -> list[str]:
    return [*_executable(), "-e", str(AUTO_COMPACT_EXTENSION), "--session-id", session_id, "--", prompt]


def resume_command(session_id: str, prompt: str) -> list[str]:
    return [*_executable(), "-e", str(AUTO_COMPACT_EXTENSION), "--session", session_id, "--", prompt]


def _resolve_dir(raw: str, base: Path) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = base / path
    return path.resolve()


def _read_session_dir_setting(path: Path) -> tuple[bool, str | None]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return False, None
    if not isinstance(data, dict) or "sessionDir" not in data:
        return False, None
    value = data["sessionDir"]
    if isinstance(value, str) and value.strip():
        return True, value
    return True, None


def _session_dir(root: Path) -> tuple[Path, bool]:
    resolved_root = root.resolve()
    env_agent_dir = os.environ.get("PI_CODING_AGENT_DIR")
    if env_agent_dir and env_agent_dir.strip():
        agent_dir = _resolve_dir(env_agent_dir, resolved_root)
    else:
        agent_dir = (Path.home() / ".pi" / "agent").resolve()

    encoded = re.sub(r"[/\\:]", "-", re.sub(r"^[/\\]", "", str(resolved_root)))
    default_dir = (agent_dir / "sessions" / f"--{encoded}--").resolve()

    env_session_dir = os.environ.get("PI_CODING_AGENT_SESSION_DIR")
    if env_session_dir and env_session_dir.strip():
        explicit = _resolve_dir(env_session_dir, resolved_root)
        return explicit, explicit != default_dir

    for settings_path in (resolved_root / ".pi" / "settings.json", agent_dir / "settings.json"):
        present, setting = _read_session_dir_setting(settings_path)
        if present:
            if setting is None:
                return default_dir, False
            explicit = _resolve_dir(setting, resolved_root)
            return explicit, explicit != default_dir

    return default_dir, False


def _read_session_header(path: Path) -> dict[str, object] | None:
    try:
        with path.open("r", encoding="utf-8") as stream:
            for line in stream:
                stripped = line.strip()
                if not stripped:
                    continue
                header = json.loads(stripped)
                return header if isinstance(header, dict) else None
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None
    return None


def has_persisted_session(root: Path, session_id: str) -> bool:
    session_dir, filter_cwd = _session_dir(root)
    if not session_dir.is_dir():
        return False
    try:
        candidates = [entry for entry in session_dir.iterdir() if entry.name.endswith(".jsonl")]
    except OSError:
        return False
    suffix = f"_{session_id}.jsonl"
    candidates.sort(key=lambda entry: not entry.name.endswith(suffix))
    resolved_root = root.resolve()
    for path in candidates:
        header = _read_session_header(path)
        if header is None:
            continue
        if header.get("type") != "session" or header.get("id") != session_id:
            continue
        if filter_cwd:
            cwd = header.get("cwd")
            if not isinstance(cwd, str) or not cwd:
                continue
            try:
                if Path(cwd).resolve() != resolved_root:
                    continue
            except OSError:
                continue
        return True
    return False
