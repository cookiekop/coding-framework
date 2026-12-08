import os
from pathlib import Path
import subprocess
import sys


root = Path(__file__).resolve().parents[1]
is_uninstall = sys.argv[1:2] == ["uninstall"]

if not is_uninstall:
    try:
        branch = subprocess.check_output(["git", "-C", root, "branch", "--show-current"], text=True).strip()
        if branch == "main":
            subprocess.run(["git", "-C", root, "pull", "--quiet", "--ff-only", "origin", "main"],
                           check=True, stdout=sys.stderr, timeout=20,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        else:
            print(f"Skipping cfw update on branch {branch!r}.", file=sys.stderr)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"cfw update failed, using installed checkout ({error}).", file=sys.stderr)

src_dir = str(root / "src")
if src_dir not in sys.path:
    sys.path.insert(0, src_dir)

from coding_framework.cli import main

raise SystemExit(main())
