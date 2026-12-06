import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = (ROOT / "bin" / "job-helper").read_text(encoding="utf-8")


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
    assert '"$(checksum "$scratch/uv.tar.gz")" != "$sum"' in LAUNCHER
