# Project workflow

Enter a project folder in any existing terminal pane and run `cfw`. On first
launch it initializes the project and selects Codex. Use `--harness agy` for
Antigravity, `--harness grok` for Grok Build, `--harness cursor` for Cursor Agent
or `--harness pi` for Pi.
Later launches use the harness saved in
`.coding/project.toml` unless you pass `--harness` to switch. The launcher
starts the native CLI at the Git root if present. In ordinary folders it uses
the nearest ancestor with a project manifest or initializes the current folder.
On first use, Cursor Agent creates an empty chat with `cursor-agent create-chat`.
Antigravity and Grok run a short initialization turn to obtain the conversation ID.
Pi opens interactively with `pi -e <extension> --session-id <id> -- <prompt>`
and pins the session once Pi writes its JSONL session file; subsequent launches
resume it with `pi -e <extension> --session <id> -- <prompt>`. The bundled Pi
extension auto-compacts long sessions before hitting provider message-count
limits (such as 2,048 messages). Stock Pi has no built-in native delegation
unless an extension provides it.
Codex opens interactively with a unique launch ID above the manager prompt.
CFW passes `--no-daemon` on Codex launch and resume so each pane's Codex
process holds its own rollout file descriptor directly for deterministic Ovis
Chat matching from the first turn. This restores Codex's normal full-screen
TUI; if a pane's PTY is killed mid-turn, no background daemon continues the
reply.
CFW checks the local Codex database (`state_5.sqlite` under `CODEX_HOME` or
`~/.codex`) read-only. It saves a Codex ID only when one CLI or VS Code
thread matches the launch marker and project directory. If metadata is
missing or ambiguous at exit, check the error before starting another session.
The launcher saves the ID in
`.coding/sessions.toml` and opens the interactive manager with the current
[roles](../roles/) and [workflow rules](../workflow/). Enter objectives in
that conversation. Subsequent launches resume the saved ID directly.

Older Codex conversations created through `codex exec` still resume by ID,
but Ovis Chat may not recognize them. To switch, close the manager, save the
old Codex ID privately, remove only the `codex` line from `.coding/sessions.toml`,
then run `cfw --harness codex`. This starts a separate conversation with the
project checkpoint available. To return to the old history, close the manager
and restore the saved ID.

If the native harness reports that a saved conversation is unavailable,
`cfw` keeps its ID so you can retry after restoring access. If you deleted
the conversation and want a replacement, remove only that harness's entry
from `.coding/sessions.toml` while the manager is closed, then launch it again.

Use `cfw status` from another shell to read the latest written checkpoint
(showing `[unset]` before the first harness is chosen). Each harness keeps
its own conversation history. When switching harnesses, the manager checks
the shared checkpoint against the working tree.

The checkpoint stays a short handoff: the active objective, any blockers, the next action, and paths to related files. Approved choices live in `.coding/decisions/`. Living facts, evidence summaries, and audit verdicts live in `.coding/records/` as slug-named Markdown files that the manager updates in place. The establish date and updated date stay inside each record. When a session starts or resumes, the manager reads every gitignored path and cleans it. `.coding/` is organized into that layout. Useful files stay, including caches such as `__pycache__/`, `.pytest_cache/`, `*.egg-info/`, and `.venv/`. Files that might still be useful move to `.tmp/archive/`, and only absolutely useless files are deleted.

The manager plans the work and gives each specialist its role instructions
and relevant history. When the harness isolates a worker, the manager includes
the requirements, decisions and prior attempts it needs in the assignment.
The manager selects the model and reasoning effort for each task using the
controls the harness exposes. Test independently audits the final changes.
