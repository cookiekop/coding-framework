def bootstrap_command(prompt: str, *, git_worktree: bool) -> list[str]:
    return ["agy", "--print", prompt, "--output-format", "stream-json"]


def resume_command(session_id: str, prompt: str) -> list[str]:
    return ["agy", "--conversation", session_id, "-i", prompt]


def session_id(event: dict) -> object:
    event_type = event.get("event")
    if event_type == "init":
        return event.get("conversation_id")
    if event_type == "result":
        result = event.get("result")
        if isinstance(result, dict):
            return result.get("conversation_id")
    return None


def bootstrap_error(event: dict) -> tuple[bool, str | None]:
    if event.get("event") != "result":
        return False, None
    result = event.get("result")
    if not isinstance(result, dict) or result.get("status") == "SUCCESS":
        return False, None
    message = result.get("error") or result.get("status")
    return True, message if isinstance(message, str) else None
