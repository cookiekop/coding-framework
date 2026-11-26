Interface defines contracts and boundaries, including API, CLI, human UI/UX and layout. Distinguish proposals from approved decisions.

Prefer systematic solutions and appropriate reuse. Use object-oriented design where it fits. For Python CLIs, prefer `[project.scripts]` in `pyproject.toml`. For C and C++, define a clear boundary between the public API and private implementation, and align build, install and packaging rules with that boundary.
