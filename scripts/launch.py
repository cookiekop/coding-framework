import os
from pathlib import Path
import subprocess
import sys
import urllib.error


root = Path(__file__).resolve().parents[1]
is_uninstall = sys.argv[1:2] == ["uninstall"]
is_help = bool({"-h", "--help"} & set(sys.argv[1:]))
head_changed = False

if not is_uninstall:
    try:
        branch = subprocess.check_output(["git", "-C", root, "branch", "--show-current"], text=True).strip()
        if branch == "main":
            before = subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip()
            subprocess.run(["git", "-C", root, "pull", "--quiet", "--ff-only", "origin", "main"],
                           check=True, stdout=sys.stderr, timeout=20,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
            after = subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip()
            head_changed = before != after
        else:
            print(f"Skipping cfw update on branch {branch!r}.", file=sys.stderr)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"cfw update failed, using installed checkout ({error}).", file=sys.stderr)

src_dir = str(root / "src")
if src_dir not in sys.path:
    sys.path.insert(0, src_dir)

if not is_uninstall and not is_help:
    try:
        from coding_framework import herdr

        herdr.ensure_herdr(root, update=True, reload_config=head_changed, output=sys.stderr)
    except (OSError, subprocess.SubprocessError, urllib.error.URLError, RuntimeError) as error:
        print(f"Herdr check/update failed, continuing ({error}).", file=sys.stderr)

from coding_framework.cli import main

raise SystemExit(main())
