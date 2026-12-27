# coding-framework

Run one project manager in a Herdr pane or ordinary terminal. Tell the manager
your objective in the conversation. It plans the work and assigns Interface,
Implementation and Test specialists as needed.

## Start

Install Git and uv. The installer uses uv to obtain Python 3.11 when needed.
On macOS or Linux, run:

```sh
curl -fsSL https://raw.githubusercontent.com/cookiekop/coding-framework/main/scripts/install.sh | sh
```

On Windows, run this in PowerShell:

```powershell
Invoke-RestMethod https://raw.githubusercontent.com/cookiekop/coding-framework/main/scripts/install.ps1 | Invoke-Expression
```

The installer clones the framework into `~/.coding`, symlinks its launcher
into a standard directory already on PATH, installs Herdr if missing, and links
`scripts/herdr/config.toml` (minimal tmux-like keybindings) to Herdr's config
path, backing up any existing config file first. On Linux and macOS the launcher
link tries `~/.local/bin`, `~/bin`, and `/usr/local/bin`, plus `/opt/homebrew/bin`
on macOS. On Windows it tries `Microsoft\WinGet\Links` and
`Microsoft\WindowsApps` under `%LOCALAPPDATA%`. When Windows denies symlink
privileges, the installer creates a hard link on the same volume. Run
`cfw --help` after installation. Each installed launcher invocation attempts a
fast-forward pull from `origin/main`, continuing with a warning if an update
fails. Authenticate your chosen CLI before starting a manager. For Grok Build,
install the native `grok` CLI and sign in with an account that has Grok Build
access. For Cursor, install Cursor Agent and make `cursor-agent` available on
PATH. For Pi, install `@earendil-works/pi-coding-agent`, make `pi` available on
PATH, and authenticate it.

Run `cfw uninstall` from any directory on Windows, macOS, or Linux to
remove the `~/.coding` checkout, `cfw` launcher links, and the Herdr config link
if it points into `~/.coding` (leaving Herdr and any config backups intact).

```sh
cd path/to/project
cfw                   # start Codex in a new project
cfw --harness codex   # select Codex explicitly
cfw --harness agy     # switch to the project's Antigravity manager
cfw --harness grok    # switch to the project's Grok Build manager
cfw --harness cursor  # switch to the project's Cursor Agent manager
cfw --harness pi      # switch to the project's Pi manager
cfw                   # return to the last selected manager
cfw status            # read the checkpoint from another pane
```

Start in any ordinary folder or Git checkout. The first launch initializes the
project automatically. You can also run `cfw init` to initialize it separately.
From a subdirectory, `cfw` uses the Git root or, outside Git, the nearest
ancestor with a project manifest.

The first launch for each harness creates a manager conversation. Later launches
resume that exact conversation, even after you use the harness directly or
switch to another manager. Before the first choice, `cfw status` shows `[unset]`.
Herdr manages panes and projects; it is optional. No global or project
`AGENTS.md` is generated, replaced or required.

## How it works

The project stores the selected harness in `.coding/project.toml`, manager
conversation IDs in `.coding/sessions.toml`, the shared handoff in
`.coding/checkpoint.md`, approved design or interface decisions in
`.coding/decisions/`, and living factual records in `.coding/records/`.
One manager can run at a time per ordinary project folder or across a Git
repository and its linked worktrees.

The shared [roles](roles/) and [workflow](docs/workflow.md) define the approval,
audit and commit rules. Those are instructions to agents, not a Git or filesystem
sandbox. Native harness permissions still apply. Without native delegation the
manager must disclose the limitation rather than simulate an independent audit.

Run `uv run pytest` to exercise the CLI against disposable folders and Git repositories.

## License

This project is licensed under the source-available
[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) (`LicenseRef-MITNC-1.0`).
