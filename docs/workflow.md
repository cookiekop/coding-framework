# Project workflow

Enter a project in any existing terminal pane. Run `cfw init --harness codex`
or `cfw init --harness agy` once, then `cfw`. The launcher starts the selected
native CLI at the Git root and passes it the shared [roles](../roles/) and
[workflow rules](../workflow/). Workers report to the manager. No Herdr API,
custom TUI, global instructions or project templates are involved.

Use `cfw status` from another shell to read the latest written checkpoint.
After a restart the manager uses that checkpoint and the working tree, not
a replay of chat history. Switching Herdr panes does not restart the manager.
