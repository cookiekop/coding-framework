import fcntl
import os
import subprocess
from pathlib import Path

import pytest


CLI = Path(__file__).resolve().parents[1] / "scripts/cfw"


def invoke(directory, *args, **env):
    return subprocess.run([CLI, *args], cwd=directory, env={**os.environ, **env},
                          capture_output=True, text=True, timeout=10)


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


@pytest.mark.parametrize("harness,expected", [("codex", "1"), ("agy", "2 -i")])
def test_manager_launch_and_handoff(repo, harness, expected):
    nested = repo / "component"
    nested.mkdir()
    (repo / "AGENTS.md").write_text("project rules")
    fake = nested / harness
    fake.write_text('#!/bin/sh\npwd\necho "$#"\n'
                    'if [ "$#" = 2 ]; then echo "$1"; shift; fi\nprintf "%s" "$1"\nexit 17\n')
    fake.chmod(0o755)
    path = f"{nested}:{os.environ['PATH']}"
    assert invoke(nested, "init", "--harness", harness).returncode == 0
    assert invoke(nested, "init").returncode != 0
    assert "No checkpoint yet" in invoke(repo, "status").stdout
    run = invoke(nested, "--objective", "sample task", PATH=path)
    assert run.returncode == 17
    lines = run.stdout.splitlines()
    assert lines[:1 + len(expected.split())] == [str(repo), *expected.split()]
    for heading in ("Manager", "Plan", "Test", "Interface", "Implementation",
                    "Approval", "Audit", "Checkpoint", "Delegation"):
        assert f"# {heading}\n" in run.stdout
    assert run.stdout.endswith("Human's requested objective:\nsample task")
    assert (repo / "AGENTS.md").read_text() == "project rules"
    (repo / ".coding/checkpoint.md").write_text("Awaiting human review")
    assert "Awaiting human review" in invoke(nested, "status").stdout


def test_exclusive_session(repo):
    assert invoke(repo, "init").returncode == 0
    fake = repo / "codex"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    path = f"{repo}:{os.environ['PATH']}"
    with (repo / ".git/cfw-manager.lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        assert "already active" in invoke(repo, PATH=path).stderr
    assert invoke(repo, PATH=path).returncode == 0


def test_refuse_symlinked_state_and_removed_open(repo):
    assert invoke(repo, "open").returncode == 2
    state = repo / ".coding"
    state.symlink_to(repo / ".git")
    assert "symlink" in invoke(repo, "init").stderr
    assert not (repo / ".git/project.toml").exists()
