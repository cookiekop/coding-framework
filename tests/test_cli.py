import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from coding_framework.adapters import codex, cursor, pi
from coding_framework.cli import main
from coding_framework.instructions import manager_prompt
from coding_framework.session import BOOTSTRAP_PROMPT, valid_session_id

if os.name == "posix":
    import fcntl


FRAMEWORK_ROOT = Path(__file__).resolve().parents[1]
CLI = FRAMEWORK_ROOT / "scripts/cfw"
REQUIRED_TOOLS = ("bash", "dirname", "realpath", "python3", "git", "sh")
SESSION_IDS = {
    "codex": "11111111-1111-4111-8111-111111111111",
    "agy": "22222222-2222-4222-8222-222222222222",
}
NATIVE_SESSION_ID = "44444444-4444-4444-8444-444444444444"
SECOND_PROJECT_ID = "33333333-3333-4333-8333-333333333333"


def invoke(directory, *args, **env):
    base_env = {key: value for key, value in os.environ.items() if key != "PI_CODING_AGENT_SESSION_DIR"}
    bin_path = Path(env.get("PATH", "."))
    return subprocess.run(
        [CLI, *args],
        cwd=directory,
        env={
            **base_env,
            "CODEX_HOME": str(bin_path / "codex-home"),
            "PI_CODING_AGENT_DIR": str(bin_path / "pi-agent"),
            **env,
        },
        capture_output=True,
        text=True,
        timeout=10,
    )


def make_path(bin_dir: Path, **fakes: str) -> str:
    if os.name != "posix":
        pytest.skip("this launcher fixture requires POSIX scripts and file locking")
    bin_dir.mkdir(exist_ok=True)
    for tool in REQUIRED_TOOLS:
        target = shutil.which(tool)
        assert target is not None, f"missing required tool: {tool}"
        link = bin_dir / tool
        if not link.exists():
            link.symlink_to(target)
    for name, content in fakes.items():
        script = bin_dir / name
        script.write_text(content)
        script.chmod(0o755)
    return str(bin_dir)


def fake_harness(log: Path, message="", status=0) -> str:
    return f'''#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

harness = Path(sys.argv[0]).name
args = sys.argv[1:]
with Path({str(log)!r}).open("a") as stream:
    stream.write(json.dumps([harness, str(Path.cwd()), args]) + "\\n")
if harness == "codex" and args[:1] == ["--no-daemon"]:
    args = args[1:]
bootstrap = harness == "codex" and args[:1] != ["resume"]
if bootstrap or "--print" in args:
    failure = os.environ.get("CFW_TEST_BOOTSTRAP_FAILURE")
    if failure == "before_id":
        sys.exit(24)
    if failure == "missing_id":
        sys.exit(0)
    session_id = os.environ.get("CFW_TEST_SESSION_ID", {SESSION_IDS!r}[harness])
    if bootstrap:
        import sqlite3
        home = Path(os.environ["CODEX_HOME"])
        home.mkdir(exist_ok=True)
        with sqlite3.connect(home / "state_5.sqlite") as db:
            db.execute("CREATE TABLE IF NOT EXISTS threads(id, cwd, source, first_user_message)")
            rows = [(session_id, str(Path.cwd()), "vscode", args[0]),
                    ("{SECOND_PROJECT_ID}", str(Path.cwd()), "cli", "other prompt")]
            if failure == "ambiguous":
                rows.append(("{SECOND_PROJECT_ID}", str(Path.cwd()), "cli", args[0]))
            db.executemany("INSERT INTO threads VALUES (?, ?, ?, ?)", rows)
    else:
        print(json.dumps({{"event": "init", "conversation_id": session_id, "init": {{}}}}))
    if failure == "after_id":
        sys.exit(24)
if bootstrap or "--print" not in args:
    if not bootstrap and os.environ.get("CFW_TEST_RESUME_FAILURE"):
        print("conversation not found", file=sys.stderr)
        sys.exit(25)
    if {bool(message)!r}:
        print({message!r})
    sys.exit({status!r})
'''


def calls(log):
    return [json.loads(line) for line in log.read_text().splitlines()]


def assert_bootstrap(call, harness, repo):
    name, cwd, args = call
    assert (name, cwd) == (harness, str(repo))
    if harness == "codex":
        assert args[:-1] == ["--no-daemon"]
        assert args[-1].startswith("CFW launch ID ")
        assert args[-1].endswith("\n\n" + manager_prompt())
        return
    else:
        assert "--print" in args
        assert args[args.index("--output-format") + 1] == "stream-json"
    assert all("# Manager" not in arg for arg in args)


def assert_resume(call, harness, repo, session_id):
    name, cwd, args = call
    assert (name, cwd) == (harness, str(repo))
    expected = ["--no-daemon", "resume", session_id] if harness == "codex" else ["--conversation", session_id, "-i"]
    assert args[:-1] == expected
    return args[-1]


def session_pins(repo):
    return tomllib.loads((repo / ".coding/sessions.toml").read_text())


@pytest.fixture
def repo(tmp_path):
    project = tmp_path / "repo"
    project.mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    return project


def test_manager_prompt_keeps_required_rules_and_stays_compact():
    prompt = manager_prompt()
    assert len(prompt) <= 6000
    for phrase in (
        "read every gitignored path",
        "__pycache__",
        ".tmp/archive/",
        "Delete only files that are absolutely useless",
        ".coding/records/",
        "Record content | Evidence",
        "one fact per row",
        "commands or numbered steps and observed results",
        "Do not follow or delete a gitignored symlink",
        "independent Test specialist",
        "propose only; implement only after explicit human approval",
        "Never bypass native approval",
        "While background tasks run, report progress regularly to the human; clean them up when finished",
    ):
        assert phrase in prompt


