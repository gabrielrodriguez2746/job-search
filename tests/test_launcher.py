import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = (ROOT / "scripts" / "job-helper").read_text(encoding="utf-8")


def pins(text: str) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for name, version in re.findall(r"^([A-Za-z0-9_.-]+)==([^\s;\\]+)", text, re.MULTILINE):
        found.setdefault(name.lower().replace("_", "-"), set()).add(version)
    return found


def test_lock_pins_every_requirement_at_its_version():
    wanted = pins((ROOT / "requirements.txt").read_text(encoding="utf-8"))
    locked = pins((ROOT / "requirements.lock").read_text(encoding="utf-8"))
    assert wanted and all(locked.get(name) == versions for name, versions in wanted.items())


def test_every_locked_library_has_a_hash():
    lock = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    entries = re.split(r"\n(?=[A-Za-z0-9_.-]+==)", lock.split("\n\n", 1)[1].strip())
    assert len(entries) == sum(len(v) for v in pins(lock).values())
    assert all("--hash=sha256:" in entry for entry in entries)


def test_launcher_installs_only_hashed_wheels_from_the_lock():
    assert '--require-hashes --only-binary :all:' in LAUNCHER and '-r "$LOCK"' in LAUNCHER
    assert 'checksum "$LOCK" > "$STAMP"' in LAUNCHER


def test_uv_is_pinned_and_checked():
    assert "releases/latest" not in LAUNCHER
    version = re.search(r"^UV_VERSION=(\d+\.\d+\.\d+)$", LAUNCHER, re.MULTILINE)
    assert version and f"releases/tag/{version[1]}" in LAUNCHER
    builds = re.findall(r'echo "([a-z0-9_-]+) ([0-9a-f]{64})"', LAUNCHER)
    assert {target for target, _ in builds} == {"x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
                                               "aarch64-apple-darwin", "x86_64-apple-darwin"}
    assert '[ "$got" != "$sum" ]' in LAUNCHER


def stub(folder: Path, name: str, body: str) -> None:
    path = folder / name
    path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def machine(tmp_path):
    """A computer with no usable Python and a curl that returns a bad file, as far as the launcher sees."""
    bin_dir = tmp_path / "stubs"
    bin_dir.mkdir()
    for name in ["python3", "python3.11", "python3.12", "python3.13", "python3.14"]:
        stub(bin_dir, name, "exit 1")
    # curl -fsSL -o FILE URL: write junk, or write half a file and fail, as CURL_MODE says
    stub(bin_dir, "curl", 'while [ "$1" != "-o" ]; do shift; done; echo junk > "$2"; '
                          '[ "$CURL_MODE" = fail ] && exit 22; exit 0')
    home = tmp_path / "home"

    def run(curl_mode="junk"):
        env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path), "JOB_HELPER_HOME": str(home),
               "CURL_MODE": curl_mode}
        return subprocess.run([str(ROOT / "scripts" / "job-helper"), "check"], env=env, cwd=tmp_path,
                              capture_output=True, text=True, timeout=60)
    return bin_dir, home, run


def leftovers(home: Path) -> list[str]:
    return sorted(p.name for p in home.iterdir()) if home.exists() else []


@pytest.mark.skipif(sys.platform == "win32", reason="the launcher is a POSIX shell script")
def test_a_download_that_fails_its_checksum_is_refused_and_removed(machine):
    _, home, run = machine
    result = run()
    assert result.returncode == 1
    assert "doesn't match its published checksum" in result.stderr and "lines above say why" in result.stderr
    assert leftovers(home) == []


@pytest.mark.skipif(sys.platform == "win32", reason="the launcher is a POSIX shell script")
def test_a_broken_download_leaves_nothing_behind(machine):
    _, home, run = machine
    (home / "uv").mkdir(parents=True)  # an unpinned uv left by an older launcher
    result = run(curl_mode="fail")
    assert result.returncode == 1 and "published checksum" not in result.stderr
    assert leftovers(home) == []


@pytest.mark.skipif(sys.platform == "win32", reason="the launcher is a POSIX shell script")
def test_libraries_that_wont_install_on_this_python_fall_back_to_uv(machine):
    bin_dir, home, run = machine
    # Python 3.13 makes a venv, but pip in it refuses the locked wheels
    stub(bin_dir, "python3.13", 'case "$1" in --version) echo "Python 3.13.0";; -c) exit 0;; '
                               '-m) mkdir -p "$3/bin"; printf "#!/bin/sh\\nexit 1\\n" > "$3/bin/python"; '
                               'chmod +x "$3/bin/python";; esac')
    result = run()
    assert "don't install on Python 3.13.0; trying Python 3.12 instead" in result.stderr
    assert "getting Python with uv" in result.stderr and result.returncode == 1
    assert leftovers(home) == []
