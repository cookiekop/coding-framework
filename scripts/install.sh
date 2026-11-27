#!/bin/sh
set -eu

install_cfw() {
    command -v git >/dev/null && command -v python3 >/dev/null || {
        echo "cfw requires Git and Python 3.11+." >&2
        return 1
    }
    installer=$(mktemp "${TMPDIR:-/tmp}/cfw-install.XXXXXXXX")
    trap 'rm -f "$installer"' EXIT
    curl -fsSL https://raw.githubusercontent.com/cookiekop/coding-framework/main/scripts/install.py -o "$installer"
    python3 "$installer"
}

install_cfw