@pytest.mark.parametrize("harness,args", [("codex", ()), ("agy", ("--harness", "agy"))])
def test_first_launch_in_plain_folder_and_nested_resume(tmp_path, harness, args):
    folder = tmp_path / "ordinary folder"
    nested = folder / "nested"
    nested.mkdir(parents=True)
    log = tmp_path / "calls.jsonl"
    path = make_path(tmp_path / "bin", **{harness: fake_harness(log)})
    (tmp_path / "bin/git").unlink()

    assert invoke(folder, "status", PATH=path).returncode == 1
    assert not (folder / ".coding").exists()
    assert invoke(folder, *args, PATH=path).returncode == 0
    assert invoke(nested, PATH=path).returncode == 0
    bootstrap, *middle, reuse = calls(log)
    resume = reuse if harness == "codex" else middle[0]
    assert_bootstrap(bootstrap, harness, folder)
    assert len(middle) == int(harness != "codex")
    assert_resume(resume, harness, folder, SESSION_IDS[harness])
    assert reuse == resume
    assert not (folder / ".git").exists()
    assert not (nested / ".coding").exists()
    assert f"{folder} [{harness}]" in invoke(nested, "status", PATH=path).stdout
    with (folder / ".coding/cfw-manager.lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        assert "already active" in invoke(nested, PATH=path).stderr


def test_init_empty_manifest_unset_status_and_reinit_refused(repo, tmp_path):
    path = make_path(tmp_path / "bin", codex=fake_harness(tmp_path / "calls.jsonl"))
    init = invoke(repo, "init", PATH=path)
    assert init.returncode == 0
    assert "Run cfw" in init.stdout
    manifest = repo / ".coding/project.toml"
    assert manifest.read_text() == ""

    reinit = invoke(repo, "init", PATH=path)
    assert reinit.returncode == 1
    assert "already initialized" in reinit.stderr
    assert manifest.read_text() == ""

    status = invoke(repo, "status", PATH=path)
    assert status.returncode == 0
    assert f"{repo} [unset]" in status.stdout
    assert "No checkpoint yet." in status.stdout

    bare = invoke(repo, PATH=path)
    assert bare.returncode == 0
    assert manifest.read_text() == 'harness = "codex"\n'

    reinit_after = invoke(repo, "init", PATH=path)
    assert reinit_after.returncode == 1
    assert "already initialized" in reinit_after.stderr
    assert manifest.read_text() == 'harness = "codex"\n'


@pytest.mark.parametrize("harness", SESSION_IDS)
def test_manager_launch_and_handoff(repo, tmp_path, harness):
    nested = repo / "component"
    nested.mkdir()
    (repo / "AGENTS.md").write_text("project rules")
    log = tmp_path / "calls.jsonl"
    path = make_path(tmp_path / "bin", **{harness: fake_harness(log, status=17)})

    assert invoke(nested, "init", PATH=path).returncode == 0
    assert invoke(nested, "init", PATH=path).returncode == 1
    status = invoke(repo, "status", PATH=path)
    assert f"{repo} [unset]" in status.stdout
    assert "No checkpoint yet." in status.stdout

    run = invoke(nested, "--harness", harness, PATH=path)
    assert run.returncode == 17
    bootstrap, *extra = calls(log)
    assert_bootstrap(bootstrap, harness, repo)
    prompt = bootstrap[2][-1] if harness == "codex" else assert_resume(extra[0], harness, repo, SESSION_IDS[harness])
    assert session_pins(repo) == {harness: SESSION_IDS[harness]}
    for folder, names in (
        ("roles", ("manager", "test", "interface", "implementation")),
        ("workflow", ("approval", "audit", "checkpoint", "delegation")),
    ):
        for name in names:
            body = (FRAMEWORK_ROOT / folder / f"{name}.md").read_text().strip()
            assert body
            assert f"# {name.title()}\n{body}" in prompt
    assert "# Plan" not in prompt.splitlines()
    assert "Use native subagents." in prompt
    assert ".coding/records/" in prompt
    assert "read every gitignored path" in prompt
    assert "__pycache__" in prompt
    assert "Delete only files that are absolutely useless" in prompt
    assert ".tmp/archive/" in prompt
    assert "Human's requested objective:" not in prompt
    assert (repo / "AGENTS.md").read_text() == "project rules"
    assert (repo / ".coding/project.toml").read_text() == f'harness = "{harness}"\n'

    (repo / ".coding/checkpoint.md").write_text("Awaiting human review")
    status_after = invoke(nested, "status", PATH=path)
    assert f"{repo} [{harness}]" in status_after.stdout
    assert "Awaiting human review" in status_after.stdout

    reuse = invoke(nested, PATH=path)
    assert reuse.returncode == 17
    assert len(calls(log)) == (2 if harness == "codex" else 3)
    assert assert_resume(calls(log)[-1], harness, repo, SESSION_IDS[harness]) == manager_prompt()


def test_switch_harness_updates_manifest_and_preserves_checkpoint(repo, tmp_path):
    log = tmp_path / "calls.jsonl"
    path = make_path(
        tmp_path / "bin",
        codex=fake_harness(log, "ran:codex"),
        agy=fake_harness(log, "ran:agy"),
    )
    assert invoke(repo, "init", PATH=path).returncode == 0

    first = invoke(repo, "--harness", "codex", PATH=path)
    assert first.returncode == 0
    assert first.stdout.strip() == "ran:codex"
    assert (repo / ".coding/project.toml").read_text() == 'harness = "codex"\n'

    (repo / ".coding/checkpoint.md").write_text("In progress handoff")

    switched = invoke(repo, "--harness", "agy", PATH=path)
    assert switched.returncode == 0
    assert switched.stdout.strip() == "ran:agy"
    assert (repo / ".coding/project.toml").read_text() == 'harness = "agy"\n'
    assert (repo / ".coding/checkpoint.md").read_text() == "In progress handoff"

    status = invoke(repo, "status", PATH=path)
    assert f"{repo} [agy]" in status.stdout
    assert "In progress handoff" in status.stdout

    reused = invoke(repo, PATH=path)
    assert reused.returncode == 0
    assert reused.stdout.strip() == "ran:agy"

    switched_back = invoke(repo, "--harness", "codex", PATH=path)
    assert switched_back.returncode == 0
    assert switched_back.stdout.strip() == "ran:codex"
    assert (repo / ".coding/project.toml").read_text() == 'harness = "codex"\n'
    assert (repo / ".coding/checkpoint.md").read_text() == "In progress handoff"

    codex_bootstrap, agy_bootstrap, agy_resume, agy_reuse, codex_reuse = calls(log)
    assert_bootstrap(codex_bootstrap, "codex", repo)
    assert_bootstrap(agy_bootstrap, "agy", repo)
    assert_resume(codex_reuse, "codex", repo, SESSION_IDS["codex"])
    assert_resume(agy_resume, "agy", repo, SESSION_IDS["agy"])
    assert agy_reuse == agy_resume
    assert session_pins(repo) == SESSION_IDS


def test_projects_pin_separate_sessions(repo, tmp_path):
    log = tmp_path / "calls.jsonl"
    path = make_path(tmp_path / "bin", codex=fake_harness(log))
    second_repo = tmp_path / "second"
    subprocess.run(["git", "init", "-q", str(second_repo)], check=True)

    for project, session_id in ((repo, SESSION_IDS["codex"]), (second_repo, SECOND_PROJECT_ID)):
        assert invoke(project, "init", PATH=path).returncode == 0
        assert invoke(project, "--harness", "codex", PATH=path, CFW_TEST_SESSION_ID=session_id).returncode == 0
        assert session_pins(project) == {"codex": session_id}

    assert invoke(repo, PATH=path).returncode == 0
    first_bootstrap, second_bootstrap, first_reuse = calls(log)
    assert_bootstrap(first_bootstrap, "codex", repo)
    assert_resume(first_reuse, "codex", repo, SESSION_IDS["codex"])
    assert_bootstrap(second_bootstrap, "codex", second_repo)
    assert first_bootstrap[2] != second_bootstrap[2]


@pytest.mark.parametrize("failure", ["before_id", "missing_id", "invalid_id", "ambiguous", "after_id"])
def test_codex_first_launch_failure_preserves_only_verified_id(repo, tmp_path, failure):
    log = tmp_path / "calls.jsonl"
    path = make_path(tmp_path / "bin", codex=fake_harness(log))
    assert invoke(repo, "init", PATH=path).returncode == 0

    failure_env = (
        {"CFW_TEST_SESSION_ID": "not-a-uuid"}
        if failure == "invalid_id"
        else {"CFW_TEST_BOOTSTRAP_FAILURE": failure}
    )
    result = invoke(repo, "--harness", "codex", PATH=path, **failure_env)
    assert result.returncode != 0
    (bootstrap,) = calls(log)
    assert_bootstrap(bootstrap, "codex", repo)

    if failure == "after_id":
        assert session_pins(repo) == {"codex": SESSION_IDS["codex"]}
        assert invoke(repo, "--harness", "codex", PATH=path).returncode == 0
        _, resume = calls(log)
        assert_resume(resume, "codex", repo, SESSION_IDS["codex"])
    else:
        assert not (repo / ".coding/sessions.toml").exists()


@pytest.mark.parametrize("harness", SESSION_IDS)
def test_missing_native_conversation_keeps_existing_pin(repo, tmp_path, harness):
    log = tmp_path / "calls.jsonl"
    path = make_path(tmp_path / "bin", **{harness: fake_harness(log)})
    assert invoke(repo, "init", PATH=path).returncode == 0
    assert invoke(repo, "--harness", harness, PATH=path).returncode == 0

    missing = invoke(repo, PATH=path, CFW_TEST_RESUME_FAILURE="1", CFW_TEST_SESSION_ID=SECOND_PROJECT_ID)
    assert missing.returncode == 25
    assert "conversation not found" in missing.stderr
    assert session_pins(repo) == {harness: SESSION_IDS[harness]}
    assert invoke(repo, PATH=path).returncode == 0
    bootstrap, *middle, failed_resume, recovered_resume = calls(log)
    assert_bootstrap(bootstrap, harness, repo)
    assert_resume(failed_resume, harness, repo, SESSION_IDS[harness])
    assert failed_resume == recovered_resume
    assert middle == ([] if harness == "codex" else [failed_resume])


def test_existing_codex_pin_resumes_without_metadata(repo, tmp_path):
    log = tmp_path / "calls.jsonl"
    path = make_path(tmp_path / "bin", codex=fake_harness(log))
    assert invoke(repo, "init", PATH=path).returncode == 0
    (repo / ".coding/sessions.toml").write_text(f'codex = "{SECOND_PROJECT_ID}"\n')
    assert invoke(repo, PATH=path).returncode == 0
    (resume,) = calls(log)
    assert_resume(resume, "codex", repo, SECOND_PROJECT_ID)
    assert session_pins(repo) == {"codex": SECOND_PROJECT_ID}


def test_legacy_manifest_works_on_bare_cfw(repo, tmp_path):
    path = make_path(tmp_path / "bin", agy=fake_harness(tmp_path / "calls.jsonl", "legacy:agy"))
    (repo / ".coding").mkdir()
    (repo / ".coding/project.toml").write_text('harness = "agy"\n')

    status = invoke(repo, "status", PATH=path)
    assert status.returncode == 0
    assert f"{repo} [agy]" in status.stdout

    run = invoke(repo, PATH=path)
    assert run.returncode == 0
    assert run.stdout.strip() == "legacy:agy"


@pytest.mark.parametrize("bad_manifest", ['harness = [\n', 'harness = "other"\n', 'harness = ["codex"]\n'])
def test_invalid_manifest_rejected(repo, tmp_path, bad_manifest):
    path = make_path(tmp_path / "bin", codex=fake_harness(tmp_path / "calls.jsonl"))
    (repo / ".coding").mkdir()
    (repo / ".coding/project.toml").write_text(bad_manifest)

    for args in ((), ("--harness", "codex"), ("status",)):
        result = invoke(repo, *args, PATH=path)
        assert result.returncode == 1
        assert (repo / ".coding/project.toml").read_text() == bad_manifest


@pytest.mark.parametrize(
    "args",
    [
        ("init", "--harness", "codex"),
        ("--harness", "agy", "init"),
        ("--harness", "agy", "status"),
        ("status", "--harness", "agy"),
        ("--harness", "codex", "--objective", "sample task"),
        ("open",),
    ],
)
def test_invalid_flag_combinations_rejected(repo, tmp_path, args):
    path = make_path(tmp_path / "bin")
    result = invoke(repo, *args, PATH=path)
    assert result.returncode == 2


def test_missing_binary_preserves_manifest(repo, tmp_path):
    path = make_path(tmp_path / "bin", codex=fake_harness(tmp_path / "calls.jsonl"))
    assert invoke(repo, "init", PATH=path).returncode == 0
    manifest = repo / ".coding/project.toml"

    missing_initial = invoke(repo, "--harness", "agy", PATH=path)
    assert missing_initial.returncode == 1
    assert "agy is not installed or not on PATH" in missing_initial.stderr
    assert manifest.read_text() == ""

    assert invoke(repo, "--harness", "codex", PATH=path).returncode == 0
    assert manifest.read_text() == 'harness = "codex"\n'

    missing_switch = invoke(repo, "--harness", "agy", PATH=path)
    assert missing_switch.returncode == 1
    assert "agy is not installed or not on PATH" in missing_switch.stderr
    assert manifest.read_text() == 'harness = "codex"\n'


def test_exclusive_session_cross_harness_preserves_manifest(repo, tmp_path):
    log = tmp_path / "calls.jsonl"
    path = make_path(
        tmp_path / "bin",
        codex=fake_harness(log),
        agy=fake_harness(log),
    )
    assert invoke(repo, "init", PATH=path).returncode == 0
    assert invoke(repo, "--harness", "codex", PATH=path).returncode == 0
    manifest = repo / ".coding/project.toml"
    assert manifest.read_text() == 'harness = "codex"\n'

    with (repo / ".git/cfw-manager.lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        blocked_switch = invoke(repo, "--harness", "agy", PATH=path)
        assert blocked_switch.returncode == 1
        assert "already active" in blocked_switch.stderr
        assert manifest.read_text() == 'harness = "codex"\n'

        blocked_bare = invoke(repo, PATH=path)
        assert blocked_bare.returncode == 1
        assert "already active" in blocked_bare.stderr
        assert len(calls(log)) == 1
        assert session_pins(repo) == {"codex": SESSION_IDS["codex"]}

    after_unlock = invoke(repo, "--harness", "agy", PATH=path)
    assert after_unlock.returncode == 0
    assert manifest.read_text() == 'harness = "agy"\n'


def test_spawn_oserror_rolls_back_manifest(repo, tmp_path):
    path = make_path(
        tmp_path / "bin",
        codex=fake_harness(tmp_path / "calls.jsonl"),
        agy="#!/nonexistent/interpreter\n",
    )
    assert invoke(repo, "init", PATH=path).returncode == 0
    manifest = repo / ".coding/project.toml"

    # Rollback to empty manifest on first launch OSError
    first_fail = invoke(repo, "--harness", "agy", PATH=path)
    assert first_fail.returncode == 1
    assert manifest.read_text() == ""
    assert list((repo / ".coding").glob(".project.*.tmp")) == []

    # Persist codex, then verify rollback restores codex on switch OSError
    assert invoke(repo, "--harness", "codex", PATH=path).returncode == 0
    assert manifest.read_text() == 'harness = "codex"\n'

    switch_fail = invoke(repo, "--harness", "agy", PATH=path)
    assert switch_fail.returncode == 1
    assert manifest.read_text() == 'harness = "codex"\n'
    assert list((repo / ".coding").glob(".project.*.tmp")) == []
    assert session_pins(repo) == {"codex": SESSION_IDS["codex"]}

    make_path(tmp_path / "bin", agy=fake_harness(tmp_path / "calls.jsonl"))
    assert invoke(repo, "--harness", "agy", PATH=path).returncode == 0
    assert invoke(repo, "--harness", "codex", PATH=path).returncode == 0

    make_path(tmp_path / "bin", agy="#!/nonexistent/interpreter\n")
    resume_fail = invoke(repo, "--harness", "agy", PATH=path)
    assert resume_fail.returncode == 1
    assert manifest.read_text() == 'harness = "codex"\n'
    assert list((repo / ".coding").glob(".project.*.tmp")) == []
    assert session_pins(repo) == SESSION_IDS


def test_refuse_symlinked_state(repo, tmp_path):
    path = make_path(tmp_path / "bin", codex=fake_harness(tmp_path / "calls.jsonl"))

    state = repo / ".coding"
    state.symlink_to(repo / ".git")
    res_dir = invoke(repo, "init", PATH=path)
    assert res_dir.returncode == 1
    assert "symlink" in res_dir.stderr
    assert not (repo / ".git/project.toml").exists()
    state.unlink()

    state.mkdir()
    outside = tmp_path / "outside.toml"
    outside.write_text('harness = "codex"\n')
    (state / "project.toml").symlink_to(outside)
    for args in (("status",), ("--harness", "codex")):
        res = invoke(repo, *args, PATH=path)
        assert res.returncode == 1
        assert "symlink" in res.stderr
    (state / "project.toml").unlink()

    (state / "project.toml").write_text('harness = "codex"\n')
    outside_cp = tmp_path / "outside.md"
    outside_cp.write_text("secret")
    (state / "checkpoint.md").symlink_to(outside_cp)
    for args in (("status",), ("--harness", "codex")):
        res = invoke(repo, *args, PATH=path)
        assert res.returncode == 1
        assert "symlink" in res.stderr


@pytest.fixture
def native_cli(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    native = tmp_path / "fake_agent.py"
    native.write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "with Path('calls.jsonl').open('a', encoding='utf-8') as log:\n"
        "    print(json.dumps(args), file=log)\n"
        "if args[0] in ('-p', 'create-chat'):\n"
        "    print(Path('output.txt').read_text())\n"
        "    sys.exit(int(Path('exit.txt').read_text()))\n"
    )
    popen = subprocess.Popen
    which = shutil.which
    cursor_exe = str(tmp_path / "cursor-agent.exe")

    def start(command, *args, **kwargs):
        if command[0] in ("grok", cursor_exe):
            command = [sys.executable, str(native), *command[1:]]
        return popen(command, *args, **kwargs)

    def locate(name):
        if name == "cursor-agent":
            return cursor_exe
        return str(native) if name == "grok" else which(name)

    monkeypatch.setattr(subprocess, "Popen", start)
    monkeypatch.setattr(shutil, "which", locate)

    def invoke(*args, output="", status=0):
        (tmp_path / "output.txt").write_text(output)
        (tmp_path / "exit.txt").write_text(str(status))
        monkeypatch.setattr(sys, "argv", ["cfw", *args])
        return main()

    return invoke


@pytest.mark.parametrize("harness", ["grok", "cursor"])
def test_native_launch_resume_and_status(native_cli, tmp_path, capsys, harness):
    if harness == "cursor":
        output = NATIVE_SESSION_ID
        bootstrap_args = ["create-chat"]
    else:
        events = [
            {"type": "system", "subtype": "init", "session_id": NATIVE_SESSION_ID},
            {"type": "result", "subtype": "success", "is_error": False, "result": "Ready."},
        ]
        output = "\n".join(map(json.dumps, events))
        bootstrap_args = ["-p", BOOTSTRAP_PROMPT, "--output-format", "stream-json"]

    assert native_cli("--harness", harness, output=output) == 0
    assert native_cli() == 0
    assert native_cli("status") == 0
    assert f"[{harness}]" in capsys.readouterr().out
    assert session_pins(tmp_path) == {harness: NATIVE_SESSION_ID}
    resume = ["--resume", NATIVE_SESSION_ID, manager_prompt()]
    assert calls(tmp_path / "calls.jsonl") == [bootstrap_args, resume, resume]


@pytest.mark.parametrize("output,status", [("invalid", 0), (NATIVE_SESSION_ID, 23)])
def test_failed_cursor_create_chat_preserves_project(native_cli, tmp_path, output, status):
    assert native_cli("--harness", "cursor", output=output, status=status) == (status or 1)
    assert calls(tmp_path / "calls.jsonl") == [["create-chat"]]
    assert not (tmp_path / ".coding/sessions.toml").exists()
    assert (tmp_path / ".coding/project.toml").read_text() == ""


@pytest.mark.skipif(sys.platform != "win32", reason="Cursor's Windows batch installation")
def test_cursor_windows_bundle_preserves_prompt_argument(tmp_path, monkeypatch):
    shim = tmp_path / "cursor-agent.cmd"
    bundle = tmp_path / "versions/2026.12.02-abc123"
    staged = bundle.with_suffix(".new")
    staged.mkdir(parents=True)
    shim.write_text(
        f'@echo off\nif not "%1"=="--version" exit /b 42\n'
        f'ren "%~dp0versions\\{staged.name}" "{bundle.name}" || exit /b 1\n'
        f'echo {bundle.name}\n'
    )
    node, entry = bundle / "node.exe", bundle / "index.js"
    (staged / node.name).touch()
    (staged / entry.name).touch()
    monkeypatch.setattr(shutil, "which", lambda name: str(shim))
    prompt = 'Line one\n"quoted" & (next) | %PATH% !'
    assert cursor.resume_command(NATIVE_SESSION_ID, prompt) == [
        str(node), str(entry), "--resume", NATIVE_SESSION_ID, prompt,
    ]


@pytest.mark.parametrize(
    "events,pinned",
    [
        ([{"type": "user", "session_id": NATIVE_SESSION_ID}], False),
        ([{"type": "system", "subtype": "init", "session_id": "invalid"}], False),
        ([
            {"type": "system", "subtype": "init", "session_id": NATIVE_SESSION_ID},
            {"type": "result", "subtype": "error_during_execution", "is_error": True},
        ], True),
    ],
)
def test_failed_grok_bootstrap_stops_before_interactive_launch(native_cli, tmp_path, events, pinned):
    assert native_cli("--harness", "grok", output="\n".join(map(json.dumps, events))) == 1
    assert len(calls(tmp_path / "calls.jsonl")) == 1
    assert (tmp_path / ".coding/sessions.toml").exists() == pinned
    assert (tmp_path / ".coding/project.toml").read_text() == ""


def fake_pi(log: Path, message="", status=0) -> str:
    return f'''#!/usr/bin/env python3
import json
import os
import re
import sys
from pathlib import Path

args = sys.argv[1:]
cwd = Path.cwd().resolve()
with Path({str(log)!r}).open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(["pi", str(cwd), args]) + "\\n")

if len(args) >= 2 and args[0] == "-e":
    parsed = args[2:]
else:
    parsed = args

if parsed[:1] == ["--session-id"]:
    session_id = parsed[1]
    failure = os.environ.get("CFW_TEST_BOOTSTRAP_FAILURE")
    if failure == "before_id":
        sys.exit(24)
    if failure == "missing_id":
        sys.exit(0)
    custom_dir = os.environ.get("PI_CODING_AGENT_SESSION_DIR")
    if custom_dir:
        session_dir = Path(custom_dir)
        if not session_dir.is_absolute():
            session_dir = cwd / session_dir
    else:
        agent_dir = Path(os.environ["PI_CODING_AGENT_DIR"])
        encoded = re.sub(r"[/\\\\:]", "-", re.sub(r"^[/\\\\]", "", str(cwd)))
        session_dir = agent_dir / "sessions" / f"--{{encoded}}--"
    session_dir.mkdir(parents=True, exist_ok=True)
    header_cwd = str(cwd.parent / "other-project") if failure == "wrong_cwd" else str(cwd)
    filename = os.environ.get("CFW_TEST_PI_FILENAME") or f"2026-01-01T00-00-00-000Z_{{session_id}}.jsonl"
    header = {{
        "type": "session",
        "version": 3,
        "id": session_id,
        "timestamp": "2026-01-01T00:00:00.000Z",
        "cwd": header_cwd,
    }}
    (session_dir / filename).write_text(json.dumps(header) + "\\n", encoding="utf-8")
    if failure == "after_id":
        sys.exit(24)
elif parsed[:1] == ["--session"]:
    if os.environ.get("CFW_TEST_RESUME_FAILURE"):
        print("session not found", file=sys.stderr)
        sys.exit(25)

if {bool(message)!r}:
    print({message!r})
sys.exit({status!r})
'''


def test_pi_first_launch_in_plain_folder_and_nested_resume(tmp_path):
    folder = tmp_path / "ordinary pi folder"
    nested = folder / "nested"
    nested.mkdir(parents=True)
    log = tmp_path / "calls.jsonl"
    path = make_path(tmp_path / "bin", pi=fake_pi(log, "ran:pi"))
    (tmp_path / "bin/git").unlink()

    assert invoke(folder, "status", PATH=path).returncode == 1
    assert not (folder / ".coding").exists()

    first = invoke(folder, "--harness", "pi", PATH=path)
    assert first.returncode == 0
    assert first.stdout.strip() == "ran:pi"

    pins = session_pins(folder)
    assert set(pins) == {"pi"}
    session_id = pins["pi"]
    assert valid_session_id(session_id)
    assert (folder / ".coding/project.toml").read_text() == 'harness = "pi"\n'

    second = invoke(nested, PATH=path)
    assert second.returncode == 0
    assert second.stdout.strip() == "ran:pi"

    launch_call, resume_call = calls(log)
    ext = str(pi.AUTO_COMPACT_EXTENSION)
    assert launch_call == ["pi", str(folder.resolve()), ["-e", ext, "--session-id", session_id, "--", manager_prompt()]]
    assert "--session-dir" not in launch_call[2]
    assert resume_call == ["pi", str(folder.resolve()), ["-e", ext, "--session", session_id, "--", manager_prompt()]]
    assert f"{folder} [pi]" in invoke(nested, "status", PATH=path).stdout
    with (folder / ".coding/cfw-manager.lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        assert "already active" in invoke(nested, PATH=path).stderr


@pytest.mark.parametrize("failure", ["before_id", "missing_id", "after_id"])
def test_pi_first_launch_failure_preserves_only_persisted_session(repo, tmp_path, failure):
    log = tmp_path / "calls.jsonl"
    path = make_path(tmp_path / "bin", pi=fake_pi(log))
    assert invoke(repo, "init", PATH=path).returncode == 0

    result = invoke(repo, "--harness", "pi", PATH=path, CFW_TEST_BOOTSTRAP_FAILURE=failure)
    assert result.returncode != 0
    (launch_call,) = calls(log)
    ext = str(pi.AUTO_COMPACT_EXTENSION)
    assert launch_call[0] == "pi"
    assert launch_call[2][:3] == ["-e", ext, "--session-id"]
    session_id = launch_call[2][3]
    assert valid_session_id(session_id)

    if failure == "after_id":
        assert session_pins(repo) == {"pi": session_id}
        assert (repo / ".coding/project.toml").read_text() == 'harness = "pi"\n'
        assert invoke(repo, "--harness", "pi", PATH=path).returncode == 0
        _, resume_call = calls(log)
        assert resume_call == ["pi", str(repo.resolve()), ["-e", ext, "--session", session_id, "--", manager_prompt()]]
    else:
        assert "no persisted Pi session found" in result.stderr
        assert not (repo / ".coding/sessions.toml").exists()
        assert (repo / ".coding/project.toml").read_text() == ""


def test_pi_missing_native_session_keeps_existing_pin(repo, tmp_path):
    log = tmp_path / "calls.jsonl"
    path = make_path(tmp_path / "bin", pi=fake_pi(log))
    assert invoke(repo, "init", PATH=path).returncode == 0
    assert invoke(repo, "--harness", "pi", PATH=path).returncode == 0
    session_id = session_pins(repo)["pi"]

    missing = invoke(repo, PATH=path, CFW_TEST_RESUME_FAILURE="1")
    assert missing.returncode == 25
    assert "session not found" in missing.stderr
    assert session_pins(repo) == {"pi": session_id}

    recovered = invoke(repo, PATH=path)
    assert recovered.returncode == 0
    launch_call, failed_resume, recovered_resume = calls(log)
    ext = str(pi.AUTO_COMPACT_EXTENSION)
    assert launch_call[2] == ["-e", ext, "--session-id", session_id, "--", manager_prompt()]
    assert failed_resume == ["pi", str(repo.resolve()), ["-e", ext, "--session", session_id, "--", manager_prompt()]]
    assert recovered_resume == failed_resume


def test_pi_switch_harness_preserves_checkpoint_and_pins(repo, tmp_path):
    log = tmp_path / "calls.jsonl"
    path = make_path(
        tmp_path / "bin",
        codex=fake_harness(log, "ran:codex"),
        pi=fake_pi(log, "ran:pi"),
    )
    assert invoke(repo, "init", PATH=path).returncode == 0
    assert invoke(repo, "--harness", "codex", PATH=path).returncode == 0
    (repo / ".coding/checkpoint.md").write_text("Pi handoff")

    switched = invoke(repo, "--harness", "pi", PATH=path)
    assert switched.returncode == 0
    assert switched.stdout.strip() == "ran:pi"
    assert (repo / ".coding/project.toml").read_text() == 'harness = "pi"\n'
    assert (repo / ".coding/checkpoint.md").read_text() == "Pi handoff"

    pi_id = session_pins(repo)["pi"]
    assert session_pins(repo) == {"codex": SESSION_IDS["codex"], "pi": pi_id}

    assert invoke(repo, "--harness", "codex", PATH=path).returncode == 0
    assert invoke(repo, "--harness", "pi", PATH=path).returncode == 0
    ext = str(pi.AUTO_COMPACT_EXTENSION)
    assert calls(log)[-1] == ["pi", str(repo.resolve()), ["-e", ext, "--session", pi_id, "--", manager_prompt()]]


def test_pi_session_dir_env_and_cwd_filtering_end_to_end(repo, tmp_path):
    log = tmp_path / "calls.jsonl"
    path = make_path(tmp_path / "bin", pi=fake_pi(log))
    shared_sessions = tmp_path / "shared-pi-sessions"

    wrong_cwd = invoke(
        repo, "--harness", "pi", PATH=path,
        PI_CODING_AGENT_SESSION_DIR=str(shared_sessions),
        CFW_TEST_BOOTSTRAP_FAILURE="wrong_cwd",
    )
    assert wrong_cwd.returncode == 1
    assert "no persisted Pi session found" in wrong_cwd.stderr
    assert not (repo / ".coding/sessions.toml").exists()
    assert (repo / ".coding/project.toml").read_text() == ""

    matched = invoke(
        repo, "--harness", "pi", PATH=path,
        PI_CODING_AGENT_SESSION_DIR=str(shared_sessions),
        CFW_TEST_PI_FILENAME="custom-name.jsonl",
    )
    assert matched.returncode == 0
    assert valid_session_id(session_pins(repo)["pi"])


def test_pi_session_dir_settings_precedence_and_filtering(tmp_path, monkeypatch):
    project = tmp_path / "project"
    other = tmp_path / "other"
    agent_dir = tmp_path / "agent"
    project.mkdir()
    other.mkdir()
    agent_dir.mkdir()
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))

    sid = NATIVE_SESSION_ID
    header_other = json.dumps({"type": "session", "id": sid, "cwd": str(other)}) + "\n"
    header_match = "\n" + json.dumps({"type": "session", "id": sid, "cwd": str(project)}) + "\n"

    # Global settings.json sessionDir (with malformed project-local settings safely ignored)
    (project / ".pi").mkdir()
    (project / ".pi/settings.json").write_text("{not valid json", encoding="utf-8")
    global_sessions = tmp_path / "global-sessions"
    global_sessions.mkdir()
    (agent_dir / "settings.json").write_text(
        json.dumps({"sessionDir": str(global_sessions)}), encoding="utf-8"
    )
    (global_sessions / "broken.jsonl").write_text("{broken\n", encoding="utf-8")
    (global_sessions / f"ts_{sid}.jsonl").write_text(header_other, encoding="utf-8")
    assert not pi.has_persisted_session(project, sid)

    (global_sessions / "anyname.jsonl").write_text(header_match, encoding="utf-8")
    assert pi.has_persisted_session(project, sid)

    # Project-local settings.json overrides global settings.json (supports relative path)
    local_sessions = project / "local-sessions"
    local_sessions.mkdir()
    (project / ".pi/settings.json").write_text(
        json.dumps({"sessionDir": "local-sessions"}), encoding="utf-8"
    )
    assert not pi.has_persisted_session(project, sid)
    (local_sessions / f"ts_{sid}.jsonl").write_text(header_other, encoding="utf-8")
    assert not pi.has_persisted_session(project, sid)
    (local_sessions / f"ts_{sid}.jsonl").write_text(header_match, encoding="utf-8")
    assert pi.has_persisted_session(project, sid)

    # PI_CODING_AGENT_SESSION_DIR overrides both settings files
    env_sessions = tmp_path / "env-sessions"
    env_sessions.mkdir()
    monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", str(env_sessions))
    assert not pi.has_persisted_session(project, sid)
    (env_sessions / f"ts_{sid}.jsonl").write_text(header_match, encoding="utf-8")
    assert pi.has_persisted_session(project, sid)


@pytest.mark.parametrize("cleared_value", ["", None])
def test_pi_project_settings_clearing_global_session_dir(tmp_path, monkeypatch, cleared_value):
    import re

    project = tmp_path / "project"
    agent_dir = tmp_path / "agent"
    global_sessions = tmp_path / "global-sessions"
    project.mkdir()
    agent_dir.mkdir()
    global_sessions.mkdir()
    (project / ".pi").mkdir()
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))

    sid = NATIVE_SESSION_ID
    header = json.dumps({"type": "session", "id": sid, "cwd": str(project)}) + "\n"
    (agent_dir / "settings.json").write_text(
        json.dumps({"sessionDir": str(global_sessions)}), encoding="utf-8"
    )
    (global_sessions / f"ts_{sid}.jsonl").write_text(header, encoding="utf-8")

    # Absent sessionDir key falls through to global settings.json
    (project / ".pi/settings.json").write_text(json.dumps({"theme": "dark"}), encoding="utf-8")
    assert pi.has_persisted_session(project, sid)

    # Explicit empty/null sessionDir clears global setting and uses default encoded dir
    (project / ".pi/settings.json").write_text(
        json.dumps({"sessionDir": cleared_value}), encoding="utf-8"
    )
    assert not pi.has_persisted_session(project, sid)

    encoded = re.sub(r"[/\\:]", "-", re.sub(r"^[/\\]", "", str(project.resolve())))
    default_dir = agent_dir / "sessions" / f"--{encoded}--"
    default_dir.mkdir(parents=True)
    (default_dir / f"ts_{sid}.jsonl").write_text(header, encoding="utf-8")
    assert pi.has_persisted_session(project, sid)


