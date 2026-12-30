Reconcile `.coding/checkpoint.md` with the tree. It cannot prove acceptance. Only the manager maintains it, `decisions/` and `records/`.

Allow only `project.toml`, `sessions.toml`, `checkpoint.md`, `cfw-manager.lock`, `decisions/` (choices) and `records/` (facts) in `.coding/`. Refile other Markdown and remove extra folders without losing facts or decisions.

Checkpoint only objective, blockers, next action and paths. After audit record verdict and set human review or repair. With no objective ask for one, no placeholder.

Update `.coding/records/<slug>.md` in place. Keep Established and Updated dates. Use a Markdown table (Record content | Evidence), one fact per row including assignments, paths and verdicts. Give prerequisites, commands or numbered steps and observed results. Mark verified, historical or unverified. Flag missing evidence. Never invent it. Keep secrets and transcripts out of `.coding/`, raw output in `.tmp/`.
