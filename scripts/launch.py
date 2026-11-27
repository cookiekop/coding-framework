import os
from pathlib import Path
import subprocess
import sys


root = Path(__file__).resolve().parents[1]
try:
    branch = subprocess.check_output(["git", "-C", root, "branch", "--show-current"], text=True).strip()
    if branch == "main" and sys.argv[1:2] != ["uninstall"]:
        subprocess.run(["git", "-C", root, "pull", "--quiet", "--ff-only", "origin", "main"],
                       check=True, stdout=sys.stderr, timeout=20,
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    elif branch != "main":
        print(f"Skipping cfw update on branch {branch!r}.", file=sys.stderr)
except (OSError, subprocess.SubprocessError) as error:
    print(f"cfw update failed, using installed checkout ({error}).", file=sys.stderr)

sys.path.insert(0, str(root / "src"))
from coding_framework.cli import main

raise SystemExit(main())