def test_pi_settings_json_utf8_bom(tmp_path, monkeypatch):
    project = tmp_path / "project"
    agent_dir = tmp_path / "agent"
    bom_global = tmp_path / "bom-global"
    bom_local = project / "bom-local"
    project.mkdir()
    agent_dir.mkdir()
    bom_global.mkdir()
    bom_local.mkdir()
    (project / ".pi").mkdir()
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))

    sid = NATIVE_SESSION_ID
    header = json.dumps({"type": "session", "id": sid, "cwd": str(project)}) + "\n"

    (agent_dir / "settings.json").write_bytes(
        b"\xef\xbb\xbf" + json.dumps({"sessionDir": str(bom_global)}).encode("utf-8")
    )
    (bom_global / f"ts_{sid}.jsonl").write_text(header, encoding="utf-8")
    assert pi.has_persisted_session(project, sid)

    (project / ".pi/settings.json").write_bytes(
        b"\xef\xbb\xbf" + json.dumps({"sessionDir": "bom-local"}).encode("utf-8")
    )
    assert not pi.has_persisted_session(project, sid)
    (bom_local / f"ts_{sid}.jsonl").write_text(header, encoding="utf-8")
    assert pi.has_persisted_session(project, sid)


def test_pi_windows_cmd_shim_resolution(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    shim = tmp_path / "pi.cmd"
    shim.touch()
    prompt = 'Line one\n"quoted" & (next) | %PATH% !'

    # Primary package with sibling node.exe
    primary = tmp_path / "node_modules/@earendil-works/pi-coding-agent/dist/bundle/cli.js"
    primary.parent.mkdir(parents=True)
    primary.touch()
    node = tmp_path / "node.exe"
    node.touch()
    monkeypatch.setattr(shutil, "which", lambda name: str(shim) if name == "pi" else None)
    ext = str(pi.AUTO_COMPACT_EXTENSION)

    assert pi.start_command(NATIVE_SESSION_ID, prompt) == [
        str(node), str(primary), "-e", ext, "--session-id", NATIVE_SESSION_ID, "--", prompt,
    ]
    assert pi.resume_command(NATIVE_SESSION_ID, prompt) == [
        str(node), str(primary), "-e", ext, "--session", NATIVE_SESSION_ID, "--", prompt,
    ]

    # Fallback package without sibling node.exe
    primary.unlink()
    node.unlink()
    fallback = tmp_path / "node_modules/@mariozechner/pi-coding-agent/dist/cli.js"
    fallback.parent.mkdir(parents=True)
    fallback.touch()
    assert pi.resume_command(NATIVE_SESSION_ID, prompt) == [
        "node", str(fallback), "-e", ext, "--session", NATIVE_SESSION_ID, "--", prompt,
    ]

    # No matching JS entry falls back to shim path
    fallback.unlink()
    assert pi.start_command(NATIVE_SESSION_ID, prompt) == [
        str(shim), "-e", ext, "--session-id", NATIVE_SESSION_ID, "--", prompt,
    ]

    # Missing pi executable raises FileNotFoundError
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(FileNotFoundError, match="pi is not installed"):
        pi.start_command(NATIVE_SESSION_ID, prompt)


def test_codex_command_uses_no_daemon_across_platforms(tmp_path, monkeypatch):
    marker = "CFW launch ID test-marker"
    prompt = 'Line one\n"quoted" & (next) | %PATH% !'
    sid = SESSION_IDS["codex"]

    for platform in ("linux", "darwin"):
        monkeypatch.setattr(sys, "platform", platform)
        start = codex.start_command(marker, prompt)
        resume = codex.resume_command(sid, prompt)
        assert start == ["codex", "--no-daemon", f"{marker}\n\n{prompt}"]
        assert resume == ["codex", "--no-daemon", "resume", sid, prompt]
        assert "--no-alt-screen" not in start
        assert "--no-alt-screen" not in resume

    monkeypatch.setattr(sys, "platform", "win32")
    shim = tmp_path / "codex.cmd"
    shim.touch()
    entry = tmp_path / "node_modules/@openai/codex/bin/codex.js"
    entry.parent.mkdir(parents=True)
    entry.touch()
    node = tmp_path / "node.exe"
    node.touch()
    monkeypatch.setattr(shutil, "which", lambda name: str(shim) if name == "codex" else None)

    assert codex.start_command(marker, prompt) == [
        str(node), str(entry), "--no-daemon", f"{marker}\n\n{prompt}",
    ]
    assert codex.resume_command(sid, prompt) == [
        str(node), str(entry), "--no-daemon", "resume", sid, prompt,
    ]

    node.unlink()
    assert codex.resume_command(sid, prompt) == [
        "node", str(entry), "--no-daemon", "resume", sid, prompt,
    ]

    entry.unlink()
    assert codex.start_command(marker, prompt) == [
        str(shim), "--no-daemon", f"{marker}\n\n{prompt}",
    ]

    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(FileNotFoundError, match="codex is not installed"):
        codex.start_command(marker, prompt)


def _run_pi_extension_script(script: str, env: dict[str, str] | None = None) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    run_env = {**os.environ}
    run_env.pop("CFW_PI_COMPACT_MESSAGES", None)
    run_env.pop("CFW_PI_COMPACT_EMERGENCY_MESSAGES", None)
    if env:
        run_env.update(env)
    result = subprocess.run(
        [node, "--input-type=module", "-e", script, str(pi.AUTO_COMPACT_EXTENSION)],
        env=run_env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"


def test_pi_auto_compact_extension_helpers():
    assert pi.AUTO_COMPACT_EXTENSION.is_file()
    _run_pi_extension_script(
        """
        import assert from "node:assert/strict";
        import { pathToFileURL } from "node:url";

        const mod = await import(pathToFileURL(process.argv[1]).href);
        const { resolveThresholds, activeMessageCount, isMessageLimitError } = mod;

        assert.deepEqual(resolveThresholds({}), { idleThreshold: 1500, turnThreshold: 1900 });
        assert.deepEqual(
          resolveThresholds({ CFW_PI_COMPACT_MESSAGES: "1200", CFW_PI_COMPACT_EMERGENCY_MESSAGES: "1600" }),
          { idleThreshold: 1200, turnThreshold: 1600 },
        );
        assert.deepEqual(
          resolveThresholds({ CFW_PI_COMPACT_MESSAGES: "1800", CFW_PI_COMPACT_EMERGENCY_MESSAGES: "1600" }),
          { idleThreshold: 1800, turnThreshold: 1800 },
        );
        assert.deepEqual(
          resolveThresholds({ CFW_PI_COMPACT_MESSAGES: "0", CFW_PI_COMPACT_EMERGENCY_MESSAGES: "1500ms" }),
          { idleThreshold: 1500, turnThreshold: 1900 },
        );
        assert.deepEqual(
          resolveThresholds({ CFW_PI_COMPACT_MESSAGES: "-5", CFW_PI_COMPACT_EMERGENCY_MESSAGES: "abc" }),
          { idleThreshold: 1500, turnThreshold: 1900 },
        );

        assert.equal(activeMessageCount(null), 0);
        assert.equal(
          activeMessageCount({
            sessionManager: {
              buildSessionProjection: () => ({ messages: [1, 2, 3, 4] }),
              buildSessionContext: () => ({ messages: [1, 2] }),
            },
          }),
          4,
        );
        assert.equal(
          activeMessageCount({
            sessionManager: {
              buildSessionContext: () => ({ messages: [1, 2, 3] }),
            },
          }),
          3,
        );
        assert.equal(
          activeMessageCount({
            sessionManager: {
              buildSessionProjection: () => { throw new Error("proj failed"); },
              buildSessionContext: () => ({ messages: [1, 2] }),
            },
          }),
          2,
        );
        assert.equal(activeMessageCount({ sessionManager: { buildSessionContext: () => { throw new Error("boom"); } } }), 0);

        assert.equal(isMessageLimitError(null), false);
        assert.equal(isMessageLimitError([]), false);
        assert.equal(
          isMessageLimitError([
            { role: "assistant", stopReason: "error", errorMessage: "Conversation has 2050 messages; the maximum is 2048." },
          ]),
          true,
        );
        assert.equal(
          isMessageLimitError([
            { role: "assistant", stopReason: "error", errorMessage: "Too many messages in request" },
            { role: "user", content: "ignored trailing user msg" },
          ]),
          true,
        );
        assert.equal(
          isMessageLimitError([
            { role: "assistant", stopReason: "error", errorMessage: "Conversation has 2050 messages; the maximum is 2048." },
            { role: "assistant", stopReason: "stop", errorMessage: "" },
          ]),
          false,
        );
        assert.equal(
          isMessageLimitError([
            { role: "assistant", stopReason: "error", errorMessage: "rate limit exceeded" },
          ]),
          false,
        );
        """
    )


def test_pi_auto_compact_lifecycle_thresholds_and_guards():
    _run_pi_extension_script(
        """
        import assert from "node:assert/strict";
        import { pathToFileURL } from "node:url";

        const { default: piAutoCompact } = await import(pathToFileURL(process.argv[1]).href);

        function createHarness() {
          const handlers = new Map();
          const sentMessages = [];
          const compactCalls = [];
          const notices = [];
          let messageCount = 0;
          let leafId = "leaf-1";
          let pendingMessages = false;

          const pi = {
            on(event, fn) {
              if (!handlers.has(event)) handlers.set(event, []);
              handlers.get(event).push(fn);
            },
            sendUserMessage(message, options) {
              sentMessages.push({ message, options });
            },
          };

          const ctx = {
            hasUI: true,
            ui: {
              notify(message, level) {
                notices.push({ message, level });
              },
            },
            hasPendingMessages() {
              return pendingMessages;
            },
            sessionManager: {
              buildSessionProjection() {
                return { messages: { length: messageCount } };
              },
              getLeafId() {
                return leafId;
              },
            },
            compact(opts) {
              compactCalls.push(opts);
            },
          };

          piAutoCompact(pi);

          const emit = (eventName, eventPayload = {}) => {
            for (const fn of handlers.get(eventName) ?? []) {
              fn(eventPayload, ctx);
            }
          };

          return {
            handlers,
            emit,
            sentMessages,
            compactCalls,
            notices,
            setCount(n) { messageCount = n; },
            setLeaf(id) { leafId = id; },
            setPendingMessages(v) { pendingMessages = v; },
          };
        }

        // 0. Deprecated session_switch listener is not registered; expected Pi 1.12.0 listeners are
        {
          const h = createHarness();
          assert.equal(h.handlers.has("session_switch"), false);
          for (const evt of ["session_start", "session_tree", "session_shutdown", "turn_end", "agent_end", "agent_settled"]) {
            assert.equal(h.handlers.get(evt)?.length, 1, `missing handler for ${evt}`);
          }
        }

        // 1. agent_end never compacts directly; agent_settled compacts at/above idleThreshold with no follow-up
        {
          const h = createHarness();
          h.setCount(9);
          h.emit("agent_end", { messages: [] });
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 0);

          h.setCount(10);
          h.emit("agent_end", { messages: [] });
          assert.equal(h.compactCalls.length, 0);
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 1);
          assert.equal(h.notices.at(-1)?.level, "info");
          h.compactCalls[0].onComplete();
          assert.equal(h.sentMessages.length, 0);
        }

        // 2. agent_settled skips idle compaction when aborted or hasPendingMessages() is true
        {
          const h = createHarness();
          h.setCount(15);
          h.emit("agent_end", { messages: [] });
          h.emit("agent_settled", { aborted: true });
          assert.equal(h.compactCalls.length, 0);

          h.setPendingMessages(true);
          h.emit("agent_end", { messages: [] });
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 0);

          h.setPendingMessages(false);
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 1);
          h.compactCalls[0].onComplete();
          assert.equal(h.sentMessages.length, 0);
        }

        // 3. pendingMessageLimitError compacts in agent_settled even below idleThreshold, and clears after use
        {
          const h = createHarness();
          h.setCount(4);
          h.emit("agent_end", {
            messages: [
              {
                role: "assistant",
                stopReason: "error",
                errorMessage: "Conversation has 2050 messages; the maximum is 2048.",
              },
            ],
          });
          assert.equal(h.compactCalls.length, 0);
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 1);
          h.compactCalls[0].onComplete();
          assert.equal(h.sentMessages.length, 0);

          // Pending error flag was consumed; next settled event on a new leaf below threshold does not compact
          h.setLeaf("leaf-2");
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 1);
        }

        // 4. turn_end gating: final answer (empty toolResults), aborts, and errors do NOT trigger turn_end resumeAfter
        {
          const h = createHarness();
          h.setCount(25);

          // Final answer with empty toolResults -> no turn_end compact
          h.emit("turn_end", { outcome: "completed", message: { role: "assistant", stopReason: "stop" }, toolResults: [] });
          assert.equal(h.compactCalls.length, 0);

          // Aborted by outcome -> no turn_end compact even with toolResults
          h.emit("turn_end", { outcome: "aborted", message: { role: "assistant", stopReason: "toolUse" }, toolResults: [{ ok: true }] });
          assert.equal(h.compactCalls.length, 0);

          // Aborted by stopReason -> no turn_end compact even with toolResults
          h.emit("turn_end", { outcome: "completed", message: { role: "assistant", stopReason: "aborted" }, toolResults: [{ ok: true }] });
          assert.equal(h.compactCalls.length, 0);

          // Full turn_end -> agent_end -> agent_settled sequence on a 2,050-message provider limit error at >= turnThreshold
          const errorMsg = {
            role: "assistant",
            stopReason: "error",
            errorMessage: "Conversation has 2050 messages; the maximum is 2048.",
          };
          h.emit("turn_end", { outcome: "error", message: errorMsg, toolResults: [{ ok: true }] });
          assert.equal(h.compactCalls.length, 0);
          h.emit("agent_end", { messages: [errorMsg] });
          assert.equal(h.compactCalls.length, 0);
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 1);
          h.compactCalls[0].onComplete();
          assert.equal(h.sentMessages.length, 0);
        }

        // 5. turn_end with non-empty toolResults at emergency threshold compacts AND sends followUp onComplete
        {
          const h = createHarness();
          const activeToolTurn = {
            outcome: "completed",
            message: { role: "assistant", stopReason: "toolUse" },
            toolResults: [{ toolCallId: "t1", content: "ok" }],
          };
          h.setCount(19);
          h.emit("turn_end", activeToolTurn);
          assert.equal(h.compactCalls.length, 0);

          h.setCount(20);
          h.emit("turn_end", activeToolTurn);
          assert.equal(h.compactCalls.length, 1);
          assert.equal(h.sentMessages.length, 0);
          h.compactCalls[0].onComplete();
          assert.equal(h.sentMessages.length, 1);
          assert.deepEqual(h.sentMessages[0].options, { deliverAs: "followUp" });
          assert.match(h.sentMessages[0].message, /auto-compacted/i);
        }

        // 6. Re-entrancy guard, same-leaf dedup, and session_tree / session_start / session_shutdown resets
        {
          const h = createHarness();
          h.setCount(25);
          h.setLeaf("leaf-a");
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 1);

          // While compacting, even a different leaf and active tool turn is blocked
          h.setLeaf("leaf-b");
          h.emit("turn_end", {
            outcome: "completed",
            message: { role: "assistant", stopReason: "toolUse" },
            toolResults: [{ toolCallId: "t1" }],
          });
          assert.equal(h.compactCalls.length, 1);

          // Complete compaction, return to leaf-a: same-leaf dedup prevents infinite loop
          h.compactCalls[0].onComplete();
          h.setLeaf("leaf-a");
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 1);

          // session_tree resets leaf dedup
          h.emit("session_tree", {});
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 2);
          h.compactCalls[1].onComplete();

          // Blocked again on leaf-a until session_start resets state
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 2);
          h.emit("session_start", {});
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 3);
          h.compactCalls[2].onComplete();

          // session_shutdown clears pendingMessageLimitError as well
          h.setCount(4);
          h.setLeaf("leaf-c");
          h.emit("agent_end", {
            messages: [
              {
                role: "assistant",
                stopReason: "error",
                errorMessage: "Conversation has 2050 messages; the maximum is 2048.",
              },
            ],
          });
          h.emit("session_shutdown", {});
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 3);
        }

        // 7. onError clears compacting so a later turn with a new leaf can compact again
        {
          const h = createHarness();
          h.setCount(15);
          h.setLeaf("leaf-err-1");
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 1);

          h.compactCalls[0].onError(new Error("transient failure"));
          assert.equal(h.notices.at(-1)?.level, "warning");
          assert.match(h.notices.at(-1)?.message ?? "", /transient failure/);

          // Same leaf still deduped after error
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 1);

          // New leaf compacts again
          h.setLeaf("leaf-err-2");
          h.emit("agent_settled", { aborted: false });
          assert.equal(h.compactCalls.length, 2);
        }
        """,
        env={
            "CFW_PI_COMPACT_MESSAGES": "10",
            "CFW_PI_COMPACT_EMERGENCY_MESSAGES": "20",
        },
    )
