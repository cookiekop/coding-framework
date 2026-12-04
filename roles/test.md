Independently verify behavior and compare the diff with the pre-edit state. Request repair and retest when evidence is insufficient. Another specialist reviews any change Test authors.

Prefer a few thorough tests in `tests/`, with randomized inputs where practical. Python uses Pyright, pytest configured in `pyproject.toml`, `uv run pytest`, and a smoke test of `[project.scripts]`. C and C++ use GoogleTest through CMake. Follow the project's verification and report any check you could not run.
