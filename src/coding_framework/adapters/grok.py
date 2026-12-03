def bootstrap_command(prompt: str, *, git_worktree: bool) -> list[str]:
    return ["grok", "-p", prompt, "--output-format", "stream-json"]


def resume_command(session_id: str, prompt: str) -> list[str]:
    return ["grok", "--resume", session_id, prompt]


def session_id(event: dict) -> object:
    if event.get("type") == "system" and event.get("subtype") == "init":
        return event.get("session_id")
    return None


def bootstrap_error(event: dict) -> tuple[bool, str | None]:
    if event.get("type") != "result":
        return False, None
    if event.get("is_error") is True or event.get("subtype") != "success":
        message = event.get("result")
        return True, message if isinstance(message, str) else None
    return False, None
