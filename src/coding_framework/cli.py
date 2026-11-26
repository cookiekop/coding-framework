import argparse
import shutil
import subprocess
import sys

from .adapters import COMMANDS
from .instructions import manager_prompt
from .project import Project


def run(args: argparse.Namespace) -> int:
    project = Project.discover()
    if args.command == "init":
        project.initialize(args.harness)
        print(f"Initialized {project.root} for {args.harness}. Run cfw in this pane.")
        return 0
    harness = project.harness()
    if args.command == "status":
        print(f"{project.root} [{harness}]")
        print(project.checkpoint.read_text() if project.checkpoint.exists() else "No checkpoint yet.")
        return 0
    if not shutil.which(harness):
        raise ValueError(f"{harness} is not installed or not on PATH")
    with project.manager_lock():
        return subprocess.run(COMMANDS[harness](manager_prompt(args.objective)), cwd=project.root).returncode


def main() -> int:
    parser = argparse.ArgumentParser(prog="cfw", description="Enter the project manager in this terminal.")
    parser.set_defaults(command=None)
    parser.add_argument("--objective", help="initial task for the manager")
    commands = parser.add_subparsers(dest="command")
    init = commands.add_parser("init", help="initialize this project")
    init.add_argument("--harness", choices=COMMANDS, default="codex")
    commands.add_parser("status", help="show the last manager checkpoint")
    args = parser.parse_args()
    if args.objective and args.command:
        parser.error("--objective is only for starting a manager")
    try:
        return run(args)
    except (OSError, ValueError) as error:
        print(f"cfw: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
