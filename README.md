# coding-framework

Run one project manager in a Herdr pane or ordinary terminal. The manager uses
the selected harness's native agents for Plan, Interface, Implementation and Test.
You talk to the manager; it assigns only the roles the objective needs.

## Start

On Linux, install Git, Python 3.11+ and an authenticated Codex or Antigravity
CLI. From this checkout, install just the launcher with `uv tool install .`
or use `scripts/cfw` directly. The Watchtower host installer also links `cfw`.

```sh
cd path/to/project
cfw init --harness codex     # or agy; once per project
cfw --objective "Fix the failing parser test"
cfw status                  # inspect the checkpoint from another pane
```

Run `cfw` again to open a new manager session using the saved checkpoint.
Herdr manages panes and projects; it is optional. No global or project
`AGENTS.md` is generated, replaced or required.

## How it works

The project stores its harness in `.coding/project.toml` and the manager's
handoff in `.coding/checkpoint.md`. The launcher prevents two managed sessions
in one repository, including linked worktrees. Ordinary harness sessions are
unaffected. Roles are assignments, not four permanently running processes.

The shared [roles](roles/) and [workflow](docs/workflow.md) define the approval,
audit and commit rules. Those are instructions to agents, not a Git or filesystem
sandbox. Native harness permissions still apply. Without native delegation the
manager must disclose the limitation rather than simulate an independent audit.

Run `uv run pytest` to exercise the CLI against disposable repositories.
