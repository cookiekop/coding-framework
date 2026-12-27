import argparse
from pathlib import Path
import shutil
import subprocess
import sys

from .adapters import HARNESSES, cursor
from .instructions import manager_prompt
from .project import Project
from .session import bootstrap, start_codex, start_pi


def run(args: argparse.Namespace) -> int:
    if args.command == "uninstall":
        script = Path.home() / ".coding" / "scripts" / "uninstall.py"
        if not script.is_file():
            raise ValueError(f"no cfw uninstaller found at {script}")
        return subprocess.run([sys.executable, script]).returncode
    project = Project.discover()
    if args.command == "init":
        project.initialize()
        print(f"Initialized {project.root}. Run cfw in this pane.")
        return 0
    if args.command == "status":
        stored = project.harness()
        print(f"{project.root} [{stored or 'unset'}]")
        print(project.checkpoint.read_text() if project.checkpoint.exists() else "No checkpoint yet.")
        return 0
    project.initialize(exist_ok=True)
    with project.manager_lock():
        stored = project.harness()
        harness = args.harness or stored or "codex"
        executable = cursor.EXECUTABLE if harness == "cursor" else harness
        if not shutil.which(executable):
            raise ValueError(f"{executable} is not installed or not on PATH")
        prompt = manager_prompt()
        session_id = project.session_ids().get(harness)
        if harness == "codex" and session_id is None:
            def pin_codex(value: str) -> None:
                project.pin_session("codex", value)
                if stored != "codex":
                    project.set_harness("codex")

            return start_codex(project.root, prompt, pin_codex)
        if harness == "pi" and session_id is None:
            def pin_pi(value: str) -> None:
                project.pin_session("pi", value)
                if stored != "pi":
                    project.set_harness("pi")

            return start_pi(project.root, prompt, pin_pi)
        if session_id is None:
            returncode, session_id = bootstrap(
                harness, project.root, lambda value: project.pin_session(harness, value),
                git_worktree=project.git_worktree,
            )
            if returncode:
                return returncode
            if session_id is None:
                raise ValueError(f"{harness} did not report a valid session ID during bootstrap")

        previous = project.set_harness(harness) if harness != stored else None
        try:
            command = HARNESSES[harness].resume_command(session_id, prompt)
            return subprocess.run(command, cwd=project.root).returncode
        except OSError:
            if previous is not None:
                project.write_manifest_bytes(previous)
            raise


def main() -> int:
    parser = argparse.ArgumentParser(prog="cfw", description="Enter the project manager in this terminal.")
    parser.set_defaults(command=None)
    parser.add_argument("--harness", choices=HARNESSES, default=None, help="harness to run for this session")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("init", help="initialize this project")
    commands.add_parser("status", help="show the last manager checkpoint")
    commands.add_parser("uninstall", help="remove the ~/.coding installation and its launcher links")
    args = parser.parse_args()
    if args.harness and args.command:
        parser.error("--harness is only for starting a manager")
    try:
        return run(args)
    except (OSError, ValueError) as error:
        print(f"cfw: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
