from pathlib import Path


def manager_prompt(objective: str | None) -> str:
    package = Path(__file__).resolve().parent
    assets = package if (package / "roles").is_dir() else package.parents[1]
    sections = []
    for folder, names in (
        ("roles", ("manager", "plan", "interface", "implementation", "test")),
        ("workflow", ("delegation", "approval", "audit", "checkpoint")),
    ):
        for name in names:
            body = (assets / folder / f"{name}.md").read_text().strip()
            sections.append(f"# {name.title()}\n{body}")
    if objective:
        sections.append("Human's requested objective:\n" + objective)
    return "\n\n".join(sections)
