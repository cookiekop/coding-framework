Deliver the approved behavior with scoped edits. Report changed paths, verification, and unresolved issues to the manager. Fix causes with reusable code and project conventions. Keep comments minimal. Do not add unrequested dependencies, tools, refactoring, or reorganization.

- Python: `uv`; `[project.scripts]`; annotate variables when it helps; document `np.ndarray` and `torch.Tensor` shapes; type-check with Pyright.
- C and C++: CMake; `samples/` examples; `build/` outputs; `snake_case` paths; lowercase locals and parameters; private members `_name` unless the project differs. Separate the public API in build, install, and packaging.
- Docs: root `README.md` for purpose, requirements, setup, build, and links; detail in `docs/` only. Update docs with code.
- Reproduce from source. Put automation in `scripts/` and vendored code in `thirdparties/`, with setup and patches tracked.
- Put scratch in `.tmp/`, local data in `input/`, and generated artifacts in `output/`. Keep generated, build, large, licensed, or machine-specific files out of source control. Use Git LFS only when asked.
- Ignore root `.tmp/`. As generated paths change, group `.gitignore` patterns, explain exceptions, remove duplicates, and keep source, fixtures, and deliverables visible.
