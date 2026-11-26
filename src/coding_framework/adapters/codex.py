def bootstrap_command(prompt: str) -> list[str]:
    return ["codex", "exec", "--json", prompt]


def resume_command(session_id: str, prompt: str) -> list[str]:
    return ["codex", "resume", session_id, prompt]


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
