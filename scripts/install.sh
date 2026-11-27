#!/bin/sh
set -eu

install_cfw() {
    command -v git >/dev/null && command -v uv >/dev/null || {
        echo "cfw requires Git and uv." >&2
        return 1
    }
    installer=$(mktemp "${TMPDIR:-/tmp}/cfw-install.XXXXXXXX")
    trap 'rm -f "$installer"' EXIT
    curl -fsSL https://raw.githubusercontent.com/cookiekop/coding-framework/main/scripts/install.py -o "$installer"
    uv run --no-project --python 3.11 --script "$installer"
}

install_cfw
