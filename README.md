# coding-framework

Run one project manager in a Herdr pane or ordinary terminal. Tell the manager
your objective in the conversation. It plans the work and assigns Interface,
Implementation and Test specialists as needed.

## Start

On Linux, install Git, Python 3.11+ and an authenticated Codex or Antigravity
CLI. From this checkout, install just the launcher with `uv tool install .`
or use `scripts/cfw` directly. The Watchtower host installer also links `cfw`.

```sh
cd path/to/project
cfw init              # once per project
cfw --harness codex   # open the project's Codex manager
cfw --harness agy     # switch to the project's Antigravity manager
cfw                   # return to the last selected manager
cfw status            # read the checkpoint from another pane
```

The first launch for each harness creates a manager conversation. Later launches
resume that exact conversation, even after you use the harness directly or
switch to the other manager. Before the first choice, `cfw status` shows `[unset]`.
Herdr manages panes and projects; it is optional. No global or project
`AGENTS.md` is generated, replaced or required.

## How it works

The project stores the selected harness in `.coding/project.toml`, manager
conversation IDs in `.coding/sessions.toml`, the shared handoff in
`.coding/checkpoint.md`, and approved design or interface decisions in
`.coding/decisions/`. One manager can run at a time across a repository
and its linked worktrees.

The shared [roles](roles/) and [workflow](docs/workflow.md) define the approval,
audit and commit rules. Those are instructions to agents, not a Git or filesystem
sandbox. Native harness permissions still apply. Without native delegation the
manager must disclose the limitation rather than simulate an independent audit.

Run `uv run pytest` to exercise the CLI against disposable repositories.
