import errno
import importlib.util
import io
import json
import os
from pathlib import Path, PosixPath
import shutil
import subprocess
import sys
import tomllib
from typing import Any

import pytest

from coding_framework import herdr


FRAMEWORK_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = FRAMEWORK_ROOT / "scripts"


def _load_script(name: str) -> Any:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


install_mod = _load_script("install")
uninstall_mod = _load_script("uninstall")


def _git(cwd: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }
    return subprocess.check_output(["git", *args], cwd=cwd, env=env, text=True).strip()


def _create_bare_framework_repo(tmp_path: Path) -> tuple[Path, Path]:
    """Create a local bare git repo containing the current framework tree on branch main."""
    work = tmp_path / "framework-src"
    work.mkdir()
    for folder in ("src", "roles", "workflow", "scripts"):
        shutil.copytree(FRAMEWORK_ROOT / folder, work / folder)
    shutil.copy2(FRAMEWORK_ROOT / "pyproject.toml", work / "pyproject.toml")
    _git(work, "init", "-b", "main")
    _git(work, "add", ".")
    _git(work, "commit", "-m", "initial")

    bare = tmp_path / "origin.git"
    _git(tmp_path, "clone", "--bare", str(work), str(bare))
    return bare, work


def _write_fake_herdr(directory: Path, log_path: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "herdr"
    script.write_text(
        f"""#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
with Path({str(log_path)!r}).open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(args) + "\\n")
if args[:1] == ["update"]:
    print("herdr update stdout")
    if os.environ.get("FAKE_HERDR_FAIL_UPDATE"):
        print("update failed", file=sys.stderr)
        sys.exit(1)
if args[:2] == ["server", "reload-config"]:
    print("herdr reload stdout")
    if os.environ.get("FAKE_HERDR_FAIL_RELOAD"):
        print("no server running", file=sys.stderr)
        sys.exit(1)
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script


def test_tracked_herdr_config_is_minimal_tmux_keys():
    config_file = FRAMEWORK_ROOT / "scripts" / "herdr" / "config.toml"
    raw = config_file.read_bytes()
    assert b"\r" not in raw
    data = tomllib.loads(raw.decode("utf-8"))
    assert set(data.keys()) == {"keys"}
    keys = data["keys"]
    assert keys == {
        "prefix": "ctrl+b",
        "new_tab": "prefix+c",
        "next_tab": "prefix+n",
        "previous_tab": "prefix+p",
        "switch_tab": "prefix+1..9",
        "split_vertical": ["prefix+percent", "prefix+v"],
        "split_horizontal": ["prefix+double_quote", "prefix+minus"],
        "zoom": "prefix+z",
        "focus_pane_left": ["prefix+left", "prefix+h"],
        "focus_pane_down": ["prefix+down", "prefix+j"],
        "focus_pane_up": ["prefix+up", "prefix+k"],
        "focus_pane_right": ["prefix+right", "prefix+l"],
        "detach": "prefix+d",
    }


def test_herdr_config_path_resolution(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("HERDR_CONFIG_PATH", "~/custom/herdr.toml")
    assert herdr.herdr_config_path() == tmp_path / "custom" / "herdr.toml"

    monkeypatch.delenv("HERDR_CONFIG_PATH", raising=False)
    monkeypatch.setattr(herdr.os, "name", "posix")
    assert herdr.herdr_config_path() == Path.home() / ".config" / "herdr" / "config.toml"

    monkeypatch.setattr(herdr.os, "name", "nt")
    monkeypatch.setattr(herdr, "Path", PosixPath)
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    assert herdr.herdr_config_path() == tmp_path / "AppData" / "herdr" / "config.toml"


def test_find_herdr_path_and_fallbacks(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("HERDR_INSTALL_DIR", raising=False)
    monkeypatch.setattr(herdr.shutil, "which", lambda name: "/usr/bin/herdr" if name == "herdr" else None)
    assert herdr.find_herdr() == "/usr/bin/herdr"

    monkeypatch.setattr(herdr.shutil, "which", lambda name: None)
    default_bin = tmp_path / ".local" / "bin" / "herdr"
    default_bin.parent.mkdir(parents=True)
    default_bin.write_text("#!/bin/sh\n")
    default_bin.chmod(0o644)
    assert herdr.find_herdr() is None
    default_bin.chmod(0o755)
    assert herdr.find_herdr() == str(default_bin)

    custom_dir = tmp_path / "custom-bin"
    custom_dir.mkdir()
    custom_bin = custom_dir / "herdr"
    custom_bin.write_text("#!/bin/sh\n")
    custom_bin.chmod(0o755)
    monkeypatch.setenv("HERDR_INSTALL_DIR", str(custom_dir))
    assert herdr.find_herdr() == str(custom_bin)

    monkeypatch.setattr(herdr.os, "name", "nt")
    monkeypatch.setattr(herdr, "Path", PosixPath)
    monkeypatch.delenv("HERDR_INSTALL_DIR", raising=False)
    local_appdata = tmp_path / "LocalAppData"
    win_bin = local_appdata / "Programs" / "Herdr" / "bin" / "herdr.exe"
    win_bin.parent.mkdir(parents=True)
    win_bin.write_text("exe")
    monkeypatch.setenv("LOCALAPPDATA", str(local_appdata))
    assert herdr.find_herdr() == str(win_bin)


def test_install_herdr_downloads_runs_and_cleans_temp(tmp_path, monkeypatch):
    install_dir = tmp_path / "bin"
    monkeypatch.setenv("HERDR_INSTALL_DIR", str(install_dir))
    monkeypatch.setattr(herdr.shutil, "which", lambda name: None)

    seen: dict[str, Any] = {}

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    def fake_urlopen(url, timeout=None):
        seen["url"] = url
        seen["url_timeout"] = timeout
        return FakeResponse(b"#!/bin/sh\necho installing\n")

    def fake_run(cmd, check=False, stdout=None, timeout=None):
        seen["cmd"] = cmd
        seen["stdout"] = stdout
        seen["run_timeout"] = timeout
        temp_file = Path(cmd[-1])
        seen["temp_path"] = temp_file
        assert temp_file.is_file()
        assert b"echo installing" in temp_file.read_bytes()
        install_dir.mkdir(parents=True, exist_ok=True)
        binary = install_dir / "herdr"
        binary.write_text("#!/bin/sh\n")
        binary.chmod(0o755)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(herdr.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(herdr.subprocess, "run", fake_run)

    result = herdr.install_herdr(output=sys.stderr, timeout=45)
    assert result == str(install_dir / "herdr")
    assert seen["url"] == herdr.POSIX_INSTALL_URL
    assert seen["cmd"][0] == "sh"
    assert seen["stdout"] is sys.stderr
    assert seen["run_timeout"] == 45
    assert not Path(seen["temp_path"]).exists()

    # Windows branch uses install.ps1 and powershell.exe
    win_seen: dict[str, Any] = {}
    win_dir = tmp_path / "win-bin"
    monkeypatch.setattr(herdr.os, "name", "nt")
    monkeypatch.setattr(herdr, "Path", PosixPath)
    monkeypatch.setenv("HERDR_INSTALL_DIR", str(win_dir))

    def fake_win_urlopen(url, timeout=None):
        win_seen["url"] = url
        return FakeResponse(b"Write-Host installing\n")

    def fake_win_run(cmd, check=False, stdout=None, timeout=None):
        win_seen["cmd"] = cmd
        win_dir.mkdir(parents=True, exist_ok=True)
        (win_dir / "herdr.exe").write_text("exe")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(herdr.urllib.request, "urlopen", fake_win_urlopen)
    monkeypatch.setattr(herdr.subprocess, "run", fake_win_run)

    win_result = herdr.install_herdr(output=sys.stderr)
    assert win_result == str(win_dir / "herdr.exe")
    assert win_seen["url"] == herdr.WINDOWS_INSTALL_URL
    assert win_seen["cmd"][:5] == ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
    assert str(win_seen["cmd"][5]).endswith(".ps1")
    assert not PosixPath(win_seen["cmd"][5]).exists()


def test_install_herdr_cleans_temp_on_failure_and_raises_if_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("HERDR_INSTALL_DIR", str(tmp_path / "empty"))
    monkeypatch.setattr(herdr.shutil, "which", lambda name: None)

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    monkeypatch.setattr(herdr.urllib.request, "urlopen", lambda url, timeout=None: FakeResponse(b"script"))

    recorded_temp: list[Path] = []

    def failing_run(cmd, **kwargs):
        recorded_temp.append(Path(cmd[-1]))
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(herdr.subprocess, "run", failing_run)
    with pytest.raises(subprocess.CalledProcessError):
        herdr.install_herdr()
    assert len(recorded_temp) == 1
    assert not recorded_temp[0].exists()

    monkeypatch.setattr(herdr.subprocess, "run", lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, 0))
    with pytest.raises(RuntimeError, match="herdr executable was not found"):
        herdr.install_herdr()


def test_link_herdr_config_fresh_idempotent_and_backups(tmp_path, monkeypatch):
    dest = tmp_path / "config" / "herdr" / "config.toml"
    monkeypatch.setenv("HERDR_CONFIG_PATH", str(dest))

    assert herdr.link_herdr_config(FRAMEWORK_ROOT) is True
    assert dest.is_symlink()
    assert herdr.is_config_link(dest, herdr.herdr_config_source(FRAMEWORK_ROOT))

    assert herdr.link_herdr_config(FRAMEWORK_ROOT) is False
    assert [p.name for p in dest.parent.iterdir()] == ["config.toml"]

    # Replace with a regular user file and verify backup + notice
    dest.unlink()
    dest.write_text('prefix = "ctrl+a"\n', encoding="utf-8")
    stream = io.StringIO()
    assert herdr.link_herdr_config(FRAMEWORK_ROOT, output=stream) is True
    assert dest.is_symlink()
    assert "Backed up existing Herdr config" in stream.getvalue()
    backups = [p for p in dest.parent.iterdir() if p.name.startswith("config.toml.backup-")]
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == 'prefix = "ctrl+a"\n'

    # Replace with a dangling symlink and verify it is backed up and replaced
    dest.unlink()
    dest.symlink_to(tmp_path / "does-not-exist.toml")
    assert herdr.link_herdr_config(FRAMEWORK_ROOT) is True
    assert dest.is_symlink()
    assert herdr.is_config_link(dest, herdr.herdr_config_source(FRAMEWORK_ROOT))
    backups = [p for p in dest.parent.iterdir() if p.name.startswith("config.toml.backup-")]
    assert len(backups) == 2
    assert any(b.is_symlink() for b in backups)


def test_link_herdr_config_restores_backup_on_failure(tmp_path, monkeypatch):
    dest = tmp_path / "herdr" / "config.toml"
    dest.parent.mkdir(parents=True)
    dest.write_text("user-owned = true\n", encoding="utf-8")
    monkeypatch.setenv("HERDR_CONFIG_PATH", str(dest))

    def fail_symlink(self, target, target_is_directory=False):
        raise OSError(errno.EACCES, "permission denied")

    monkeypatch.setattr(Path, "symlink_to", fail_symlink)
    with pytest.raises(OSError, match="permission denied"):
        herdr.link_herdr_config(FRAMEWORK_ROOT)

    assert dest.is_file()
    assert not dest.is_symlink()
    assert dest.read_text(encoding="utf-8") == "user-owned = true\n"
    assert [p.name for p in dest.parent.iterdir()] == ["config.toml"]


def test_link_herdr_config_windows_hardlink_fallback(tmp_path, monkeypatch):
    root = tmp_path / "root"
    source = root / "scripts" / "herdr" / "config.toml"
    source.parent.mkdir(parents=True)
    source.write_text('[keys]\nprefix = "ctrl+b"\n', encoding="utf-8")
    dest = tmp_path / "herdr" / "config.toml"
    monkeypatch.setenv("HERDR_CONFIG_PATH", str(dest))

    def win_privilege_error(self, target, target_is_directory=False):
        err = OSError("A required privilege is not held by the client")
        err.winerror = 1314  # type: ignore[attr-defined]
        raise err

    monkeypatch.setattr(Path, "symlink_to", win_privilege_error)
    assert herdr.link_herdr_config(root) is True
    assert not dest.is_symlink()
    assert dest.is_file()
    assert dest.samefile(source)
    assert herdr.is_config_link(dest, source)
    assert herdr.link_herdr_config(root) is False

    assert herdr.unlink_herdr_config(root) is True
    assert not dest.exists()
    assert source.is_file()


def test_is_config_link_handles_broken_and_loop_symlinks(tmp_path):
    source = tmp_path / "source.toml"
    dangling_to_source = tmp_path / "link_to_missing_source.toml"
    dangling_to_source.symlink_to(source)
    assert herdr.is_config_link(dangling_to_source, source) is True

    dangling_other = tmp_path / "link_other.toml"
    dangling_other.symlink_to(tmp_path / "other.toml")
    assert herdr.is_config_link(dangling_other, source) is False

    loop_a = tmp_path / "loop_a"
    loop_b = tmp_path / "loop_b"
    loop_a.symlink_to(loop_b)
    loop_b.symlink_to(loop_a)
    assert herdr.is_config_link(loop_a, source) is False


def test_unlink_herdr_config_only_removes_managed_links(tmp_path, monkeypatch):
    dest = tmp_path / "herdr" / "config.toml"
    dest.parent.mkdir(parents=True)
    monkeypatch.setenv("HERDR_CONFIG_PATH", str(dest))

    # Unrelated regular file stays untouched
    dest.write_text("custom = true\n", encoding="utf-8")
    assert herdr.unlink_herdr_config(FRAMEWORK_ROOT) is False
    assert dest.is_file()

    # Symlink to another file stays untouched
    other = tmp_path / "other.toml"
    other.write_text("other = true\n", encoding="utf-8")
    dest.unlink()
    dest.symlink_to(other)
    assert herdr.unlink_herdr_config(FRAMEWORK_ROOT) is False
    assert dest.is_symlink()

    # Symlink to managed source is removed
    dest.unlink()
    dest.symlink_to(herdr.herdr_config_source(FRAMEWORK_ROOT))
    assert herdr.unlink_herdr_config(FRAMEWORK_ROOT) is True
    assert not dest.exists() and not dest.is_symlink()


def test_ensure_herdr_install_reload_and_update_behavior(tmp_path, monkeypatch):
    dest = tmp_path / "herdr" / "config.toml"
    monkeypatch.setenv("HERDR_CONFIG_PATH", str(dest))
    calls: list[tuple[str, object]] = []

    # Case 1: missing herdr -> installs, links config, reloads, skips immediate update
    monkeypatch.setattr(herdr, "find_herdr", lambda: None)
    monkeypatch.setattr(
        herdr,
        "install_herdr",
        lambda *, output=None, timeout=120: (calls.append(("install", output)), "/fake/herdr")[1],
    )
    monkeypatch.setattr(herdr, "reload_herdr_config", lambda h, *, timeout=5: calls.append(("reload", h)))
    monkeypatch.setattr(
        herdr, "update_herdr", lambda h, *, output=None, timeout=20: calls.append(("update", h))
    )

    herdr.ensure_herdr(FRAMEWORK_ROOT, update=True, output=sys.stderr)
    assert calls == [("install", sys.stderr), ("reload", "/fake/herdr")]
    assert dest.is_symlink()

    # Case 2: already installed & config linked -> plain update only (no reload)
    calls.clear()
    subprocess_cmds: list[list[str]] = []

    def fake_subprocess_run(cmd, **kwargs):
        subprocess_cmds.append(cmd)
        if cmd[1:] == ["server", "reload-config"]:
            raise subprocess.TimeoutExpired(cmd, 5)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.undo()
    monkeypatch.setenv("HERDR_CONFIG_PATH", str(dest))
    monkeypatch.setattr(herdr, "find_herdr", lambda: "/fake/herdr")
    monkeypatch.setattr(herdr.subprocess, "run", fake_subprocess_run)

    herdr.ensure_herdr(FRAMEWORK_ROOT, update=True, reload_config=False, output=sys.stderr)
    assert subprocess_cmds == [["/fake/herdr", "update"]]
    assert "--handoff" not in subprocess_cmds[0]

    # Case 3: reload_config=True triggers reload-config (and silently ignores reload failure)
    subprocess_cmds.clear()
    herdr.ensure_herdr(FRAMEWORK_ROOT, update=True, reload_config=True, output=sys.stderr)
    assert subprocess_cmds == [["/fake/herdr", "server", "reload-config"], ["/fake/herdr", "update"]]


def test_install_script_standalone_and_end_to_end(tmp_path, monkeypatch):
    if os.name != "posix":
        pytest.skip("POSIX launcher installation test")

    # Verify standalone install.py has no non-stdlib top-level imports when isolated
    standalone = tmp_path / "standalone_install.py"
    shutil.copy2(SCRIPTS_DIR / "install.py", standalone)
    check = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                f"import importlib.util; "
                f"s = importlib.util.spec_from_file_location('s', {str(standalone)!r}); "
                f"m = importlib.util.module_from_spec(s); s.loader.exec_module(m)"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert check.returncode == 0

    bare, _ = _create_bare_framework_repo(tmp_path)
    root = tmp_path / ".coding"
    link_dir = tmp_path / "path-bin"
    link_dir.mkdir()
    herdr_log = tmp_path / "herdr.jsonl"
    _write_fake_herdr(link_dir, herdr_log)
    config_dest = tmp_path / "herdr-cfg" / "config.toml"

    monkeypatch.setattr(install_mod, "ROOT", root)
    monkeypatch.setattr(install_mod, "BIN", root / "bin")
    monkeypatch.setattr(install_mod, "REPO", str(bare))
    monkeypatch.setattr(install_mod, "link_directories", lambda: [link_dir])
    monkeypatch.setenv("PATH", f"{link_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("HERDR_CONFIG_PATH", str(config_dest))

    install_mod.install()
    assert (root / "bin" / "cfw").is_file()
    assert (link_dir / "cfw").is_symlink()
    assert config_dest.is_symlink()
    assert config_dest.resolve() == (root / "scripts" / "herdr" / "config.toml").resolve()
    # Install should NOT run `herdr update`, only reload-config on fresh link
    recorded = [json.loads(line) for line in herdr_log.read_text(encoding="utf-8").splitlines()]
    assert recorded == [["server", "reload-config"]]

    # Re-running install pulls cleanly and leaves config link intact without backups
    install_mod.install()
    assert [p.name for p in config_dest.parent.iterdir()] == ["config.toml"]


def test_launch_script_herdr_update_stderr_reload_and_skip_cases(tmp_path):
    if os.name != "posix":
        pytest.skip("POSIX launcher subprocess test")

    bare, work = _create_bare_framework_repo(tmp_path)
    installed = tmp_path / "installed-cfw"
    _git(tmp_path, "clone", "--branch", "main", str(bare), str(installed))

    project = tmp_path / "proj"
    (project / ".coding").mkdir(parents=True)
    (project / ".coding" / "project.toml").write_text("", encoding="utf-8")
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    fake_bin = tmp_path / "bin"
    herdr_log = tmp_path / "herdr.jsonl"
    _write_fake_herdr(fake_bin, herdr_log)
    config_dest = tmp_path / "herdr-config" / "config.toml"

    base_env = {
        **os.environ,
        "HOME": str(fake_home),
        "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
        "HERDR_CONFIG_PATH": str(config_dest),
    }

    def run_launch(*args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        env = {**base_env, **(extra_env or {})}
        return subprocess.run(
            [sys.executable, str(installed / "scripts" / "launch.py"), *args],
            cwd=project,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )

    # 1. --help and -h skip Herdr check/update completely
    for flag in ("--help", "-h"):
        res = run_launch(flag)
        assert res.returncode == 0
        assert "usage: cfw" in res.stdout
        assert not herdr_log.exists()
        assert not config_dest.exists()

    # 2. First `cfw status` links config, reloads config, runs plain `herdr update`, keeps stdout clean
    res = run_launch("status")
    assert res.returncode == 0
    assert f"{project} [unset]" in res.stdout
    assert "herdr update stdout" not in res.stdout
    assert "herdr update stdout" in res.stderr
    assert config_dest.is_symlink()
    assert config_dest.resolve() == (installed / "scripts" / "herdr" / "config.toml").resolve()
    recorded = [json.loads(line) for line in herdr_log.read_text(encoding="utf-8").splitlines()]
    assert recorded == [["server", "reload-config"], ["update"]]

    # 3. Second `cfw status` with no git change only runs `herdr update`
    herdr_log.unlink()
    res = run_launch("status")
    assert res.returncode == 0
    recorded = [json.loads(line) for line in herdr_log.read_text(encoding="utf-8").splitlines()]
    assert recorded == [["update"]]

    # 4. New commit on origin advances HEAD -> triggers reload-config + update
    herdr_log.unlink()
    (work / "README_CHANGE.txt").write_text("updated\n", encoding="utf-8")
    _git(work, "add", "README_CHANGE.txt")
    _git(work, "commit", "-m", "update")
    _git(work, "push", str(bare), "main")
    res = run_launch("status")
    assert res.returncode == 0
    recorded = [json.loads(line) for line in herdr_log.read_text(encoding="utf-8").splitlines()]
    assert recorded == [["server", "reload-config"], ["update"]]

    # 5. Soft-fail on Herdr update error warns to stderr without blocking `cfw status`
    herdr_log.unlink()
    res = run_launch("status", extra_env={"FAKE_HERDR_FAIL_UPDATE": "1"})
    assert res.returncode == 0
    assert f"{project} [unset]" in res.stdout
    assert "Herdr check/update failed, continuing" in res.stderr

    # 6. `uninstall` skips both git pull and Herdr check/update
    herdr_log.unlink()
    (work / "UNPULLED.txt").write_text("later\n", encoding="utf-8")
    _git(work, "add", "UNPULLED.txt")
    _git(work, "commit", "-m", "later")
    _git(work, "push", str(bare), "main")
    head_before = _git(installed, "rev-parse", "HEAD")

    fake_uninstaller = fake_home / ".coding" / "scripts" / "uninstall.py"
    fake_uninstaller.parent.mkdir(parents=True)
    fake_uninstaller.write_text('print("stub-uninstall")\n', encoding="utf-8")
    res = run_launch("uninstall")
    assert res.returncode == 0
    assert "stub-uninstall" in res.stdout
    assert not herdr_log.exists()
    assert _git(installed, "rev-parse", "HEAD") == head_before


def test_uninstall_script_removes_managed_config_link_and_preserves_user_files(tmp_path, monkeypatch):
    bare, _ = _create_bare_framework_repo(tmp_path)
    root = tmp_path / ".coding"
    _git(tmp_path, "clone", "--branch", "main", str(bare), str(root))
    bin_dir = root / "bin"
    bin_dir.mkdir()
    launcher = bin_dir / ("cfw.cmd" if os.name == "nt" else "cfw")
    launcher.write_text("#!/bin/sh\n", encoding="utf-8")
    link_dir = tmp_path / "path-bin"
    link_dir.mkdir()
    launcher_link = link_dir / launcher.name
    launcher_link.symlink_to(launcher)

    fake_herdr = link_dir / "herdr"
    fake_herdr.write_text("#!/bin/sh\n", encoding="utf-8")

    config_dest = tmp_path / "herdr-cfg" / "config.toml"
    config_dest.parent.mkdir(parents=True)
    backup_file = config_dest.parent / "config.toml.backup-20261206000000-1"
    backup_file.write_text("old-user-config = true\n", encoding="utf-8")
    config_dest.symlink_to(root / "scripts" / "herdr" / "config.toml")

    monkeypatch.setattr(uninstall_mod, "ROOT", root)
    monkeypatch.setattr(uninstall_mod, "BIN", bin_dir)
    monkeypatch.setattr(uninstall_mod, "REPO", str(bare))
    monkeypatch.setattr(uninstall_mod, "link_directories", lambda: [link_dir])
    monkeypatch.setenv("HERDR_CONFIG_PATH", str(config_dest))

    # Dirty checkout aborts before touching launcher link, Herdr config link, or ROOT
    (root / "untracked.txt").write_text("dirty\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="Save local changes"):
        uninstall_mod.uninstall()
    assert root.exists()
    assert launcher_link.is_symlink()
    assert config_dest.is_symlink()
    (root / "untracked.txt").unlink()

    # Clean checkout removes ROOT, launcher link, and managed Herdr config link
    uninstall_mod.uninstall()
    assert not root.exists()
    assert not launcher_link.exists()
    assert not config_dest.exists() and not config_dest.is_symlink()
    assert backup_file.is_file()
    assert fake_herdr.is_file()

    # Unrelated user config file is preserved on uninstall
    _git(tmp_path, "clone", "--branch", "main", str(bare), str(root))
    config_dest.write_text("user-owned = true\n", encoding="utf-8")
    uninstall_mod.uninstall()
    assert not root.exists()
    assert config_dest.is_file()
    assert config_dest.read_text(encoding="utf-8") == "user-owned = true\n"
